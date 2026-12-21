"""Django admin for itinerary content."""

from django.contrib import admin

from .models import ItineraryDay, ItineraryFile


@admin.register(ItineraryDay)
class ItineraryDayAdmin(admin.ModelAdmin):
    list_display = ("trek", "day_number", "title", "date", "altitude_m", "distance_km", "stay")
    list_filter = ("trek",)
    search_fields = ("trek__title", "title")
    ordering = ("trek", "day_number")
    raw_id_fields = ("trek",)


@admin.register(ItineraryFile)
class ItineraryFileAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "trek", "uploaded_by_name_display", "uploaded_at")
    list_filter = ("kind", "trek")
    search_fields = ("title", "trek__title")
    raw_id_fields = ("trek", "uploaded_by")

    @admin.display(description="Uploaded by")
    def uploaded_by_name_display(self, obj: ItineraryFile) -> str:
        return obj.uploaded_by.display_name
