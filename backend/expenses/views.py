"""Expense API: list/create, balances + simplified transfers, settlements, CSV export.

Any member logs expenses and settlements; hosts moderate everything.
"""

import csv
from decimal import Decimal

from django.contrib.auth import get_user_model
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
from core.throttling import SCOPED_THROTTLES
from notifications.services import notify
from treks.models import Trek, TrekMember, active_users

from .models import Expense, Settlement
from .serializers import (
    BalanceSerializer,
    ExpenseCreateSerializer,
    ExpenseSerializer,
    IdentityField,
    SettlementCreateSerializer,
    SettlementSerializer,
)
from .services import (
    compute_balances,
    create_expense,
    ledger_user_ids,
    share_amount,
    simplify_debts,
    update_expense,
)


def _organizer(user, trek_slug: str) -> bool:
    return user.is_superuser or TrekMember.objects.filter(
        trek__slug=trek_slug, user=user, role=TrekMember.Role.HOST
    ).exists()


def _csv_text(value: str) -> str:
    """Keep user text as text: spreadsheets run cells starting with these as formulas."""
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


class ExpenseViewSet(ModelViewSet):
    """Expenses on a trek: members create, payers and hosts edit, hosts delete."""

    # Edits are PATCH only.
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    throttle_classes = SCOPED_THROTTLES
    throttle_scope = "write"
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    filterset_fields = ("category", "paid_by")
    ordering_fields = ("expense_date", "created_at", "amount")

    def get_permissions(self):
        if self.action in ("list", "retrieve", "create", "partial_update"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def get_serializer_class(self):
        if self.action in ("create", "partial_update"):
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
        notify(
            active_users(trek, exclude=expense.paid_by),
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
        """PATCH — the payer (or a host) edits the expense."""
        expense = self.get_object()
        is_organizer = _organizer(request.user, self.kwargs["trek_slug"])
        if not (is_organizer or expense.paid_by_id == request.user.pk):
            raise exceptions.PermissionDenied("Only the payer or a host can edit this expense.")
        serializer = ExpenseCreateSerializer(
            expense, data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        paid_by = data.pop("paid_by", None)
        if paid_by is not None:
            data["paid_by_id"] = paid_by
        update_expense(expense, request.user, data)
        expense = self.get_object()  # re-read: the shares prefetched above are stale
        return Response(ExpenseSerializer(expense, context={"request": request}).data)


@api_view(["GET"])
def balances_view(request, trek_slug: str):
    """GET /treks/{slug}/expenses/balances/ → net balances + suggested transfers."""
    from core.permissions import _is_member

    trek = get_object_or_404(Trek, slug=trek_slug)
    if not request.user.is_superuser and not _is_member(request.user, trek.slug):
        raise exceptions.PermissionDenied("You are not a participant of this trek.")

    rows = compute_balances(trek)
    users = (
        get_user_model().objects.select_related("profile").in_bulk([row["user_id"] for row in rows])
    )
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
    throttle_classes = SCOPED_THROTTLES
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
        from_user_id = serializer.validated_data.get("from_user") or request.user.pk
        if (
            from_user_id != request.user.pk
            and to_user_id != request.user.pk
            and not _organizer(request.user, trek.slug)
        ):
            raise exceptions.PermissionDenied("Only a host or the person who was paid can record this payment.")
        if from_user_id == to_user_id:
            raise exceptions.ValidationError({"to_user": "Cannot settle with yourself."})
        # Someone who left or was removed can still pay and be paid back.
        ledger = ledger_user_ids(trek)
        for field, user_id in (("to_user", to_user_id), ("from_user", from_user_id)):
            if user_id not in ledger and user_id != request.user.pk:
                raise exceptions.ValidationError({field: "Not a member of this trek."})
        settlement = Settlement.objects.create(
            trek=trek,
            from_user_id=from_user_id,
            to_user_id=to_user_id,
            amount=serializer.validated_data["amount"],
            note=serializer.validated_data.get("note", ""),
            created_by=request.user,
        )
        note = f" ({settlement.note[:80]})" if settlement.note else "."
        payer, payee, recorder = settlement.from_user, settlement.to_user, request.user
        by = "" if recorder == payer else f"{recorder.display_name} recorded: "
        # Push: whoever did not record it learns about the payment.
        for person, text in (
            (payee, f"{recorder.display_name} recorded a payment to you" if not by else f"{by}{payer.display_name} paid you"),
            (payer, f"{by}you paid {payee.display_name}"),
        ):
            if person == recorder:
                continue
            notify(
                [person],
                "expense_settled",
                title=f"₹ {settlement.amount} settled — {trek.title}",
                body=text + note,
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
    from core.permissions import _is_member

    trek = get_object_or_404(Trek, slug=trek_slug)
    if not (request.user.is_superuser or _is_member(request.user, trek.slug)):
        raise exceptions.PermissionDenied("You are not a participant of this trek.")

    expenses = list(
        Expense.objects.filter(trek=trek)
        .select_related("paid_by", "paid_by__profile")
        .prefetch_related("shares__member__profile")
    )

    def member_row(user) -> dict:
        return by_member.setdefault(
            user.pk, {"user": user, "paid": Decimal("0.00"), "owed": Decimal("0.00")}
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
        member_row(expense.paid_by)["paid"] += expense.amount
        for share in expense.shares.all():
            member_row(share.member)["owed"] += share_amount(expense, share)

    identity = IdentityField()
    member_rows = [
        {
            "user": identity.to_representation(row["user"]),
            "paid": str(row["paid"]),
            "owed": str(row["owed"]),
        }
        for row in by_member.values()
    ]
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
                _csv_text(expense.paid_by.display_name),
                str(expense.amount),
                expense.category,
                _csv_text(expense.description),
                _csv_text(expense.notes),
                expense.split_type,
                _csv_text(shares_text),
            ]
        )
        total += expense.amount
    writer.writerow([])
    writer.writerow(["", "TOTAL", str(total), "", "", "", "", ""])
    return response
