"""Trek serializers.

Visibility rules:
- Public serializer: what an anonymous visitor sees on the browse page.
- Member serializer: adds meeting point, links, counts, own role; the join
  code only appears to hosts of that trek.
- Member list serializer: display identity only — never emails/phones.
"""

from django.db.models import Count, Prefetch
from rest_framework import serializers

from interactions.models import PollOption

from .models import WORKSPACE_COUNTS, Announcement, JoinRequest, Trek, TrekLink, TrekMember, TripHighlight
from .requirements import personal_details
from .services import create_trek
from .uploads import MAX_COVER_BYTES, check_video


class TrekLinkSerializer(serializers.ModelSerializer):
    """A shared link (WhatsApp group, Drive album, map pin…)."""

    class Meta:
        model = TrekLink
        fields = ("id", "kind", "label", "url", "is_public", "created_at")
        read_only_fields = ("id", "created_at")


class TripHighlightSerializer(serializers.ModelSerializer):
    """A showcase image or short video (members view + download; public follows the trek flag)."""

    image = serializers.ImageField(write_only=True, required=False, allow_null=True)
    video = serializers.FileField(write_only=True, required=False, allow_null=True)
    image_url = serializers.SerializerMethodField()
    video_url = serializers.SerializerMethodField()
    is_video = serializers.SerializerMethodField()

    class Meta:
        model = TripHighlight
        fields = (
            "id",
            "image",
            "video",
            "image_url",
            "video_url",
            "is_video",
            "caption",
            "created_at",
        )
        read_only_fields = ("id", "image_url", "video_url", "is_video", "created_at")

    def get_image_url(self, obj) -> str | None:
        return obj.image.url if obj.image else None

    def get_video_url(self, obj) -> str | None:
        return obj.video.url if obj.video else None

    def get_is_video(self, obj) -> bool:
        return bool(obj.video)

    def validate_video(self, file):
        return check_video(file) if file else file

    def validate(self, attrs):
        image = attrs.get("image", getattr(self.instance, "image", None))
        video = attrs.get("video", getattr(self.instance, "video", None))
        has_image = bool(image)
        has_video = bool(video)
        if has_image and has_video:
            raise serializers.ValidationError("A highlight is either an image or a video, not both.")
        if not has_image and not has_video:
            raise serializers.ValidationError("Attach an image or a video.")
        return attrs


class TrekPublicSerializer(serializers.ModelSerializer):
    """Anonymous-safe trek card for the browse section."""

    host_id = serializers.IntegerField(source="created_by.pk", read_only=True)
    host_name = serializers.CharField(source="created_by.display_name", read_only=True)
    host_avatar = serializers.SerializerMethodField()
    member_count = serializers.SerializerMethodField()
    gender_counts = serializers.DictField(child=serializers.IntegerField(), read_only=True)
    spots_left = serializers.SerializerMethodField()
    cover_image_url = serializers.SerializerMethodField()
    cover_thumbnail_url = serializers.SerializerMethodField()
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
            "kind",
            "trip_type",
            "difficulty",
            "status",
            "cost_estimate",
            "currency",
            "map_location",
            "auto_accept",
            "require_health_info",
            "require_personal_info",
            "gender_policy",
            "cover_image_url",
            "cover_thumbnail_url",
            "host_id",
            "host_name",
            "host_avatar",
            "member_count",
            "gender_counts",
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

    def get_cover_thumbnail_url(self, obj) -> str | None:
        return obj.cover_thumbnail_url

    def get_avg_rating(self, obj) -> str | None:
        # Prefer the annotated aggregate on list querysets.
        if hasattr(obj, "avg_rating_ann"):
            return f"{obj.avg_rating_ann:.1f}" if obj.avg_rating_ann is not None else None
        reviews = obj.reviews.all()
        if not reviews:
            return None
        return f"{sum(review.rating for review in reviews) / len(reviews):.1f}"

    def get_review_count(self, obj) -> int:
        return obj.review_count_ann if hasattr(obj, "review_count_ann") else obj.reviews.count()


