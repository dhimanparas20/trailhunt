"""Host profile + links + reviews API.

- GET    /api/v1/hosts/<user_id>/           public host profile (links, stats,
        hosted treks, first reviews page, can_review for the caller)
- CRUD   /api/v1/users/me/links/            manage own public links
- POST   /api/v1/hosts/<user_id>/reviews/   participants review the host
        (stars + comment + up to 3 photos; photos served presigned)
- POST   /api/v1/reviews/<id>/reply/        host replies once
"""

import logging
import re
from urllib.parse import urlsplit

from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, permissions, serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.generics import ListCreateAPIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from core.params import parse_text
from core.parsers import JSONObjectParser
from core.permissions import _is_member
from core.s3_urls import sign_media_url
from notifications.services import notify
from treks.models import Trek, TrekMember, with_card_stats
from treks.serializers import TrekPublicSerializer

from .models import HostReview, HostReviewImage, ProfileLink, User

logger = logging.getLogger(__name__)

MAX_REVIEW_IMAGES = 3
MAX_IMAGE_MB = 5
MAX_COMMENT_LENGTH = 5000
_SCRIPT_SCHEMES = ("javascript:", "data:", "vbscript:")
# Social kinds take a handle or a link on that site: a "LinkedIn" button must
# never lead somewhere else.
_SOCIAL_HOSTS = {
    ProfileLink.Kind.INSTAGRAM: ("instagram.com",),
    ProfileLink.Kind.YOUTUBE: ("youtube.com", "youtu.be"),
    ProfileLink.Kind.FACEBOOK: ("facebook.com", "fb.com", "fb.me"),
    ProfileLink.Kind.LINKEDIN: ("linkedin.com",),
    ProfileLink.Kind.TIKTOK: ("tiktok.com",),
    ProfileLink.Kind.X: ("x.com", "twitter.com"),
}
_HANDLE = re.compile(r"@?[\w.\-]{1,100}")


def clean_social(kind: str, value: str) -> str:
    """A handle, or an https link on one of the kind's own hosts."""
    hosts = _SOCIAL_HOSTS[kind]
    label = ProfileLink.Kind(kind).label
    bare = re.sub(r"^https?://", "", value, flags=re.IGNORECASE)
    if "/" not in bare and bare == value:
        if _HANDLE.fullmatch(value):
            return value
        raise serializers.ValidationError(f"Enter your {label} username or a {hosts[0]} link.")
    try:
        host = (urlsplit(f"https://{bare}").hostname or "").lower()
    except ValueError:
        host = ""
    # Browsers read "evil.com\\.site.com" as evil.com: plain host names only.
    if not re.fullmatch(r"[\w.\-]+(:443)?", bare.split("/")[0].split("?")[0]) or not any(host == allowed or host.endswith(f".{allowed}") for allowed in hosts):
        raise serializers.ValidationError(f"That isn't a {hosts[0]} link.")
    return f"https://{bare}"


def _review_input(request) -> tuple[dict, list]:
    """Validated (fields, images) from a multipart review body.

    Everything is checked before the caller writes anything, and images must
    decode as real PNG/JPG/WebP — an SVG or HTML "photo" would run as script
    when opened from the media host.
    """
    try:
        rating = int(request.data.get("rating", "0"))
    except (TypeError, ValueError):
        raise exceptions.ValidationError({"rating": "Rating must be 1-5."}) from None
    if not 1 <= rating <= 5:
        raise exceptions.ValidationError({"rating": "Rating must be 1-5."})

    images = request.FILES.getlist("images")[:MAX_REVIEW_IMAGES]
    for image in images:
        if image.size > MAX_IMAGE_MB * 1024 * 1024:
            raise exceptions.ValidationError({"images": f"Each image must be under {MAX_IMAGE_MB} MB."})
        if not (image.name or "").lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            raise exceptions.ValidationError({"images": "Only PNG, JPG, or WebP images are supported."})
        try:
            serializers.ImageField().run_validation(image)
        except serializers.ValidationError as exc:
            raise exceptions.ValidationError({"images": exc.detail}) from None

    fields = {
        "rating": rating,
        "comment": parse_text(request.data.get("comment"), "comment", MAX_COMMENT_LENGTH),
        "is_anonymous": str(request.data.get("is_anonymous", "")).lower() in ("true", "1"),
    }
    return fields, images


