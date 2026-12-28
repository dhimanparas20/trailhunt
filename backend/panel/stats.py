"""The numbers on the panel. Every table is read once per answer."""

from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.db.models import Avg, Count, F, Max, Min, Q
from django.db.models.functions import TruncDate, TruncHour, TruncMonth, TruncWeek
from django.utils import timezone

from connections.models import ChatMessage, Connection
from core.models import Feedback
from expenses.models import Expense
from interactions.models import DirectMessage, Poll
from itinerary.models import ItineraryDay
from notifications.models import Notification
from qa.models import Question
from treks.models import Announcement, JoinRequest, Trek, TrekMember, TripHighlight
from users.models import HostReview

from .events import BROWSE, REGISTER, TRIP
from .models import SiteEvent, TraceEvent

RANGES = (1, 7, 30, 90)
ONLINE = timedelta(minutes=5)
K = SiteEvent.Kind
VISITORS = Count("visitor", distinct=True)


def window(days: int) -> tuple[datetime, datetime, datetime, datetime]:
    """(start, end, start before, end before). The earlier period is cut at the
    same time of day, so a half-finished today is not compared with a whole one."""
    now = timezone.localtime()
    first = now.date() - timedelta(days=days - 1)
    start = timezone.make_aware(datetime.combine(first, time.min))
    back = timedelta(days=days)
    return start, now, start - back, now - back


def _pair(queryset, field: str, days: int) -> dict:
    start, end, before, before_end = window(days)
    return queryset.aggregate(
        now=Count("pk", filter=Q(**{f"{field}__gte": start, f"{field}__lte": end})),
        before=Count("pk", filter=Q(**{f"{field}__gte": before, f"{field}__lte": before_end})),
    )


def _events(days: int):
    start, end, _, _ = window(days)
    return SiteEvent.objects.filter(created_at__gte=start, created_at__lte=end).order_by()


def _series(days: int) -> list[dict]:
    """Visitors and page views per hour (one day) or per day, gaps filled."""
    trunc = TruncHour if days == 1 else TruncDate
    rows = {
        row["at"]: row
        for row in _events(days)
        .filter(kind=K.VIEW)
        .annotate(at=trunc("created_at"))
        .values("at")
        .annotate(visitors=VISITORS, views=Count("pk"))
    }
    start = window(days)[0]
    if days == 1:
        slots = [start + timedelta(hours=hour) for hour in range(24)]
    else:
        slots = [start.date() + timedelta(days=day) for day in range(days)]
    empty = {"visitors": 0, "views": 0}
    return [
        {"at": slot.isoformat(), "visitors": row["visitors"], "views": row["views"]}
        for slot in slots
        for row in [rows.get(slot, empty)]
    ]


def _top(queryset, field: str, limit: int = 8) -> list[dict]:
    rows = queryset.exclude(**{field: ""}).values(field).annotate(count=VISITORS).order_by("-count", field)[:limit]
    return [{"name": row[field], "count": row["count"]} for row in rows]


def _funnel(queryset) -> dict:
    """Visitors who got at least this far on the same day."""
    joined = Q(kind=K.JOIN)
    opened = Q(kind=K.VIEW, page=TRIP) | joined
    looked = Q(kind=K.VIEW, page=BROWSE) | opened
    made = Q(kind=K.SIGNUP)
    form = Q(kind=K.VIEW, page=REGISTER) | made
    return queryset.aggregate(
        visited=VISITORS,
        looked=Count("visitor", filter=looked, distinct=True),
        opened=Count("visitor", filter=opened, distinct=True),
        joined=Count("visitor", filter=joined, distinct=True),
        form=Count("visitor", filter=form, distinct=True),
        account=Count("visitor", filter=made, distinct=True),
    )


def _numbers(days: int) -> dict:
    start, end, before, before_end = window(days)
    now, then = Q(created_at__gte=start, created_at__lte=end), Q(created_at__gte=before, created_at__lte=before_end)
    row = SiteEvent.objects.filter(created_at__gte=before).aggregate(
        visitors=Count("visitor", filter=now & Q(kind=K.VIEW), distinct=True),
        visitors_before=Count("visitor", filter=then & Q(kind=K.VIEW), distinct=True),
        views=Count("pk", filter=now & Q(kind=K.VIEW)),
        views_before=Count("pk", filter=then & Q(kind=K.VIEW)),
        searches=Count("pk", filter=now & Q(kind=K.SEARCH)),
        searches_before=Count("pk", filter=then & Q(kind=K.SEARCH)),
    )
    numbers = {name: {"now": row[name], "before": row[f"{name}_before"]} for name in ("visitors", "views", "searches")}
    numbers["signups"] = _pair(get_user_model().objects.all(), "date_joined", days)
    numbers["trips"] = _pair(Trek.objects.all(), "created_at", days)
    numbers["requests"] = _pair(JoinRequest.objects.all(), "created_at", days)
    numbers["joins"] = _pair(TrekMember.objects.exclude(role=TrekMember.Role.HOST), "joined_at", days)
    return numbers


