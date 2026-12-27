"""Notification API: VAPID public key, per-event preferences, subscriptions.

All routes under /api/v1/notifications/. Anonymous access only for the
public key; everything else is JWT + lightly throttled.
"""

from django.utils import timezone
from rest_framework import exceptions, permissions, serializers, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response

from core import mail
from core.pagination import StandardPagination
from core.params import parse_bool
from core.throttling import SCOPED_THROTTLES

from .models import MASTER, NotificationPreference, PushSubscription
from .services import (
    CONNECTION_EVENTS,
    EVENTS,
    HOST_EVENTS,
    MAX_SUBSCRIPTIONS,
    PARTICIPANT_EVENTS,
    activity_for,
    email_preferences_for,
    ensure_vapid_keys,
    is_push_service,
    preferences_for,
    vapid_keys,
)


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def public_key_view(request):
    """GET /notifications/public-key/ → VAPID key for pushManager.subscribe."""
    if vapid_keys() is None:
        # Generate on first ask so the FE can always subscribe.
        ensure_vapid_keys()
    keys = vapid_keys() or {}
    return Response({"public_key": keys.get("public", "")})


@api_view(["GET", "POST"])
def activity_view(request):
    """GET  /notifications/ → my in-app activity, newest first.
    POST /notifications/ → mark everything as read."""
    rows = activity_for(request.user)
    if request.method == "POST":
        return Response({"read": rows.filter(read_at__isnull=True).update(read_at=timezone.now())})
    paginator = StandardPagination()
    page = paginator.paginate_queryset(rows.order_by("-created_at", "-pk"), request)
    return paginator.get_paginated_response(
        [
            {
                "id": row.pk,
                "event": row.event,
                "title": row.title,
                "body": row.body,
                "url": row.url,
                "read": row.read_at is not None,
                "created_at": row.created_at,
            }
            for row in page
        ]
    )


@api_view(["GET", "PATCH"])
def settings_view(request):
    """GET   /notifications/settings/ → push and email maps (defaults filled in).
    PATCH {event: bool, …, "email": {event: bool, …}} → upsert preferences.
    Top-level keys are push; ``email`` holds the email alerts."""
    user = request.user
    if not (user and user.is_authenticated):
        raise exceptions.PermissionDenied("Sign in to manage notifications.")

    if request.method == "PATCH":
        data = dict(request.data.items())
        email_data = data.pop("email", {})
        if not isinstance(email_data, dict):
            raise serializers.ValidationError({"email": "Send {event: true or false}."})
        # Everything is checked before anything is written.
        changes = [
            (event, field, parse_bool(value, event))
            for field, source in (("enabled", data), ("email_enabled", email_data))
            for event, value in source.items()
            if _known(event)
        ]
        for event, field, value in changes:
            NotificationPreference.objects.update_or_create(user=user, event=event, defaults={field: value})
    push, email = preferences_for(user), email_preferences_for(user)
    return Response(
        {
            "master": push[MASTER],
            "events": push,
            "email_master": email[MASTER],
            "email_events": email,
            "email_available": mail.available(),
            "email_verified": user.email_verified,
            "groups": {
                "connection": CONNECTION_EVENTS,
                "host": HOST_EVENTS,
                "participant": PARTICIPANT_EVENTS,
            },
            "labels": {spec.key: spec.label for spec in EVENTS.values()},
        }
    )


def _known(event: str) -> bool:
    if event != MASTER and event not in EVENTS:
        raise serializers.ValidationError({event: "Unknown notification event."})
    return True


@api_view(["POST", "DELETE"])
@throttle_classes(SCOPED_THROTTLES)
def subscriptions_view(request):
    """POST   {endpoint, keys:{p256dh, auth}} → register this browser.
    DELETE ?endpoint=… → unregister it."""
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
    keys = request.data.get("keys")
    if not isinstance(keys, dict):
        raise serializers.ValidationError({"keys": "Send {p256dh, auth}."})
    p256dh = str(keys.get("p256dh") or "")
    auth_key = str(keys.get("auth") or "")
    if not (is_push_service(endpoint) and p256dh and auth_key):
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
    newest = PushSubscription.objects.filter(user=user).order_by("-created_at", "-pk")
    PushSubscription.objects.filter(pk__in=list(newest.values_list("pk", flat=True)[MAX_SUBSCRIPTIONS:])).delete()
    return Response(
        {"id": subscription.pk, "created": created, "settings": preferences_for(user)},
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


# DRF reads the scope off the view class, not the request.
subscriptions_view.cls.throttle_scope = "write"
