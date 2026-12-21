"""Platform analytics dashboard for the super admin, inside /admin.

Stat tiles, signups-per-day chart (server-rendered SVG, no CDN), treks by
status, largest treks, pending join requests and recent users. Emails are
decrypted in the view only for superusers (BACKEND.md: no secrets for
non-privileged staff).
"""

import logging
from datetime import timedelta

from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.urls import path
from django.utils import timezone

logger = logging.getLogger(__name__)

_Patched = False


def _signup_chart(days: int = 14) -> list[dict]:
    """(day, count) rows for the last N days, zero-filled."""
    from users.models import User

    since = (timezone.now() - timedelta(days=days - 1)).date()
    counted = dict(
        User.objects.filter(date_joined__date__gte=since)
        .annotate(day=TruncDate("date_joined"))
        .values_list("day")
        .annotate(total=Count("id"))
        .values_list("day", "total")
    )
    today = timezone.localdate()
    return [
        {"day": today - timedelta(days=offset), "count": counted.get(today - timedelta(days=offset), 0)}
        for offset in range(days - 1, -1, -1)
    ]


@staff_member_required
def analytics_view(request):
    """GET /admin/analytics/ — the super admin's platform overview."""
    from checklists.models import ItemCompletion
    from expenses.models import Expense
    from qa.models import Question
    from treks.models import JoinRequest, Trek, TrekMember
    from users.models import User

    is_superadmin = request.user.is_superuser
    trek_status_counts = dict(
        Trek.objects.values_list("status").annotate(total=Count("id")).values_list("status", "total")
    )
    expense_total = Expense.objects.aggregate(total=Sum("amount"))["total"] or 0
    pending_requests = (
        JoinRequest.objects.filter(status=JoinRequest.Status.PENDING)
        .select_related("trek", "user")
        .order_by("-created_at")[:8]
    )
    recent_users = User.objects.order_by("-date_joined").prefetch_related("profile")[:10]
    largest_treks = (
        Trek.objects.annotate(member_total=Count("members")).order_by("-member_total")[:5]
    )
    chart_rows = _signup_chart()
    chart_max = max((row["count"] for row in chart_rows), default=0) or 1

    stats = [
        {"label": "Users", "value": User.objects.count(), "icon": "users"},
        {"label": "Active users", "value": User.objects.filter(is_active=True).count(), "icon": "check"},
        {
            "label": "Hosts",
            "value": TrekMember.objects.filter(role=TrekMember.Role.HOST)
            .values("user")
            .distinct()
            .count(),
            "icon": "star",
        },
        {"label": "Treks", "value": Trek.objects.count(), "icon": "mountain"},
        {
            "label": "Listed treks",
            "value": Trek.objects.filter(is_listed=True).count(),
            "icon": "eye",
        },
        {"label": "Trek members", "value": TrekMember.objects.count(), "icon": "hiking"},
        {"label": "Expenses logged", "value": Expense.objects.count(), "icon": "cash"},
        {"label": "Expense volume", "value": expense_total, "icon": "wallet"},
        {"label": "Questions", "value": Question.objects.count(), "icon": "chat"},
        {
            "label": "Pending join requests",
            "value": JoinRequest.objects.filter(status=JoinRequest.Status.PENDING).count(),
            "icon": "hourglass",
        },
        {"label": "Items packed", "value": ItemCompletion.objects.filter(checked=True).count(), "icon": "backpack"},
    ]

    context = {
        **admin.site.each_context(request),
        "title": "Platform analytics",
        "stats": stats,
        "trek_status_counts": trek_status_counts,
        "status_rows": [
            {"value": value, "label": label, "count": trek_status_counts.get(value, 0)}
            for value, label in Trek.Status.choices
        ],
        "chart_rows": chart_rows,
        "chart_max": chart_max,
        "recent_users": recent_users,
        "largest_treks": largest_treks,
        "pending_requests": pending_requests,
        "show_emails": is_superadmin,
    }
    return render(request, "core/analytics.html", context)


def register_analytics() -> None:
    """Attach /admin/analytics/ by extending the admin site URL table once."""
    global _Patched
    if _Patched:
        return

    original_get_urls = admin.site.get_urls

    def get_urls():
        urls = original_get_urls()
        return [path("analytics/", analytics_view, name="admin-analytics")] + urls

    admin.site.get_urls = get_urls
    _Patched = True
    logger.info("Admin analytics dashboard registered at /admin/analytics/")
