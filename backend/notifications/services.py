"""Push notification fan-out: event vocabulary, VAPID, delivery.

``notify()`` persists one ``Notification`` row per recipient and enqueues a
Huey job (``tasks.notifications_tasks.send_notification``) carrying only the
row id — durable by construction: if the worker is down, rows stay PENDING
and the periodic sweep re-enqueues them. Delivery itself (below) never
raises; retries and status transitions are the task layer's job.
"""

import logging
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from django.conf import settings
from django.db import close_old_connections

from .models import MASTER, Notification, NotificationPreference, PushSubscription, VapidKey

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EventSpec:
    key: str
    label: str
    role: str  # "host" | "participant" | "both" | "connection" — which settings group shows the toggle
    email: bool = True  # default for the email alert; push is on for every event


# Fixed event vocabulary — the FE settings UI reads this order/grouping.
EVENTS: dict[str, EventSpec] = {
    spec.key: spec
    for spec in [
        EventSpec("join_request", "Someone requests to join your trip", "host"),
        EventSpec("new_member", "Someone joins via your link or code", "host"),
        EventSpec("host_question", "New question on your trip", "host", email=False),
        EventSpec("new_review", "You receive a new review", "host", email=False),
        EventSpec("member_left", "A participant leaves your trip", "host", email=False),
        EventSpec("request_approved", "Your join request is approved", "participant"),
        EventSpec("announcement", "Host posts an announcement", "participant"),
        EventSpec("chat_message", "New private chat message", "both", email=False),
        EventSpec("reply_on_my_question", "Someone answers your question", "participant", email=False),
        EventSpec("new_poll", "New poll on a trip you're in", "participant", email=False),
        EventSpec("new_expense", "New expense logged on your trip", "participant", email=False),
        EventSpec("trip_update", "A trip you're in changes status", "participant"),
        EventSpec("gear_assigned", "You're assigned a shared item to carry", "participant", email=False),
        EventSpec("new_document", "Host uploads a plan document", "participant", email=False),
        EventSpec("promoted_to_host", "You're promoted to co-host", "participant"),
        EventSpec("member_held", "You were put on hold by the host", "participant"),
        EventSpec("member_activated", "You're back — hold was lifted", "participant"),
        EventSpec("expense_settled", "Someone settled an expense with you", "participant"),
        EventSpec("new_link", "Host adds a shared link", "participant", email=False),
        EventSpec("itinerary_updated", "The itinerary changed", "participant", email=False),
        EventSpec("trip_reminder", "Reminder before a trip: unpacked or unpaid", "both"),
        EventSpec("site_news", "News from TrailHunt", "both", email=False),
        EventSpec("connection_request", "Someone wants to connect with you", "connection"),
        EventSpec("connection_accepted", "Your connection request is accepted", "connection"),
        EventSpec("connection_rejected", "Your connection request is declined", "connection", email=False),
        EventSpec("connection_message", "New message from a connection", "connection", email=False),
        EventSpec("connection_new_trip", "A connection posts a new trip", "connection", email=False),
    ]
}

# Settings-UI ordering: chat messages reach both roles, so the toggle shows
# in both groups (it is still ONE preference).
HOST_EVENTS = [
    "join_request",
    "new_member",
    "host_question",
    "chat_message",
    "new_review",
    "member_left",
    "trip_reminder",
    "site_news",
]
PARTICIPANT_EVENTS = [
    "trip_reminder",
    "request_approved",
    "announcement",
    "chat_message",
    "reply_on_my_question",
    "new_poll",
    "new_expense",
    "trip_update",
    "gear_assigned",
    "new_document",
    "promoted_to_host",
    "member_held",
    "member_activated",
    "expense_settled",
    "new_link",
    "itinerary_updated",
    "site_news",
]
CONNECTION_EVENTS = [spec.key for spec in EVENTS.values() if spec.role == "connection"]
# Chats have their own unread badges, so the Activity list leaves them out.
CHAT_EVENTS = ("chat_message", "connection_message")
# The only events whose body goes into an email: text the app writes itself,
# plus announcements. Every other body can quote a private message or note.
_EMAIL_DETAIL_EVENTS = frozenset(
    {
        "announcement",
        "connection_accepted",
        "gear_assigned",
        "itinerary_updated",
        "member_activated",
        "member_held",
        "new_document",
        "new_link",
        "new_member",
        "new_review",
        "promoted_to_host",
        "trip_reminder",
        "trip_update",
    }
)


def vapid_keys() -> dict[str, str] | None:
    """Env vars win; otherwise the DB-cached generated pair; None if the
    notifications app should stay dark (never blocks anything)."""
    public_key = getattr(settings, "WEBPUSH_VAPID_PUBLIC_KEY", "")
    private_key = getattr(settings, "WEBPUSH_VAPID_PRIVATE_KEY", "")
    if public_key and private_key:
        return {
            "public": public_key,
            "private": private_key,
            "subject": getattr(settings, "WEBPUSH_VAPID_SUBJECT", "mailto:admin@trailhunt.in"),
        }
    cached = VapidKey.objects.first()
    if cached:
        return {
            "public": cached.public_key,
            "private": cached.private_key,
            "subject": getattr(settings, "WEBPUSH_VAPID_SUBJECT", "mailto:admin@trailhunt.in"),
        }
    return None


