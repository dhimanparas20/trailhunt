"""Django admin for core models (feedback)."""

from django.contrib import admin

from .models import Feedback


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    """Bug reports / feature requests from users — the super admin's inbox."""

    list_display = ("subject", "name", "email", "is_read", "created_at")
    list_filter = ("is_read",)
    search_fields = ("name", "subject", "content")  # email is encrypted: not searchable
    readonly_fields = ("created_at",)
    list_editable = ("is_read",)
    ordering = ("-created_at",)
