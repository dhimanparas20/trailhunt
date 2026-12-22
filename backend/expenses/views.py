"""Expense API: list/create, balances + simplified transfers, settlements, CSV export.

Any member logs expenses and settlements; hosts moderate everything.
"""

import csv
from decimal import Decimal

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import exceptions, permissions, status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from core.filters import SafeOrderingFilter
from core.pagination import StandardPagination
from core.permissions import IsTrekHost, IsTrekMember
from core.throttling import RedisScopedRateThrottle
from notifications.services import notify
from treks.models import Trek, TrekMember

from .models import Expense, Settlement
from .serializers import (
    BalanceSerializer,
    ExpenseCreateSerializer,
    ExpenseSerializer,
    SettlementCreateSerializer,
    SettlementSerializer,
)
from .services import compute_balances, create_expense, share_amount, simplify_debts, update_expense


def _organizer(user, trek_slug: str) -> bool:
    return user.is_superuser or TrekMember.objects.filter(
        trek__slug=trek_slug, user=user, role=TrekMember.Role.HOST
    ).exists()


class ExpenseViewSet(ModelViewSet):
    """Expenses on a trek: members create, hosts edit/delete."""

    throttle_classes = [RedisScopedRateThrottle]
    throttle_scope = "write"
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    filterset_fields = ("category", "paid_by")
    ordering_fields = ("expense_date", "created_at", "amount")

    def get_permissions(self):
        if self.action in ("list", "retrieve", "create", "partial_update", "update"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return ExpenseCreateSerializer
        return ExpenseSerializer

    def get_queryset(self):
        return (
            Expense.objects.filter(trek__slug=self.kwargs["trek_slug"])
            .select_related("trek", "paid_by", "paid_by__profile")
            .prefetch_related("shares__member__profile")
        )

    def create(self, request, *args, **kwargs):
        serializer = ExpenseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        data["paid_by_id"] = data.pop("paid_by", None)
        expense = create_expense(trek, request.user, data)
        # Push: the crew learns a new spend hit the ledger.
        members = [
            membership.user
            for membership in trek.members.select_related("user").exclude(user=expense.paid_by)
        ]
        notify(
            members,
            "new_expense",
            title=f"₹{expense.amount} logged — {trek.title}",
            body=f"{expense.paid_by.display_name}: {expense.description[:120] or expense.get_category_display()}.",
            url=f"/trek/{trek.slug}/expenses",
            trek_title=trek.title,
        )
        return Response(
            ExpenseSerializer(expense, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request, *args, **kwargs):
        """PATCH — the payer (or a host) rewrites the expense; shares rebuilt."""
        expense = self.get_object()
        is_organizer = _organizer(request.user, self.kwargs["trek_slug"])
        if not (is_organizer or expense.paid_by_id == request.user.pk):
            raise exceptions.PermissionDenied("Only the payer or a host can edit this expense.")
        serializer = ExpenseCreateSerializer(
            expense, data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        # Fill defaults from the current expense so a partial patch works.
        data.setdefault("amount", expense.amount)
        data.setdefault("split_type", expense.split_type)
        data.setdefault("category", expense.category)
        data.setdefault("description", expense.description)
        data.setdefault("notes", expense.notes)
        data.setdefault("expense_date", expense.expense_date)
        paid_by = data.pop("paid_by", None)
        if paid_by is not None:
            data["paid_by_id"] = paid_by
        expense = update_expense(expense, request.user, data)
        return Response(ExpenseSerializer(expense, context={"request": request}).data)


@api_view(["GET"])
def balances_view(request, trek_slug: str):
    """GET /treks/{slug}/expenses/balances/ → net balances + suggested transfers."""
    trek = get_object_or_404(Trek, slug=trek_slug)
    if not request.user.is_superuser and not TrekMember.objects.filter(
        trek=trek, user=request.user
    ).exists():
        raise exceptions.PermissionDenied("You are not a participant of this trek.")

    rows = compute_balances(trek)
    users = {
        membership.user_id: membership.user
        for membership in trek.members.select_related("user", "user__profile")
    }
    for row in rows:
        row["user"] = users[row["user_id"]]

    balances = BalanceSerializer(rows, many=True).data
    transfers = simplify_debts(rows)
    for transfer in transfers:
        transfer["from_user"] = users[transfer["from_user_id"]].display_name
        transfer["to_user"] = users[transfer["to_user_id"]].display_name

    return Response({"balances": balances, "suggested_transfers": transfers})


class SettlementViewSet(ModelViewSet):
    """Direct repayments between members."""

    serializer_class = SettlementSerializer
    throttle_classes = [RedisScopedRateThrottle]
    throttle_scope = "write"
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    ordering_fields = ("created_at", "amount")

    def get_permissions(self):
        # destroy is open to members; the destroy() method itself enforces
        # "host or the person who recorded it".
        if self.action in ("list", "retrieve", "create", "destroy"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def destroy(self, request, *args, **kwargs):
        """DELETE — hosts, superusers, or the member who recorded it can clear a settlement."""
        settlement = self.get_object()
        is_organizer = request.user.is_superuser or TrekMember.objects.filter(
            trek=settlement.trek, user=request.user, role=TrekMember.Role.HOST
        ).exists()
        if not is_organizer and settlement.created_by_id != request.user.pk:
            raise exceptions.PermissionDenied("Only hosts or the person who recorded it can clear this.")
        settlement.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    def get_queryset(self):
        return Settlement.objects.filter(trek__slug=self.kwargs["trek_slug"]).select_related(
            "from_user", "from_user__profile", "to_user", "to_user__profile"
        )

    def create(self, request, *args, **kwargs):
        serializer = SettlementCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        to_user_id = serializer.validated_data["to_user"]
        if not TrekMember.objects.filter(trek=trek, user_id=to_user_id).exists():
            raise exceptions.ValidationError({"to_user": "Not a member of this trek."})
        if to_user_id == request.user.pk:
            raise exceptions.ValidationError({"to_user": "Cannot settle with yourself."})
        settlement = Settlement.objects.create(
            trek=trek,
            from_user=request.user,
            to_user_id=to_user_id,
            amount=serializer.validated_data["amount"],
            note=serializer.validated_data.get("note", ""),
            created_by=request.user,
        )
        # Push: the recipient learns they've been repaid.
        from django.contrib.auth import get_user_model

        to_user = get_user_model().objects.filter(pk=to_user_id).first()
        if to_user:
            notify(
                [to_user],
                "expense_settled",
                title=f"₹ {settlement.amount} settled — {trek.title}",
                body=f"{request.user.display_name} recorded a payment to you"
                + (f" ({settlement.note[:80]})" if settlement.note else "."),
                url=f"/trek/{trek.slug}/expenses",
                trek_title=trek.title,
            )
        return Response(
            SettlementSerializer(settlement, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


@api_view(["GET"])
def expense_stats(request, trek_slug: str):
    """GET /treks/{slug}/expenses/stats/ — totals for the charts:
    by member (paid vs share), by category and by date."""
    trek = get_object_or_404(Trek, slug=trek_slug)
    if not (
        request.user.is_superuser
        or TrekMember.objects.filter(trek=trek, user=request.user).exists()
    ):
        raise exceptions.PermissionDenied("You are not a participant of this trek.")

    expenses = list(
        Expense.objects.filter(trek=trek)
        .select_related("paid_by", "paid_by__profile")
        .prefetch_related("shares")
    )

    total = Decimal("0.00")
    by_category: dict[str, Decimal] = {}
    by_date: dict[str, Decimal] = {}
    by_member: dict[int, dict] = {}
    for expense in expenses:
        total += expense.amount
        by_category[expense.category] = by_category.get(expense.category, Decimal("0.00")) + expense.amount
        day = str(expense.expense_date)
        by_date[day] = by_date.get(day, Decimal("0.00")) + expense.amount
        row = by_member.setdefault(
            expense.paid_by_id,
            {"user": {"user_id": expense.paid_by_id, "display_name": expense.paid_by.display_name, "avatar_url": getattr(expense.paid_by.profile, "avatar_url", None)}, "paid": Decimal("0.00"), "owed": Decimal("0.00")},
        )
        row["paid"] += expense.amount
        for share in expense.shares.all():
            if share.member_id == expense.paid_by_id:
                continue
            debtor = by_member.setdefault(
                share.member_id,
                {"user": None, "paid": Decimal("0.00"), "owed": Decimal("0.00")},
            )
            debtor["owed"] += share_amount(expense, share)
        # the payer also owes their own share
        own_share = sum(
            share_amount(expense, share)
            for share in expense.shares.all()
            if share.member_id == expense.paid_by_id
        )
        row["owed"] += own_share

    # Fill identities for members who only owe (no expenses paid).
    member_rows = []
    for user_id, row in by_member.items():
        if row["user"] is None:
            membership = trek.members.select_related("user", "user__profile").filter(user_id=user_id).first()
            row["user"] = (
                {"user_id": user_id, "display_name": membership.user.display_name, "avatar_url": getattr(membership.user.profile, "avatar_url", None)}
                if membership
                else {"user_id": user_id, "display_name": f"#{user_id}", "avatar_url": None}
            )
        member_rows.append(
            {
                "user": row["user"],
                "paid": str(row["paid"]),
                "owed": str(row["owed"]),
            }
        )
    member_rows.sort(key=lambda row: -Decimal(row["paid"]))

    return Response(
        {
            "total": str(total),
            "count": len(expenses),
            "by_category": [
                {"category": key, "total": str(value)} for key, value in sorted(by_category.items())
            ],
            "by_date": [
                {"date": key, "total": str(value)} for key, value in sorted(by_date.items())
            ],
            "by_member": member_rows,
        }
    )


@api_view(["GET"])
def export_expenses(request, trek_slug: str):
    """GET /treks/{slug}/expenses/export/ → CSV for the organizer (WhatsApp-able)."""
    trek = get_object_or_404(Trek, slug=trek_slug)
    if not _organizer(request.user, trek_slug):
        raise exceptions.PermissionDenied("Only trek hosts can export expenses.")

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{trek.slug}-expenses.csv"'

    writer = csv.writer(response)
    writer.writerow(["date", "paid_by", f"amount ({trek.currency})", "category", "description", "notes", "split_type", "split"])
    rows = (
        Expense.objects.filter(trek=trek)
        .select_related("paid_by", "paid_by__profile")
        .prefetch_related("shares__member__profile")
        .order_by("expense_date", "created_at")
    )
    total = Decimal("0.00")
    for expense in rows:
        shares_text = "; ".join(
            f"{share.member.display_name} ({share_amount(expense, share)})"
            for share in expense.shares.all()
        )
        writer.writerow(
            [
                expense.expense_date,
                expense.paid_by.display_name,
                str(expense.amount),
                expense.category,
                expense.description,
                expense.notes,
                expense.split_type,
                shares_text,
            ]
        )
        total += expense.amount
    writer.writerow([])
    writer.writerow(["", "TOTAL", str(total), "", "", "", "", ""])
    return response
