"""Trek serializers.

Visibility rules:
- Public serializer: what an anonymous visitor sees on the browse page.
- Member serializer: adds meeting point, links, counts, own role; the join
  code only appears to hosts of that trek.
- Member list serializer: display identity only — never emails/phones.
"""

from rest_framework import serializers

from .models import Announcement, JoinRequest, Trek, TrekLink, TrekMember
from .services import create_trek


class TrekLinkSerializer(serializers.ModelSerializer):
    """A shared link (WhatsApp group, Drive album, map pin…)."""

    class Meta:
        model = TrekLink
        fields = ("id", "kind", "label", "url", "created_at")
        read_only_fields = ("id", "created_at")


class TrekPublicSerializer(serializers.ModelSerializer):
    """Anonymous-safe trek card for the browse section."""

    host_id = serializers.IntegerField(source="created_by.pk", read_only=True)
    host_name = serializers.CharField(source="created_by.display_name", read_only=True)
    host_avatar = serializers.SerializerMethodField()
    member_count = serializers.SerializerMethodField()
    spots_left = serializers.SerializerMethodField()
    cover_image_url = serializers.SerializerMethodField()
    avg_rating = serializers.SerializerMethodField()
    review_count = serializers.SerializerMethodField()

    class Meta:
        model = Trek
        fields = (
            "slug",
            "title",
            "description",
            "location",
            "state",
            "start_date",
            "end_date",
            "difficulty",
            "status",
            "cost_estimate",
            "currency",
            "cover_image_url",
            "host_id",
            "host_name",
            "host_avatar",
            "member_count",
            "spots_left",
            "avg_rating",
            "review_count",
        )

    def get_host_avatar(self, obj) -> str | None:
        profile = getattr(obj.created_by, "profile", None)
        return profile.avatar_url if profile else None

    def get_member_count(self, obj) -> int:
        return obj.member_count

    def get_spots_left(self, obj) -> int | None:
        return obj.spots_left

    def get_cover_image_url(self, obj) -> str | None:
        return obj.cover_image_url

    def get_avg_rating(self, obj) -> str | None:
        # Prefer the annotated aggregate on list querysets.
        value = getattr(obj, "avg_rating_ann", None)
        if value is not None:
            return f"{value:.1f}"
        reviews = obj.reviews.all()
        if not reviews:
            return None
        return f"{sum(review.rating for review in reviews) / len(reviews):.1f}"

    def get_review_count(self, obj) -> int:
        return obj.review_count_ann if hasattr(obj, "review_count_ann") else obj.reviews.count()


class TrekDetailSerializer(TrekPublicSerializer):
    """Member view of a trek: everything they need inside the workspace."""

    links = TrekLinkSerializer(many=True, read_only=True)
    my_role = serializers.SerializerMethodField()
    is_host = serializers.SerializerMethodField()
    join_code = serializers.SerializerMethodField()
    join_url = serializers.SerializerMethodField()
    counts = serializers.SerializerMethodField()
    is_full = serializers.SerializerMethodField()

    class Meta(TrekPublicSerializer.Meta):
        fields = TrekPublicSerializer.Meta.fields + (
            "meeting_point",
            "is_listed",
            "is_full",
            "links",
            "join_code",
            "join_url",
            "my_role",
            "is_host",
            "counts",
        )

    def _viewer_is_host(self, obj) -> bool:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated):
            return False
        if user.is_superuser:
            return True
        return obj.members.filter(user=user, role=TrekMember.Role.HOST).exists()

    def get_my_role(self, obj) -> str | None:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated):
            return None
        membership = obj.members.filter(user=user).first()
        return membership.role if membership else None

    def get_is_host(self, obj) -> bool:
        return self._viewer_is_host(obj)

    def get_join_code(self, obj) -> str | None:
        return obj.join_code if self._viewer_is_host(obj) else None

    def get_join_url(self, obj) -> str | None:
        return obj.join_url if self._viewer_is_host(obj) else None

    def get_counts(self, obj) -> dict:
        return {
            "days": obj.days.count(),
            "general_items": obj.general_items.count(),
            "questions": obj.questions.filter(is_hidden=False).count(),
            "expenses": obj.expenses.count(),
        }

    def get_is_full(self, obj) -> bool:
        return obj.is_full


class TrekWriteSerializer(serializers.ModelSerializer):
    """Host create/update: explicit whitelist, validated on the model."""

    cover_image = serializers.ImageField(write_only=True, required=False, allow_null=True)

    class Meta:
        model = Trek
        fields = (
            "title",
            "description",
            "location",
            "state",
            "meeting_point",
            "start_date",
            "end_date",
            "difficulty",
            "status",
            "is_listed",
            "max_participants",
            "cost_estimate",
            "currency",
            "cover_image",
        )

    def validate_title(self, value: str) -> str:
        title = value.strip()
        if len(title) < 3:
            raise serializers.ValidationError("Title must be at least 3 characters.")
        return title

    def validate_max_participants(self, value):
        if value is not None and value < 1:
            raise serializers.ValidationError("Max participants must be at least 1.")
        return value

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "End date cannot be before the start date."})
        return attrs

    def create(self, validated: dict) -> Trek:
        return create_trek(self.context["request"].user, validated)


class TrekMemberSerializer(serializers.ModelSerializer):
    """A person on a trek — display identity only."""

    user_id = serializers.IntegerField(source="user.pk", read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)
    bio = serializers.CharField(source="user.profile.bio", read_only=True)
    avatar_url = serializers.SerializerMethodField()

    class Meta:
        model = TrekMember
        fields = ("user_id", "display_name", "bio", "avatar_url", "role", "joined_at")
        read_only_fields = fields

    def get_avatar_url(self, obj) -> str | None:
        return getattr(obj.user.profile, "avatar_url", None)


class JoinRequestSerializer(serializers.ModelSerializer):
    """A request to join a listed trek (seen by the requester and hosts)."""

    user_id = serializers.IntegerField(source="user.pk", read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)
    avatar_url = serializers.SerializerMethodField()
    trek_title = serializers.CharField(source="trek.title", read_only=True)
    trek_slug = serializers.CharField(source="trek.slug", read_only=True)

    class Meta:
        model = JoinRequest
        fields = (
            "id",
            "user_id",
            "display_name",
            "avatar_url",
            "message",
            "status",
            "decided_note",
            "created_at",
            "decided_at",
            "trek_title",
            "trek_slug",
        )
        read_only_fields = fields

    def get_avatar_url(self, obj) -> str | None:
        return getattr(obj.user.profile, "avatar_url", None)


class AnnouncementSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.display_name", read_only=True)
    author_avatar = serializers.SerializerMethodField()

    class Meta:
        model = Announcement
        fields = ("id", "author_name", "author_avatar", "body", "created_at")
        read_only_fields = ("id", "created_at", "author_name", "author_avatar")

    def get_author_avatar(self, obj) -> str | None:
        return getattr(obj.author.profile, "avatar_url", None)

    def create(self, validated: dict) -> Announcement:
        validated["author"] = self.context["request"].user
        return super().create(validated)


class MeTrekSerializer(serializers.Serializer):
    """One membership row for /me/treks/ (role + public trek card + open requests)."""

    role = serializers.CharField(read_only=True)
    joined_at = serializers.DateTimeField(read_only=True)
    open_requests = serializers.IntegerField(read_only=True, default=0)
    trek = TrekPublicSerializer(read_only=True)
