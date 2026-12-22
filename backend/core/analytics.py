"""Platform analytics dashboard for the super admin, inside /admin.

Stat tiles grouped by theme, signup + trek-creation charts (server-rendered
bars, no CDN), range control via ``?days=`` (7/14/30/90), treks by status,
largest treks, top hosts, pending join requests, recent users, notification
delivery health and the feedback inbox. Emails are decrypted in the view only
for superusers (BACKEND.md: no secrets for non-privileged staff).
"""

import logging
from datetime import timedelta

from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.urls import path
from django.utils import timezone

logger = logging.getLogger(__name__)

_Patched = False
RANGE_CHOICES = (7, 14, 30, 90)


def _daily_counts(queryset, days: int, field: str = "created_at") -> list[dict]:
    """(day, count) rows for the last N days, zero-filled."""
    since = (timezone.now() - timedelta(days=days - 1)).date()
    counted = dict(
        queryset.filter(**{f"{field}__date__gte": since})
        .annotate(day=TruncDate(field))
        .values_list("day")
        .annotate(total=Count("id"))
        .values_list("day", "total")
    )
    today = timezone.localdate()
    return [
        {"day": today - timedelta(days=offset), "count": counted.get(today - timedelta(days=offset), 0)}
        for offset in range(days - 1, -1, -1)
    ]


def _chart_max(rows: list[dict]) -> int:
    return max((row["count"] for row in rows), default=0) or 1


