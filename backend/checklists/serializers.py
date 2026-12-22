"""Checklist serializers: host CRUD + member "my checklist" view."""

from rest_framework import serializers

from treks.models import TrekMember

from .models import GeneralItem, PersonalItem


def _active_member(trek_slug: str, user_id: int) -> TrekMember | None:
    """HELD/LEFT members cannot open the checklist, so nothing is assigned to them."""
    return (
        TrekMember.objects.filter(trek__slug=trek_slug, user_id=user_id)
        .exclude(role__in=[TrekMember.Role.HELD, TrekMember.Role.LEFT])
        .first()
    )


class GeneralItemSerializer(serializers.ModelSerializer):
    """Shared item; ``assigned_to`` is a trek member's USER id.

    The FE member APIs speak user ids (``user_id`` on member rows), so this
    serializer accepts a user id and resolves it to the TrekMember row of the
    trek in the URL context.
    """

    assigned_to = serializers.IntegerField(
        write_only=True, required=False, allow_null=True, min_value=1
    )
    assigned_to_user_id = serializers.IntegerField(source="assigned_to.user_id", read_only=True, default=None)
    assigned_to_name = serializers.CharField(source="assigned_to.user.display_name", read_only=True, default="")
    done_by_name = serializers.CharField(source="done_by.display_name", read_only=True, default="")

    class Meta:
        model = GeneralItem
        fields = (
            "id",
            "name",
            "category",
            "quantity",
            "notes",
            "assigned_to",
            "assigned_to_user_id",
            "assigned_to_name",
            "done",
            "done_by_name",
            "created_at",
        )
        read_only_fields = ("id", "created_at", "assigned_to_user_id", "assigned_to_name", "done_by_name")

    def validate_assigned_to(self, user_id) -> int | None:
        """Resolve a user id to this trek's TrekMember pk (or None)."""
        if user_id is None:
            return None
        trek_slug = self.context.get("trek_slug")
        if trek_slug is None and self.instance is not None:
            trek_slug = self.instance.trek.slug
        current = getattr(self.instance, "assigned_to", None)
        if current is not None and current.user_id == user_id:
            return current  # unchanged: re-saving the form must not fail
        membership = _active_member(trek_slug, user_id)
        if membership is None:
            raise serializers.ValidationError("This user is not a member of this trek.")
        return membership


class PersonalItemSerializer(serializers.ModelSerializer):
    """Personal packing item: host templates (for all / one member) or a
    member's own private packing list entries."""

    member_name = serializers.CharField(source="member.display_name", read_only=True, default="")

    class Meta:
        model = PersonalItem
        fields = (
            "id",
            "name",
            "category",
            "notes",
            "applies_to_all",
            "is_private",
            "member",
            "member_name",
            "created_at",
        )
        read_only_fields = ("id", "created_at", "member_name")

    def validate(self, attrs):
        applies_to_all = attrs.get("applies_to_all", getattr(self.instance, "applies_to_all", None))
        if applies_to_all is None:
            # Field absent on create: apply the model default.
            applies_to_all = True
            attrs["applies_to_all"] = True
        is_private = attrs.get("is_private", getattr(self.instance, "is_private", False))
        member = attrs.get("member", getattr(self.instance, "member", None))
        if is_private:
            # Private items are always the author's own, never for-all.
            author = self.context.get("request_user")
            if author is None:
                raise serializers.ValidationError({"member": "Private items need a member (you)."})
            assignee_id = getattr(self.instance, "member_id", None)
            if assignee_id not in (None, author.pk):
                raise serializers.ValidationError({"is_private": "This item belongs to another member."})
            attrs["applies_to_all"] = False
            attrs["member"] = author
            return attrs
        if not applies_to_all and member is None:
            raise serializers.ValidationError({"member": "Pick a member, or mark the item as for everyone."})
        if applies_to_all:
            attrs["member"] = None
        else:
            trek_slug = self.context.get("trek_slug")
            unchanged = self.instance is not None and self.instance.member_id == member.pk
            if trek_slug and not unchanged and _active_member(trek_slug, member.pk) is None:
                raise serializers.ValidationError({"member": "This user is not a member of the trek."})
        return attrs


class MyChecklistItemSerializer(serializers.Serializer):
    """One row of /treks/{slug}/checklist/: a personal item + my tick state."""

    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    category = serializers.CharField(read_only=True)
    notes = serializers.CharField(read_only=True)
    member_specific = serializers.SerializerMethodField()
    checked = serializers.SerializerMethodField()
    checked_at = serializers.SerializerMethodField()

    def get_member_specific(self, obj) -> bool:
        return not obj.applies_to_all

    def get_checked(self, obj) -> bool:
        completion = getattr(obj, "my_completion", None)
        return bool(completion and completion.checked)

    def get_checked_at(self, obj):
        completion = getattr(obj, "my_completion", None)
        return completion.checked_at if completion and completion.checked else None