def ensure_vapid_keys() -> dict[str, str]:
    """Generate + persist a keypair on first use (idempotent)."""
    keys = vapid_keys()
    if keys:
        return keys
    from py_vapid import Vapid  # local import: optional dep in tests

    vapid = Vapid()
    vapid.generate_keys()
    # The browser applicationServerKey is the base64url of the raw
    # 65-byte uncompressed P-256 point (0x04 || x || y). The private key
    # is stored the same raw base64url way pywebpush's Vapid.from_string
    # expects (the 32-byte private scalar).
    import base64

    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    raw_point = vapid.public_key.public_bytes(
        encoding=Encoding.X962, format=PublicFormat.UncompressedPoint
    )
    public_raw = base64.urlsafe_b64encode(raw_point).decode().rstrip("=")
    private_raw = base64.urlsafe_b64encode(
        vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    ).decode().rstrip("=")
    pair = VapidKey.objects.create(public_key=public_raw, private_key=private_raw)
    logger.info("Generated VAPID keypair id=%s", pair.pk)
    return {
        "public": pair.public_key,
        "private": pair.private_key,
        "subject": getattr(settings, "WEBPUSH_VAPID_SUBJECT", "mailto:admin@trailhunt.in"),
    }


def preferences_for(user) -> dict[str, bool]:
    """Effective settings map: every event + master, defaults synthesized."""
    stored = {row.event: row.enabled for row in NotificationPreference.objects.filter(user=user)}
    result = {event: stored.get(event, True) for event in EVENTS}
    result[MASTER] = stored.get(MASTER, True)
    return result


def email_preferences_for(user) -> dict[str, bool]:
    """Effective email-alert map: every event + master."""
    stored = {
        row.event: row.email_enabled
        for row in NotificationPreference.objects.filter(user=user, email_enabled__isnull=False)
    }
    result = {event: stored.get(event, spec.email) for event, spec in EVENTS.items()}
    result[MASTER] = stored.get(MASTER, True)
    return result


def email_recipients(user_ids, event: str) -> list[int]:
    """Who gets this event by email: verified address, master and event on."""
    from django.contrib.auth import get_user_model
    from django.db.models import F

    verified = list(
        get_user_model()
        .objects.filter(pk__in=user_ids, is_active=True, verified_email_hash=F("email_hash"))
        .values_list("pk", flat=True)
    )
    if not verified:
        return []
    stored = {
        (row.user_id, row.event): row.email_enabled
        for row in NotificationPreference.objects.filter(
            user_id__in=verified, event__in=(event, MASTER), email_enabled__isnull=False
        )
    }
    default = EVENTS[event].email
    return sorted(pk for pk in verified if stored.get((pk, MASTER), True) and stored.get((pk, event), default))


def _queue_emails(user_ids, event: str, title: str, body: str, url: str, trek_title: str) -> None:
    from core import mail
    from tasks import email_tasks

    if not mail.available():
        return
    detail = body[:400] if event in _EMAIL_DETAIL_EVENTS else ""
    for user_id in email_recipients(user_ids, event):
        email_tasks.enqueue(email_tasks.send_alert_email, user_id, event, title[:120], detail, url, trek_title)


def activity_for(user):
    """The user's in-app Activity: every notification except chats and muted events."""
    muted = NotificationPreference.objects.filter(user=user, enabled=False).exclude(event=MASTER)
    return Notification.objects.filter(user=user).exclude(event__in=CHAT_EVENTS).exclude(
        event__in=muted.values("event")
    )


def unread_activity(user) -> int:
    """Connection requests are left out: they have their own badge."""
    return activity_for(user).filter(read_at__isnull=True).exclude(event="connection_request").count()


def _enabled_for(user_id: int, event: str) -> bool:
    row = NotificationPreference.objects.filter(user_id=user_id, event=event).first()
    if row is not None and not row.enabled:
        return False
    master = NotificationPreference.objects.filter(user_id=user_id, event=MASTER).first()
    return master.enabled if master else True


# Browsers one person can get pushes on; the oldest make room.
MAX_SUBSCRIPTIONS = 10
# One notification may not hold a worker longer than this over all browsers.
DELIVERY_BUDGET_SECONDS = 30

_PRIVATE_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")