@staff_member_required
def analytics_view(request):
    """GET /admin/analytics/ — the super admin's platform overview."""
    from checklists.models import ItemCompletion
    from expenses.models import Expense
    from interactions.models import DirectMessage, Poll, Reaction
    from notifications.models import Notification, PushSubscription
    from qa.models import Question, Reply
    from treks.models import Announcement, JoinRequest, Trek, TrekMember
    from users.models import HostReview, User

    is_superadmin = request.user.is_superuser
    try:
        days = int(request.GET.get("days", 14))
    except ValueError:
        days = 14
    if days not in RANGE_CHOICES:
        days = 14
    range_start = timezone.now() - timedelta(days=days - 1)

    trek_status_counts = dict(
        Trek.objects.values_list("status").annotate(total=Count("id")).values_list("status", "total")
    )
    expense_volume = Expense.objects.aggregate(total=Sum("amount"))["total"] or 0
    expense_volume_range = (
        Expense.objects.filter(created_at__gte=range_start).aggregate(total=Sum("amount"))["total"] or 0
    )
    pending_requests = (
        JoinRequest.objects.filter(status=JoinRequest.Status.PENDING)
        .select_related("trek", "user")
        .order_by("-created_at")[:8]
    )
    recent_users = User.objects.order_by("-date_joined").prefetch_related("profile")[:10]
    largest_treks = (
        Trek.objects.annotate(member_total=Count("members")).order_by("-member_total")[:5]
    )
    top_hosts = (
        User.objects.annotate(
            treks_hosted=Count("trek_memberships", filter=Q(trek_memberships__role=TrekMember.Role.HOST), distinct=True),
            members_hosted=Count(
                "trek_memberships__trek__members", filter=Q(trek_memberships__role=TrekMember.Role.HOST), distinct=True
            ),
        )
        .filter(treks_hosted__gt=0)
        .order_by("-members_hosted")[:5]
    )
    signup_rows = _daily_counts(User.objects, days, "date_joined")
    trek_rows = _daily_counts(Trek.objects, days)

    review_stats = HostReview.objects.aggregate(total=Count("id"), avg=Avg("rating"))
    notified = dict(
        Notification.objects.values_list("status").annotate(total=Count("id")).values_list("status", "total")
    )
    notified_sent = notified.get(Notification.Status.SENT, 0)
    notified_attempted = notified_sent + notified.get(Notification.Status.FAILED, 0)
    day_ago = timezone.now() - timedelta(hours=24)

    from core.models import Feedback

    unread_feedback = Feedback.objects.filter(is_read=False).count()
    recent_feedback = Feedback.objects.order_by("-created_at")[:5]

    stats = {
        "community": [
            {"label": "Users", "value": User.objects.count()},
            {"label": f"New users ({days}d)", "value": User.objects.filter(date_joined__gte=range_start).count()},
            {"label": "Active users", "value": User.objects.filter(is_active=True).count()},
            {"label": "Hosts", "value": TrekMember.objects.filter(role=TrekMember.Role.HOST).values("user").distinct().count()},
            {"label": "Push-enabled users", "value": PushSubscription.objects.values("user").distinct().count()},
        ],
        "trips": [
            {"label": "Trips", "value": Trek.objects.count()},
            {"label": f"New trips ({days}d)", "value": Trek.objects.filter(created_at__gte=range_start).count()},
            {"label": "Listed", "value": Trek.objects.filter(is_listed=True).count()},
            {"label": "Members", "value": TrekMember.objects.count()},
            {"label": "Avg members / trip", "value": round(TrekMember.objects.count() / max(Trek.objects.count(), 1), 1)},
        ],
        "engagement": [
            {"label": "Questions", "value": Question.objects.count()},
            {"label": "Answers", "value": Reply.objects.filter(is_answer=True).count()},
            {"label": "Polls", "value": Poll.objects.count()},
            {"label": "Chat messages", "value": DirectMessage.objects.count()},
            {"label": "Reactions", "value": Reaction.objects.count()},
            {"label": "Announcements", "value": Announcement.objects.count()},
            {"label": "Reviews", "value": review_stats["total"] or 0},
            {"label": "Avg rating", "value": round(review_stats["avg"], 1) if review_stats["avg"] else None},
        ],
        "money": [
            {"label": "Expenses logged", "value": Expense.objects.count()},
            {"label": f"Volume ({days}d) ₹", "value": expense_volume_range},
            {"label": "Volume total ₹", "value": expense_volume},
        ],
        "delivery": [
            {"label": "Pushes sent", "value": notified_sent},
            {"label": "Sent (24h)", "value": Notification.objects.filter(
                status=Notification.Status.SENT, created_at__gte=day_ago
            ).count()},
            {"label": "Failed", "value": notified.get(Notification.Status.FAILED, 0)},
            {"label": "Waiting (DB)", "value": notified.get(Notification.Status.PENDING, 0)},
            {"label": "Items packed", "value": ItemCompletion.objects.filter(checked=True).count()},
        ],
    }

    context = {
        **admin.site.each_context(request),
        "title": "Platform analytics",
        "days": days,
        "range_choices": RANGE_CHOICES,
        "stat_groups": [
            {"label": "Community", "tiles": stats["community"]},
            {"label": "Trips", "tiles": stats["trips"]},
            {"label": "Engagement", "tiles": stats["engagement"]},
            {"label": "Money", "tiles": stats["money"]},
            {"label": "Delivery", "tiles": stats["delivery"]},
        ],
        "trek_status_counts": trek_status_counts,
        "status_rows": [
            {"value": value, "label": label, "count": trek_status_counts.get(value, 0)}
            for value, label in Trek.Status.choices
        ],
        "signup_rows": signup_rows,
        "signup_max": _chart_max(signup_rows),
        "trek_rows": trek_rows,
        "trek_max": _chart_max(trek_rows),
        "recent_users": recent_users,
        "largest_treks": largest_treks,
        "top_hosts": top_hosts,
        "pending_requests": pending_requests,
        "pending_requests_total": JoinRequest.objects.filter(status=JoinRequest.Status.PENDING).count(),
        "waitlisted_total": JoinRequest.objects.filter(status=JoinRequest.Status.WAITLISTED).count(),
        "notifications": {
            "sent": notified_sent,
            "failed": notified.get(Notification.Status.FAILED, 0),
            "pending": notified.get(Notification.Status.PENDING, 0),
            "skipped": notified.get(Notification.Status.SKIPPED, 0),
            "success_rate": round(100 * notified_sent / notified_attempted) if notified_attempted else None,
        },
        "unread_feedback": unread_feedback,
        "recent_feedback": recent_feedback,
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
