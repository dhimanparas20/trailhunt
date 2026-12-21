"""Push notification delivery: event vocabulary, VAPID, fan-out.

Everything here is fire-and-forget: a daemon thread delivers payloads with
pywebpush, so request paths never wait on the push service. Failed and
expired (410) endpoints are pruned silently.
"""

import logging
import threading
from dataclasses import dataclass

from django.conf import settings
from django.db import close_old_connections

from .models import MASTER, NotificationPreference, PushSubscription, VapidKey

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EventSpec:
    key: str
    label: str
    role: str  # "host" | "participant" — which settings group shows the toggle


# Fixed event vocabulary — the FE settings UI reads this order/grouping.
EVENTS: dict[str, EventSpec] = {
    spec.key: spec
    for spec in [
        EventSpec("join_request", "Someone requests to join your trip", "host"),
        EventSpec("new_member", "Someone joins via your link or code", "host"),
        EventSpec("host_question", "New question on your trip", "host"),
        EventSpec("new_review", "You receive a new review", "host"),
        EventSpec("request_approved", "Your join request is approved", "participant"),
        EventSpec("announcement", "Host posts an announcement", "participant"),
        EventSpec("chat_message", "New private chat message", "both"),
        EventSpec("reply_on_my_question", "Someone answers your question", "participant"),
        EventSpec("new_poll", "New poll on a trip you're in", "participant"),
        EventSpec("new_expense", "New expense logged on your trip", "participant"),
        EventSpec("trip_update", "A trip you're in changes status", "participant"),
    ]
}

# Settings-UI ordering: chat messages reach both roles, so the toggle shows
# in both groups (it is still ONE preference).
HOST_EVENTS = ["join_request", "new_member", "host_question", "chat_message", "new_review"]
PARTICIPANT_EVENTS = [
    "request_approved",
    "announcement",
    "chat_message",
    "reply_on_my_question",
    "new_poll",
    "new_expense",
    "trip_update",
]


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


def _enabled_for(user_id: int, event: str) -> bool:
    row = NotificationPreference.objects.filter(user_id=user_id, event=event).first()
    if row is not None and not row.enabled:
        return False
    master = NotificationPreference.objects.filter(user_id=user_id, event=MASTER).first()
    return master.enabled if master else True


def _deliver(user_id: int, event: str, payload: dict) -> None:
    """Runs on a worker thread: send to every subscription of one user."""
    import json

    from django.contrib.auth import get_user_model
    from pywebpush import WebPushException, webpush

    close_old_connections()
    try:
        if not _enabled_for(user_id, event):
            return
        keys = vapid_keys()
        if not keys:
            return
        subscriptions = list(PushSubscription.objects.filter(user_id=user_id))
        if not subscriptions:
            return
        user = get_user_model().objects.filter(pk=user_id).first()
        if user is None:
            return
        for subscription in subscriptions:
            try:
                webpush(
                    subscription_info={
                        "endpoint": subscription.endpoint,
                        "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth_key},
                    },
                    data=json.dumps(payload).encode(),
                    vapid_private_key=keys["private"],
                    vapid_claims={"sub": keys["subject"]},
                    ttl=86400,
                )
                subscription.last_used_at = timezone_now()
                subscription.save(update_fields=["last_used_at"])
            except WebPushException as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status in (404, 410):
                    subscription.delete()  # endpoint expired — prune quietly
                    logger.info("Pruned expired push subscription id=%s", subscription.pk)
                else:
                    logger.warning("Push failed (status=%s): %s", status, str(exc)[:200])
    except Exception:  # noqa: BLE001 — never let a push thread crash loudly
        logger.exception("Push delivery thread failed for user_id=%s event=%s", user_id, event)


def timezone_now():
    from django.utils import timezone

    return timezone.now()


def notify(users, event: str, *, title: str, body: str, url: str = "/") -> None:
    """Fire-and-forget web push to a user iterable.

    Respects the master switch + the per-event preference. Payload shape is
    the contract with public/sw.js: {title, body, url, tag}.
    """
    if event not in EVENTS:
        raise ValueError(f"Unknown notification event: {event}")
    # Tests disable push entirely: the delivery threads would outlive the
    # test runner's teardown and hold database connections.
    if getattr(settings, "WEBPUSH_DISABLE", False):
        return
    user_ids = {user.pk for user in users if user is not None and user.pk}
    if not user_ids:
        return
    payload = {"title": title[:80], "body": body[:180], "url": url, "tag": event}

    def runner():
        for user_id in user_ids:
            thread = threading.Thread(
                target=_deliver, args=(user_id, event, payload), daemon=True
            )
            thread.start()
            # Stagger sends a hair so bursts don't stampede the push service.
            import time

            time.sleep(0.05)

    threading.Thread(target=runner, daemon=True).start()