def is_public_push_endpoint(url: str) -> bool:
    """True for ``https://<public host name>`` on the default port.

    The worker POSTs to whatever endpoint a user registers, so internal
    targets (IP literals, single-label service names, custom ports) are
    refused. Every real push service is a public https host name.
    """
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").rstrip(".")
    if parts.scheme != "https" or port not in (None, 443) or parts.username is not None:
        return False
    # A top-level domain never starts with a digit; every IP spelling does
    # (127.0.0.1, 127.1, 0x7f.0.0.0x1). ":" means an IPv6 literal.
    top_level = host.rpartition(".")[2]
    if "." not in host or ":" in host or not top_level[:1].isalpha():
        return False
    return not host.endswith(_PRIVATE_SUFFIXES)


def is_push_service(url: str) -> bool:
    """True for the browsers' own push services, the only hosts we post to."""
    if not is_public_push_endpoint(url):
        return False
    host = (urlsplit(url).hostname or "").rstrip(".")
    return any(host == name or host.endswith(f".{name}") for name in settings.PUSH_SERVICE_HOSTS)


def deliver_notification(row: Notification) -> tuple[str, str]:
    """Deliver one Notification row to every registered browser of its user.

    Returns ``(status, detail)`` — status is "SENT" (detail = endpoint count),
    "SKIPPED" (detail = why) or "FAILED" (detail = error). Never raises:
    push is best-effort and the task layer owns retries. Expired (404/410)
    endpoints are pruned silently.
    """
    import json

    from django.contrib.auth import get_user_model
    from pywebpush import WebPushException, webpush
    from requests import Session

    close_old_connections()
    if not _enabled_for(row.user_id, row.event):
        return (Notification.Status.SKIPPED, "disabled by preference")
    keys = vapid_keys()
    if not keys:
        return (Notification.Status.FAILED, "no VAPID keys available")
    subscriptions = list(
        PushSubscription.objects.filter(user_id=row.user_id).order_by("-created_at", "-pk")[:MAX_SUBSCRIPTIONS]
    )
    if not subscriptions:
        return (Notification.Status.SKIPPED, "no registered browsers")
    user = get_user_model().objects.filter(pk=row.user_id).first()
    if user is None:
        return (Notification.Status.SKIPPED, "user deleted")

    payload = json.dumps({"title": row.title, "body": row.body, "url": row.url, "tag": row.event}).encode()
    # Push services answer directly; following a redirect could lead inside
    # our network.
    session = Session()
    deadline = time.monotonic() + DELIVERY_BUDGET_SECONDS
    session.max_redirects = 0
    delivered = 0
    errors: list[str] = []
    for subscription in subscriptions:
        if not is_push_service(subscription.endpoint):
            errors.append("endpoint is not a known push service")
            continue
        if time.monotonic() > deadline:
            errors.append("ran out of time")
            break
        try:
            webpush(
                subscription_info={
                    "endpoint": subscription.endpoint,
                    "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth_key},
                },
                data=payload,
                vapid_private_key=keys["private"],
                vapid_claims={"sub": keys["subject"]},
                ttl=86400,
                timeout=10,
                requests_session=session,
            )
            delivered += 1
            subscription.last_used_at = timezone_now()
            subscription.save(update_fields=["last_used_at"])
        except WebPushException as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in (404, 410):
                logger.info("Pruning expired push subscription id=%s", subscription.pk)
                subscription.delete()
            else:
                errors.append(f"status={status} {str(exc)[:120]}")
        except Exception as exc:  # noqa: BLE001 — one bad endpoint must not stop the rest
            errors.append(str(exc)[:160])
    if delivered:
        return (Notification.Status.SENT, str(delivered))
    return (Notification.Status.FAILED, "; ".join(errors)[:280] or "no endpoint accepted the push")


def timezone_now():
    from django.utils import timezone

    return timezone.now()


def notify(users, event: str, *, title: str, body: str, url: str = "/", trek_title: str = "") -> None:
    """Persist + queue a web push and email alerts for a user iterable.

    One ``Notification`` row per recipient is written first, then a Huey
    job per row is enqueued; the API response never waits on delivery. The
    payload shape {title, body, url, tag} is the contract with public/sw.js.
    Logs the event and recipient ids so the trigger is traceable from the BE
    logs alone. Tests disable push (WEBPUSH_DISABLE) and email
    (EMAIL_ENABLED) so view tests stay free of queue side effects.
    """
    from tasks.notifications_tasks import requeue_notification

    if event not in EVENTS:
        raise ValueError(f"Unknown notification event: {event}")
    users = list(users)
    user_ids = {user.pk for user in users if user is not None and user.pk}
    if not user_ids:
        return
    _queue_emails(user_ids, event, title, body, url, trek_title)
    if getattr(settings, "WEBPUSH_DISABLE", False):
        return

    # Ids only: names, trip titles and message texts stay out of the logs.
    logger.info("notifications: queued event=%s to_user_ids=%s", event, sorted(user_ids))

    rows = Notification.objects.bulk_create(
        Notification(
            user_id=user_id,
            event=event,
            trek_title=trek_title[:120],
            title=title[:80],
            body=body[:180],
            url=url[:200],
        )
        for user_id in sorted(user_ids)
    )
    for row in rows:
        requeue_notification(row)
