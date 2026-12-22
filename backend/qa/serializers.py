"""Q&A serializers: questions with nested replies; hosts answer-flag."""

from rest_framework import serializers

from .models import Question, Reply


def _author_identity(author) -> dict:
    return {
        "user_id": author.pk,
        "display_name": author.display_name,
        "avatar_url": getattr(author.profile, "avatar_url", None),
    }


class AuthorField(serializers.Field):
    """Compact public identity for an author (no email/phone ever)."""

    def to_representation(self, value):
        return _author_identity(value)


class ReplySerializer(serializers.ModelSerializer):
    author = AuthorField(read_only=True)
    reactions = serializers.SerializerMethodField()
    edited = serializers.SerializerMethodField()

    class Meta:
        model = Reply
        fields = ("id", "author", "body", "is_answer", "reactions", "edited", "created_at", "updated_at")
        read_only_fields = ("id", "author", "is_answer", "reactions", "edited", "created_at", "updated_at")

    def get_edited(self, obj) -> bool:
        # "Edited" when the body was touched meaningfully after creation.
        return obj.updated_at and (obj.updated_at - obj.created_at).total_seconds() > 60

    def get_reactions(self, obj) -> list[dict]:
        request = self.context.get("request")
        me = getattr(getattr(request, "user", None), "pk", None)
        from interactions.models import Reaction

        rows: dict[str, dict] = {}
        for reaction in Reaction.objects.filter(
            content_type__model="reply", object_id=obj.pk
        ).select_related("user"):
            bucket = rows.setdefault(
                reaction.emoji, {"emoji": reaction.emoji, "count": 0, "mine": False}
            )
            bucket["count"] += 1
            if reaction.user_id == me:
                bucket["mine"] = True
        return list(rows.values())

    def create(self, validated: dict) -> Reply:
        validated["author"] = self.context["request"].user
        return super().create(validated)


class QuestionSerializer(serializers.ModelSerializer):
    author = AuthorField(read_only=True)
    replies = serializers.SerializerMethodField()
    reply_count = serializers.SerializerMethodField()
    edited = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = (
            "id",
            "author",
            "body",
            "is_hidden",
            "reply_policy",
            "replies",
            "reply_count",
            "edited",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "author", "is_hidden", "replies", "reply_count", "edited", "created_at", "updated_at")

    def get_edited(self, obj) -> bool:
        return obj.updated_at and (obj.updated_at - obj.created_at).total_seconds() > 60

    def get_replies(self, obj) -> list:
        return ReplySerializer(obj.replies.all(), many=True, context=self.context).data

    def get_reply_count(self, obj) -> int:
        return len(obj.replies.all())

    def create(self, validated: dict) -> Question:
        validated["author"] = self.context["request"].user
        return super().create(validated)
