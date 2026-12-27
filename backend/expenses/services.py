"""Expense math: share computation, net balances, simplified debt transfers.

All amounts are Decimal with 2 places. Equal and weighted splits
allot leftover cents too, so shares always sum exactly to the expense.
"""

import logging
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone
from rest_framework import exceptions

from treks.models import TrekMember

from .models import Expense, ExpenseShare

logger = logging.getLogger(__name__)

CENT = Decimal("0.01")
MAX_WEIGHT = 1000
MAX_AMOUNT = Decimal("99999999.99")  # the column's max_digits=10


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def share_amount(expense: Expense, share: ExpenseShare) -> Decimal:
    """One member's owed amount for an expense share.

    The stored ``exact_amount`` is authoritative for every split type (cents
    are allotted when the split is made, so shares always sum to the expense).
    The computed fallbacks only serve rows saved before amounts were stored.
    """
    if share.exact_amount is not None:
        return _money(share.exact_amount)
    if expense.split_type == Expense.SplitType.EXACT:
        return Decimal("0.00")
    if expense.split_type == Expense.SplitType.WEIGHTS:
        total_weight = sum(s.weight for s in expense.shares.all())
        if not total_weight:
            return Decimal("0.00")
        return _money(Decimal(expense.amount) * Decimal(share.weight) / Decimal(total_weight))
    members_count = expense.shares.count()
    if not members_count:
        return Decimal("0.00")
    return _money(Decimal(expense.amount) / Decimal(members_count))


