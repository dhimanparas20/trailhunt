"""Checklist models: shared/general items (with carry assignments) and
per-person packing items (default-for-everyone or member-specific).

Members tick their own copy of personal items (``ItemCompletion``); the
host sees each member's progress from the admin.
"""

from django.conf import settings
from django.db import models


class GeneralItem(models.Model):
    """A shared/group item the hosts coordinate (tent, stove, first-aid kit…)."""

    class Category(models.TextChoices):
        GEAR = "GEAR", "Gear"
        FOOD = "FOOD", "Food"
        FIRST_AID = "FIRST_AID", "First aid"
        TRANSPORT = "TRANSPORT", "Transport"
        DOCUMENTS = "DOCUMENTS", "Documents"
        OTHER = "OTHER", "Other"

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="general_items")
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=12, choices=Category.choices, default=Category.GEAR)
    quantity = models.CharField(max_length=40, blank=True)
    notes = models.CharField(max_length=240, blank=True)
    # Optional carry assignment: who physically carries this item on the trek.
    assigned_to = models.ForeignKey(
        "treks.TrekMember",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="general_assignments",
    )
    done = models.BooleanField(default=False)
    done_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("category", "name")
        verbose_name = "general item"
        verbose_name_plural = "general items"

    def __str__(self) -> str:
        return f"{self.name} @ {self.trek.title}"


class PersonalItem(models.Model):
    """A personal packing item: default for everyone or for a specific member."""

    class Category(models.TextChoices):
        CLOTHING = "CLOTHING", "Clothing"
        FOOTWEAR = "FOOTWEAR", "Footwear"
        TOILETRIES = "TOILETRIES", "Toiletries"
        DOCUMENTS = "DOCUMENTS", "Documents"
        ELECTRONICS = "ELECTRONICS", "Electronics"
        MEDS = "MEDS", "Medicines"
        FOOD = "FOOD", "Food"
        OTHER = "OTHER", "Other"

    trek = models.ForeignKey("treks.Trek", on_delete=models.CASCADE, related_name="personal_items")
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=12, choices=Category.choices, default=Category.CLOTHING)
    notes = models.CharField(max_length=240, blank=True)
    applies_to_all = models.BooleanField(default=True)
    # Private items are a member's own packing list: only that member (and
    # the platform admin) ever sees them — never the host.
    is_private = models.BooleanField(default=False)
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="personal_items",
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("category", "name")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(applies_to_all=True) | models.Q(member__isnull=False),
                name="personal_item_needs_member_unless_for_all",
            ),
        ]
        verbose_name = "personal item"
        verbose_name_plural = "personal items"

    def __str__(self) -> str:
        scope = "everyone" if self.applies_to_all else f"member #{self.member_id}"
        return f"{self.name} ({scope}) @ {self.trek.title}"


class ItemCompletion(models.Model):
    """One member's tick state for a personal item (their own copy)."""

    item = models.ForeignKey(PersonalItem, on_delete=models.CASCADE, related_name="completions")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="item_completions"
    )
    checked = models.BooleanField(default=True)
    checked_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("item", "user"), name="unique_completion_per_item_user"),
        ]
        verbose_name = "item completion"
        verbose_name_plural = "item completions"

    def __str__(self) -> str:
        state = "packed" if self.checked else "unchecked"
        return f"{self.user.display_name}: {self.item.name} ({state})"
