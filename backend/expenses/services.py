"""Expense math: share computation, net balances, simplified debt transfers.

All amounts are Decimal with 2 places. Equal splits distribute remainder
cents to the first members so shares always sum exactly to the expense.
"""

import logging
from collections.abc import Iterable
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework import exceptions

from treks.models import TrekMember

from .models import Expense, ExpenseShare

logger = logging.getLogger(__name__)

CENT = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def _money_floor(value) -> Decimal:
    """Round down to cents (equal-split base; remainder cents re-distributed)."""
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_DOWN)


def share_amount(expense: Expense, share: ExpenseShare) -> Decimal:
    """One member's owed amount for an expense share."""
    if expense.split_type == Expense.SplitType.EXACT:
        return _money(share.exact_amount or 0)
    if expense.split_type == Expense.SplitType.WEIGHTS:
        total_weight = sum(s.weight for s in expense.shares.all())
        if not total_weight:
            return Decimal("0.00")
        raw = (Decimal(expense.amount) * Decimal(share.weight)) / Decimal(total_weight)
        return _money(raw)
    # EQUAL: prefer the stored exact share (remainder cents are distributed
    # deterministically at creation time); fall back to a plain split.
    if share.exact_amount is not None:
        return _money(share.exact_amount)
    members_count = expense.shares.count()
    if not members_count:
        return Decimal("0.00")
    return _money(Decimal(expense.amount) / Decimal(members_count))


@transaction.atomic
def create_expense(trek, user, validated: dict) -> Expense:
    """Create an expense with validated shares (whitelist, BACKEND.md 5).

    ``validated`` must contain amount/split_type/shares (user ids + weight or
    exact amount) and paid_by (defaults to the caller).
    """
    member_ids = set(
        TrekMember.objects.filter(trek=trek).values_list("user_id", flat=True)
    )

    paid_by = validated.get("paid_by_id") or user.pk
    if paid_by not in member_ids:
        raise exceptions.ValidationError({"paid_by": "Payer must be a member of this trek."})

    split_type = validated["split_type"]
    raw_shares = validated.get("shares") or []

    if split_type == Expense.SplitType.EQUAL:
        if raw_shares:
            raise exceptions.ValidationError(
                {"shares": "Equal splits do not take explicit shares."}
            )
        split_member_ids = sorted(member_ids)
    else:
        if not raw_shares:
            raise exceptions.ValidationError(
                {"shares": "Provide who shares this expense and how."}
            )
        seen: set[int] = set()
        split_member_ids = []
        for entry in raw_shares:
            try:
                member_id = int(entry["user_id"])
            except (KeyError, TypeError, ValueError):
                raise exceptions.ValidationError({"shares": "Each share needs a user_id."}) from None
            if member_id not in member_ids:
                raise exceptions.ValidationError({"shares": "All sharers must be trek members."})
            if member_id in seen:
                raise exceptions.ValidationError({"shares": "Duplicate member in shares."})
            seen.add(member_id)
            split_member_ids.append(member_id)

    expense = Expense.objects.create(
        trek=trek,
        paid_by_id=paid_by,
        amount=validated["amount"],
        category=validated.get("category", Expense.Category.OTHER),
        description=validated.get("description", ""),
        notes=validated.get("notes", ""),
        split_type=split_type,
        expense_date=validated.get("expense_date") or timezone.localdate(),
        created_by=user,
    )

    _create_shares(expense, split_type, Decimal(validated["amount"]), split_member_ids, raw_shares)

    logger.info("Expense id=%s created on trek id=%s by user_id=%s", expense.pk, trek.pk, user.pk)
    return expense


@transaction.atomic
def update_expense(expense: Expense, user, validated: dict) -> Expense:
    """Rewrite an expense (payer or hosts only). Shares are rebuilt from the
    validated split payload — same rules as create_expense."""
    from treks.models import TrekMember  # noqa: F811 — local import mirrors create path

    trek = expense.trek
    member_ids = set(TrekMember.objects.filter(trek=trek).values_list("user_id", flat=True))
    paid_by = validated.get("paid_by_id") or expense.paid_by_id
    if paid_by not in member_ids:
        raise exceptions.ValidationError({"paid_by": "Payer must be a member of this trek."})

    split_type = validated["split_type"]
    raw_shares = validated.get("shares") or []

    if split_type == Expense.SplitType.EQUAL:
        if raw_shares:
            raise exceptions.ValidationError({"shares": "Equal splits do not take explicit shares."})
        split_member_ids = sorted(member_ids)
    else:
        if not raw_shares:
            raise exceptions.ValidationError({"shares": "Provide who shares this expense and how."})
        seen: set[int] = set()
        split_member_ids = []
        for entry in raw_shares:
            try:
                member_id = int(entry["user_id"])
            except (KeyError, TypeError, ValueError):
                raise exceptions.ValidationError({"shares": "Each share needs a user_id."}) from None
            if member_id not in member_ids:
                raise exceptions.ValidationError({"shares": "All sharers must be trek members."})
            if member_id in seen:
                raise exceptions.ValidationError({"shares": "Duplicate member in shares."})
            seen.add(member_id)
            split_member_ids.append(member_id)

    expense.paid_by_id = paid_by
    expense.amount = validated["amount"]
    expense.category = validated.get("category", expense.category)
    expense.description = validated.get("description", expense.description)
    expense.notes = validated.get("notes", expense.notes)
    expense.split_type = split_type
    expense.expense_date = validated.get("expense_date") or expense.expense_date
    expense.save()

    expense.shares.all().delete()
    _create_shares(expense, split_type, Decimal(validated["amount"]), split_member_ids, raw_shares)
    logger.info("Expense id=%s updated on trek id=%s by user_id=%s", expense.pk, trek.pk, user.pk)
    return expense


