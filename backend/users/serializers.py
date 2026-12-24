"""User serializers: register, self profile, password change, Google auth.

Whitelist rule (BACKEND.md 5): writable serializers list fields explicitly;
``is_staff`` / ``is_superuser`` / ``email_hash`` are never client-writable.
"""

import logging
from datetime import date

from django.contrib.auth import password_validation
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from core import mail
from core.crypto import lookup_hash

from .models import User, UserProfile, years_between

logger = logging.getLogger(__name__)


MIN_AGE = 13


def clean_date_of_birth(value: date | None) -> str:
    """ISO text for the encrypted column; empty clears it."""
    if value is None:
        return ""
    today = timezone.localdate()
    if value > today or years_between(value, today) > 110:
        raise serializers.ValidationError("Enter your real date of birth.")
    if years_between(value, today) < MIN_AGE:
        raise serializers.ValidationError(f"You must be at least {MIN_AGE} to use TrailHunt.")
    return value.isoformat()


def token_pair_for(user: User) -> dict:
    """Fresh JWT pair (register/google responses include tokens)."""
    refresh = RefreshToken.for_user(user)
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


def revoke_refresh_tokens(user: User) -> None:
    """Blacklist every refresh token issued to ``user`` so far."""
    for token in OutstandingToken.objects.filter(user=user, blacklistedtoken=None):
        BlacklistedToken.objects.get_or_create(token=token)


class ProfilePublicSerializer(serializers.ModelSerializer):
    """Trekker-facing profile fields — no contact/medical data."""

    avatar_url = serializers.SerializerMethodField()

    class Meta:
        model = UserProfile
        fields = (
            "display_name",
            "bio",
            "avatar_url",
            "city",
            "state",
            "gender",
            "height_cm",
            "weight_kg",
            "trekking_experience",
            "fitness_ratings",
        )
        read_only_fields = fields

    def get_avatar_url(self, obj) -> str | None:
        return obj.avatar_url


class ProfilePrivateSerializer(serializers.ModelSerializer):
    """Owner-facing profile: includes the encrypted safety fields (plaintext)."""

    avatar_url = serializers.SerializerMethodField()
    date_of_birth = serializers.DateField(required=False, allow_null=True)

    class Meta:
        model = UserProfile
        fields = (
            "display_name",
            "bio",
            "avatar",
            "avatar_url",
            "city",
            "state",
            "gender",
            "height_cm",
            "weight_kg",
            "trekking_experience",
            "fitness_ratings",
            "date_of_birth",
            "show_age",
            "age",
            # Encrypted safety/medical (host/admin-only visibility).
            "allergies",
            "medications",
            "medical_notes",
            "phone",
            "emergency_contact",
            "blood_group",
        )
        read_only_fields = ("avatar_url", "age")
        extra_kwargs = {
            "avatar": {
                "write_only": True,
                "required": False,
                "allow_null": True,
            },
            "height_cm": {"required": False, "allow_null": True},
            "weight_kg": {"required": False, "allow_null": True},
        }

    def get_avatar_url(self, obj) -> str | None:
        return obj.avatar_url

    def validate_date_of_birth(self, value):
        return clean_date_of_birth(value)

    def validate_avatar(self, file):
        if not file:
            return file
        if file.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Avatar must be under 5 MB.")
        lowered = (file.name or "").lower()
        if not lowered.endswith((".png", ".jpg", ".jpeg", ".webp")):
            raise serializers.ValidationError("Only PNG, JPG, or WebP avatars are supported.")
        return file

    def validate_fitness_ratings(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Ratings must be an object.")
        allowed = {"strength", "endurance", "altitude"}
        cleaned = {}
        for key, score in value.items():
            if key not in allowed:
                continue
            try:
                score = int(score)
            except (TypeError, ValueError):
                raise serializers.ValidationError(f"{key} must be a number 1-10.") from None
            if not 1 <= score <= 10:
                raise serializers.ValidationError(f"{key} must be between 1 and 10.")
            cleaned[key] = score
        return cleaned


class RegisterSerializer(serializers.ModelSerializer):
    """Signup: email + password (validated), names, optional display name + gender."""

    email = serializers.EmailField(write_only=True)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    password_confirm = serializers.CharField(write_only=True, style={"input_type": "password"})
    display_name = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=120)
    # Optional at signup (email form only; Google sign-in fills it via Profile).
    gender = serializers.ChoiceField(
        choices=UserProfile.Gender.choices, required=False, allow_blank=True, write_only=True
    )
    date_of_birth = serializers.DateField(write_only=True)

    class Meta:
        model = User
        fields = (
            "email",
            "password",
            "password_confirm",
            "first_name",
            "last_name",
            "display_name",
            "gender",
            "date_of_birth",
        )
        extra_kwargs = {
            "first_name": {"required": False, "allow_blank": True, "max_length": 150},
            "last_name": {"required": False, "allow_blank": True, "max_length": 150},
        }

    def validate_date_of_birth(self, value: date) -> str:
        return clean_date_of_birth(value)

    def validate_email(self, value: str) -> str:
        email = value.strip().lower()
        if User.objects.filter(email_hash=lookup_hash(email)).exists():
            # Registration is the one place where existence may be revealed
            # (rate limited) — BACKEND.md 4.6.
            raise serializers.ValidationError("An account with this email already exists.")
        return email

    def validate(self, attrs):
        if attrs.get("password") != attrs.get("password_confirm"):
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        # An unsaved user lets the similarity validator compare against the
        # email and names being registered.
        candidate = User(**{key: attrs.get(key, "") for key in ("email", "first_name", "last_name")})
        password_validation.validate_password(attrs.get("password", ""), candidate)
        return attrs

    def create(self, validated_data: dict) -> User:
        validated_data.pop("password_confirm", None)
        display_name = validated_data.pop("display_name", "")
        gender = validated_data.pop("gender", "")
        date_of_birth = validated_data.pop("date_of_birth")
        user = User.objects.create_user(
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data.get("first_name", ""),
            last_name=validated_data.get("last_name", ""),
        )
        profile = user.profile
        profile.display_name = (display_name or user.display_name)[:120]
        if gender:
            profile.gender = gender
        profile.date_of_birth = date_of_birth
        profile.save(update_fields=["display_name", "gender", "date_of_birth", "updated_at"])
        return user


