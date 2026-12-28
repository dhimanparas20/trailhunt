"""Switches, notices and blocked addresses the whole site obeys.

Every process keeps its copy for a few seconds, so a change made in the panel
reaches all of them within ``FRESH_S`` without a query on each request.
"""

import logging
import time

from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException

from core.crypto import encrypt_text, lookup_hash
from core.redis_util import get_redis

from .models import BlockedAddress, SiteAlert, SiteSettings

logger = logging.getLogger(__name__)

FRESH_S = 15
_copies: dict[str, tuple[float, object]] = {}


def _fresh(name: str, load):
    kept = _copies.get(name)
    if kept and time.monotonic() - kept[0] < FRESH_S:
        return kept[1]
    value = load()
    _copies[name] = (time.monotonic(), value)
    return value


def forget() -> None:
    """Drop this process's copies, after a change (and between tests)."""
    _copies.clear()


# -- switches and notices ----------------------------------------------------


def switches() -> dict:
    def load():
        row = SiteSettings.objects.filter(pk=1).first() or SiteSettings()
        return {
            "signups": row.signups_paused,
            "trips": row.trips_paused,
            "joins": row.joins_paused,
            "message": row.message,
        }

    return _fresh("switches", load)


class Paused(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    public_message = True


_PAUSED = {
    "signups": "New accounts are paused for now. Please try again later.",
    "trips": "Creating trips is paused for now. Please try again later.",
    "joins": "Joining trips is paused for now. Please try again later.",
}


def require_open(what: str, user=None) -> None:
    """Stop here while an admin has paused ``what``. Admins pass."""
    state = switches()
    if state[what] and not getattr(user, "is_superuser", False):
        raise Paused(state["message"] or _PAUSED[what])


def alerts() -> list[dict]:
    def load():
        return list(SiteAlert.objects.live().values("id", "level", "title", "body", "ends_at")[:5])

    now = timezone.now()
    return [row for row in _fresh("alerts", load) if not row["ends_at"] or row["ends_at"] > now]


# -- addresses ----------------------------------------------------------------


def address_hash(address: str) -> str:
    return lookup_hash(address, purpose="address")


def is_blocked(address: str) -> bool:
    def load():
        return dict(BlockedAddress.objects.filter(until__gt=timezone.now()).values_list("address_hash", "until"))

    blocked = _fresh("blocked", load)
    if not blocked:
        return False
    until = blocked.get(address_hash(address))
    return bool(until and until > timezone.now())


_REFUSED_S = 2 * 86400
REFUSED_COUNTS, REFUSED_ADDRESSES = "panel:refused", "panel:refused:who"


def note_refused(address: str, why: str) -> None:
    """Remember who hits a limit, so an admin can block a real attack.

    Kept in Valkey for two days, the address encrypted.
    """
    from django.conf import settings

    if not settings.PANEL_COUNTERS or not address:
        return
    try:
        key = address_hash(address)[:32]
        day = timezone.localdate().isoformat()
        pipe = get_redis().pipeline(transaction=False)
        pipe.hincrby(f"{REFUSED_COUNTS}:{day}", f"{key}:{why}", 1)
        pipe.hset(f"{REFUSED_ADDRESSES}:{day}", key, encrypt_text(address))
        pipe.expire(f"{REFUSED_COUNTS}:{day}", _REFUSED_S)
        pipe.expire(f"{REFUSED_ADDRESSES}:{day}", _REFUSED_S)
        pipe.execute()
    except Exception:  # noqa: BLE001
        logger.warning("Refused request not counted")
