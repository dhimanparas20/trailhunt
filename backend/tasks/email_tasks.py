"""Email tasks: codes, welcome, event alerts and admin error alerts.

Arguments are ids and system text only, so the queue never holds an address,
a code or a private message.
"""

import hashlib
import logging

from django.conf import settings

from tasks.huey_app import huey

logger = logging.getLogger(__name__)

RETRIES = 3
RETRY_DELAY = 30
# One chat alert mail per conversation in this window.
CHAT_QUIET_SECONDS = 900


def enqueue(task, *args) -> None:
    """Queue a mail task. A dead queue must not fail the request."""
    try:
        task(*args)
    except Exception:  # noqa: BLE001
        logger.warning("Could not queue %s", getattr(task, "name", "email task"))


def _user(**lookup):
    from users.models import User

    return User.objects.select_related("profile").filter(is_active=True, **lookup).first()


@huey.task(retries=RETRIES, retry_delay=RETRY_DELAY)
def send_code(purpose: str, email_hash: str) -> None:
    """Make and mail a one-time code. Unknown addresses end here silently, so
    the request that queued this behaves the same either way."""
    from core import mail, otp

    user = _user(email_hash=email_hash)
    if user is None or not mail.available() or (purpose == otp.VERIFY and user.email_verified):
        return
    code = otp.issue(purpose, email_hash)
    reset = purpose == otp.RESET
    mail.deliver(
        "code",
        to=user.email,
        subject="Your TrailHunt password reset code" if reset else "Your TrailHunt verification code",
        context={"code": code, "reset": reset, "minutes": otp.TTL_SECONDS // 60},
    )


@huey.task(retries=RETRIES, retry_delay=RETRY_DELAY)
def send_welcome(user_id: int) -> None:
    from core import mail

    user = _user(pk=user_id)
    if user is None or not mail.available():
        return
    mail.deliver(
        "welcome",
        to=user.email,
        subject="Welcome to TrailHunt",
        context={"name": user.display_name, "browse_url": mail.app_url("/treks")},
    )


@huey.task(retries=RETRIES, retry_delay=RETRY_DELAY)
def send_alert_email(user_id: int, event: str, title: str, detail: str, url: str, trek_title: str) -> None:
    """One event alert, checked again against the preferences at send time."""
    from core import mail
    from core.redis_util import get_redis
    from notifications.services import CHAT_EVENTS, EVENTS, email_recipients

    user = _user(pk=user_id)
    if user is None or not mail.available() or not email_recipients([user_id], event):
        return
    if event in CHAT_EVENTS:
        thread = hashlib.sha256(f"{user_id}|{event}|{url}".encode()).hexdigest()[:24]
        try:
            if not get_redis().set(f"mail:chat:{thread}", "1", ex=CHAT_QUIET_SECONDS, nx=True):
                return
        except Exception:  # noqa: BLE001 — without the store, skip rather than flood
            return
    mail.deliver(
        "notice",
        to=user.email,
        subject=title,
        context={
            "heading": title,
            "label": EVENTS[event].label,
            "detail": detail,
            "trek_title": trek_title,
            "action_url": mail.app_url(url),
        },
    )


@huey.task(retries=2, retry_delay=60)
def send_error_alert(report: dict) -> None:
    from django.core.mail import send_mail

    if not (settings.EMAIL_ENABLED and settings.ADMIN_ALERT_EMAIL):
        return
    body = "\n".join(
        [
            f"Error:   {report['error']}",
            f"Where:   {report['where']}",
            f"Origin:  {report['origin']}",
            f"Causes:  {', '.join(report['causes']) or '-'}",
            f"Version: {report['version']}",
            f"Time:    {report['time']}",
            "",
            "Stack (oldest first):",
            *report["frames"],
            "",
            "Messages and values are left out. Full details are in the server logs.",
        ]
    )
    subject = f"[TrailHunt] {report['error'].rsplit('.', 1)[-1]} in {report['where']}"[:150]
    send_mail(" ".join(subject.split()), body, None, settings.ADMIN_ALERT_EMAIL)
