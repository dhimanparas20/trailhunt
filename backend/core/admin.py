"""Django admin for core models (rate-limit counters, feedback)."""

from django.contrib import admin

from .models import Feedback, RateLimitCounter


@admin.register(RateLimitCounter)
class RateLimitCounterAdmin(admin.ModelAdmin):
    list_display = ("key", "count", "expires_at")
    search_fields = ("key",)
    readonly_fields = ("key", "count", "expires_at")


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    """Bug reports / feature requests from users — the super admin's inbox."""

    list_display = ("subject", "name", "email", "is_read", "created_at")
    list_filter = ("is_read",)
    search_fields = ("name", "email", "subject", "content")
    readonly_fields = ("created_at",)
    list_editable = ("is_read",)
    ordering = ("-created_at",)
