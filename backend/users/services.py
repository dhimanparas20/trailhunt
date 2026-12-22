"""Google OAuth: ID-token verification (server-side, fail-closed).

Verification is signature + issuer + audience + expiry via Google's
verifier; ``email_verified`` must be true before the email is trusted. On any
failure the caller receives ``None`` (the endpoint then rejects — no fallback
to a weaker path).
"""

import logging

from core.crypto import lookup_hash

logger = logging.getLogger(__name__)

_GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")


def verify_google_id_token(credential: str, audience: list[str]) -> dict | None:
    """Verify a Google ID token; return the claims dict or None.

    Args:
        credential: the one-time ID token from Google Identity Services.
        audience: accepted OAuth Web client IDs (settings.GOOGLE_CLIENT_IDS).

    Returns:
        Claims dict with at least ``email`` / ``email_verified``, or None when
        verification fails for any reason (logged at WARNING, never leaked).
    """
    if not audience:
        logger.warning("Google auth attempted with no GOOGLE_CLIENT_ID configured")
        return None
    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token

        info = google_id_token.verify_oauth2_token(
            credential, google_requests.Request(), audience=audience
        )
    except Exception:
        logger.warning("Google ID token verification failed", exc_info=True)
        return None

    if info.get("iss") not in _GOOGLE_ISSUERS:
        logger.warning("Google ID token rejected: wrong issuer")
        return None
    if not info.get("email_verified"):
        logger.warning("Google ID token rejected: email not verified by Google")
        return None
    return info


def get_or_create_google_user(claims: dict):
    """Find-or-create the local user for verified Google claims.

    Returns:
        (user, created) where the user's email/hash columns follow the same
        rules as password registration.
    """
    from users.models import User

    email = claims["email"].strip().lower()
    user = User.objects.filter(email_hash=lookup_hash(email)).first()
    if user:
        return user, False

    name_parts = (claims.get("name") or "").strip().split(" ", 1)
    user = User.objects.create_user(
        email=email,
        password=None,
        first_name=name_parts[0][:150] if name_parts else "",
        last_name=name_parts[1][:150] if len(name_parts) > 1 else "",
    )
    profile = user.profile
    profile.display_name = (claims.get("name") or user.display_name)[:120]
    profile.save(update_fields=["display_name", "updated_at"])
    return user, True
