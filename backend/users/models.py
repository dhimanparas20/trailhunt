"""Custom User (email login, encrypted at rest) + UserProfile.

Security notes:
- ``email`` is an ``EncryptedTextField``: plaintext in Python, Fernet
  ciphertext in the database. Uniqueness and lookups use ``email_hash``
  (keyed HMAC-SHA256 of the normalized email — case-insensitive).
- ``UserProfile`` carries the participant-facing identity (display name, bio,
  avatar) and admin-only safety data (phone, emergency contact), also
  encrypted. Member-facing serializers never expose these fields.
"""

from datetime import date

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from core.crypto import lookup_hash
from core.fields import EncryptedTextField

from .managers import UserManager


class User(AbstractUser):
    """Email-authenticated user; no username."""

    username = None
    # Plaintext in Python (decrypted on load), Fernet-encrypted in the DB.
    # ``unique=True`` is required by Django's USERNAME_FIELD check (auth.E003);
    # it is a no-op on the encrypted column (every encryption is distinct) —
    # real uniqueness is enforced by ``email_hash`` below.
    email = EncryptedTextField(blank=False, unique=True)
    # Keyed hash of the normalized email: unique + lookup column.
    email_hash = models.CharField(max_length=64, unique=True, editable=False, db_index=True)
    # The email_hash that was proven with a code or by Google. Comparing the
    # two means a changed address is unverified again.
    verified_email_hash = models.CharField(max_length=64, blank=True, default="", editable=False)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"

    def clean(self):
        super().clean()
        if self.email:
            self.email = self.email.strip().lower()
            validate_email(self.email)
            # unique=True cannot see duplicates in an encrypted column; without
            # this the admin form fails on email_hash with a server error.
            if User.objects.filter(email_hash=lookup_hash(self.email)).exclude(pk=self.pk).exists():
                raise ValidationError({"email": "An account with this email already exists."})

    def save(self, *args, **kwargs):
        if self.email:
            self.email = self.email.strip().lower()
            self.email_hash = lookup_hash(self.email)
        super().save(*args, **kwargs)

    @property
    def email_verified(self) -> bool:
        return bool(self.verified_email_hash) and self.verified_email_hash == self.email_hash

    @property
    def display_name(self) -> str:
        """Profile display name, else full name. Never anything taken from the email."""
        profile = getattr(self, "profile", None)
        if profile and profile.display_name:
            return profile.display_name
        if self.get_full_name():
            return self.get_full_name()
        return f"Trekker {self.pk}" if self.pk else "Trekker"


def years_between(born: date, today: date) -> int:
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


class UserProfile(models.Model):
    """Trekker profile: public identity + encrypted safety fields."""

    class BloodGroup(models.TextChoices):
        A_POSITIVE = "A+", "A+"
        A_NEGATIVE = "A-", "A-"
        B_POSITIVE = "B+", "B+"
        B_NEGATIVE = "B-", "B-"
        AB_POSITIVE = "AB+", "AB+"
        AB_NEGATIVE = "AB-", "AB-"
        O_POSITIVE = "O+", "O+"
        O_NEGATIVE = "O-", "O-"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField(max_length=120, blank=True, db_index=True)
    bio = models.TextField(blank=True)
    avatar = models.ImageField(upload_to="avatars/", blank=True, null=True)

    # Location (optional, public)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=60, blank=True)

    # Physical (optional, self-reported)
    height_cm = models.PositiveIntegerField(null=True, blank=True)
    weight_kg = models.PositiveIntegerField(null=True, blank=True)

    # Trekking background
    class Experience(models.TextChoices):
        FIRST_TIMERS = "FIRST_TIMER", "First-timer"
        BEGINNER = "BEGINNER", "Beginner (< 5 treks)"
        INTERMEDIATE = "INTERMEDIATE", "Intermediate (5-15 treks)"
        ADVANCED = "ADVANCED", "Advanced (15+ treks)"
        EXPERT = "EXPERT", "Expert / guide-level"

    trekking_experience = models.CharField(max_length=12, blank=True, choices=Experience.choices)

    # Self-ratings (1-10, JSON: {"strength": 7, "endurance": 6, "altitude": 5})
    fitness_ratings = models.JSONField(blank=True, default=dict)

    # Gender — always public (visible on every profile view, used for host
    # analytics). Users choose: Male / Female / Other / prefer not to say.
    class Gender(models.TextChoices):
        MALE = "MALE", "Male"
        FEMALE = "FEMALE", "Female"
        OTHER = "OTHER", "Other"
        UNSET = "", "Prefer not to say"

    gender = models.CharField(max_length=8, blank=True, choices=Gender.choices, default="")

    # ISO date, encrypted at rest. Only the owner ever sees it; others get
    # the age, and only while show_age is on.
    date_of_birth = EncryptedTextField(blank=True, default="")
    show_age = models.BooleanField(default=True)

    # Safety / medical (encrypted at rest, host/admin-only)
    allergies = EncryptedTextField(blank=True, default="")
    medications = EncryptedTextField(blank=True, default="")
    medical_notes = EncryptedTextField(blank=True, default="")

    # Admin-only (encrypted at rest, never in member-facing serializers)
    phone = EncryptedTextField(blank=True, default="")
    emergency_contact = EncryptedTextField(blank=True, default="")
    blood_group = EncryptedTextField(max_length=4, blank=True, choices=BloodGroup.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "user profile"
        verbose_name_plural = "user profiles"

    def __str__(self) -> str:
        return f"Profile of {self.user.display_name}"

    @property
    def age(self) -> int | None:
        if not self.date_of_birth:
            return None
        born = date.fromisoformat(str(self.date_of_birth))
        return years_between(born, timezone.localdate())

    @property
    def avatar_url(self) -> str | None:
        """The uploaded photo, else None (the app shows initials). No third-party
        lookup: a hash of the email would let anyone confirm a guessed address."""
        if self.avatar and self.avatar.name:
            return self.avatar.url
        return None


class ProfileLink(models.Model):
    """A public link on a host's profile (website, insta, YouTube, phone…).

    Values like phone numbers are still encrypted at rest — publishing them is
    a deliberate choice by the owner, shown via the host profile endpoints.
    """

    class Kind(models.TextChoices):
        WEBSITE = "WEBSITE", "Website"
        INSTAGRAM = "INSTAGRAM", "Instagram"
        YOUTUBE = "YOUTUBE", "YouTube"
        FACEBOOK = "FACEBOOK", "Facebook"
        LINKEDIN = "LINKEDIN", "LinkedIn"
        TIKTOK = "TIKTOK", "TikTok"
        X = "X", "X"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        EMAIL = "EMAIL", "Email"
        PHONE = "PHONE", "Phone"
        OTHER = "OTHER", "Other"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="public_links")
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.OTHER)
    label = models.CharField(max_length=60, blank=True)
    # Public-by-intent, but still encrypted at rest (phones/emails).
    value = EncryptedTextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("kind", "created_at")
        verbose_name = "profile link"
        verbose_name_plural = "profile links"

    def __str__(self) -> str:
        return f"{self.kind}: {self.label or self.value} ({self.user.display_name})"


class HostReview(models.Model):
    """A participant's star review — of a host or of a trek.

    Exactly one of ``host`` / ``trek`` is set (constraint below). One review
    per author per target; the reviewed side may reply once.
    """

    host = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="host_reviews_received", null=True, blank=True
    )
    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name="host_reviews_written")
    trek = models.ForeignKey(
        "treks.Trek", on_delete=models.CASCADE, related_name="reviews", null=True, blank=True
    )
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True)
    is_anonymous = models.BooleanField(default=False)
    host_reply = models.CharField(max_length=600, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("host", "author"),
                condition=models.Q(host__isnull=False),
                name="one_review_per_host_per_author",
            ),
            models.UniqueConstraint(
                fields=("trek", "author"),
                condition=models.Q(trek__isnull=False),
                name="one_review_per_trek_per_author",
            ),
            models.CheckConstraint(
                condition=(models.Q(host__isnull=False) & models.Q(trek__isnull=True))
                | (models.Q(host__isnull=True) & models.Q(trek__isnull=False)),
                name="review_targets_exactly_one_side",
            ),
            models.CheckConstraint(
                condition=models.Q(rating__gte=1) & models.Q(rating__lte=5),
                name="review_rating_between_1_and_5",
            ),
        ]
        verbose_name = "review"
        verbose_name_plural = "reviews"

    def __str__(self) -> str:
        target = self.host.display_name if self.host else (self.trek.title if self.trek else "?")
        return f"{self.rating}★ for {target} by {self.author.display_name}"


class HostReviewImage(models.Model):
    """One photo attached to a review.

    Images live under the media storage (S3 when ``DJANGO_USE_S3=true``) and
    are served through short-lived signed URLs — plain object URLs are never
    exposed (read-time presign, in60z §3.0.1 pattern).
    """

    review = models.ForeignKey(HostReview, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="reviews/")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        verbose_name = "host review image"
        verbose_name_plural = "host review images"

    def __str__(self) -> str:
        return f"Image on review #{self.review_id}"


@receiver(post_save, sender=User)
def ensure_user_profile(sender, instance: User, created: bool, **kwargs) -> None:
    """Every user gets a profile row automatically."""
    if not hasattr(instance, "profile"):
        UserProfile.objects.create(user=instance)