def _allocate(amount: Decimal, weights: list[int]) -> list[Decimal]:
    """Split ``amount`` by weight into cents that sum to it exactly.

    Largest remainder: everyone gets their floor, leftover cents go to the
    biggest fractions (ties to the earlier member).
    """
    cents, total = int(_money(amount) * 100), sum(weights)
    base = [cents * weight // total for weight in weights]
    by_fraction = sorted(range(len(weights)), key=lambda i: -(cents * weights[i] % total))
    for index in by_fraction[: cents - sum(base)]:
        base[index] += 1
    return [Decimal(value).scaleb(-2) for value in base]


def _parse_share(entry: dict, split_type: str) -> tuple[int, int, Decimal | None]:
    """``(user_id, weight, exact_amount)`` from one raw share, or a 400."""
    try:
        member_id = int(entry["user_id"])
    except (KeyError, TypeError, ValueError):
        raise exceptions.ValidationError({"shares": "Each share needs a user_id."}) from None
    if split_type == Expense.SplitType.WEIGHTS:
        try:
            weight = int(entry.get("weight", 1))
        except (TypeError, ValueError):
            weight = 0
        if not 1 <= weight <= MAX_WEIGHT:
            raise exceptions.ValidationError({"shares": f"Weights are whole numbers from 1 to {MAX_WEIGHT}."})
        return member_id, weight, None
    try:
        exact = Decimal(str(entry.get("exact_amount", 0)))
    except InvalidOperation:
        exact = Decimal("NaN")
    if not exact.is_finite() or exact > MAX_AMOUNT:
        raise exceptions.ValidationError({"shares": "Exact amounts must be valid numbers."})
    if exact < 0:
        raise exceptions.ValidationError({"shares": "Exact amounts cannot be negative."})
    return member_id, 1, _money(exact)


def _build_split(
    split_type: str, amount: Decimal, raw_shares: list, *, everyone: set[int], allowed: set[int]
) -> list[dict]:
    """ExpenseShare values for a split; EQUAL covers ``everyone``, the other
    types take explicit shares among ``allowed`` users."""
    if split_type == Expense.SplitType.EQUAL:
        if raw_shares:
            raise exceptions.ValidationError({"shares": "Equal splits do not take explicit shares."})
        member_ids = sorted(everyone)
        if not member_ids:
            raise exceptions.ValidationError({"shares": "There is nobody to split this with."})
        amounts = _allocate(amount, [1] * len(member_ids))
        return [
            {"member_id": member_id, "exact_amount": share}
            for member_id, share in zip(member_ids, amounts, strict=True)
        ]

    if not raw_shares:
        raise exceptions.ValidationError({"shares": "Provide who shares this expense and how."})
    parsed = [_parse_share(entry, split_type) for entry in raw_shares]
    member_ids = [member_id for member_id, _, _ in parsed]
    if not set(member_ids) <= allowed:
        raise exceptions.ValidationError({"shares": "All sharers must be trek members."})
    if len(set(member_ids)) != len(member_ids):
        raise exceptions.ValidationError({"shares": "Duplicate member in shares."})

    if split_type == Expense.SplitType.WEIGHTS:
        weights = [weight for _, weight, _ in parsed]
        amounts = _allocate(amount, weights)
    else:
        weights = [1] * len(parsed)
        # Compared as stored (whole paise): any gap would leave balances that never net to zero.
        amounts = [_money(exact) for _, _, exact in parsed]
        total = sum(amounts, Decimal("0.00"))
        if total != _money(amount):
            raise exceptions.ValidationError({"shares": f"Exact amounts add up to {total}, not {amount}."})
    return [
        {"member_id": member_id, "weight": weight, "exact_amount": share}
        for member_id, weight, share in zip(member_ids, weights, amounts, strict=True)
    ]


def _member_ids(trek) -> tuple[set[int], set[int]]:
    """``(all members, members an equal split covers)`` — people who left keep
    their ledger history but are not charged for new expenses."""
    rows = list(TrekMember.objects.filter(trek=trek).values_list("user_id", "role"))
    return {pk for pk, _ in rows}, {pk for pk, role in rows if role != TrekMember.Role.LEFT}


@transaction.atomic
def create_expense(trek, user, validated: dict) -> Expense:
    """Create an expense with validated shares (whitelist, BACKEND.md 5).

    ``validated`` must contain amount/split_type/shares (user ids + weight or
    exact amount) and paid_by (defaults to the caller).
    """
    members, current = _member_ids(trek)
    paid_by = validated.get("paid_by_id") or user.pk
    if paid_by not in members:
        raise exceptions.ValidationError({"paid_by": "Payer must be a member of this trek."})

    split_type = validated["split_type"]
    amount = Decimal(validated["amount"])
    shares = _build_split(
        split_type, amount, validated.get("shares") or [], everyone=current, allowed=members
    )
    expense = Expense.objects.create(
        trek=trek,
        paid_by_id=paid_by,
        amount=amount,
        category=validated.get("category", Expense.Category.OTHER),
        description=validated.get("description", ""),
        notes=validated.get("notes", ""),
        split_type=split_type,
        expense_date=validated.get("expense_date") or timezone.localdate(),
        created_by=user,
    )
    ExpenseShare.objects.bulk_create(ExpenseShare(expense=expense, **share) for share in shares)
    logger.info("Expense id=%s created on trek id=%s by user_id=%s", expense.pk, trek.pk, user.pk)
    return expense


@transaction.atomic
def update_expense(expense: Expense, user, validated: dict) -> Expense:
    """Apply the given fields to an expense (payer or hosts only).

    Shares are re-split only when the amount, split type or shares change:
    fixing a typo must not charge people who joined after the expense.
    """
    expense = Expense.objects.select_for_update(of=("self",)).select_related("trek").get(pk=expense.pk)
    old_type = expense.split_type
    existing = list(expense.shares.all())
    members, current = _member_ids(expense.trek)
    # Removed members stay valid where they already are part of this expense.
    members |= {share.member_id for share in existing} | {expense.paid_by_id}

    if validated.get("paid_by_id") and validated["paid_by_id"] not in members:
        raise exceptions.ValidationError({"paid_by": "Payer must be a member of this trek."})

    raw_shares = validated.get("shares") or []
    resplit = (
        bool(raw_shares)
        or validated.get("amount", expense.amount) != expense.amount
        or validated.get("split_type", old_type) != old_type
    )
    for field in ("paid_by_id", "amount", "category", "description", "notes", "split_type", "expense_date"):
        if validated.get(field) is not None:
            setattr(expense, field, validated[field])

    if resplit:
        if old_type == expense.split_type:
            if old_type == Expense.SplitType.EQUAL and existing:
                # A corrected amount stays between the people it was split with.
                current = {share.member_id for share in existing}
            elif old_type == Expense.SplitType.WEIGHTS and not raw_shares:
                raw_shares = [{"user_id": share.member_id, "weight": share.weight} for share in existing]
        shares = _build_split(
            expense.split_type, Decimal(expense.amount), raw_shares, everyone=current, allowed=members
        )
        expense.shares.all().delete()
        ExpenseShare.objects.bulk_create(ExpenseShare(expense=expense, **share) for share in shares)
    expense.save()
    logger.info("Expense id=%s updated on trek id=%s by user_id=%s", expense.pk, expense.trek_id, user.pk)
    return expense


def ledger_user_ids(trek) -> set[int]:
    """Members plus everyone the trek's money records mention, so people who
    left or were removed can still settle up."""
    ids = set(TrekMember.objects.filter(trek=trek).values_list("user_id", flat=True))
    ids.update(trek.expenses.values_list("paid_by_id", flat=True))
    ids.update(ExpenseShare.objects.filter(expense__trek=trek).values_list("member_id", flat=True))
    for pair in trek.settlements.values_list("from_user_id", "to_user_id"):
        ids.update(pair)
    return ids


def compute_balances(trek) -> list[dict]:
    """Net balance per member: paid − owed ± settlements.

    Positive net = is owed money; negative = owes money. Covers everyone in
    the ledger, including people since removed from the trek: dropping them
    would erase their debt and the nets would no longer sum to zero.
    """
    member_ids = set(TrekMember.objects.filter(trek=trek).values_list("user_id", flat=True))
    paid: dict[int, Decimal] = {member_id: Decimal("0.00") for member_id in member_ids}
    owed: dict[int, Decimal] = {member_id: Decimal("0.00") for member_id in member_ids}

    for expense in trek.expenses.prefetch_related("shares"):
        paid[expense.paid_by_id] = paid.get(expense.paid_by_id, Decimal("0.00")) + _money(expense.amount)
        for share in expense.shares.all():
            owed[share.member_id] = owed.get(share.member_id, Decimal("0.00")) + share_amount(expense, share)

    for settlement in trek.settlements.all():
        amount = _money(settlement.amount)
        paid[settlement.from_user_id] = paid.get(settlement.from_user_id, Decimal("0.00")) + amount
        owed[settlement.to_user_id] = owed.get(settlement.to_user_id, Decimal("0.00")) + amount

    balances = []
    for member_id in sorted(paid.keys() | owed.keys()):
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
