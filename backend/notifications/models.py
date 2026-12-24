"""Notification models: push subscriptions + per-event user preferences.

Events are a fixed vocabulary (services.EVENTS). A user's preference rows
only exist once toggled — missing rows mean "enabled" (except ``master``,
which is also enabled by default but can mute everything with one switch).
"""

from django.conf import settings
from django.db import models

from core.fields import EncryptedTextField

MASTER = "master"


class PushSubscription(models.Model):
    """One browser subscription (a Push API endpoint) owned by a user."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.URLField(max_length=500, unique=True)
    p256dh = EncryptedTextField(max_length=200)
    auth_key = EncryptedTextField(max_length=200)
    user_agent = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "push subscription"
        verbose_name_plural = "push subscriptions"

    def __str__(self):
        return f"{self.user.display_name} → {self.endpoint[:50]}…"


class NotificationPreference(models.Model):
    """Per-event opt-out. Rows are created only when a user toggles away
    from the default (enabled). The special ``master`` event mutes all."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_preferences"
    )
    event = models.CharField(max_length=30)
    # Push notifications.
    enabled = models.BooleanField(default=True)
    # Email alerts; empty means the event's default (services.EventSpec.email).
    email_enabled = models.BooleanField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "event"), name="unique_pref_per_user_event"),
        ]
        verbose_name = "notification preference"
        verbose_name_plural = "notification preferences"

    def __str__(self):
        state = "on" if self.enabled else "off"
        return f"{self.user.display_name}: {self.event} {state}"


class TripReminder(models.Model):
    """Who was already reminded about which trip (one reminder each, ever)."""

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="reminders")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trip_reminders")
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("trek", "user"), name="unique_reminder_per_trek_user")]
        verbose_name = "trip reminder"
        verbose_name_plural = "trip reminders"

    def __str__(self):
        return f"Reminder #{self.pk} for trek #{self.trek_id}"


class Notification(models.Model):
    """One durable web-push notification with its delivery state.

    Rows are written before anything is queued, so a worker crash can never
    lose a notification: the Huey task only carries the row id and the
    periodic sweep (tasks.notifications_tasks) re-enqueues PENDING/FAILED
    rows. SKIPPED means "user preference off / no registered browser", not
    an error.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SENT = "SENT", "Sent"
        FAILED = "FAILED", "Failed"
        SKIPPED = "SKIPPED", "Skipped"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    event = models.CharField(max_length=30)
    # Trip context for logs/ledger (plain title; the row is operational, not user content).
    trek_title = models.CharField(max_length=120, blank=True)
    title = models.CharField(max_length=120)
    body = EncryptedTextField(max_length=200)
    url = models.CharField(max_length=200)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    delivered = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=300, blank=True)
    # Huey job id of the latest enqueued delivery (status lookups / dedupe).
    task_id = models.CharField(max_length=64, blank=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    # When the recipient saw it in the app (the Activity list).
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["status", "updated_at"]),
            models.Index(fields=["user", "-created_at"]),
        ]
        verbose_name = "notification"
        verbose_name_plural = "notifications"

    def __str__(self) -> str:
        return f"{self.event} → {self.user.display_name} ({self.status})"


class VapidKey(models.Model):
    """Server-side VAPID keypair, generated once and cached here.

    Env vars (WEBPUSH_VAPID_PUBLIC_KEY / _PRIVATE_KEY / _SUBJECT) win when
    set; otherwise the first send generates and stores a pair so production
    needs no env rollout to start pushing.
    """

    public_key = models.CharField(max_length=200)
    private_key = EncryptedTextField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "VAPID key"
        verbose_name_plural = "VAPID keys"

    def __str__(self):
        return f"VAPID key #{self.pk} (created {self.created_at.date()})"