class TrekPublicDetailSerializer(TrekPublicSerializer):
    """Anonymous trek preview: sections the host chose to show publicly.

    Links are per-link opt-in (``is_public``); itinerary/announcements/shared
    items/personal items follow the trek-level ``show_*`` toggles.
    """

    show_itinerary = serializers.BooleanField(read_only=True)
    show_announcements = serializers.BooleanField(read_only=True)
    show_shared_items = serializers.BooleanField(read_only=True)
    show_personal_items = serializers.BooleanField(read_only=True)
    show_highlights = serializers.BooleanField(read_only=True)
    show_polls = serializers.BooleanField(read_only=True)
    show_members = serializers.BooleanField(read_only=True)
    polls = serializers.SerializerMethodField()
    members = serializers.SerializerMethodField()
    cost_includes = serializers.JSONField(read_only=True)
    links = serializers.SerializerMethodField()
    announcements = serializers.SerializerMethodField()
    itinerary_days = serializers.SerializerMethodField()
    shared_items = serializers.SerializerMethodField()
    personal_items = serializers.SerializerMethodField()
    highlights = serializers.SerializerMethodField()
    # The viewer was removed by a host: joining needs approval, even on auto-accept.
    removed_me = serializers.SerializerMethodField()

    class Meta(TrekPublicSerializer.Meta):
        fields = TrekPublicSerializer.Meta.fields + (
            "show_itinerary",
            "show_announcements",
            "show_shared_items",
            "show_personal_items",
            "show_highlights",
            "show_polls",
            "show_members",
            "polls",
            "members",
            "cost_includes",
            "links",
            "announcements",
            "itinerary_days",
            "shared_items",
            "personal_items",
            "highlights",
            "removed_me",
        )

    def get_polls(self, obj) -> list[dict]:
        """Questions and totals only: who voted or asked stays on the trip."""
        if not obj.show_polls:
            return []
        polls = obj.polls.prefetch_related(
            Prefetch("options", queryset=PollOption.objects.annotate(vote_total=Count("votes")))
        )[:20]
        return [
            {
                "id": poll.pk,
                "question": poll.question,
                "closed": poll.is_effectively_closed,
                "options": [{"id": o.pk, "text": o.text, "votes": o.vote_total} for o in poll.options.all()],
            }
            for poll in polls
        ]

    def get_members(self, obj) -> list[dict]:
        """Name, photo, gender and role; no ids, profiles stay behind their own rules."""
        if not obj.show_members:
            return []
        rows = (
            obj.members.exclude(role__in=[TrekMember.Role.HELD, TrekMember.Role.LEFT])
            .select_related("user", "user__profile")
            .order_by("joined_at", "pk")[:100]
        )
        people = [
            {
                "display_name": row.user.display_name,
                "avatar_url": getattr(row.user.profile, "avatar_url", None),
                "gender": row.user.profile.gender,
                "is_host": row.role == TrekMember.Role.HOST,
            }
            for row in rows
        ]
        return sorted(people, key=lambda person: not person["is_host"])

    def get_removed_me(self, obj) -> bool:
        user = getattr(self.context.get("request"), "user", None)
        return bool(user and user.is_authenticated and obj.removals.filter(user=user).exists())

    def get_links(self, obj) -> list[dict]:
        links = obj.links.filter(is_public=True).order_by("kind", "created_at")
        return TrekLinkSerializer(links, many=True).data

    def get_announcements(self, obj) -> list[dict]:
        if not obj.show_announcements:
            return []
        latest = obj.announcements.select_related("author", "author__profile").order_by("-created_at")[:10]
        return AnnouncementSerializer(latest, many=True).data

    def get_itinerary_days(self, obj) -> list[dict]:
        if not obj.show_itinerary:
            return []
        return [
            {
                "day_number": day.day_number,
                "date": day.date,
                "title": day.title,
                "description": day.description,
                "altitude_m": day.altitude_m,
                "distance_km": str(day.distance_km) if day.distance_km is not None else None,
                "stay": day.stay,
            }
            for day in obj.days.order_by("day_number")
        ]

    def get_shared_items(self, obj) -> list[dict]:
        if not obj.show_shared_items:
            return []
        return [
            {
                "name": item.name,
                "category": item.category,
                "quantity": item.quantity,
                "notes": item.notes,
                "done": item.done,
            }
            for item in obj.general_items.all()
        ]

    def get_personal_items(self, obj) -> list[dict]:
        """The host's for-everyone template. Members' private items and items
        addressed to one member (often medicines) are never public."""
        if not obj.show_personal_items:
            return []
        return [
            {
                "name": item.name,
                "category": item.category,
                "notes": item.notes,
            }
            for item in obj.personal_items.filter(applies_to_all=True, is_private=False)
        ]

    def get_highlights(self, obj) -> list[dict]:
        if not obj.show_highlights:
            return []
        return TripHighlightSerializer(
            obj.highlights.order_by("created_at", "id"), many=True
        ).data