class UserMeSerializer(serializers.ModelSerializer):
    """Own account: decrypted email + private profile fields."""

    profile = ProfilePrivateSerializer()
    email_verified = serializers.BooleanField(read_only=True)
    # False on a server without mail settings: the app hides the prompts.
    email_available = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "email", "email_verified", "email_available", "first_name", "last_name", "profile")
        read_only_fields = ("id", "email")

    def get_email_available(self, obj) -> bool:
        return mail.available()

    def update(self, instance: User, validated_data: dict) -> User:
        profile_data = validated_data.pop("profile", None)
        for field in ("first_name", "last_name"):
            if field in validated_data:
                setattr(instance, field, validated_data[field])
        instance.save(update_fields=["first_name", "last_name"])
        if profile_data is not None:
            profile = instance.profile
            for field, value in profile_data.items():
                setattr(profile, field, value)
            profile.save()
        return instance


class ChangePasswordSerializer(serializers.Serializer):
    """Change own password: requires the current one."""

    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, style={"input_type": "password"})
    new_password_confirm = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate_current_password(self, value: str) -> str:
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate(self, attrs):
        if attrs.get("new_password") != attrs.get("new_password_confirm"):
            raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})
        password_validation.validate_password(attrs.get("new_password", ""), self.context["request"].user)
        return attrs

    def save(self, **kwargs):
        user = self.context["request"].user
        user.set_password(self.validated_data["new_password"])
        user.save(update_fields=["password"])
        revoke_refresh_tokens(user)
        logger.info("Password changed for user id=%s", user.pk)
        return user


class GoogleAuthSerializer(serializers.Serializer):
    """Google Identity Services: verify an ID token, get-or-create the user.

    The client sends the one-time credential from the GIS button; we verify
    signature + issuer + audience + expiry with Google's own verifier and
    require ``email_verified`` (BACKEND.md 4.4 — no weaker fallback path).
    """

    credential = serializers.CharField(write_only=True)

    def validate(self, attrs):
        from django.conf import settings

        from .services import verify_google_id_token

        audience = getattr(settings, "GOOGLE_CLIENT_IDS", [])
        info = verify_google_id_token(attrs["credential"], audience=audience)
        if info is None:
            raise serializers.ValidationError({"credential": "Google sign-in could not be verified."})
        if not info.get("email"):
            raise serializers.ValidationError({"credential": "Google account has no email address."})
        attrs["google_user"] = info
        return attrs
