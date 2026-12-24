"""Account email flows: signup mails, verification, password reset."""

from django.utils import timezone

from core import mail, otp
from tasks import email_tasks

from .models import User

BAD_CODE = "That code is wrong or has expired. Ask for a new one."


def mark_verified(user: User) -> bool:
    """Record that the current address is proven; True when that is news."""
    if user.email_verified:
        return False
    user.verified_email_hash = user.email_hash
    user.save(update_fields=["verified_email_hash", "email_hash"])
    return True


def welcome(user: User) -> None:
    if mail.available():
        email_tasks.enqueue(email_tasks.send_welcome, user.pk)


def send_signup_code(user: User) -> None:
    """Mail the verification code right after registration (best effort)."""
    if not mail.available():
        return
    try:
        request_code(otp.VERIFY, user.email_hash)
    except Exception:  # noqa: BLE001 — a signup never fails over mail
        return


def request_code(purpose: str, email_hash: str) -> None:
    otp.claim_send(purpose, email_hash)
    email_tasks.enqueue(email_tasks.send_code, purpose, email_hash)


def confirm_verification(user: User) -> None:
    """After a right code. New accounts get their welcome mail now: it carries
    their chosen name, so it only goes to an address they have proven."""
    if mark_verified(user) and (timezone.now() - user.date_joined).days < 7:
        welcome(user)
