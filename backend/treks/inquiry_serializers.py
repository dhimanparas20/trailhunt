"""Inquiry serializers: non-members ask hosts before joining."""

from rest_framework import serializers

from .models import TrekInquiry


class TrekInquirySerializer(serializers.ModelSerializer):
    sender_name = serializers.CharField(source="sender.display_name", read_only=True)
    sender_id = serializers.IntegerField(source="sender.pk", read_only=True)
    sender_avatar = serializers.SerializerMethodField()
    replied_by_name = serializers.CharField(source="replied_by.display_name", read_only=True)
    trek_title = serializers.CharField(source="trek.title", read_only=True)
    trek_slug = serializers.CharField(source="trek.slug", read_only=True)

    class Meta:
        model = TrekInquiry
        fields = (
            "id",
            "trek_title",
            "trek_slug",
            "sender_id",
            "sender_name",
            "sender_avatar",
            "body",
            "host_reply",
            "replied_by_name",
            "replied_at",
            "created_at",
        )
        read_only_fields = ("id", "host_reply", "replied_by_name", "replied_at", "created_at")

    def get_sender_avatar(self, obj) -> str | None:
        profile = getattr(obj.sender, "profile", None)
        return profile.avatar_url if profile else None


class TrekInquiryCreateSerializer(serializers.ModelSerializer):
    """POST /treks/{slug}/inquiries/ — a logged-in non-member asks a question."""

    body = serializers.CharField(max_length=600, min_length=3)

    class Meta:
        model = TrekInquiry
        fields = ("body",)

    def to_representation(self, instance) -> dict:
        return TrekInquirySerializer(instance, context=self.context).data
