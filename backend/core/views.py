"""Health/liveness endpoint.

Public, unauthenticated, unthrottled, body minimal (no versions/hosts/stack
details — BACKEND.md 12). Reports database reachability; Compose healthcheck
and uptime monitors point here.
"""

import logging

from django.contrib.auth import get_user_model
from django.db import connection
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.exceptions import AuthenticationFailed, Throttled
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.views import TokenObtainPairView

from core import login_guard
from core.throttling import SCOPED_THROTTLES
from panel.models import TraceEvent
from panel.trace import trace

logger = logging.getLogger(__name__)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([])
@throttle_classes([])
def ping(request):
    """GET /ping/ → {status, db, time}; 503 when the database is down."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        db_up = True
    except Exception:
        db_up = False
    return Response(
        {"status": "pong" if db_up else "degraded", "db": db_up, "time": timezone.now().isoformat()},
        status=status.HTTP_200_OK if db_up else status.HTTP_503_SERVICE_UNAVAILABLE,
    )


class LoggedTokenObtainPairView(TokenObtainPairView):
    """POST /api/token/ — JWT login that logs the signed-in user.

    The access log only shows the URL (and successful GETs are filtered),
    so without this line a login is invisible in the container logs.
    """

    throttle_classes = SCOPED_THROTTLES
    throttle_scope = "auth"

    def post(self, request, *args, **kwargs):
        email = str(request.data.get(get_user_model().USERNAME_FIELD) or "")
        if login_guard.is_blocked(request, email):
            raise Throttled(wait=login_guard.WINDOW_SECONDS)
        try:
            response = super().post(request, *args, **kwargs)
        except (AuthenticationFailed, InvalidToken):
            login_guard.failed(request, email)
            raise
        login_guard.succeeded(request, email)
        if response.status_code == 200 and isinstance(response.data, dict) and response.data.get("access"):
            try:
                from rest_framework_simplejwt.state import token_backend

                payload = token_backend.decode(response.data["access"], verify=False)
                user = get_user_model().objects.filter(pk=payload.get("user_id")).first()
                if user:
                    logger.info("Login: user_id=%s", user.pk)
                    trace(TraceEvent.Kind.LOGIN, user_id=user.pk)
            except Exception:  # noqa: BLE001 — logging must never break auth
                logger.debug("Login log line failed", exc_info=True)
        return response


def robots(request):
    """The API host has nothing to index. The app's own pages load data from
    /api/v1/ while a crawler renders them, so that stays allowed."""
    return HttpResponse("User-agent: *\nDisallow: /admin/\nDisallow: /api/docs/\nDisallow: /share/\n", content_type="text/plain")
