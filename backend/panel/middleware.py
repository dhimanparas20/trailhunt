"""Turns blocked addresses away and counts API requests per day."""

import logging
import time

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone

from core.redis_util import get_redis
from core.throttling import client_ip

from . import site

logger = logging.getLogger(__name__)

KEEP_S = 31 * 86400
# The panel stays open, or an admin could lock themselves out.
_ALWAYS_OPEN = "/api/v1/admin/"


def day_key(day) -> str:
    return f"panel:requests:{day.isoformat()}"


def routes_key(day) -> str:
    return f"panel:routes:{day.isoformat()}"


# Upper ends of the response time groups; the last one takes the rest.
STEPS_MS = (25, 50, 100, 200, 400, 800, 1500, 3000, 6000, 10**9)


class PanelMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith("/api/"):
            return self.get_response(request)
        started = time.monotonic()
        if not request.path.startswith(_ALWAYS_OPEN) and self._blocked(request):
            response = JsonResponse({"message": "Too many requests from this network. Try again later."}, status=403)
        else:
            response = self.get_response(request)
        if settings.PANEL_COUNTERS:
            self._count(request, response.status_code, round((time.monotonic() - started) * 1000))
        return response

    @staticmethod
    def _blocked(request) -> bool:
        try:
            return site.is_blocked(client_ip(request))
        except Exception:  # noqa: BLE001 — without the list, let people in
            logger.warning("Blocked addresses could not be read")
            return False

    @staticmethod
    def _count(request, status: int, took_ms: int) -> None:
        try:
            key = day_key(timezone.localdate())
            pipe = get_redis().pipeline(transaction=False)
            pipe.hincrby(key, "all", 1)
            pipe.hincrby(key, "ms", took_ms)
            pipe.hincrby(key, f"le:{next(step for step in STEPS_MS if took_ms <= step)}", 1)
            match = getattr(request, "resolver_match", None)
            if match:  # the route pattern, never the path: codes and names live in paths
                route = f"{request.method} {match.route}"
                pipe.hincrby(routes_key(timezone.localdate()), f"{route}|n", 1)
                pipe.hincrby(routes_key(timezone.localdate()), f"{route}|ms", took_ms)
                pipe.expire(routes_key(timezone.localdate()), KEEP_S)
            if status == 429:
                pipe.hincrby(key, "limited", 1)
            elif status >= 500:
                pipe.hincrby(key, "failed", 1)
            pipe.expire(key, KEEP_S)
            pipe.execute()
        except Exception:  # noqa: BLE001
            logger.warning("Request not counted")
