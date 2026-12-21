"""Notification API: VAPID public key, per-event preferences, subscriptions.

All routes under /api/v1/notifications/. Anonymous access only for the
public key; everything else is JWT + lightly throttled.
"""

from django.contrib.auth import get_user_model
from rest_framework import exceptions, permissions, serializers, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response

from core.throttling import DbScopedRateThrottle
from .models import MASTER, NotificationPreference, PushSubscription
from .services import EVENTS, HOST_EVENTS, PARTICIPANT_EVENTS, ensure_vapid_keys, preferences_for, vapid_keys


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def public_key_view(request):
    """GET /notifications/public-key/ → VAPID key for pushManager.subscribe."""
    if vapid_keys() is None:
        # Generate on first ask so the FE can always subscribe.
        ensure_vapid_keys()
    keys = vapid_keys() or {}
    return Response({"public_key": keys.get("public", "")})


@api_view(["GET", "PATCH"])
def settings_view(request):
    """GET  /notifications/settings/ → {master, events…} (defaults synthesized).
    PATCH {event: bool, …} → upsert preferences (unknown events rejected)."""
    user = request.user
    if not (user and user.is_authenticated):
        raise exceptions.PermissionDenied("Sign in to manage notifications.")

    if request.method == "PATCH":
        incoming = request.data
        if not isinstance(incoming, dict):
            raise serializers.ValidationError("Send {event_key: true|false}.")
        for event, enabled in incoming.items():
            if event != MASTER and event not in EVENTS:
                raise serializers.ValidationError({event: "Unknown notification event."})
            NotificationPreference.objects.update_or_create(
                user=user, event=event, defaults={"enabled": bool(enabled)}
            )
    return Response(
        {
            "master": preferences_for(user)[MASTER],
            "events": preferences_for(user),
            "groups": {"host": HOST_EVENTS, "participant": PARTICIPANT_EVENTS},
        }
    )


@api_view(["POST", "DELETE"])
@throttle_classes([DbScopedRateThrottle])
def subscriptions_view(request):
    """POST   {endpoint, keys:{p256dh, auth}} → register this browser.
    DELETE ?endpoint=… → unregister it."""
    request.throttle_scope = "write"
    user = request.user
    if not (user and user.is_authenticated):
        raise exceptions.PermissionDenied("Sign in to manage notifications.")

    if request.method == "DELETE":
        endpoint = str(request.query_params.get("endpoint") or request.data.get("endpoint") or "")
        if not endpoint:
            raise serializers.ValidationError({"endpoint": "Which subscription?"})
        deleted, _ = PushSubscription.objects.filter(user=user, endpoint=endpoint).delete()
        return Response({"deleted": deleted})

    endpoint = str(request.data.get("endpoint") or "")
    keys = request.data.get("keys") or {}
    p256dh = str(keys.get("p256dh") or "")
    auth_key = str(keys.get("auth") or "")
    if not (endpoint.startswith("http") and p256dh and auth_key):
        raise serializers.ValidationError({"subscription": "Malformed push subscription."})
    if len(endpoint) > 500:
        raise serializers.ValidationError({"endpoint": "Endpoint too long."})
    subscription, created = PushSubscription.objects.update_or_create(
        endpoint=endpoint,
        defaults={
            "user": user,
            "p256dh": p256dh[:200],
            "auth_key": auth_key[:200],
            "user_agent": str(request.META.get("HTTP_USER_AGENT", ""))[:300],
        },
    )
    return Response(
        {"id": subscription.pk, "created": created, "settings": preferences_for(user)},
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )
