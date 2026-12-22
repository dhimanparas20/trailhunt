"""Host profile + links + reviews API.

- GET    /api/v1/hosts/<user_id>/           public host profile (links, stats,
        hosted treks, first reviews page, can_review for the caller)
- CRUD   /api/v1/users/me/links/            manage own public links
- POST   /api/v1/hosts/<user_id>/reviews/   participants review the host
        (stars + comment + up to 3 photos; photos served presigned)
- POST   /api/v1/reviews/<id>/reply/        host replies once
"""

import logging

from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, permissions, serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.generics import ListCreateAPIView
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from core.s3_urls import sign_media_url
from notifications.services import notify
from treks.models import Trek, TrekMember
from treks.serializers import TrekPublicSerializer

from .models import HostReview, HostReviewImage, ProfileLink, User

logger = logging.getLogger(__name__)

MAX_REVIEW_IMAGES = 3
MAX_IMAGE_MB = 5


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
        return value.strip()

    def validate_kind(self, value: str) -> str:
        if value not in ProfileLink.Kind.values:
            raise serializers.ValidationError("Unknown link kind.")
        return value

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
    treks = (
        Trek.objects.filter(members__user=host, members__role=TrekMember.Role.HOST)
        .filter(Q(is_listed=True) | Q(status__in=[Trek.Status.COMPLETED]))
        .exclude(status__in=[Trek.Status.DRAFT, Trek.Status.CANCELLED])
        .select_related("created_by", "created_by__profile")
        .annotate(member_count_ann=Count("members"))
        .order_by("-start_date")
        .distinct()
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
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        return self.request.user.public_links.all()

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


@api_view(["DELETE"])
def delete_my_link(request, pk: int):
    """DELETE /api/v1/users/me/links/<pk>/."""
    link = get_object_or_404(ProfileLink, pk=pk, user=request.user)
    link.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
def create_review(request, host_id: int):
    """POST /api/v1/hosts/<host_id>/reviews/ — a participant reviews the host.

    Multipart body: rating (1-5), comment, is_anonymous, optional trek slug,
    up to 3 images (<= 5 MB each).
    """
    host = get_object_or_404(User, pk=host_id, is_active=True)
    caller = request.user

    if caller.pk == host.pk:
        raise exceptions.ValidationError("You can't review yourself.")
    if not _can_review(caller, host):
        raise exceptions.PermissionDenied("Only participants of this host's treks can review.")

    try:
        rating = int(request.data.get("rating", "0"))
    except (TypeError, ValueError):
        raise exceptions.ValidationError({"rating": "Rating must be 1-5."}) from None
    if not 1 <= rating <= 5:
        raise exceptions.ValidationError({"rating": "Rating must be 1-5."})

    trek_slug = (request.data.get("trek") or "").strip()
    trek = Trek.objects.filter(slug=trek_slug).first() if trek_slug else None

    review, created = HostReview.objects.update_or_create(
        host=host,
        author=caller,
        defaults={
            "rating": rating,
            "comment": (request.data.get("comment") or "").strip(),
            "is_anonymous": str(request.data.get("is_anonymous", "")).lower() in ("true", "1"),
            "trek": trek,
        },
    )
    if not created:
        # Editing an existing review replaces its photos.
        review.images.all().delete()

    images = request.FILES.getlist("images")[:MAX_REVIEW_IMAGES]
    for image in images:
        if image.size > MAX_IMAGE_MB * 1024 * 1024:
            raise exceptions.ValidationError({"images": f"Each image must be under {MAX_IMAGE_MB} MB."})
        HostReviewImage.objects.create(review=review, image=image)

    logger.info("Review for host_id=%s by user_id=%s rating=%s", host.pk, caller.pk, rating)
    # Push: the host earns a star — tell them.
    if created:
        notify(
            [host],
            "new_review",
            title=f"⭐ New {rating}-star review",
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

    try:
        rating = int(request.data.get("rating", "0"))
    except (TypeError, ValueError):
        raise exceptions.ValidationError({"rating": "Rating must be 1-5."}) from None
    if not 1 <= rating <= 5:
        raise exceptions.ValidationError({"rating": "Rating must be 1-5."})

    review, created = HostReview.objects.update_or_create(
        trek=trek,
        author=caller,
        defaults={
            "rating": rating,
            "comment": (request.data.get("comment") or "").strip(),
            "is_anonymous": str(request.data.get("is_anonymous", "")).lower() in ("true", "1"),
        },
    )
    if not created:
        review.images.all().delete()
    for image in request.FILES.getlist("images")[:MAX_REVIEW_IMAGES]:
        if image.size > MAX_IMAGE_MB * 1024 * 1024:
            raise exceptions.ValidationError({"images": f"Each image must be under {MAX_IMAGE_MB} MB."})
        HostReviewImage.objects.create(review=review, image=image)

    logger.info("Trek review for slug=%s by user_id=%s rating=%s", slug, caller.pk, rating)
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
    reply = (request.data.get("reply") or "").strip()
    if not reply:
        raise exceptions.ValidationError({"reply": "Write something first."})
    review.host_reply = reply[:600]
    review.save(update_fields=["host_reply", "updated_at"])
    return Response(HostReviewSerializer(review, context={"request": request}).data)
