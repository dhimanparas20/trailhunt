"""User account API: register, Google auth, me, change password.

Register and Google auth are anonymous + strictly throttled; everything else
requires a JWT. Responses never include other users' private data.
"""

import logging

from drf_spectacular.utils import extend_schema
from rest_framework import exceptions, generics, permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from core.parsers import JSONObjectParser
from core.throttling import SCOPED_THROTTLES, RedisScopedRateThrottle
from notifications.models import PushSubscription
from panel.events import record
from panel.models import SiteEvent, TraceEvent
from panel.site import require_open
from panel.trace import trace
from users import account

from .email_services import mark_verified, send_signup_code, welcome
from .serializers import (
    ChangePasswordSerializer,
    GoogleAuthSerializer,
    LogoutSerializer,
    RegisterSerializer,
    UserMeSerializer,
    token_pair_for,
)
from .services import get_or_create_google_user

logger = logging.getLogger(__name__)


class RegisterView(generics.CreateAPIView):
    """POST /api/v1/auth/register/ → user + JWT pair."""

    permission_classes = [permissions.AllowAny]
    throttle_classes = [RedisScopedRateThrottle]
    throttle_scope = "register"
    serializer_class = RegisterSerializer

    def create(self, request, *args, **kwargs):
        require_open("signups")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        logger.info("New user registered id=%s", user.pk)
        record(request, SiteEvent.Kind.SIGNUP, user=user)
        send_signup_code(user)
        payload = UserMeSerializer(user, context={"request": request}).data
        payload.update(token_pair_for(user))
        return Response(payload, status=status.HTTP_201_CREATED)


class GoogleAuthView(APIView):
    """POST /api/v1/auth/google/ {credential} → user + JWT pair."""

    permission_classes = [permissions.AllowAny]
    throttle_classes = [RedisScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(
        request=GoogleAuthSerializer,
        # User fields + access/refresh; documented inline to keep the
        # serializer module free of a one-off response type.
        responses={(200, "application/json"): {
            "type": "object",
            "properties": {
                "access": {"type": "string"},
                "refresh": {"type": "string"},
            },
            "additionalProperties": True,
        }},
    )
    def post(self, request):
        serializer = GoogleAuthSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        claims = serializer.validated_data["google_user"]
        user, created = get_or_create_google_user(claims)
        if not user.is_active:
            raise exceptions.ValidationError({"credential": "This account is disabled."})
        logger.info("Google sign-in user_id=%s created=%s", user.pk, created)
        mark_verified(user)  # Google has checked the address
        trace(TraceEvent.Kind.LOGIN, user_id=user.pk)
        if created:
            record(request, SiteEvent.Kind.SIGNUP, user=user)
            welcome(user)
        payload = UserMeSerializer(user, context={"request": request}).data
        payload.update(token_pair_for(user))
        return Response(payload, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class LogoutView(APIView):
    """POST /api/v1/auth/logout/ {refresh, push_endpoint?} → 204.

    The refresh token is the proof, so this works after the access token ran
    out. Ends that session and stops alerts to that browser.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [RedisScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(request=LogoutSerializer, responses={204: None})
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token = RefreshToken(serializer.validated_data["refresh"])
            token.blacklist()
        except TokenError:  # already ended: the caller is signed out either way
            return Response(status=status.HTTP_204_NO_CONTENT)
        endpoint = serializer.validated_data["push_endpoint"]
        if endpoint:
            PushSubscription.objects.filter(user_id=token["user_id"], endpoint=endpoint).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(generics.RetrieveUpdateAPIView):
    """GET/PATCH /api/v1/users/me/ — own account + private profile."""

    serializer_class = UserMeSerializer
    parser_classes = [JSONObjectParser, MultiPartParser, FormParser]  # multipart for avatar

    def get_object(self):
        return self.request.user


class DeleteAccountView(APIView):
    """GET: what deleting would remove. POST: delete (password, or "DELETE" for
    accounts that only sign in with Google)."""

    throttle_classes = SCOPED_THROTTLES
    throttle_scope = "auth"

    def get(self, request):
        return Response(account.preview(request.user))

    def post(self, request):
        user = request.user
        if user.is_staff:
            raise ValidationError({"detail": "Admin accounts are removed from the admin panel."})
        if user.has_usable_password():
            if not user.check_password(str(request.data.get("password") or "")):
                raise ValidationError({"password": "That password is not right."})
        elif request.data.get("confirm") != "DELETE":
            raise ValidationError({"confirm": "Type DELETE to confirm."})
        account.delete_account(user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ChangePasswordView(APIView):
    """POST /api/v1/users/me/password/ — change own password (fresh tokens).

    Every other session is signed out: older refresh tokens are blacklisted.
    """

    throttle_classes = SCOPED_THROTTLES
    throttle_scope = "auth"

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        logger.info("Password changed for user_id=%s", user.pk)
        return Response({"message": "Password updated.", **token_pair_for(user)})
