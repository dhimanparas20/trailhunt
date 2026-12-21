"""Database-backed fixed-window rate limiting (BACKEND.md 7).

This project intentionally has no Redis (caching skipped), so throttle state
lives in Postgres: shared across gunicorn workers, keyed by window index,
never keyed by PII (identifiers are hashed), and cleaned up opportunistically.

Rules implemented here:
- Fixed-window counter; TTL = end of the current window (+ cleanup grace).
- Authenticated requests are keyed by user id (from the verified JWT user),
  anonymous by client IP; both buckets can apply on the same view.
- Client IP behind a proxy: X-Forwarded-For is honoured only when
  ``TRUSTED_PROXY_COUNT`` > 0, counting from the right (spoofed left entries
  are ignored).
- Fails open on database errors (the request needs the DB anyway) and always
  returns 429-friendly ``wait()`` seconds for the Retry-After header.
"""

import hashlib
import logging
import random
import time

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from rest_framework.throttling import BaseThrottle

from core.models import RateLimitCounter

logger = logging.getLogger(__name__)

# Opportunistic cleanup probability per throttled request.
_CLEANUP_PROBABILITY = 0.05
# Delete counters older than window end + this grace (seconds).
_CLEANUP_GRACE_SECONDS = 3600

_DURATION_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_rate(rate: str) -> tuple[int, int]:
    """Parse ``"10/hour"`` into ``(10, 3600)``; raises ValueError on bad input."""
    count, _, period = rate.partition("/")
    count = int(count.strip())
    unit = period.strip()[:1].lower()
    if count <= 0 or unit not in _DURATION_SECONDS:
        raise ValueError(f"Invalid throttle rate: {rate!r}")
    return count, _DURATION_SECONDS[unit]


def client_ip(request) -> str:
    """Best-effort client IP, honouring trusted proxies only (right-most)."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    trusted_count = getattr(settings, "TRUSTED_PROXY_COUNT", 0)
    if trusted_count > 0 and forwarded:
        parts = [part.strip() for part in forwarded.split(",") if part.strip()]
        trusted = parts[-trusted_count:]
        if trusted:
            return trusted[0]
    return request.META.get("REMOTE_ADDR", "")


class DbThrottle(BaseThrottle):
    """Base fixed-window throttle stored in the database.

    Subclasses set ``scope`` (or read ``view.throttle_scope`` for the scoped
    variant) and provide ``get_ident``. Rates come from
    ``settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]``.
    """

    scope: str | None = None
    # Set by allow_request for wait() after a denied request.
    _retry_after: int = 0

    # -- subclass API ------------------------------------------------------
    def get_scope(self, view) -> str | None:
        return self.scope

    def get_ident(self, request, view) -> str | None:
        raise NotImplementedError

    # -- DRF API -----------------------------------------------------------
    def get_rate(self) -> tuple[int, int]:
        scope = self.scope or "anon"
        rates = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
        return parse_rate(rates[scope])

    def allow_request(self, request, view) -> bool:  # noqa: F811 (DRF contract)
        scope = self.get_scope(view)
        if not scope:
            return True
        try:
            limit, duration = self.get_rate()
        except (KeyError, ValueError):
            logger.error("Missing/invalid throttle rate for scope %s; allowing request", scope)
            return True
        ident = self.get_ident(request, view)
        if not ident:
            return True
        return self._hit(scope, ident, limit, duration)

    def wait(self) -> float:
        """Seconds until the current window rolls over (Retry-After)."""
        return float(max(self._retry_after, 1))

    # -- internals ----------------------------------------------------------
    def _hit(self, scope: str, ident: str, limit: int, duration: int) -> bool:
        now = int(time.time())
        window_index = now // duration
        window_end = window_index * duration + duration
        self._retry_after = max(window_end - now, 1)

        # No PII in keys: hash the identifier (BACKEND.md 30).
        ident_hash = hashlib.sha256(f"{scope}|{ident}".encode()).hexdigest()[:24]
        key = f"{scope}:{ident_hash}:{window_index}"
        try:
            with transaction.atomic():
                counter, created = RateLimitCounter.objects.get_or_create(
                    key=key, defaults={"count": 1, "expires_at": window_end + _CLEANUP_GRACE_SECONDS}
                )
                if not created:
                    RateLimitCounter.objects.filter(pk=counter.pk).update(count=F("count") + 1)
                    counter.refresh_from_db()
        except IntegrityError:
            # Concurrent create lost the race: lock the winner's row and increment.
            try:
                with transaction.atomic():
                    counter = RateLimitCounter.objects.select_for_update().get(key=key)
                    RateLimitCounter.objects.filter(pk=counter.pk).update(count=F("count") + 1)
                    counter.refresh_from_db()
            except RateLimitCounter.DoesNotExist:
                return True
        except Exception:
            # Fail open: the request needs the database anyway.
            logger.warning("Throttle store unavailable; failing open for scope %s", scope)
            return True
        allowed = counter.count <= limit

        if not allowed and random.random() < _CLEANUP_PROBABILITY:
            self._cleanup(now)
        return allowed

    def _cleanup(self, now: int) -> None:
        try:
            RateLimitCounter.objects.filter(expires_at__lt=now).delete()
        except Exception:
            logger.exception("Throttle counter cleanup failed (non-fatal)")


class DbAnonRateThrottle(DbThrottle):
    """Applies to anonymous requests only, keyed by client IP."""

    scope = "anon"

    def get_ident(self, request, view):
        if request.user and request.user.is_authenticated:
            return None  # authenticated traffic is covered by the user throttle
        return client_ip(request) or "unknown"


class DbUserRateThrottle(DbThrottle):
    """Applies to all requests; keyed by user id when authenticated, else IP."""

    scope = "user"

    def get_ident(self, request, view):
        if request.user and request.user.is_authenticated:
            return f"user:{request.user.pk}"
        return client_ip(request) or "unknown"


class DbScopedRateThrottle(DbThrottle):
    """Per-view budget via ``throttle_scope`` (e.g. register/join/upload/write)."""

    def get_scope(self, view) -> str | None:
        return getattr(view, "throttle_scope", None)

    def get_ident(self, request, view):
        if request.user and request.user.is_authenticated:
            return f"user:{request.user.pk}"
        return client_ip(request) or "unknown"
