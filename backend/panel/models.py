"""Tables behind the admin panel on the site (/admin).

Visits of signed-out people carry no address and no lasting id: see ``panel.events``.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.fields import EncryptedTextField


class AdminSession(models.Model):
    """One signed-in admin browser. Only a hash of its token is stored."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    token_hash = models.CharField(max_length=64, unique=True)
    # Changes with the password, which ends the session.
    auth_hash = models.CharField(max_length=64)
    device = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("-last_seen",)

    def __str__(self) -> str:
        return f"Admin session #{self.pk}"


class AdminLog(models.Model):
    """What an admin changed. People are named by id only."""

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    action = models.CharField(max_length=80)
    kind = models.CharField(max_length=20, blank=True)
    object_id = models.PositiveBigIntegerField(null=True, blank=True)
    detail = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-pk",)
        indexes = [models.Index(fields=["kind", "object_id"])]

    def __str__(self) -> str:
        return self.action


class SiteSettings(models.Model):
    """The single row of switches; always pk 1."""

    signups_paused = models.BooleanField(default=False)
    trips_paused = models.BooleanField(default=False)
    joins_paused = models.BooleanField(default=False)
    message = models.CharField(max_length=300, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return "Site settings"


class SiteAlertQuerySet(models.QuerySet):
    def live(self):
        return self.filter(Q(ends_at__isnull=True) | Q(ends_at__gt=timezone.now()))


class SiteAlert(models.Model):
    """A notice shown on every page of the site until it ends."""

    class Level(models.TextChoices):
        INFO = "INFO", "Info"
        WARNING = "WARNING", "Warning"
        URGENT = "URGENT", "Urgent"

    level = models.CharField(max_length=8, choices=Level.choices, default=Level.INFO)
    title = models.CharField(max_length=80)
    body = models.CharField(max_length=300, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    notified = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = SiteAlertQuerySet.as_manager()

    class Meta:
        ordering = ("-pk",)

    def __str__(self) -> str:
        return self.title


class BlockedAddress(models.Model):
    """An internet address that may not use the API until ``until``."""

    address = EncryptedTextField()
    address_hash = models.CharField(max_length=64, unique=True)
    reason = models.CharField(max_length=120, blank=True)
    until = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-pk",)

    def __str__(self) -> str:
        return f"Blocked address #{self.pk}"


class SiteEvent(models.Model):
    """One page view, search or milestone. ``visitor`` changes every day; ``user``
    is set for signed-in people, whose rows go with their account."""

    class Kind(models.TextChoices):
        VIEW = "VIEW", "Page view"
        SEARCH = "SEARCH", "Search"
        SIGNUP = "SIGNUP", "New account"
        TRIP = "TRIP", "New trip"
        JOIN = "JOIN", "Joined or asked to join"

    kind = models.CharField(max_length=8, choices=Kind.choices)
    visitor = models.CharField(max_length=16, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    page = models.CharField(max_length=30, blank=True)
    trek = models.ForeignKey("treks.Trek", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    term = models.CharField(max_length=60, blank=True)
    results = models.PositiveIntegerField(null=True, blank=True)
    # Set on the first page of a visit only.
    source = models.CharField(max_length=60, blank=True)
    # How long the first page took to load in the browser.
    load_ms = models.PositiveIntegerField(null=True, blank=True)
    device = models.CharField(max_length=10, blank=True)
    browser = models.CharField(max_length=20, blank=True)
    system = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ("-pk",)
        indexes = [models.Index(fields=["kind", "created_at"])]

    def __str__(self) -> str:
        return f"{self.kind} {self.page or self.term}"


class TraceEvent(models.Model):
    """What happened to accounts and trips, kept after they are gone.

    Plain ids, not foreign keys, and never a person's name: a deleted account
    leaves only its number and dates.
    """

    class Kind(models.TextChoices):
        SIGNUP = "SIGNUP", "Account created"
        LOGIN = "LOGIN", "Signed in"
        ACCOUNT_DELETED = "ACCOUNT_DELETED", "Account deleted"
        TRIP_CREATED = "TRIP_CREATED", "Trip created"
        TRIP_DELETED = "TRIP_DELETED", "Trip deleted"
        REQUESTED = "REQUESTED", "Asked to join"
        JOINED = "JOINED", "Joined a trip"
        LEFT = "LEFT", "Left a trip"
        REMOVED = "REMOVED", "Removed from a trip"

    kind = models.CharField(max_length=16, choices=Kind.choices)
    user_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)
    trek_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)
    label = models.CharField(max_length=160, blank=True)  # the trip's title
    by = models.CharField(max_length=30, blank=True)
    at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("-at", "-pk")
        indexes = [models.Index(fields=["kind", "at"]), models.Index(fields=["-at"])]

    def __str__(self) -> str:
        return self.kind


class StorageDay(models.Model):
    """What the file storage held on one day."""

    day = models.DateField(unique=True)
    files = models.PositiveIntegerField(default=0)
    bytes = models.PositiveBigIntegerField(default=0)
    detail = models.JSONField(default=dict)
    measured_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("-day",)

    def __str__(self) -> str:
        return f"Storage on {self.day}"
