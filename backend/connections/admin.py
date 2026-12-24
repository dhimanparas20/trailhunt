"""Admin for connections and blocks. Chat messages are private: not registered."""

from django.contrib import admin

from .models import Block, Connection


@admin.register(Connection)
class ConnectionAdmin(admin.ModelAdmin):
    list_display = ("id", "requester", "receiver", "status", "requested_at", "responded_at")
    list_filter = ("status",)
    list_select_related = ("requester__profile", "receiver__profile")
    raw_id_fields = ("requester", "receiver")


@admin.register(Block)
class BlockAdmin(admin.ModelAdmin):
    list_display = ("id", "blocker", "blocked", "created_at")
    list_select_related = ("blocker__profile", "blocked__profile")
    raw_id_fields = ("blocker", "blocked")