@transaction.atomic
def _save_review(target: dict, author: User, fields: dict, images: list) -> tuple[HostReview, bool]:
    """Create or edit the author's review of ``target``; an edit replaces its photos."""
    review, created = HostReview.objects.update_or_create(**target, author=author, defaults=fields)
    if not created:
        review.images.all().delete()
    for image in images:
        HostReviewImage.objects.create(review=review, image=image)
    return review, created


def _identity(user: User) -> dict:
    return {
        "user_id": user.pk,
        "display_name": user.display_name,
        "avatar_url": getattr(user.profile, "avatar_url", None),
    }


class HostLinkSerializer(serializers.ModelSerializer):
    value = serializers.CharField(write_only=True)

    class Meta:
        model = ProfileLink
        fields = ("id", "kind", "label", "value", "created_at")
        read_only_fields = ("id", "created_at")

    def validate_value(self, value: str) -> str:
        value = value.strip()
        # Published as a clickable link; browsers ignore whitespace/control
        # characters inside the scheme, so drop them before checking.
        compact = "".join(char for char in value if char.isprintable() and not char.isspace()).lower()
        if compact.startswith(_SCRIPT_SCHEMES):
            raise serializers.ValidationError("That link type is not allowed.")
        return value

    def validate_kind(self, value: str) -> str:
        if value not in ProfileLink.Kind.values:
            raise serializers.ValidationError("Unknown link kind.")
        return value

    def validate(self, attrs: dict) -> dict:
        if attrs.get("kind") in _SOCIAL_HOSTS and attrs.get("value"):
            try:
                attrs["value"] = clean_social(attrs["kind"], attrs["value"])
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({"value": exc.detail}) from None
        return attrs

    def to_representation(self, instance: ProfileLink) -> dict:
        # value is encrypted at rest; expose it only through the public
        # profile (owner chose to publish it).
        return {
            "id": instance.pk,
            "kind": instance.kind,
            "label": instance.label,
            "value": instance.value,
        }


class HostReviewSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    author = serializers.SerializerMethodField()
    is_anonymous = serializers.BooleanField(read_only=True)
    rating = serializers.IntegerField(read_only=True)
    comment = serializers.CharField(read_only=True)
    host_reply = serializers.CharField(read_only=True)
    images = serializers.SerializerMethodField()
    trek_title = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)

    def get_author(self, review: HostReview) -> dict | None:
        if review.is_anonymous:
            return None
        return _identity(review.author)

    def get_images(self, review: HostReview) -> list[str]:
        return [url for url in (sign_media_url(image.image) for image in review.images.all()) if url]

    def get_trek_title(self, review: HostReview) -> str | None:
        return review.trek.title if review.trek else None


def _can_review(user: User, host: User) -> bool:
    """True when ``user`` participated in at least one trek hosted by ``host``."""
    return TrekMember.objects.filter(
        user=user, role=TrekMember.Role.PARTICIPANT, trek__members__user=host, trek__members__role=TrekMember.Role.HOST
    ).exists()