def online() -> int:
    return SiteEvent.objects.filter(created_at__gte=timezone.now() - ONLINE).aggregate(n=VISITORS)["n"]


def active_people() -> dict:
    """Different signed-in people seen in the last day, week and month."""
    now = timezone.now()
    month = SiteEvent.objects.filter(user__isnull=False, created_at__gte=now - timedelta(days=30))
    return month.aggregate(
        day=Count("user", filter=Q(created_at__gte=now - timedelta(days=1)), distinct=True),
        week=Count("user", filter=Q(created_at__gte=now - timedelta(days=7)), distinct=True),
        month=Count("user", distinct=True),
    )


STEPS = {"day": (TruncDate, 30), "week": (TruncWeek, 12), "month": (TruncMonth, 12)}

# Written by people, counted by date; never their content.
POSTS = {
    "reviews": (HostReview, "created_at"),
    "questions": (Question, "created_at"),
    "announcements": (Announcement, "created_at"),
    "photos": (TripHighlight, "created_at"),
    "polls": (Poll, "created_at"),
    "expenses": (Expense, "created_at"),
    "trip_messages": (DirectMessage, "created_at"),
    "private_messages": (ChatMessage, "created_at"),
    "connections": (Connection, "created_at"),
    "feedback": (Feedback, "created_at"),
}


def _slots(by: str) -> list:
    today = timezone.localdate()
    count = STEPS[by][1]
    if by == "day":
        return [today - timedelta(days=back) for back in range(count - 1, -1, -1)]
    if by == "week":
        monday = today - timedelta(days=today.weekday())
        return [monday - timedelta(weeks=back) for back in range(count - 1, -1, -1)]
    months = [divmod(today.year * 12 + today.month - 1 - back, 12) for back in range(count - 1, -1, -1)]
    return [today.replace(year=year, month=month + 1, day=1) for year, month in months]


def growth(by: str) -> dict:
    trunc = STEPS[by][0]
    slots = _slots(by)
    since = timezone.make_aware(datetime.combine(slots[0], time.min))
    rows: dict = {slot: {} for slot in slots}

    def add(slot, name: str, count: int) -> None:
        day = timezone.localtime(slot).date() if isinstance(slot, datetime) else slot
        if day in rows:
            rows[day][name] = count

    found = (
        TraceEvent.objects.filter(at__gte=since).order_by().annotate(slot=trunc("at")).values("slot", "kind")
    ).annotate(count=Count("pk"))
    for row in found:
        add(row["slot"], row["kind"].lower(), row["count"])
    for name, (model, field) in POSTS.items():
        counted = (
            model.objects.filter(**{f"{field}__gte": since})
            .order_by()
            .annotate(slot=trunc(field))
            .values("slot")
            .annotate(count=Count("pk"))
        )
        for row in counted:
            add(row["slot"], name, row["count"])
    names = [kind.lower() for kind in TraceEvent.Kind.values] + list(POSTS)
    return {
        "by": by,
        "rows": [{"at": slot.isoformat(), **{name: rows[slot].get(name, 0) for name in names}} for slot in slots],
        "totals": {name: sum(row.get(name, 0) for row in rows.values()) for name in names},
        "active": active_people(),
        "mix": mix(),
    }


def mix() -> dict:
    """What the accounts and trips look like today."""
    User = get_user_model()
    people = User.objects.filter(is_active=True).aggregate(
        all=Count("pk", distinct=True),
        verified=Count("pk", filter=Q(verified_email_hash=F("email_hash")), distinct=True),
        photo=Count("pk", filter=Q(profile__avatar__gt=""), distinct=True),
        hosted=Count("pk", filter=Q(trek_memberships__role=TrekMember.Role.HOST), distinct=True),
        joined=Count("pk", filter=Q(trek_memberships__role=TrekMember.Role.PARTICIPANT), distinct=True),
        push=Count("pk", filter=Q(push_subscriptions__isnull=False), distinct=True),
    )

    def split(queryset, field):
        rows = queryset.exclude(**{field: ""}).order_by().values(field).annotate(count=Count("pk")).order_by("-count")
        return [{"name": row[field], "count": row["count"]} for row in rows[:10]]

    return {
        "people": people,
        "genders": split(User.objects.filter(is_active=True), "profile__gender"),
        "home_states": split(User.objects.filter(is_active=True), "profile__state"),
        "trip_kinds": split(Trek.objects.all(), "kind"),
        "trip_status": split(Trek.objects.all(), "status"),
        "trip_states": split(Trek.objects.all(), "state"),
        "itinerary_days": ItineraryDay.objects.count(),
    }


