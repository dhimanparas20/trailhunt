"""Expense serializers: member-facing reads, validated create input.

Writes go through ``services.create_expense``; hosts may edit/delete any
expense afterwards. Amounts are Decimal; member identity only (no emails).
"""

from decimal import Decimal

from rest_framework import serializers

from .models import Expense, ExpenseShare, Settlement
from .services import share_amount


class IdentityField(serializers.Field):
    """Compact public identity for a user (never email/phone)."""

    def to_representation(self, value):
        return {
            "user_id": value.pk,
            "display_name": value.display_name,
            "avatar_url": getattr(value.profile, "avatar_url", None),
        }


class ShareSerializer(serializers.ModelSerializer):
    member = IdentityField(read_only=True)
    amount = serializers.SerializerMethodField()

    class Meta:
        model = ExpenseShare
        fields = ("member", "weight", "amount")
        read_only_fields = fields

    def get_amount(self, obj) -> str:
        return str(share_amount(obj.expense, obj))


class ExpenseSerializer(serializers.ModelSerializer):
    paid_by = IdentityField(read_only=True)
    shares = ShareSerializer(many=True, read_only=True)

    class Meta:
        model = Expense
        fields = (
            "id",
            "paid_by",
            "amount",
            "category",
            "description",
            "notes",
            "split_type",
            "expense_date",
            "shares",
            "created_at",
        )
        read_only_fields = fields

    def get_amount(self, obj) -> str:
        return str(obj.amount)


class ExpenseCreateSerializer(serializers.Serializer):
    """Validated input for logging an expense (shares validated in services)."""

    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    category = serializers.ChoiceField(choices=Expense.Category.choices, default=Expense.Category.OTHER)
    description = serializers.CharField(max_length=240, required=False, allow_blank=True, default="")
    notes = serializers.CharField(max_length=700, required=False, allow_blank=True, default="")
    split_type = serializers.ChoiceField(choices=Expense.SplitType.choices, default=Expense.SplitType.EQUAL)
    expense_date = serializers.DateField(required=False)
    paid_by = serializers.IntegerField(required=False)
    shares = serializers.ListField(child=serializers.DictField(child=serializers.CharField()), required=False)

    def validate_amount(self, value) -> str:
        if value <= 0:
            raise serializers.ValidationError("Amount must be positive.")
        return value


class SettlementSerializer(serializers.ModelSerializer):
    from_user = IdentityField(read_only=True)
    to_user = IdentityField(read_only=True)

    class Meta:
        model = Settlement
        fields = ("id", "from_user", "to_user", "amount", "note", "created_at")
        read_only_fields = ("id", "created_at", "from_user", "to_user")


class SettlementCreateSerializer(serializers.Serializer):
    # Who paid; the caller unless a host or the person paid records it for them.
    from_user = serializers.IntegerField(required=False, allow_null=True)
    to_user = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    note = serializers.CharField(max_length=240, required=False, allow_blank=True, default="")


class BalanceSerializer(serializers.Serializer):
    """One row of /treks/{slug}/expenses/balances/."""

    user = IdentityField(read_only=True)
    paid = serializers.SerializerMethodField()
    owed = serializers.SerializerMethodField()
    net = serializers.SerializerMethodField()

    def get_paid(self, row) -> str:
        return str(row["paid"])

    def get_owed(self, row) -> str:
        return str(row["owed"])

    def get_net(self, row) -> str:
        return str(row["net"])