def _host_stats(host: User) -> dict:
    hosted_treks = Trek.objects.filter(members__user=host, members__role=TrekMember.Role.HOST)
    reviews = HostReview.objects.filter(host=host)
    aggregate = reviews.aggregate(avg=Avg("rating"), total=Count("id"))
    return {
        "treks_hosted": hosted_treks.count(),
        "avg_rating": f"{aggregate['avg']:.1f}" if aggregate["avg"] is not None else None,
        "review_count": aggregate["total"],
    }


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def host_profile(request, user_id: int):
    """GET /api/v1/hosts/<user_id>/ — the public host page."""
    host = get_object_or_404(User.objects.select_related("profile"), pk=user_id, is_active=True)
    if not TrekMember.objects.filter(user=host, role=TrekMember.Role.HOST).exists():
        raise exceptions.NotFound("No host profile found.")

    links = [
        HostLinkSerializer(link).data for link in host.public_links.all()
    ]
    treks = with_card_stats(
        # Subquery, not a join: a joined members filter would also restrict
        # the member count to the host's own row.
        Trek.objects.filter(
            pk__in=TrekMember.objects.filter(user=host, role=TrekMember.Role.HOST).values("trek_id")
        )
        .filter(Q(is_listed=True) | Q(status__in=[Trek.Status.COMPLETED]))
        .exclude(status__in=[Trek.Status.DRAFT, Trek.Status.CANCELLED])
        .select_related("created_by", "created_by__profile")
        .order_by("-start_date", "-id")
    )
    reviews = HostReview.objects.filter(host=host).select_related("author", "author__profile", "trek").prefetch_related("images")[:20]

    caller = request.user if request.user.is_authenticated else None
    payload = {
        **_identity(host),
        "bio": host.profile.bio,
        "links": links,
        "stats": _host_stats(host),
        "treks": TrekPublicSerializer(treks, many=True).data,
        "reviews": {
            "items": HostReviewSerializer(reviews, many=True).data,
            "page": 1,
            "page_size": 20,
            "total": HostReview.objects.filter(host=host).count(),
            "pages": 1,
            "next": None,
            "previous": None,
        },
        "can_review": bool(caller and caller.pk != host.pk and _can_review(caller, host)),
        "is_my_profile": bool(caller and caller.pk == host.pk),
    }
    return Response(payload)


class MyHostLinksView(ListCreateAPIView):
    """GET my public links / POST a new one."""

    serializer_class = HostLinkSerializer
    parser_classes = [JSONObjectParser, MultiPartParser, FormParser]

    def get_queryset(self):
        return self.request.user.public_links.all()

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


@api_view(["PUT"])
def my_socials(request):
    """PUT /api/v1/users/me/socials/ {INSTAGRAM: "handle or link", ...}.

    One entry per site: updates the first link of that kind, creates it, or
    removes it when blank. Kinds left out stay untouched.
    """
    cleaned, errors = {}, {}
    for kind, raw in request.data.items():
        if kind not in _SOCIAL_HOSTS:
            raise serializers.ValidationError({kind: "Unknown social site."})
        try:
            value = parse_text(raw, kind, 300)
            cleaned[kind] = clean_social(kind, value) if value else ""
        except serializers.ValidationError as exc:
            errors[kind] = exc.detail[kind] if isinstance(exc.detail, dict) else exc.detail
    if errors:
        raise serializers.ValidationError(errors)
    with transaction.atomic():
        for kind, value in cleaned.items():
            link = request.user.public_links.filter(kind=kind).order_by("created_at", "pk").first()
            if not value:
                if link:
                    link.delete()
            elif link is None:
                ProfileLink.objects.create(user=request.user, kind=kind, value=value)
            elif link.value != value:
                link.value = value
                link.save(update_fields=["value"])
    return Response({"items": [HostLinkSerializer(link).data for link in request.user.public_links.all()]})


@api_view(["DELETE"])
def delete_my_link(request, pk: int):
    """DELETE /api/v1/users/me/links/<pk>/."""
    link = get_object_or_404(ProfileLink, pk=pk, user=request.user)
    link.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