class TrekDetailSerializer(TrekPublicSerializer):
    """Member view of a trek: everything they need inside the workspace."""

    links = TrekLinkSerializer(many=True, read_only=True)
    highlights = TripHighlightSerializer(many=True, read_only=True)
    my_role = serializers.SerializerMethodField()
    is_host = serializers.SerializerMethodField()
    is_platform_admin = serializers.SerializerMethodField()
    join_code = serializers.SerializerMethodField()
    join_url = serializers.SerializerMethodField()
    counts = serializers.SerializerMethodField()
    is_full = serializers.SerializerMethodField()

    class Meta(TrekPublicSerializer.Meta):
        fields = TrekPublicSerializer.Meta.fields + (
            "max_participants",
            "meeting_point",
            "is_listed",
            "is_full",
            "cost_includes",
            "show_itinerary",
            "show_announcements",
            "show_shared_items",
            "show_personal_items",
            "show_highlights",
            "show_polls",
            "show_members",
            "allow_member_polls",
            "links",
            "highlights",
            "join_code",
            "join_url",
            "my_role",
            "is_host",
            "is_platform_admin",
            "counts",
            "view_count",
            "share_count",
        )

    def to_representation(self, instance) -> dict:
        """HELD/LEFT members get the public card plus ``my_role`` (the FE shows
        "your spot is on hold" from it), never the workspace data."""
        data = super().to_representation(instance)
        if data["my_role"] in (TrekMember.Role.HELD, TrekMember.Role.LEFT) and not data["is_platform_admin"]:
            data.update(
                meeting_point="",
                links=[],
                highlights=[],
                counts=dict.fromkeys(data["counts"], 0),
            )
        return data

    def _viewer_is_host(self, obj) -> bool:
        """Strictly a HOST-role member of this trek.

        Superusers get is_platform_admin instead — they keep management
        powers through permissions but no longer masquerade as hosts.
        """
        return self.get_my_role(obj) == TrekMember.Role.HOST

    def _viewer_is_platform_admin(self, obj) -> bool:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        return bool(user and user.is_authenticated and user.is_superuser)

    def get_my_role(self, obj) -> str | None:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated):
            return None
        if hasattr(obj, "my_role_ann"):  # with_workspace_stats
            return obj.my_role_ann
        # Asked four times per trek (role, is_host, code, link).
        roles = self.__dict__.setdefault("_roles", {})
        if obj.pk not in roles:
            roles[obj.pk] = obj.members.filter(user=user).values_list("role", flat=True).first()
        return roles[obj.pk]

    def get_is_host(self, obj) -> bool:
        return self._viewer_is_host(obj)

    def get_is_platform_admin(self, obj) -> bool:
        return self._viewer_is_platform_admin(obj)

    def get_join_code(self, obj) -> str | None:
        return obj.join_code if (self._viewer_is_host(obj) or self._viewer_is_platform_admin(obj)) else None

    def get_join_url(self, obj) -> str | None:
        return obj.join_url if (self._viewer_is_host(obj) or self._viewer_is_platform_admin(obj)) else None

    def get_counts(self, obj) -> dict:
        if hasattr(obj, "days_total_ann"):  # with_workspace_stats
            return {name: getattr(obj, f"{name}_total_ann") for name in WORKSPACE_COUNTS}
        return {name: getattr(obj, name).filter(**filters).count() for name, filters in WORKSPACE_COUNTS.items()}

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
            "kind",
            "trip_type",
            "difficulty",
            "status",
            "is_listed",
            "auto_accept",
            "require_health_info",
            "require_personal_info",
            "gender_policy",
            "show_itinerary",
            "show_announcements",
            "show_shared_items",
            "show_personal_items",
            "show_highlights",
            "show_polls",
            "show_members",
            "allow_member_polls",
            "max_participants",
            "cost_estimate",
            "currency",
            "cost_includes",
            "map_location",
            "cover_image",
        )

    def validate_cover_image(self, file):
        if file and file.size > MAX_COVER_BYTES:
            raise serializers.ValidationError("Cover images must be under 5 MB.")
        return file

    def validate_map_location(self, value: str) -> str:
        """Accept "" or a "lat,lng" pair; normalize to 6 decimal places."""
        value = (value or "").strip()
        if not value:
            return ""
        import re

        if not re.fullmatch(r"-?\d{1,2}\.?\d*,-?\d{1,3}\.?\d*", value):
            raise serializers.ValidationError('Map pin must be "lat,lng" (e.g. "30.7333,78.4167").')
        lat_s, lng_s = value.split(",", 1)
        lat, lng = float(lat_s), float(lng_s)
        if not -90 <= lat <= 90 or not -180 <= lng <= 180:
            raise serializers.ValidationError("Map pin is out of range.")
        return f"{lat:.6f},{lng:.6f}"

    def validate_cost_includes(self, value) -> list[str]:
        if not isinstance(value, list):
            raise serializers.ValidationError("cost_includes must be a list of short strings.")
        cleaned: list[str] = []
        for entry in value:
            text = str(entry).strip()
            if text and text not in cleaned:
                cleaned.append(text)
        if len(cleaned) > 12:
            raise serializers.ValidationError("Keep it to 12 line items at most.")
        if any(len(text) > 60 for text in cleaned):
            raise serializers.ValidationError("Each line item must be 60 characters or less.")
        return cleaned

    def validate_trip_type(self, value) -> str:
        return str(value).strip()[:60]

    def validate_title(self, value: str) -> str:
        title = value.strip()
        if len(title) < 3:
            raise serializers.ValidationError("Title must be at least 3 characters.")
        return title

    def validate_cost_estimate(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError("Cost cannot be negative.")
        return value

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

    def update(self, instance: Trek, validated: dict) -> Trek:
        """Save only what was sent: writing every column would undo a date
        choice or counter that changed since this trek was read."""
        fields = [*validated, "updated_at"]
        for name, value in validated.items():
            setattr(instance, name, value)
        if "cover_image" in validated:
            # Rebuilt from the new cover while saving (core.images).
            instance.cover_thumbnail = None
            fields.append("cover_thumbnail")
        instance.save(update_fields=fields)
        return instance


class TrekMemberSerializer(serializers.ModelSerializer):
    """A person on a trek — display identity only."""

    user_id = serializers.IntegerField(source="user.pk", read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)
    bio = serializers.CharField(source="user.profile.bio", read_only=True)
    gender = serializers.CharField(source="user.profile.gender", read_only=True)
    city = serializers.CharField(source="user.profile.city", read_only=True)
    state = serializers.CharField(source="user.profile.state", read_only=True)
    avatar_url = serializers.SerializerMethodField()
    is_creator = serializers.SerializerMethodField()
    # Between the viewer and this person; only the crew list fills it in.
    connection = serializers.SerializerMethodField()

    class Meta:
        model = TrekMember
        fields = (
            "user_id",
            "display_name",
            "bio",
            "gender",
            "city",
            "state",
            "avatar_url",
            "role",
            "is_creator",
            "joined_at",
            "connection",
        )
        read_only_fields = fields

    def get_avatar_url(self, obj) -> str | None:
        return getattr(obj.user.profile, "avatar_url", None)

    def get_is_creator(self, obj) -> bool:
        return obj.trek.created_by_id == obj.user_id

    def get_connection(self, obj) -> dict | None:
        return self.context.get("connections", {}).get(obj.user_id)


class JoinRequestSerializer(serializers.ModelSerializer):
    """A request to join a listed trek (seen by the requester and hosts)."""

    user_id = serializers.IntegerField(source="user.pk", read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)
    avatar_url = serializers.SerializerMethodField()
    trek_title = serializers.CharField(source="trek.title", read_only=True)
    trek_slug = serializers.CharField(source="trek.slug", read_only=True)
    # Only on requests where the person agreed to share it with the hosts.
    personal = serializers.SerializerMethodField()
    trek_is_listed = serializers.BooleanField(source="trek.is_listed", read_only=True)
    # Host list only (annotated there): a host removed this person earlier.
    was_removed = serializers.SerializerMethodField()

    class Meta:
        model = JoinRequest
        fields = (
            "id",
            "user_id",
            "display_name",
            "avatar_url",
            "message",
            "share_health_info",
            "personal",
            "status",
            "decided_note",
            "created_at",
            "decided_at",
            "trek_title",
            "trek_slug",
            "trek_is_listed",
            "was_removed",
        )
        read_only_fields = fields

    def get_was_removed(self, obj) -> bool:
        return bool(getattr(obj, "was_removed", False))

    def get_avatar_url(self, obj) -> str | None:
        return getattr(obj.user.profile, "avatar_url", None)

    def get_personal(self, obj) -> dict | None:
        """Live profile details, so only while the request is open or approved."""
        visible = (JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED, JoinRequest.Status.APPROVED)
        return personal_details(obj.user) if obj.share_personal_info and obj.status in visible else None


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
