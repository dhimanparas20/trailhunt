from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    """Web push notifications: per-event, role-aware, opt-in per browser."""

    name = "notifications"
    verbose_name = "Notifications"