def _create_shares(expense, split_type, amount, split_member_ids, raw_shares) -> None:
    if split_type == Expense.SplitType.EQUAL:
        total_cents = int(amount * 100)
        base_cents = total_cents // len(split_member_ids)
        remainder = total_cents - base_cents * len(split_member_ids)
        for index, member_id in enumerate(split_member_ids):
            cents = base_cents + (1 if index < remainder else 0)
            ExpenseShare.objects.create(
                expense=expense, member_id=member_id, exact_amount=Decimal(cents).scaleb(-2)
            )
    elif split_type == Expense.SplitType.WEIGHTS:
        entries = {int(entry["user_id"]): entry for entry in raw_shares}
        for member_id in split_member_ids:
            ExpenseShare.objects.create(
                expense=expense,
                member_id=member_id,
                weight=max(int(entries[member_id].get("weight", 1)), 1),
            )
    else:  # EXACT
        entries = {int(entry["user_id"]): entry for entry in raw_shares}
        total = Decimal("0.00")
        for member_id in split_member_ids:
            amount_share = _money(entries[member_id].get("exact_amount", 0))
            if amount_share < 0:
                raise exceptions.ValidationError({"shares": "Exact amounts cannot be negative."})
            total += amount_share
        if abs(total - _money(amount)) > CENT:
            raise exceptions.ValidationError(
                {"shares": f"Exact amounts add up to {total}, not {amount}."}
            )
        for member_id in split_member_ids:
            ExpenseShare.objects.create(
                expense=expense,
                member_id=member_id,
                exact_amount=_money(entries[member_id].get("exact_amount", 0)),
            )


def compute_balances(trek) -> list[dict]:
    """Net balance per member: paid − owed ± settlements.

    Positive net = is owed money; negative = owes money.
    """
    member_ids = set(TrekMember.objects.filter(trek=trek).values_list("user_id", flat=True))
    paid: dict[int, Decimal] = {member_id: Decimal("0.00") for member_id in member_ids}
    owed: dict[int, Decimal] = {member_id: Decimal("0.00") for member_id in member_ids}

    for expense in trek.expenses.prefetch_related("shares"):
        paid[expense.paid_by_id] = paid.get(expense.paid_by_id, Decimal("0.00")) + _money(expense.amount)
        for share in expense.shares.all():
            owed[share.member_id] = owed.get(share.member_id, Decimal("0.00")) + share_amount(expense, share)

    for settlement in trek.settlements.all():
        if settlement.from_user_id in paid:
            paid[settlement.from_user_id] += _money(settlement.amount)
        if settlement.to_user_id in owed:
            owed[settlement.to_user_id] += _money(settlement.amount)

    balances = []
    for member_id in member_ids:
        balances.append(
            {
                "user_id": member_id,
                "paid": _money(paid.get(member_id, Decimal("0.00"))),
                "owed": _money(owed.get(member_id, Decimal("0.00"))),
                "net": _money(paid.get(member_id, Decimal("0.00")) - owed.get(member_id, Decimal("0.00"))),
            }
        )
    balances.sort(key=lambda row: row["net"], reverse=True)
    return balances


def simplify_debts(balances: Iterable[dict]) -> list[dict]:
    """Greedy min-cash-flow: fewest transfers to settle everyone to zero."""
    debtors = sorted(
        (row for row in balances if row["net"] < 0), key=lambda row: row["net"]
    )  # most negative first
    creditors = sorted(
        (row for row in balances if row["net"] > 0), key=lambda row: -row["net"]
    )  # most positive first

    transfers: list[dict] = []
    debtor_index, creditor_index = 0, 0
    while debtor_index < len(debtors) and creditor_index < len(creditors):
        debtor = debtors[debtor_index]
        creditor = creditors[creditor_index]
        amount = min(-debtor["net"], creditor["net"])
        if amount > 0:
            transfers.append(
                {
                    "from_user_id": debtor["user_id"],
                    "to_user_id": creditor["user_id"],
                    "amount": _money(amount),
                }
            )
            debtor["net"] += amount
            creditor["net"] -= amount
        if debtor["net"] == 0:
            debtor_index += 1
        if creditor["net"] == 0:
            creditor_index += 1
    return transfers
