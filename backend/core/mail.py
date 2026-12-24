"""Outgoing email: one renderer for the HTML + plain-text templates.

Email is optional. Without ``EMAIL_HOST_USER``/``EMAIL_HOST_PASSWORD``
``available()`` is False and callers skip (or answer "unavailable").
Sending happens in Huey tasks (tasks.email_tasks), never in a request.
"""

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def available() -> bool:
    return bool(settings.EMAIL_ENABLED)


def app_url(path: str = "/") -> str:
    return f"{settings.FRONTEND_URL}/{path.lstrip('/')}"


def deliver(template: str, *, to: str, subject: str, context: dict) -> None:
    """Send ``emails/<template>.{txt,html}`` to one address. Raises on failure
    so the calling task can retry."""
    # A header cannot hold a newline, and titles carry user-typed text.
    subject = " ".join(subject.split())[:150]
    context = {**context, "subject": subject, "home_url": app_url(), "settings_url": app_url("/profile?tab=notifications")}
    message = EmailMultiAlternatives(subject, render_to_string(f"emails/{template}.txt", context), to=[to])
    message.attach_alternative(render_to_string(f"emails/{template}.html", context), "text/html")
    message.send()
