"""Expense routes (mounted at /api/v1/)."""

from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import ExpenseViewSet, SettlementViewSet, balances_view, export_expenses

router = DefaultRouter()
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/expenses", ExpenseViewSet, basename="trek-expenses"
)
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/settlements", SettlementViewSet, basename="trek-settlements"
)

urlpatterns = [
    # Custom routes first: the router's {pk} pattern would otherwise swallow
    # "balances"/"export" as an expense id.
    path(
        "treks/<str:trek_slug>/expenses/balances/",
        balances_view,
        name="trek-expense-balances",
    ),
    path(
        "treks/<str:trek_slug>/expenses/export/",
        export_expenses,
        name="trek-expense-export",
    ),
] + router.urls