def create_review(request, host_id: int):
    """POST /api/v1/hosts/<host_id>/reviews/ — a participant reviews the host.

    Multipart body: rating (1-5), comment, is_anonymous, optional trek slug
    (context for the notification), up to 3 images (<= 5 MB each).
    """
    host = get_object_or_404(User, pk=host_id, is_active=True)
    caller = request.user

    if caller.pk == host.pk:
        raise exceptions.ValidationError("You can't review yourself.")
    if not _can_review(caller, host):
        raise exceptions.PermissionDenied("Only participants of this host's treks can review.")

    fields, images = _review_input(request)
    # A review targets a host OR a trek (DB constraint); the optional trek
    # slug is only context for the notification.
    trek_slug = parse_text(request.data.get("trek"), "trek", 180)
    trek = Trek.objects.filter(slug=trek_slug, members__user=caller).first() if trek_slug else None
    review, created = _save_review({"host": host}, caller, fields, images)

    logger.info("Review for host_id=%s by user_id=%s rating=%s", host.pk, caller.pk, review.rating)
    # Push: the host earns a star — tell them.
    if created:
        notify(
            [host],
            "new_review",
            title=f"⭐ New {review.rating}-star review",
            body=f"{caller.display_name if not review.is_anonymous else 'An anonymous participant'} reviewed you.",
            url=f"/host/{host.pk}",
            trek_title=trek.title if trek else "",
        )
    return Response(
        HostReviewSerializer(review, context={"request": request}).data,
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


def _can_review_trek(user: User, trek: Trek) -> bool:
    """True when ``user`` is a participant (not the host) of ``trek``."""
    return TrekMember.objects.filter(
        user=user, trek=trek, role=TrekMember.Role.PARTICIPANT
    ).exists()


@api_view(["GET", "POST"])
@permission_classes([permissions.AllowAny])
def trek_reviews(request, slug: str):
    """GET /api/v1/treks/{slug}/reviews/ — public list.

    POST — participants only: rate the trek (stars + comment + photos).
    """
    trek = get_object_or_404(Trek, slug=slug)
    if request.method == "GET":
        # Same audience as the trip itself: public trips and finished ones
        # (host profiles show those) for everyone, the rest for members.
        is_public = trek.status not in (Trek.Status.DRAFT, Trek.Status.CANCELLED) and (
            trek.is_listed or trek.status == Trek.Status.COMPLETED
        )
        viewer = request.user
        if not is_public and not (
            viewer.is_authenticated and (viewer.is_superuser or _is_member(viewer, trek.slug))
        ):
            raise exceptions.NotFound("Trek not found.")
        reviews = (
            HostReview.objects.filter(trek=trek)
            .select_related("author", "author__profile")
            .prefetch_related("images")[:20]
        )
        return Response(
            {
                "items": HostReviewSerializer(reviews, many=True).data,
                "page": 1,
                "page_size": 20,
                "total": HostReview.objects.filter(trek=trek).count(),
                "pages": 1,
                "next": None,
                "previous": None,
            }
        )

    caller = request.user
    if not caller.is_authenticated:
        raise exceptions.NotAuthenticated("Sign in to review this trek.")
    if not _can_review_trek(caller, trek):
        raise exceptions.PermissionDenied("Only participants of this trek can review it.")

    fields, images = _review_input(request)
    review, created = _save_review({"trek": trek}, caller, fields, images)

    logger.info("Trek review for slug=%s by user_id=%s rating=%s", slug, caller.pk, review.rating)
    return Response(
        HostReviewSerializer(review).data,
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@api_view(["POST"])
def reply_to_review(request, review_id: int):
    """POST /api/v1/reviews/<id>/reply/ — the reviewed side replies once.

    Host reviews: the reviewed host. Trek reviews: the trek's host.
    """
    review = get_object_or_404(HostReview.objects.select_related("host", "trek"), pk=review_id)
    if review.host is not None:
        if review.host.pk != request.user.pk:
            raise exceptions.PermissionDenied("Only the reviewed host can reply.")
    elif review.trek is not None:
        is_trek_host = TrekMember.objects.filter(
            trek=review.trek, user=request.user, role=TrekMember.Role.HOST
        ).exists()
        if not (is_trek_host or request.user.is_superuser):
            raise exceptions.PermissionDenied("Only the trek's host can reply.")
    else:
        raise exceptions.NotFound("Review not found.")
    if review.host_reply:
        raise exceptions.ValidationError("This review already has a reply.")
    reply = parse_text(request.data.get("reply"), "reply", 600)
    if not reply:
        raise exceptions.ValidationError({"reply": "Write something first."})
    review.host_reply = reply
    review.save(update_fields=["host_reply", "updated_at"])
    return Response(HostReviewSerializer(review, context={"request": request}).data)
