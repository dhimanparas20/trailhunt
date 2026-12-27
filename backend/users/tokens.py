"""Ending sessions: refresh tokens are blacklisted, and access tokens issued
before that stop working too instead of living out their last minutes."""

import logging
import time

from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from core.redis_util import get_redis

logger = logging.getLogger(__name__)


def _key(user_id) -> str:
    return f"auth:revoked:{user_id}"


def revoke_sessions(user) -> None:
    """Sign ``user`` out everywhere. Tokens issued from now on are fine."""
    open_tokens = OutstandingToken.objects.filter(user=user, blacklistedtoken=None)
    BlacklistedToken.objects.bulk_create([BlacklistedToken(token=token) for token in open_tokens], ignore_conflicts=True)
    lifetime = settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"] + settings.SIMPLE_JWT["LEEWAY"]
    try:
        get_redis().set(_key(user.pk), int(time.time()), ex=int(lifetime.total_seconds()))
    except Exception:  # noqa: BLE001 — access tokens then simply run out
        logger.warning("Could not revoke access tokens for user_id=%s", user.pk)


class RevocableJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        try:
            revoked_at = get_redis().get(_key(user.pk))
        except Exception:  # noqa: BLE001 — fail open: the token itself is valid
            return user
        # Same second counts as new: a password change returns fresh tokens at once.
        if revoked_at and validated_token.get("iat", 0) < int(revoked_at):
            raise InvalidToken("Session ended.")
        return user


class RefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        try:
            return super().validate(attrs)
        except get_user_model().DoesNotExist:  # the account was deleted
            raise InvalidToken("Session ended.") from None
