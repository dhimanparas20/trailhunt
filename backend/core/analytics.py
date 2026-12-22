"""Platform analytics dashboard for the super admin, inside /admin.

Stat tiles grouped by theme, signup + trek-creation charts (server-rendered
bars, no CDN), range control via ``?days=`` (7/14/30/90), treks by status,
largest treks, top hosts, pending join requests, recent users, notification
delivery health and the feedback inbox. Emails are decrypted in the view only
for superusers (BACKEND.md: no secrets for non-privileged staff).
"""

import logging
from datetime import datetime, time, timedelta

from django.contrib import admin
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Avg, Count, F, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.urls import path
from django.utils import timezone

logger = logging.getLogger(__name__)

_Patched = False
RANGE_CHOICES = (7, 14, 30, 90)
# What the tables show. Skipping the rest avoids decrypting phone numbers,
# emergency contacts and the like just to print a name.
USER_FIELDS = ("email", "first_name", "last_name", "date_joined", "profile__display_name")


def _range_start(days: int) -> datetime:
    """Local midnight opening an N-day window that includes today."""
    first_day = timezone.localdate() - timedelta(days=days - 1)
    return timezone.make_aware(datetime.combine(first_day, time.min))


def _daily_counts(queryset, days: int, field: str = "created_at") -> list[dict]:
    """(day, count) rows for the last N days, zero-filled."""
    # A plain datetime bound (not ``__date``) skips a timezone cast per row.
    counted = dict(
        queryset.filter(**{f"{field}__gte": _range_start(days)})
        .annotate(day=TruncDate(field))
        .values("day")
        .annotate(total=Count("id"))
        .order_by()
        .values_list("day", "total")
    )
    today = timezone.localdate()
    return [
        {"day": today - timedelta(days=offset), "count": counted.get(today - timedelta(days=offset), 0)}
        for offset in range(days - 1, -1, -1)
    ]


def _top_hosts(limit: int = 5) -> list:
    """Hosts with the most people across their treks.

    Walks hosted memberships only. Joining every user to every co-member
    grows with the square of the trek sizes.
    """
    from treks.models import TrekMember
    from users.models import User

    rows = list(
        TrekMember.objects.filter(role=TrekMember.Role.HOST)
        .values("user_id")
        .annotate(treks_hosted=Count("trek_id", distinct=True), members_hosted=Count("trek__members"))
        .order_by("-members_hosted", "user_id")[:limit]
    )
    users = User.objects.select_related("profile").only(*USER_FIELDS).in_bulk([row["user_id"] for row in rows])
    hosts = []
    for row in rows:
        host = users[row["user_id"]]
        host.treks_hosted = row["treks_hosted"]
        host.members_hosted = row["members_hosted"]
        hosts.append(host)
    return hosts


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
    range_start = _range_start(days)
    day_ago = timezone.now() - timedelta(hours=24)

    trek_status_counts = dict(
        Trek.objects.values_list("status").annotate(total=Count("id")).values_list("status", "total")
    )
    # One scan per table: every tile over the same model shares an aggregate.
    users = User.objects.aggregate(
        total=Count("id"),
        new=Count("id", filter=Q(date_joined__gte=range_start)),
        active=Count("id", filter=Q(is_active=True)),
    )
    trips = Trek.objects.aggregate(
        total=Count("id"),
        new=Count("id", filter=Q(created_at__gte=range_start)),
        listed=Count("id", filter=Q(is_listed=True)),
    )
    memberships = TrekMember.objects.aggregate(
        total=Count("id"),
        hosts=Count("user_id", filter=Q(role=TrekMember.Role.HOST), distinct=True),
    )
    money = Expense.objects.aggregate(
        total=Count("id"),
        volume=Sum("amount"),
        volume_range=Sum("amount", filter=Q(created_at__gte=range_start)),
    )
    join_requests = JoinRequest.objects.aggregate(
        pending=Count("id", filter=Q(status=JoinRequest.Status.PENDING)),
        waitlisted=Count("id", filter=Q(status=JoinRequest.Status.WAITLISTED)),
    )
    pending_requests = (
        JoinRequest.objects.filter(status=JoinRequest.Status.PENDING)
        .select_related("trek", "user__profile")
        .only(
            "message", "created_at", "trek__title",
            "user__email", "user__first_name", "user__last_name", "user__profile__display_name",
        )
        .order_by("-created_at")[:8]
    )
    recent_users = User.objects.select_related("profile").only(*USER_FIELDS).order_by("-date_joined")[:10]
    largest_treks = (
        Trek.objects.annotate(member_total=Count("members"))
        .only("title", "status", "start_date")
        .order_by("-member_total", F("start_date").desc(nulls_last=True), "-pk")[:5]
    )
    top_hosts = _top_hosts()
    signup_rows = _daily_counts(User.objects, days, "date_joined")
    trek_rows = _daily_counts(Trek.objects, days)

    review_stats = HostReview.objects.aggregate(total=Count("id"), avg=Avg("rating"))
    notified = {
        row["status"]: row
        for row in Notification.objects.order_by()
        .values("status")
        .annotate(total=Count("id"), last_24h=Count("id", filter=Q(created_at__gte=day_ago)))
    }

    def notified_total(status) -> int:
        return notified.get(status, {}).get("total", 0)

    notified_sent = notified_total(Notification.Status.SENT)
    notified_failed = notified_total(Notification.Status.FAILED)
    notified_attempted = notified_sent + notified_failed

    from core.models import Feedback

    unread_feedback = Feedback.objects.filter(is_read=False).count()
    recent_feedback = Feedback.objects.order_by("-created_at")[:5]

    stats = {
        "community": [
            {"label": "Users", "value": users["total"]},
            {"label": f"New users ({days}d)", "value": users["new"]},
            {"label": "Active users", "value": users["active"]},
            {"label": "Hosts", "value": memberships["hosts"]},
            {"label": "Push-enabled users", "value": PushSubscription.objects.values("user").distinct().count()},
        ],
        "trips": [
            {"label": "Trips", "value": trips["total"]},
            {"label": f"New trips ({days}d)", "value": trips["new"]},
            {"label": "Listed", "value": trips["listed"]},
            {"label": "Members", "value": memberships["total"]},
            {"label": "Avg members / trip", "value": round(memberships["total"] / max(trips["total"], 1), 1)},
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
            {"label": "Expenses logged", "value": money["total"]},
            {"label": f"Volume ({days}d) ₹", "value": money["volume_range"] or 0},
            {"label": "Volume total ₹", "value": money["volume"] or 0},
        ],
        "delivery": [
            {"label": "Pushes sent", "value": notified_sent},
            {"label": "Sent (24h)", "value": notified.get(Notification.Status.SENT, {}).get("last_24h", 0)},
            {"label": "Failed", "value": notified_failed},
            {"label": "Waiting (DB)", "value": notified_total(Notification.Status.PENDING)},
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
        "pending_requests_total": join_requests["pending"],
        "waitlisted_total": join_requests["waitlisted"],
        "notifications": {
            "sent": notified_sent,
            "failed": notified_failed,
            "pending": notified_total(Notification.Status.PENDING),
            "skipped": notified_total(Notification.Status.SKIPPED),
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
