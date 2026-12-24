"""Interactions serializers: polls with live results, chat threads, reactions."""

from rest_framework import serializers

from .models import DirectMessage, Poll, PollOption, Reaction


def _identity(user) -> dict:
    return {
        "user_id": user.pk,
        "display_name": user.display_name,
        "avatar_url": getattr(user.profile, "avatar_url", None),
    }


class PollOptionSerializer(serializers.ModelSerializer):
    votes = serializers.SerializerMethodField()

    class Meta:
        model = PollOption
        fields = ("id", "text", "sort_order", "votes")
        read_only_fields = fields

    def get_votes(self, obj) -> list[dict]:
        request = self.context.get("request")
        me = getattr(getattr(request, "user", None), "pk", None)
        rows = []
        for vote in obj.votes.select_related("user", "user__profile"):
            if obj.poll.is_anonymous:
                # Anonymous polls reveal only whether *I* voted, never who did.
                rows.append({"user": None, "mine": vote.user_id == me})
            else:
                rows.append({"user": _identity(vote.user), "mine": vote.user_id == me})
        return rows


class PollSerializer(serializers.ModelSerializer):
    created_by = serializers.SerializerMethodField()
    options = PollOptionSerializer(many=True, read_only=True)
    my_votes = serializers.SerializerMethodField()
    closed = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = Poll
        fields = (
            "id",
            "question",
            "allow_multiple",
            "is_anonymous",
            "closed",
            "closes_at",
            "is_mine",
            "created_by",
            "options",
            "my_votes",
            "created_at",
        )
        read_only_fields = fields

    def get_created_by(self, obj) -> dict:
        return _identity(obj.created_by)

    def get_my_votes(self, obj) -> list[int]:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated):
            return []
        return list(
            obj.votes.filter(user=user).values_list("option_id", flat=True)
        )

    def get_closed(self, obj) -> bool:
        # Auto-close: past the deadline counts as closed.
        return obj.is_effectively_closed

    def get_is_mine(self, obj) -> bool:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        return bool(user and user.is_authenticated and obj.created_by_id == user.pk)


class PollCreateSerializer(serializers.Serializer):
    """Create input: question + 2..10 option texts."""

    question = serializers.CharField(max_length=240)
    allow_multiple = serializers.BooleanField(required=False, default=False)
    is_anonymous = serializers.BooleanField(required=False, default=False)
    closes_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    options = serializers.ListField(
        child=serializers.CharField(max_length=120), min_length=2, max_length=10
    )

    def validate_options(self, value):
        cleaned = [text.strip() for text in value]
        if any(not text for text in cleaned):
            raise serializers.ValidationError("Options cannot be empty.")
        return cleaned

    def validate_closes_at(self, value):
        from django.utils import timezone

        if value is not None and value <= timezone.now():
            raise serializers.ValidationError("Pick a closing time in the future.")
        return value


class VoteSerializer(serializers.Serializer):
    option_ids = serializers.ListField(
        child=serializers.IntegerField(), allow_empty=True
    )


class DirectMessageSerializer(serializers.ModelSerializer):
    sender = serializers.SerializerMethodField()
    reply_preview = serializers.SerializerMethodField()
    deleted = serializers.SerializerMethodField()
    reactions = serializers.SerializerMethodField()

    class Meta:
        model = DirectMessage
        fields = ("id", "sender", "body", "deleted", "reply_preview", "reactions", "created_at")
        read_only_fields = fields

    def to_representation(self, instance) -> dict:
        data = super().to_representation(instance)
        data["body"] = instance.visible_body
        return data

    def get_deleted(self, obj) -> bool:
        return obj.deleted_at is not None

    def get_sender(self, obj) -> dict:
        return _identity(obj.sender)

    def get_reply_preview(self, obj) -> dict | None:
        if not obj.reply_to_id:
            return None
        quoted = obj.reply_to
        return {
            "id": quoted.id,
            "sender": quoted.sender.display_name,
            "body": quoted.visible_body[:120],
        }

    def get_reactions(self, obj) -> list[dict]:
        from django.contrib.contenttypes.models import ContentType

        request = self.context.get("request")
        me = getattr(getattr(request, "user", None), "pk", None)
        rows: dict[str, dict] = {}
        reactions = Reaction.objects.filter(
            content_type=ContentType.objects.get_for_model(DirectMessage), object_id=obj.pk
        ).select_related("user")
        for reaction in reactions:
            bucket = rows.setdefault(
                reaction.emoji, {"emoji": reaction.emoji, "count": 0, "mine": False}
            )
            bucket["count"] += 1
            if reaction.user_id == me:
                bucket["mine"] = True
        return list(rows.values())


class ConversationSerializer(serializers.Serializer):
    """One chat partner row: latest message + unread count."""

    user = serializers.SerializerMethodField()
    is_host = serializers.BooleanField()
    unread = serializers.IntegerField()
    last_message = serializers.CharField(allow_blank=True)
    last_message_from = serializers.CharField(allow_blank=True)
    last_message_at = serializers.DateTimeField(allow_null=True)

    def get_user(self, obj) -> dict:
        return _identity(obj["user"])


class ReactionSerializer(serializers.Serializer):
    """Toggle input: target kind + object id + emoji."""

    target = serializers.ChoiceField(choices=["reply", "message"])
    id = serializers.IntegerField()
    emoji = serializers.ChoiceField(choices=Reaction.Emoji.choices)
