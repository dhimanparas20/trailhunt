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

    class Meta:
        model = Reply
        fields = ("id", "author", "body", "is_answer", "created_at")
        read_only_fields = ("id", "author", "is_answer", "created_at")

    def create(self, validated: dict) -> Reply:
        validated["author"] = self.context["request"].user
        return super().create(validated)


class QuestionSerializer(serializers.ModelSerializer):
    author = AuthorField(read_only=True)
    replies = serializers.SerializerMethodField()
    reply_count = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = ("id", "author", "body", "is_hidden", "replies", "reply_count", "created_at")
        read_only_fields = ("id", "author", "is_hidden", "created_at")

    def get_replies(self, obj) -> list:
        return ReplySerializer(obj.replies.all(), many=True).data

    def get_reply_count(self, obj) -> int:
        return obj.replies.count()

    def create(self, validated: dict) -> Question:
        validated["author"] = self.context["request"].user
        return super().create(validated)