def attention() -> dict:
    """What waits for an admin."""
    day_ago = timezone.now() - timedelta(days=1)
    return {
        "feedback": Feedback.objects.filter(is_read=False).count(),
        "failed_notifications": Notification.objects.filter(
            status=Notification.Status.FAILED, updated_at__gte=day_ago
        ).count(),
        "old_requests": JoinRequest.objects.filter(
            status=JoinRequest.Status.PENDING, created_at__lt=timezone.now() - timedelta(days=3)
        ).count(),
    }


def totals() -> dict:
    users = get_user_model().objects.aggregate(all=Count("pk"), disabled=Count("pk", filter=Q(is_active=False)))
    trips = Trek.objects.aggregate(
        all=Count("pk"),
        listed=Count("pk", filter=Q(is_listed=True)),
        open=Count("pk", filter=Q(status__in=[Trek.Status.PLANNING, Trek.Status.CONFIRMED])),
    )
    reviews = HostReview.objects.aggregate(all=Count("pk"), rating=Avg("rating"))
    return {
        "users": users["all"],
        "disabled": users["disabled"],
        "trips": trips["all"],
        "listed": trips["listed"],
        "open": trips["open"],
        "reviews": reviews["all"],
        "rating": round(reviews["rating"], 1) if reviews["rating"] else None,
    }


def overview(days: int) -> dict:
    events = _events(days)
    views = events.filter(kind=K.VIEW)
    trips = (
        views.filter(trek__isnull=False)
        .values("trek_id", "trek__title")
        .annotate(count=VISITORS)
        .order_by("-count", "trek_id")[:8]
    )
    return {
        "days": days,
        "online": online(),
        "numbers": _numbers(days),
        "series": _series(days),
        "attention": attention(),
        "totals": totals(),
        "funnel": _funnel(events),
        "funnel_by_device": {
            device: _funnel(events.filter(device=device)) for device in ("Phone", "Tablet", "Computer")
        },
        "pages": _top(views, "page", 12),
        "trips": [{"id": row["trek_id"], "name": row["trek__title"], "count": row["count"]} for row in trips],
        "load_ms": round(views.aggregate(ms=Avg("load_ms"))["ms"] or 0) or None,
        "sources": _top(views, "source"),
        "devices": _top(views, "device"),
        "browsers": _top(views, "browser"),
        "systems": _top(views, "system"),
    }


def visitors(days: int):
    """One row per visitor and day, newest first."""
    return (
        _events(days)
        .values("visitor")
        .annotate(
            first=Min("created_at"),
            last=Max("created_at"),
            views=Count("pk", filter=Q(kind=K.VIEW)),
            user=Max("user"),
            searches=Count("pk", filter=Q(kind=K.SEARCH)),
            joined=Count("pk", filter=Q(kind=K.JOIN)),
            signed_up=Count("pk", filter=Q(kind=K.SIGNUP)),
            source=Max("source"),
            device=Max("device"),
            browser=Max("browser"),
            system=Max("system"),
        )
        .order_by("-last", "visitor")
    )


SEARCH_SORTS = {
    "searches": ("-searches", "term"),
    "people": ("-people", "-searches", "term"),
    "empty": ("-empty", "-searches", "term"),
    "recent": ("-last", "term"),
    "term": ("term",),
}


def searches(days: int, *, q: str = "", only_empty: bool = False, sort: str = "searches"):
    rows = _events(days).filter(kind=K.SEARCH)
    if q:
        rows = rows.filter(term__contains=q.lower())
    rows = rows.values("term").annotate(
        searches=Count("pk"),
        people=VISITORS,
        empty=Count("pk", filter=Q(results=0)),
        results=Avg("results"),
        last=Max("created_at"),
    )
    if only_empty:
        rows = rows.filter(empty__gt=0)
    return rows.order_by(*SEARCH_SORTS.get(sort, SEARCH_SORTS["searches"]))


def search_numbers(days: int) -> dict:
    return _events(days).filter(kind=K.SEARCH).aggregate(
        searches=Count("pk"),
        people=VISITORS,
        terms=Count("term", distinct=True),
        empty=Count("pk", filter=Q(results=0)),
    )
