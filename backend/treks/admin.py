"""Django admin for treks: management home for the platform super admin.

Shows the join link + a QR code (generated server-side with ``qrcode``) so
the organizer can drop it straight into a WhatsApp group from the admin.
"""

import base64
import io

from django.contrib import admin
from django.utils.html import format_html
from import_export.admin import ExportActionModelAdmin

from .models import Announcement, JoinRequest, Trek, TrekLink, TrekMember, TrekRemoval


def _qr_data_uri(url: str) -> str:
    """Render a QR code for ``url`` as an <img> data URI."""
    import qrcode

    image = qrcode.make(url)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


class TrekMemberInline(admin.TabularInline):
    model = TrekMember
    extra = 0
    fields = ("user", "role", "joined_at")
    readonly_fields = ("joined_at",)
    raw_id_fields = ("user",)


class TrekRemovalInline(admin.TabularInline):
    """Delete a row to let that person use the join code again."""

    model = TrekRemoval
    extra = 0
    fields = ("user", "removed_by", "created_at")
    readonly_fields = ("created_at",)
    raw_id_fields = ("user", "removed_by")


class TrekLinkInline(admin.TabularInline):
    model = TrekLink
    extra = 0
    fields = ("kind", "label", "url", "created_at")
    readonly_fields = ("created_at",)


class JoinRequestInline(admin.TabularInline):
    model = JoinRequest
    extra = 0
    fields = ("user", "message", "status", "created_at", "decided_at")
    readonly_fields = ("created_at", "decided_at")
    raw_id_fields = ("user",)
    can_delete = False


@admin.register(Trek)
class TrekAdmin(ExportActionModelAdmin):
    list_display = (
        "title",
        "location",
        "status",
        "difficulty",
        "is_listed",
        "member_count_display",
        "organizer_display",
        "start_date",
    )
    list_filter = ("status", "difficulty", "is_listed")
    search_fields = ("title", "location")
    date_hierarchy = "start_date"
    inlines = (TrekMemberInline, TrekRemovalInline, TrekLinkInline, JoinRequestInline)
    readonly_fields = (
        "slug",
        "join_code",
        "join_url_display",
        "join_qr_display",
        "created_by",
        "created_at",
        "updated_at",
    )
    fieldsets = (
        (
            "Trek",
            {
                "fields": (
                    "title",
                    "description",
                    "location",
                    "meeting_point",
                    "start_date",
                    "end_date",
                    "difficulty",
                    "status",
                    "is_listed",
                    "gender_policy",
                    "max_participants",
                    "cost_estimate",
                    "currency",
                    "cover_image",
                )
            },
        ),
        ("Sharing", {"fields": ("slug", "join_code", "join_url_display", "join_qr_display")}),
        ("Meta", {"fields": ("created_by", "created_at", "updated_at")}),
    )

    @admin.display(description="Members")
    def member_count_display(self, obj: Trek) -> int:
        return obj.member_count

    @admin.display(description="Host")
    def organizer_display(self, obj: Trek) -> str:
        return obj.host_names

    @admin.display(description="Join URL")
    def join_url_display(self, obj: Trek) -> str:
        return obj.join_url

    @admin.display(description="Join QR")
    def join_qr_display(self, obj: Trek) -> str:
        if not obj.pk:
            return "Save the trek to generate a QR code."
        return format_html(
            '<img src="{}" width="160" height="160" alt="Join QR for {}" />',
            _qr_data_uri(obj.join_url),
            obj.title,
        )


@admin.register(TrekMember)
class TrekMemberAdmin(ExportActionModelAdmin):
    list_display = ("user", "trek", "role", "joined_at")
    list_filter = ("role",)
    search_fields = ("trek__title", "user__first_name", "user__last_name")
    raw_id_fields = ("user", "trek")


@admin.register(JoinRequest)
class JoinRequestAdmin(ExportActionModelAdmin):
    list_display = ("user", "trek", "status", "created_at", "decided_at")
    list_filter = ("status",)
    search_fields = ("trek__title", "user__first_name", "user__last_name")
    raw_id_fields = ("user", "trek")
    actions = ("approve_selected", "reject_selected")

    @admin.action(description="Approve selected join requests")
    def approve_selected(self, request, queryset):
        from .services import decide_join_request

        approved = 0
        for join_request in queryset:
            try:
                decide_join_request(join_request, approve=True)
                approved += 1
            except Exception as exc:
                self.message_user(request, f"Could not approve #{join_request.pk}: {exc}", level="ERROR")
        self.message_user(request, f"Approved {approved} join request(s).")

    @admin.action(description="Reject selected join requests")
    def reject_selected(self, request, queryset):
        from .services import decide_join_request

        rejected = 0
        for join_request in queryset:
            try:
                decide_join_request(join_request, approve=False)
                rejected += 1
            except Exception as exc:
                self.message_user(request, f"Could not reject #{join_request.pk}: {exc}", level="ERROR")
        self.message_user(request, f"Rejected {rejected} join request(s).")


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ("trek", "author", "created_at")
    search_fields = ("trek__title", "body")
    raw_id_fields = ("trek", "author")
