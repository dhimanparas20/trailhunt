"""Health/liveness endpoint.

Public, unauthenticated, unthrottled, body minimal (no versions/hosts/stack
details — BACKEND.md 12). Reports database reachability; Compose healthcheck
and uptime monitors point here.
"""

from django.db import connection
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.response import Response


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
