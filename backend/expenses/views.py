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
from core.throttling import DbScopedRateThrottle
from treks.models import Trek, TrekMember

from .models import Expense, Settlement
from .serializers import (
    BalanceSerializer,
    ExpenseCreateSerializer,
    ExpenseSerializer,
    SettlementCreateSerializer,
    SettlementSerializer,
)
from .services import compute_balances, create_expense, share_amount, simplify_debts


def _organizer(user, trek_slug: str) -> bool:
    return user.is_superuser or TrekMember.objects.filter(
        trek__slug=trek_slug, user=user, role=TrekMember.Role.HOST
    ).exists()


class ExpenseViewSet(ModelViewSet):
    """Expenses on a trek: members create, hosts edit/delete."""

    throttle_classes = [DbScopedRateThrottle]
    throttle_scope = "write"
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    filterset_fields = ("category", "paid_by")
    ordering_fields = ("expense_date", "created_at", "amount")

    def get_permissions(self):
        if self.action in ("list", "retrieve", "create"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def get_serializer_class(self):
        if self.action == "create":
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
        return Response(
            ExpenseSerializer(expense, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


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
    throttle_classes = [DbScopedRateThrottle]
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
        return Response(
            SettlementSerializer(settlement, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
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
