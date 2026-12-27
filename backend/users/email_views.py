"""Password reset and email verification with one-time codes."""

import logging

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import exceptions, permissions, serializers
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response

from core import mail, otp
from core.crypto import lookup_hash
from core.params import parse_text
from core.throttling import SCOPED_THROTTLES

from .email_services import BAD_CODE, confirm_verification, mark_verified, request_code
from .models import User
from .tokens import revoke_sessions

logger = logging.getLogger(__name__)

# Same answer whether or not the address has an account.
RESET_SENT = "If an account uses that email, a code is on its way."


class EmailUnavailable(exceptions.APIException):
    status_code = 503
    public_message = True
    default_detail = "Email is not available on this server."


def _require_mail() -> None:
    if not mail.available():
        raise EmailUnavailable()


def _email_hash(data) -> str:
    field = serializers.EmailField()
    try:
        value = field.run_validation(data.get("email", ""))
    except serializers.ValidationError as exc:
        raise serializers.ValidationError({"email": exc.detail}) from None
    return lookup_hash(value.strip().lower())


def _check_password(password: str, user=None) -> None:
    try:
        password_validation.validate_password(password, user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({"new_password": exc.messages}) from None


def _bad_code() -> serializers.ValidationError:
    return serializers.ValidationError({"code": BAD_CODE})


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes(SCOPED_THROTTLES)
def password_reset_request(request):
    """POST {email} → mails a reset code. Never says whether the account exists."""
    _require_mail()
    request_code(otp.RESET, _email_hash(request.data))
    return Response({"message": RESET_SENT, "retry_after": otp.COOLDOWN_SECONDS})


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
@throttle_classes(SCOPED_THROTTLES)
def password_reset_confirm(request):
    """POST {email, code, new_password, new_password_confirm}. Signs out every
    session."""
    ident = _email_hash(request.data)
    code = parse_text(request.data.get("code"), "code", 12)
    password = str(request.data.get("new_password") or "")
    if password != str(request.data.get("new_password_confirm") or ""):
        raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})
    # Before the code, so a weak password answers the same for any address.
    _check_password(password)
    if not otp.check(otp.RESET, ident, code):
        raise _bad_code()
    user = User.objects.filter(email_hash=ident, is_active=True).first()
    if user is None:
        raise _bad_code()
    _check_password(password, user)
    if not otp.consume(otp.RESET, ident):
        raise _bad_code()
    user.set_password(password)
    user.save(update_fields=["password"])
    revoke_sessions(user)
    # Browsers signed in by whoever had the old password get no more alerts.
    user.push_subscriptions.all().delete()
    mark_verified(user)  # the code proved the address
    logger.info("Password reset for user_id=%s", user.pk)
    return Response({"message": "Password updated. Sign in with the new one."})


@api_view(["POST"])
@throttle_classes(SCOPED_THROTTLES)
def email_verify_send(request):
    """POST → mails me a verification code (60 s between sends)."""
    if request.user.email_verified:
        return Response({"message": "Your email is already verified.", "email_verified": True})
    _require_mail()
    request_code(otp.VERIFY, request.user.email_hash)
    return Response(
        {"message": "Code sent. Check your inbox.", "email_verified": False, "retry_after": otp.COOLDOWN_SECONDS}
    )


@api_view(["POST"])
@throttle_classes(SCOPED_THROTTLES)
def email_verify_confirm(request):
    """POST {code} → marks my email verified."""
    user = request.user
    if not user.email_verified:
        code = parse_text(request.data.get("code"), "code", 12)
        if not (otp.check(otp.VERIFY, user.email_hash, code) and otp.consume(otp.VERIFY, user.email_hash)):
            raise _bad_code()
        confirm_verification(user)
    return Response({"message": "Email verified.", "email_verified": True})


# DRF reads the scope off the view class.
password_reset_request.cls.throttle_scope = "code_send"
email_verify_send.cls.throttle_scope = "code_send"
password_reset_confirm.cls.throttle_scope = "code_check"
email_verify_confirm.cls.throttle_scope = "code_check"
