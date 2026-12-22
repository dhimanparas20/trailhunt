"""Django admin for notification delivery state (read-only audit view)."""

from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    """Push delivery ledger: who was notified, what happened, retries left."""

    list_display = ("event", "trek_title", "user", "status", "attempts", "delivered", "created_at", "sent_at")
    list_filter = ("status", "event")
    search_fields = ("title", "last_error", "task_id")
    readonly_fields = [field.name for field in Notification._meta.fields]
    ordering = ("-created_at",)
    list_select_related = ("user",)
