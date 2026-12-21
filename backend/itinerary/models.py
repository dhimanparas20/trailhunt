"""Itinerary models: day-by-day plan + uploaded plan files (.md/.pdf)."""

from django.conf import settings
from django.db import models


class ItineraryDay(models.Model):
    """One day of a trek (markdown description, rendered by the frontend)."""

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="days")
    day_number = models.PositiveSmallIntegerField()
    date = models.DateField(null=True, blank=True)
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True, help_text="Markdown")
    image = models.ImageField(upload_to="itinerary/", blank=True, null=True)
    altitude_m = models.PositiveIntegerField(null=True, blank=True)
    distance_km = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    stay = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("trek", "day_number")
        constraints = [
            models.UniqueConstraint(fields=("trek", "day_number"), name="unique_day_number_per_trek"),
        ]
        verbose_name = "itinerary day"
        verbose_name_plural = "itinerary days"

    def __str__(self) -> str:
        return f"Day {self.day_number}: {self.title} @ {self.trek.title}"


class ItineraryFile(models.Model):
    """An uploaded plan document (markdown or PDF) attached to a trek."""

    class Kind(models.TextChoices):
        MARKDOWN = "MARKDOWN", "Markdown"
        PDF = "PDF", "PDF"
        OTHER = "OTHER", "Other"

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="files")
    title = models.CharField(max_length=160)
    file = models.FileField(upload_to="itinerary/")
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.OTHER)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="itinerary_files"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-uploaded_at",)
        verbose_name = "itinerary file"
        verbose_name_plural = "itinerary files"

    def __str__(self) -> str:
        return f"{self.title} ({self.kind}) @ {self.trek.title}"

    @property
    def filename(self) -> str:
        return self.file.name.rsplit("/", 1)[-1]

    @property
    def size_bytes(self) -> int:
        try:
            return self.file.size
        except Exception:
            return 0

    def save(self, *args, **kwargs):
        if self.file and self.file.name:
            lowered = self.file.name.lower()
            if lowered.endswith((".md", ".markdown", ".mdown")):
                self.kind = self.Kind.MARKDOWN
            elif lowered.endswith(".pdf"):
                self.kind = self.Kind.PDF
        super().save(*args, **kwargs)
