"""Django admin for users.

Email is encrypted at rest; in Python it is plaintext, so admin fields show
it directly. Searching by email works through the keyed hash (an exact
match), alongside name/display-name substring search.
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from import_export import resources
from import_export.admin import ExportActionMixin

from core.crypto import lookup_hash

from .models import User, UserProfile


class ProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = "Trekker profile"
    fields = ("display_name", "bio", "phone", "emergency_contact", "blood_group", "avatar")


class UserResource(resources.ModelResource):
    """Export columns: never credentials or lookup hashes."""

    class Meta:
        model = User
        exclude = ("password", "email_hash", "verified_email_hash")


@admin.register(User)
class UserAdmin(DjangoUserAdmin, ExportActionMixin):
    """Custom user admin: email login, profile inline, CSV/XLSX export."""

    resource_classes = [UserResource]

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name")}),
        (
            "Permissions",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "password1", "password2")}),
    )
    list_display = ("id", "email_display", "display_name_display", "is_staff", "is_active", "date_joined")
    list_filter = ("is_staff", "is_superuser", "is_active")
    search_fields = ("first_name", "last_name", "profile__display_name")
    ordering = ("-date_joined",)
    inlines = (ProfileInline,)
    filter_horizontal = ("groups", "user_permissions")

    @admin.display(description="Email (decrypted)")
    def email_display(self, obj: User) -> str:
        return obj.email

    @admin.display(description="Display name")
    def display_name_display(self, obj: User) -> str:
        return obj.display_name

    def get_search_results(self, request, queryset, search_term):
        queryset, use_distinct = super().get_search_results(request, queryset, search_term)
        if "@" in search_term:
            # Exact email match through the keyed hash column.
            queryset = queryset | self.model.objects.filter(email_hash=lookup_hash(search_term.strip()))
        return queryset, use_distinct
