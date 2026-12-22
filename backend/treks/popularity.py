"""Which listed treks are popular right now.

Each visitor counts once per trek per day (deduplicated in Valkey), a visit
that came from search results weighs more, and hosts opening their own trek
count for nothing. The ranking sums the last ``WINDOW_DAYS`` days.
"""

import hashlib
import logging
from datetime import timedelta

from django.db.models import F, IntegerField, OuterRef, Subquery, Sum
from django.utils import timezone

from core.redis_util import get_redis
from core.throttling import client_ip

from .models import Trek, TrekDailyInterest

logger = logging.getLogger(__name__)

WINDOW_DAYS = 7
# Searching for a trek and opening it shows more intent than browsing past it.
SEARCH_WEIGHT = 3
_DAY_SECONDS = 24 * 60 * 60


def _visitor(request) -> str:
    if request.user and request.user.is_authenticated:
        return f"user:{request.user.pk}"
    # People behind one address still differ by browser.
    return f"{client_ip(request)}|{request.META.get('HTTP_USER_AGENT', '')}"


def _first_time_today(kind: str, trek: Trek, day, visitor: str) -> bool:
    """True once per visitor, trek and day. Counts nothing if the store is down."""
    digest = hashlib.sha256(visitor.encode()).hexdigest()[:32]
    try:
        key = f"trailhunt:interest:{kind}:{trek.pk}:{day.isoformat()}:{digest}"
        return bool(get_redis().set(key, "1", nx=True, ex=_DAY_SECONDS))
    except Exception:  # noqa: BLE001 - ranking is optional, the page is not
        logger.warning("Interest store unreachable; visit not counted")
        return False


def record_visit(request, trek: Trek, *, from_search: bool) -> None:
    """Count one public page view towards the trek's popularity."""
    if request.user and request.user.is_authenticated and request.user.pk == trek.created_by_id:
        return
    day = timezone.localdate()
    visitor = _visitor(request)
    added = {}
    if _first_time_today("visit", trek, day, visitor):
        added["visits"] = F("visits") + 1
    if from_search and _first_time_today("search", trek, day, visitor):
        added["search_visits"] = F("search_visits") + 1
    if added:
        row, _ = TrekDailyInterest.objects.get_or_create(trek=trek, day=day)
        TrekDailyInterest.objects.filter(pk=row.pk).update(**added)


def rank_popular(queryset):
    """Treks with recent interest that people can still join, hottest first."""
    since = timezone.localdate() - timedelta(days=WINDOW_DAYS - 1)
    # A subquery, so the join cannot inflate the card's member/review counts.
    interest = (
        TrekDailyInterest.objects.filter(trek=OuterRef("pk"), day__gte=since)
        .order_by()
        .values("trek")
        .annotate(score=Sum(F("visits") + F("search_visits") * SEARCH_WEIGHT))
        .values("score")
    )
    return (
        queryset.filter(status__in=[Trek.Status.PLANNING, Trek.Status.CONFIRMED])
        .annotate(interest_ann=Subquery(interest, output_field=IntegerField()))
        .filter(interest_ann__gt=0)
        .order_by("-interest_ann", "start_date", "pk")
    )
