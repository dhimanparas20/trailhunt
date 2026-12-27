"""Itinerary serializers: day plan + file metadata (files stream via views)."""

from rest_framework import serializers

from treks.uploads import check_plan_file

from .models import ItineraryDay, ItineraryFile

MAX_FILE_MB = 10


class ItineraryDaySerializer(serializers.ModelSerializer):
    image_url = serializers.SerializerMethodField()

    class Meta:
        model = ItineraryDay
        fields = (
            "id",
            "day_number",
            "date",
            "title",
            "description",
            "image",
            "image_url",
            "altitude_m",
            "distance_km",
            "stay",
            "notes",
        )
        read_only_fields = ("id", "image_url")

    def get_image_url(self, obj) -> str | None:
        if obj.image and obj.image.name:
            return obj.image.url
        return None

    def validate_image(self, file):
        if not file:
            return file
        if file.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Day images must be under 5 MB.")
        lowered = (file.name or "").lower()
        if not lowered.endswith((".png", ".jpg", ".jpeg", ".webp")):
            raise serializers.ValidationError("Only PNG, JPG, or WebP images are supported.")
        return file

    def validate_day_number(self, value):
        if value < 1:
            raise serializers.ValidationError("Day numbers start at 1.")
        return value

    def validate(self, attrs):
        day_number = attrs.get("day_number", getattr(self.instance, "day_number", None))
        trek = self.context["trek"]
        existing = ItineraryDay.objects.filter(trek=trek, day_number=day_number)
        if self.instance:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise serializers.ValidationError({"day_number": "This day number is already used."})
        return attrs


class ItineraryFileSerializer(serializers.ModelSerializer):
    filename = serializers.CharField(read_only=True)
    size_bytes = serializers.IntegerField(read_only=True)
    uploaded_by_name = serializers.CharField(source="uploaded_by.display_name", read_only=True)
    file = serializers.FileField(write_only=True)

    class Meta:
        model = ItineraryFile
        fields = (
            "id",
            "title",
            "file",
            "kind",
            "filename",
            "size_bytes",
            "uploaded_by_name",
            "uploaded_at",
        )
        read_only_fields = ("id", "kind", "uploaded_at", "filename", "size_bytes", "uploaded_by_name")

    MAX_FILES = 10

    def validate_file(self, file):
        if file.size > MAX_FILE_MB * 1024 * 1024:
            raise serializers.ValidationError(f"Files must be under {MAX_FILE_MB} MB.")
        lowered = (file.name or "").lower()
        if not lowered.endswith((".md", ".markdown", ".mdown", ".pdf")):
            raise serializers.ValidationError("Only .md and .pdf files are supported.")
        return check_plan_file(file)

    def validate(self, attrs):
        # Cap: up to 10 plan documents per trek (hosts asked for a hard limit).
        trek = self.context.get("trek")
        if trek is not None and not self.instance:
            if ItineraryFile.objects.filter(trek=trek).count() >= self.MAX_FILES:
                raise serializers.ValidationError(
                    {"file": f"Up to {self.MAX_FILES} plan files per trip — remove one first."}
                )
        return attrs

    def create(self, validated: dict) -> ItineraryFile:
        lowered = (validated["file"].name or "").lower()
        if lowered.endswith(".pdf"):
            validated["kind"] = ItineraryFile.Kind.PDF
        elif lowered.endswith((".md", ".markdown", ".mdown")):
            validated["kind"] = ItineraryFile.Kind.MARKDOWN
        return super().create(validated)
