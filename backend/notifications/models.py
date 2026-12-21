"""Notification models: push subscriptions + per-event user preferences.

Events are a fixed vocabulary (services.EVENTS). A user's preference rows
only exist once toggled — missing rows mean "enabled" (except ``master``,
which is also enabled by default but can mute everything with one switch).
"""

from django.conf import settings
from django.db import models

MASTER = "master"


class PushSubscription(models.Model):
    """One browser subscription (a Push API endpoint) owned by a user."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.URLField(max_length=500, unique=True)
    p256dh = models.CharField(max_length=200)
    auth_key = models.CharField(max_length=200)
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
    enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "event"), name="unique_pref_per_user_event"),
        ]
        verbose_name = "notification preference"
        verbose_name_plural = "notification preferences"

    def __str__(self):
        state = "on" if self.enabled else "off"
        return f"{self.user.display_name}: {self.event} {state}"


class VapidKey(models.Model):
    """Server-side VAPID keypair, generated once and cached here.

    Env vars (WEBPUSH_VAPID_PUBLIC_KEY / _PRIVATE_KEY / _SUBJECT) win when
    set; otherwise the first send generates and stores a pair so production
    needs no env rollout to start pushing.
    """

    public_key = models.CharField(max_length=200)
    private_key = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "VAPID key"
        verbose_name_plural = "VAPID keys"

    def __str__(self):
        return f"VAPID key #{self.pk} (created {self.created_at.date()})"
