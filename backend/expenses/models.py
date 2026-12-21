"""Expense models: Splitwise-lite splits with equal/weighted/exact shares.

Any member can log an expense; hosts moderate (edit/delete). Settlements
record direct "I paid you back" transfers and fold into net balances.
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Expense(models.Model):
    """One expense paid by one member, split across members."""

    class Category(models.TextChoices):
        TRAVEL = "TRAVEL", "Travel"
        FOOD = "FOOD", "Food"
        PRETRIP = "PRETRIP", "Pre-trip purchases"
        RENTAL = "RENTAL", "Rentals"
        GEAR = "GEAR", "Gear"
        GUIDE = "GUIDE", "Guide / instructor"
        PERMIT = "PERMIT", "Permits / entry"
        STAY = "STAY", "Stay"
        FEES = "FEES", "Fees / tickets"
        OTHER = "OTHER", "Other"

    class SplitType(models.TextChoices):
        EQUAL = "EQUAL", "Equal"
        WEIGHTS = "WEIGHTS", "Weights"
        EXACT = "EXACT", "Exact amounts"

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="expenses")
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="expenses_paid")
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    category = models.CharField(max_length=12, choices=Category.choices, default=Category.OTHER)
    description = models.CharField(max_length=240, blank=True)
    notes = models.TextField(max_length=700, blank=True)
    split_type = models.CharField(max_length=12, choices=SplitType.choices, default=SplitType.EQUAL)
    expense_date = models.DateField(default=timezone.localdate)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-expense_date", "-created_at")
        verbose_name = "expense"
        verbose_name_plural = "expenses"

    def __str__(self) -> str:
        return f"{self.paid_by.display_name}: {self.amount} ({self.category}) @ {self.trek.title}"


class ExpenseShare(models.Model):
    """Who owes what part of an expense (weight for WEIGHTS, exact for EXACT)."""

    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="shares")
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="expense_shares"
    )
    weight = models.PositiveIntegerField(default=1)
    exact_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("expense", "member"), name="unique_share_per_expense_member"),
        ]
        verbose_name = "expense share"
        verbose_name_plural = "expense shares"

    def __str__(self) -> str:
        return f"{self.member.display_name} on expense #{self.expense_id}"


class Settlement(models.Model):
    """A direct repayment between two members of a trek."""

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="settlements")
    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="settlements_paid"
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="settlements_received"
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    note = models.CharField(max_length=240, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(from_user=models.F("to_user")),
                name="settlement_needs_two_sides",
            ),
        ]
        verbose_name = "settlement"
        verbose_name_plural = "settlements"

    def __str__(self) -> str:
        return f"{self.from_user.display_name} → {self.to_user.display_name}: {self.amount}"
