"""Signing in to the admin panel.

The accounts are the Django admin's superusers, but the session is separate from
the site's: a random token, valid for one browser, that ends after two idle hours,
after twelve hours at most, and when the password changes. The site's own login
tokens never open the panel.
"""

import hashlib
import logging
import secrets
from datetime import timedelta

from django.contrib.auth import authenticate
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed, Throttled
from rest_framework.permissions import BasePermission

from core import login_guard

from .events import describe_browser
from .models import AdminSession

logger = logging.getLogger(__name__)

IDLE = timedelta(hours=2)
LONGEST = timedelta(hours=12)
SEEN_EVERY = timedelta(minutes=1)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def live_sessions():
    now = timezone.now()
    return AdminSession.objects.filter(last_seen__gt=now - IDLE, created_at__gt=now - LONGEST)


def sign_in(request, email: str, password: str) -> tuple[str, AdminSession]:
    if login_guard.is_blocked(request, email):
        raise Throttled(wait=login_guard.WINDOW_SECONDS)
    user = authenticate(request, username=email.strip().lower(), password=password)
    # One answer for every failure: it must not tell which accounts are admins.
    if user is None or not user.is_superuser:
        login_guard.failed(request, email)
        raise AuthenticationFailed("Wrong email or password, or this account is not an admin.")
    login_guard.succeeded(request, email)
    browser, system, _ = describe_browser(request.META.get("HTTP_USER_AGENT", ""))
    token = secrets.token_urlsafe(32)
    session = AdminSession.objects.create(
        user=user,
        token_hash=_hash(token),
        auth_hash=user.get_session_auth_hash(),
        device=f"{browser} on {system}",
    )
    logger.info("Admin panel sign-in: user_id=%s", user.pk)
    return token, session


class PanelAuthentication(BaseAuthentication):
    """``Authorization: Panel <token>``"""

    keyword = b"panel"

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if len(parts) != 2 or parts[0].lower() != self.keyword:
            return None
        session = (
            live_sessions().select_related("user__profile").filter(token_hash=_hash(parts[1].decode("latin-1"))).first()
        )
        user = session.user if session else None
        if user is None or not user.is_active or session.auth_hash != user.get_session_auth_hash():
            raise AuthenticationFailed("Your admin session has ended. Sign in again.")
        now = timezone.now()
        if now - session.last_seen > SEEN_EVERY:
            AdminSession.objects.filter(pk=session.pk).update(last_seen=now)
        return user, session

    def authenticate_header(self, request):
        return "Panel"


class IsPanelAdmin(BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, AdminSession) and request.user.is_superuser
