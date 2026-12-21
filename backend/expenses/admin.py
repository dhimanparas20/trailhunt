"""Django admin for expenses (platform oversight + CSV/XLSX export)."""

from django.contrib import admin
from import_export.admin import ExportActionModelAdmin

from .models import Expense, ExpenseShare, Settlement


class ExpenseShareInline(admin.TabularInline):
    model = ExpenseShare
    extra = 0
    fields = ("member", "weight", "exact_amount")
    raw_id_fields = ("member",)


@admin.register(Expense)
class ExpenseAdmin(ExportActionModelAdmin):
    list_display = ("trek", "paid_by_display", "amount", "category", "split_type", "expense_date")
    list_filter = ("trek", "category", "split_type")
    search_fields = ("description", "trek__title")
    date_hierarchy = "expense_date"
    raw_id_fields = ("trek", "paid_by", "created_by")
    inlines = (ExpenseShareInline,)

    @admin.display(description="Paid by")
    def paid_by_display(self, obj: Expense) -> str:
        return obj.paid_by.display_name


@admin.register(Settlement)
class SettlementAdmin(ExportActionModelAdmin):
    list_display = ("trek", "from_user_display", "to_user_display", "amount", "created_at")
    list_filter = ("trek",)
    raw_id_fields = ("trek", "from_user", "to_user", "created_by")

    @admin.display(description="From")
    def from_user_display(self, obj: Settlement) -> str:
        return obj.from_user.display_name

    @admin.display(description="To")
    def to_user_display(self, obj: Settlement) -> str:
        return obj.to_user.display_name
