"""Trek API: public browse, organizer CRUD, join flows, links, announcements.

Endpoint map (all under /api/v1/):
- GET    /treks/public/              anonymous browse of listed treks
- GET    /treks/public/{slug}/       public preview
- POST   /treks/                     create (any authenticated user)
- GET    /treks/                     treks I organize
- GET    /treks/{slug}/              member detail (members only)
- PATCH  /treks/{slug}/              organizer edit
- DELETE /treks/{slug}/              creator only
- POST   /join/{code}/               join via shared code (auto-join, capped)
- POST   /treks/{slug}/join-requests/ my pending request (listed treks)
- POST   /treks/{slug}/join-requests/{pk}/decide/ organizer approve/reject
- GET    /treks/{slug}/members/      member directory (display identity only)
- CRUD   /treks/{slug}/links/        shared links
- CRUD   /treks/{slug}/announcements/ organizer broadcasts
- GET    /me/treks/                  my memberships (role, upcoming/past)
"""

import logging

from django.db.models import Case, Count, Exists, OuterRef, Prefetch, Value, When
from django.db.models import Q as ModelsQ
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import exceptions, mixins, permissions, status
from rest_framework.decorators import action, api_view, throttle_classes
from rest_framework.generics import ListAPIView, ListCreateAPIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet, ModelViewSet, ReadOnlyModelViewSet

from connections.services import announce_trip, states_for
from core.filters import SafeOrderingFilter, SafeSearchFilter
from core.pagination import StandardPagination
from core.params import parse_bool, parse_int, parse_text
from core.permissions import IsTrekHost, IsTrekMember, _is_member
from core.throttling import SCOPED_THROTTLES
from expenses.services import compute_balances
from notifications.services import notify
from panel.events import record
from panel.models import SiteEvent
from panel.site import require_open

from .filters import PublicTrekFilter
from .inquiry_serializers import TrekInquiryCreateSerializer, TrekInquirySerializer
from .models import (
    Announcement,
    JoinRequest,
    Trek,
    TrekInquiry,
    TrekLink,
    TrekMember,
    TrekRemoval,
    TripHighlight,
    ended_before,
    with_card_stats,
    with_workspace_stats,
)
from .popularity import rank_popular, record_visit
from .requirements import gender_blocked, missing_fields, personal_details
from .serializers import (
    AnnouncementSerializer,
    JoinRequestSerializer,
    MeTrekSerializer,
    TrekDetailSerializer,
    TrekLinkSerializer,
    TrekMemberSerializer,
    TrekPublicSerializer,
    TrekWriteSerializer,
    TripHighlightSerializer,
)
from .services import (
    decide_join_request,
    join_via_code,
    leave_trek,
    remove_member,
    request_join,
    was_removed,
    withdraw_request,
)
from .uploads import UploadThrottleMixin

logger = logging.getLogger(__name__)


def is_host_view(user, view) -> bool:
    """True when ``user`` organizes the trek referenced by ``view``."""
    if user.is_superuser:
        return True
    slug = view.kwargs.get("trek_slug") or view.kwargs.get("slug")
    if not slug:
        return False
    return TrekMember.objects.filter(
        trek__slug=slug, user=user, role=TrekMember.Role.HOST
    ).exists()


def highlight_file_response(highlight: TripHighlight) -> FileResponse:
    """Stream a highlight as an attachment.

    The CDN sends no CORS headers, so the browser cannot save the media from
    its public URL; the SPA fetches it from here instead.
    """
    media = highlight.video or highlight.image
    try:
        handle = media.open("rb")
    except OSError as error:
        raise Http404("File is missing on the server.") from error
    return FileResponse(handle, as_attachment=True, filename=media.name.rsplit("/", 1)[-1])


class PublicTrekViewSet(ReadOnlyModelViewSet):
    """Anonymous browse of publicly listed treks (no membership data)."""

    permission_classes = [permissions.AllowAny]
    lookup_field = "slug"
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter, SafeSearchFilter]
    filterset_class = PublicTrekFilter
    # q= searches title, location, description AND the host's display name.
    search_fields = ("title", "location", "description", "created_by__profile__display_name")
    # sort= whitelist (annotations ordered via their _ann names).
    ordering_fields = (
        "start_date",
        "created_at",
        "title",
        "cost_estimate",
        "member_count_ann",
        "review_count_ann",
        "avg_rating_ann",
        "spots_sort_ann",
    )
    # Default keeps pagination deterministic (no UnorderedObjectListWarning).
    ordering = ("start_date", "id")

    def get_serializer_class(self):
        from .serializers import TrekPublicDetailSerializer

        if self.action == "retrieve":
            return TrekPublicDetailSerializer
        return TrekPublicSerializer

    def retrieve(self, request, *args, **kwargs):
        """Public detail; fire-and-forget view count increment (host analytics)."""
        trek = self.get_object()
        from django.db.models import F

        Trek.objects.filter(pk=trek.pk).update(view_count=F("view_count") + 1)
        record_visit(request, trek, from_search=request.query_params.get("via") == "search")
        serializer = self.get_serializer(trek)
        return Response(serializer.data)

    @action(detail=False, filter_backends=[], permission_classes=[permissions.AllowAny])
    def popular(self, request):
        """GET /treks/public/popular/ — upcoming treks by visits and searches this week."""
        upcoming = self.get_queryset().exclude(ended_before(timezone.localdate()))
        page = self.paginate_queryset(rank_popular(upcoming))
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @action(detail=True, methods=["post"], permission_classes=[permissions.AllowAny])
    def share(self, request, slug=None):
        """POST /treks/public/{slug}/share/ — increment the share counter."""
        from django.db.models import F

        Trek.objects.filter(pk=self.get_object().pk).update(share_count=F("share_count") + 1)
        return Response({"shared": True}, status=status.HTTP_200_OK)

    @action(detail=True, url_path=r"highlights/(?P<highlight_id>\d+)/download")
    def highlight_download(self, request, slug=None, highlight_id=None):
        """GET /treks/public/{slug}/highlights/{id}/download/ — only while highlights are public."""
        trek = self.get_object()
        if not trek.show_highlights:
            raise Http404
        return highlight_file_response(get_object_or_404(trek.highlights, pk=highlight_id))

    def get_queryset(self):
        from django.db.models import F
        from django.db.models.functions import Coalesce

        return (
            with_card_stats(
                Trek.objects.filter(is_listed=True)
                .exclude(status__in=[Trek.Status.DRAFT, Trek.Status.CANCELLED])
                .select_related("created_by", "created_by__profile")
            )
            # Sort key for "most spots left" (NULL max = unlimited → sorts
            # as a huge number so unlimited trips top the list).
            .annotate(spots_sort_ann=Coalesce(F("max_participants"), Value(1000000)) - F("member_count_ann"))
        )


class TrekViewSet(UploadThrottleMixin, ModelViewSet):
    """Host manage + member detail for a single trek."""

    lookup_field = "slug"
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return TrekWriteSerializer
        return TrekDetailSerializer

    def get_queryset(self):
        # Spectacular introspects views as anonymous (in60z pattern).
        if getattr(self, "swagger_fake_view", False):
            return Trek.objects.all()
        if self.action in ("summary", "destroy"):  # no card to draw; summary is polled
            return Trek.objects.all()
        queryset = with_card_stats(Trek.objects.select_related("created_by", "created_by__profile"))
        if self.action == "list":
            # Subquery, not a join: see with_card_stats.
            hosted = TrekMember.objects.filter(user=self.request.user, role=TrekMember.Role.HOST)
            return (
                with_workspace_stats(queryset, self.request.user)
                .filter(pk__in=hosted.values("trek_id"))
                .prefetch_related("links", "highlights")
                .order_by("-created_at", "-id")
            )
        return queryset

    def retrieve(self, request, *args, **kwargs):
        trek = self.get_object()
        is_member = trek.members.filter(user=request.user).exists()
        if not (request.user.is_superuser or is_member):
            # Slugs are not secret; non-members get the same answer whether
            # the trek exists or not unless it is publicly listed.
            raise exceptions.NotFound("Trek not found.")
        serializer = self.get_serializer(trek)
        return Response(serializer.data)

    def update(self, request, *args, **kwargs):
        """Host edits (PUT/PATCH); responds with the detail payload.

        The default mixin would answer with the write serializer (no
        ``cover_image_url``), which made uploads look broken to the FE.
        """
        if not is_host_view(request.user, self):
            raise exceptions.PermissionDenied("Only trek hosts can edit this trek.")
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        before_status = instance.status
        was_public = instance.is_public
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        if instance.is_public and not was_public:
            announce_trip(instance)
        # Push: a status change (confirmed / cancelled / …) reaches everyone.
        if "status" in request.data and instance.status != before_status:
            participants = [
                membership.user
                for membership in instance.members.select_related("user").filter(role=TrekMember.Role.PARTICIPANT)
            ]
            notify(
                participants,
                "trip_update",
                title=f"⚠️ {instance.title} is now {instance.get_status_display()}",
                body="The status of a trip you're in changed — open it for details.",
                url=f"/trek/{instance.slug}",
                trek_title=instance.title,
            )
        detail = TrekDetailSerializer(instance, context=self.get_serializer_context())
        return Response(detail.data)

    def destroy(self, request, *args, **kwargs):
        trek = self.get_object()
        if not (request.user.is_superuser or trek.created_by_id == request.user.pk):
            raise exceptions.PermissionDenied("Only the trek creator can delete it.")
        if trek.status == Trek.Status.CONFIRMED:
            raise exceptions.ValidationError(
                {"status": "A confirmed trip cannot be deleted. Set it back to Planning (or Cancelled) first."}
            )
        # Deleting the trip deletes its ledger, and with it who owes whom.
        if any(row["net"] for row in compute_balances(trek)):
            raise exceptions.ValidationError(
                "People still owe each other money on this trip. Settle every balance before deleting it."
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["get"])
    def summary(self, request, **kwargs):
        """GET /treks/{slug}/summary/ — lightweight counters for tab badges.

        Members get unread chat messages; hosts also get open join requests.
        """
        trek = self.get_object()
        if not (request.user.is_superuser or _is_member(request.user, trek.slug)):
            raise exceptions.PermissionDenied("You are not a participant of this trek.")
        from interactions.models import DirectMessage, Poll

        unread = DirectMessage.objects.filter(
            trek=trek, recipient=request.user, read_at__isnull=True
        ).count()
        # Past the deadline counts as closed (Poll.is_effectively_closed).
        open_polls = Poll.objects.filter(trek=trek, closed=False).filter(
            ModelsQ(closes_at__isnull=True) | ModelsQ(closes_at__gt=timezone.now())
        )
        newest_poll = open_polls.order_by("-created_at").first()
        data = {
            "unread_messages": unread,
            "open_polls": open_polls.count(),
            "newest_poll_at": newest_poll.created_at if newest_poll else None,
        }
        if is_host_view(request.user, self):
            data["pending_requests"] = trek.join_requests.filter(
                status__in=["PENDING", "WAITLISTED"]
            ).count()
        return Response(data)

    def perform_create(self, serializer):
        trek = serializer.save()
        logger.info("Trek id=%s created by user_id=%s", trek.pk, self.request.user.pk)
        record(self.request, SiteEvent.Kind.TRIP, trek=trek)
        announce_trip(trek)

    def create(self, request, *args, **kwargs):
        """Create returns the *detail* payload (write serializer has no slug)."""
        require_open("trips", request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        trek = serializer.instance
        detail = TrekDetailSerializer(trek, context={"request": request})
        return Response(detail.data, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@throttle_classes(SCOPED_THROTTLES)
def join_via_code_view(request, code: str):
    """POST /api/v1/join/{code}/ {share_health_info?, share_personal_info?}."""
    require_open("joins", request.user)
    trek, joined_now = join_via_code(
        request.user,
        code,
        share_health_info=parse_bool(request.data.get("share_health_info", False), "share_health_info"),
        share_personal_info=parse_bool(request.data.get("share_personal_info", False), "share_personal_info"),
    )
    if joined_now:
        record(request, SiteEvent.Kind.JOIN, trek=trek)
    return Response(
        {
            "trek": TrekDetailSerializer(trek, context={"request": request}).data,
            "joined": joined_now,
            "redirect": f"/treks/{trek.slug}/",
        },
        status=status.HTTP_201_CREATED if joined_now else status.HTTP_200_OK,
    )


# DRF reads the scope off the view class; codes must not be guessable at speed.
join_via_code_view.cls.throttle_scope = "join"


@api_view(["GET"])
@throttle_classes(SCOPED_THROTTLES)
def join_requirements_view(request):
    """GET /api/v1/join-requirements/?code=… or ?trek=slug

    What the host requires and which of my profile fields are still empty.
    """
    code = parse_text(request.query_params.get("code"), "code", 12).strip().upper()
    if code:
        trek = get_object_or_404(Trek, join_code=code)
    else:
        trek = get_object_or_404(
            Trek.objects.filter(is_listed=True).exclude(
                status__in=[Trek.Status.DRAFT, Trek.Status.CANCELLED]
            ),
            slug=parse_text(request.query_params.get("trek"), "trek", 180),
        )
    return Response(
        {
            "trek_title": trek.title,
            "host_name": trek.created_by.display_name,
            "already_member": trek.members.filter(user=request.user)
            .exclude(role=TrekMember.Role.LEFT)
            .exists(),
            "require_health_info": trek.require_health_info,
            "require_personal_info": trek.require_personal_info,
            "missing": missing_fields(trek, request.user),
            "gender_policy": trek.gender_policy,
            "gender_blocked": gender_blocked(trek, request.user),
            "removed": was_removed(trek, request.user),
            "request_open": trek.join_requests.filter(
                user=request.user, status__in=[JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED]
            ).exists(),
        }
    )


join_requirements_view.cls.throttle_scope = "join_check"
# A read, but one that tells whether a join code exists.
join_requirements_view.cls.throttle_safe_methods = True


class MyJoinRequestView(ListCreateAPIView):
    """GET my join requests / POST a join request for a listed trek."""

    serializer_class = JoinRequestSerializer
    throttle_classes = SCOPED_THROTTLES
    throttle_scope = "join"

    def get_queryset(self):
        return (
            JoinRequest.objects.filter(user=self.request.user)
            .select_related("trek", "user", "user__profile")
            .order_by("-created_at")
        )

    def create(self, request, *args, **kwargs):
        # Withdraw: cancel my own PENDING/WAITLISTED request.
        if "withdraw" in request.data:
            pk = parse_int(request.data.get("withdraw"), "withdraw")
            request_obj = get_object_or_404(
                JoinRequest, pk=pk, user=request.user,
                status__in=[JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED],
            )
            if not withdraw_request(request.user, request_obj.pk):
                raise exceptions.ValidationError("A host just decided this request. Reload to see their answer.")
            request_obj.refresh_from_db()
            logger.info("Join request withdrawn id=%s by user_id=%s", request_obj.pk, request.user.pk)
            return Response(JoinRequestSerializer(request_obj, context={"request": request}).data)

        require_open("joins", request.user)
        slug = parse_text(request.data.get("trek"), "trek", 180)
        message = parse_text(request.data.get("message"), "message", 2000)
        share_health_info = parse_bool(request.data.get("share_health_info", False), "share_health_info")
        # The join code opens a private trek for someone who was removed from it.
        code = parse_text(request.data.get("code"), "code", 12).strip().upper()
        if code:
            trek = get_object_or_404(Trek, join_code=code)
        else:
            trek = get_object_or_404(
                Trek.objects.filter(is_listed=True).exclude(
                    status__in=[Trek.Status.DRAFT, Trek.Status.CANCELLED]
                ),
                slug=slug,
            )
        request_obj = request_join(
            request.user,
            trek,
            message,
            share_health_info=share_health_info,
            share_personal_info=parse_bool(
                request.data.get("share_personal_info", False), "share_personal_info"
            ),
            via_code=bool(code),
        )
        record(request, SiteEvent.Kind.JOIN, trek=trek)
        # Push: let every host of this trip know someone new wants in.
        hosts = [membership.user for membership in trek.members.select_related("user").filter(role=TrekMember.Role.HOST)]
        notify(
            hosts,
            "join_request",
            title=f"New join request — {trek.title}",
            body=f"{request.user.display_name}: {message.strip()[:100] or 'wants to join.'}",
            url=f"/organize/{trek.slug}?tab=requests",
            trek_title=trek.title,
        )
        return Response(
            JoinRequestSerializer(request_obj, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class HostJoinRequestViewSet(ReadOnlyModelViewSet):
    """Host view of a trek's join requests + decide action."""

    serializer_class = JoinRequestSerializer
    permission_classes = [permissions.IsAuthenticated, IsTrekHost]

    def get_queryset(self):
        return (
            JoinRequest.objects.filter(trek__slug=self.kwargs["trek_slug"])
            .select_related("trek", "user", "user__profile")
            .annotate(
                was_removed=Exists(TrekRemoval.objects.filter(trek=OuterRef("trek"), user=OuterRef("user")))
            )
            # What needs a decision first.
            .order_by(
                Case(
                    When(status=JoinRequest.Status.PENDING, then=Value(0)),
                    When(status=JoinRequest.Status.WAITLISTED, then=Value(1)),
                    default=Value(2),
                ),
                "-created_at",
                "-id",
            )
        )

    @action(detail=True, methods=["post"])
    def decide(self, request, *args, **kwargs):
        """POST {action: "approve" | "reject", note?: str} → JoinRequest."""
        join_request = self.get_object()
        action = str(request.data.get("action") or "").strip().lower()
        if action not in ("approve", "reject"):
            raise exceptions.ValidationError({"action": "Must be 'approve' or 'reject'."})
        note = parse_text(request.data.get("note"), "note", 240)
        join_request = decide_join_request(join_request, approve=(action == "approve"), note=note)
        return Response(JoinRequestSerializer(join_request, context={"request": request}).data)


class TrekMemberViewSet(ReadOnlyModelViewSet):
    """Member directory; hosts manage (kick, hold, promote to host)."""

    serializer_class = TrekMemberSerializer
    throttle_classes = SCOPED_THROTTLES
    throttle_scope = "write"
    permission_classes = [permissions.IsAuthenticated, IsTrekMember]
    pagination_class = StandardPagination
    # The URL carries the user id (/members/{user_pk}/…), not the membership pk.
    lookup_field = "user__pk"
    lookup_url_kwarg = "pk"

    def get_permissions(self):
        if self.action == "leave":  # also for people on hold; the action checks the rest
            return [permissions.IsAuthenticated()]
        return super().get_permissions()

    def get_queryset(self):
        queryset = TrekMember.objects.filter(trek__slug=self.kwargs["trek_slug"]).select_related(
            "user", "user__profile", "trek"
        )
        if self.action == "list":
            # The crew list; hosts can ask for the history with ?include_left=true.
            wants_left = self.request.query_params.get("include_left", "").lower() in ("true", "1")
            if not (wants_left and is_host_view(self.request.user, self)):
                queryset = queryset.exclude(role=TrekMember.Role.LEFT)
        return queryset

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        context = {
            **self.get_serializer_context(),
            "connections": states_for(request.user, [membership.user for membership in page]),
        }
        return self.get_paginated_response(TrekMemberSerializer(page, many=True, context=context).data)

    def destroy(self, request, *args, **kwargs):
        """DELETE — host removes a participant; creator/superuser may remove co-hosts too."""
        membership = self.get_object()
        trek = membership.trek
        is_creator_or_admin = request.user.is_superuser or trek.created_by_id == request.user.pk
        if not is_host_view(request.user, self):
            raise exceptions.PermissionDenied("Only hosts can remove participants.")
        if membership.user_id == trek.created_by_id:
            raise exceptions.ValidationError("Cannot remove the trip creator.")
        if membership.role == TrekMember.Role.HOST and not is_creator_or_admin:
            raise exceptions.PermissionDenied("Only the trip creator can remove a co-host.")
        remove_member(membership, removed_by=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def promote(self, request, **kwargs):
        """POST — host promotes a participant to co-host."""
        membership = self.get_object()
        if not is_host_view(request.user, self):
            raise exceptions.PermissionDenied("Only hosts can promote.")
        if membership.user_id == membership.trek.created_by_id:
            raise exceptions.ValidationError("The creator is already a host.")
        if membership.role == TrekMember.Role.HELD:
            raise exceptions.ValidationError("Activate this member first.")
        if membership.role != TrekMember.Role.PARTICIPANT:
            raise exceptions.ValidationError("Only participants can be promoted.")
        membership.role = TrekMember.Role.HOST
        membership.save(update_fields=["role"])
        logger.info("User id=%s promoted to HOST on trek id=%s", membership.user_id, membership.trek_id)
        # Push: the promoted co-host learns instantly.
        notify(
            [membership.user],
            "promoted_to_host",
            title=f"⭐ You're now a co-host on {membership.trek.title}",
            body=f"{request.user.display_name} promoted you to co-host.",
            url=f"/organize/{membership.trek.slug}",
            trek_title=membership.trek.title,
        )
        return Response(TrekMemberSerializer(membership).data)

    @action(detail=False, methods=["post"], url_path="leave")
    def leave(self, request, **kwargs):
        """POST /treks/{slug}/members/leave/ — anyone but the creator leaves voluntarily.

        The membership is kept as LEFT (history for the host), an optional
        reason goes host-only, and every host gets a chat message + push.
        """
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        membership = TrekMember.objects.filter(trek=trek, user=request.user).first()
        if trek.created_by_id == request.user.pk:
            raise exceptions.ValidationError(
                "The trip creator cannot leave their own trip — cancel or delete it instead."
            )
        if not membership or membership.role == TrekMember.Role.LEFT:
            raise exceptions.PermissionDenied("You are not a participant on this trip.")

        reason = parse_text(request.data.get("reason"), "reason", 400)
        carried = leave_trek(membership, reason)
        gear = ""
        if carried:
            extra = f" and {len(carried) - 5} more" if len(carried) > 5 else ""
            gear = f"Needs a new carrier: {', '.join(name[:60] for name in carried[:5])}{extra}."
        # Notify every host via DM + push so it shows in the chat.
        hosts = [m.user for m in trek.members.select_related("user").filter(role=TrekMember.Role.HOST)]
        from interactions.models import DirectMessage

        for host in hosts:
            DirectMessage.objects.create(
                trek=trek,
                sender=request.user,
                recipient=host,
                body=f"↩ {request.user.display_name} left the trip" + (f" — {reason[:200]}" if reason else "")
                + (f"\n🎒 {gear}" if gear else ""),
            )
        notify(
            hosts,
            "member_left",
            title=f"{request.user.display_name} left {trek.title}",
            body=" ".join(
                filter(None, [reason[:160] or "They left the trip voluntarily. See the chat for details.", gear])
            ),
            url=f"/trek/{trek.slug}/members",
            trek_title=trek.title,
        )
        return Response({"message": "You have left the trip.", "reason": reason}, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"])
    def demote(self, request, **kwargs):
        """POST — creator demotes a co-host back to participant."""
        membership = self.get_object()
        trek = membership.trek
        if not (request.user.is_superuser or trek.created_by_id == request.user.pk):
            raise exceptions.PermissionDenied("Only the creator can demote a co-host.")
        if membership.user_id == trek.created_by_id:
            raise exceptions.ValidationError("Cannot demote the creator.")
        if membership.role != TrekMember.Role.HOST:
            raise exceptions.ValidationError("Only co-hosts can be demoted.")
        membership.role = TrekMember.Role.PARTICIPANT
        membership.save(update_fields=["role"])
        return Response(TrekMemberSerializer(membership).data)

    @action(detail=True, methods=["get"], permission_classes=[permissions.IsAuthenticated, IsTrekMember])
    def health(self, request, **kwargs):
        """GET /treks/{slug}/members/{user_pk}/health/ — hosts only.

        Returns what a participant agreed to share at join time: personal
        details, fitness + medical details, or both. ``consented`` covers the
        medical half, whose fields are absent without it. Neither → 403.
        """
        membership = self.get_object()
        trek = membership.trek
        if not (
            request.user.is_superuser
            or trek.members.filter(user=request.user, role=TrekMember.Role.HOST).exists()
        ):
            raise exceptions.PermissionDenied("Only hosts can view safety details.")
        agreed = trek.join_requests.filter(user=membership.user, status=JoinRequest.Status.APPROVED)
        if membership.role == TrekMember.Role.LEFT:
            agreed = agreed.none()
        health_ok = agreed.filter(share_health_info=True).exists()
        personal_ok = agreed.filter(share_personal_info=True).exists()
        if not (health_ok or personal_ok):
            raise exceptions.PermissionDenied(
                "This participant did not opt in to sharing their fitness & medical details."
            )
        profile = membership.user.profile
        shared = {
            "user_id": membership.user_id,
            "display_name": membership.user.display_name,
            "consented": health_ok,
            "personal": personal_details(membership.user) if personal_ok else None,
        }
        if not health_ok:
            return Response(shared)
        return Response(
            {
                **shared,
                "trekking_experience": profile.trekking_experience,
                "fitness_ratings": profile.fitness_ratings,
                "height_cm": profile.height_cm,
                "weight_kg": profile.weight_kg,
                "blood_group": profile.blood_group,
                "allergies": profile.allergies,
                "medications": profile.medications,
                "medical_notes": profile.medical_notes,
                "phone": profile.phone,
                "emergency_contact": profile.emergency_contact,
            }
        )

    @action(detail=True, methods=["post"])
    def hold(self, request, **kwargs):
        """POST — host puts a confirmed participant on hold (loses workspace access)."""
        membership = self.get_object()
        if not is_host_view(request.user, self):
            raise exceptions.PermissionDenied("Only hosts can hold participants.")
        if membership.role != TrekMember.Role.PARTICIPANT:
            raise exceptions.ValidationError("Only participants can be put on hold.")
        membership.role = TrekMember.Role.HELD
        membership.save(update_fields=["role"])
        logger.info("User id=%s put on HOLD on trek id=%s", membership.user_id, membership.trek_id)
        # Push: the held member learns what happened.
        notify(
            [membership.user],
            "member_held",
            title=f"⏸ You're on hold on {membership.trek.title}",
            body=f"{request.user.display_name} put you on hold. You'll regain access when they reactivate you.",
            url="/dashboard",
            trek_title=membership.trek.title,
        )
        return Response(TrekMemberSerializer(membership).data)

    @action(detail=True, methods=["post"])
    def activate(self, request, **kwargs):
        """POST — host lifts the hold, restoring full participant access."""
        membership = self.get_object()
        if not is_host_view(request.user, self):
            raise exceptions.PermissionDenied("Only hosts can activate participants.")
        if membership.role != TrekMember.Role.HELD:
            raise exceptions.ValidationError("This member is not on hold.")
        membership.role = TrekMember.Role.PARTICIPANT
        membership.save(update_fields=["role"])
        # Push: welcome back.
        notify(
            [membership.user],
            "member_activated",
            title=f"✅ You're back on {membership.trek.title}",
            body=f"{request.user.display_name} reactivated your access.",
            url=f"/trek/{membership.trek.slug}",
            trek_title=membership.trek.title,
        )
        return Response(TrekMemberSerializer(membership).data)


class TrekLinkViewSet(ModelViewSet):
    """Shared links: members read, hosts manage."""

    serializer_class = TrekLinkSerializer

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def get_queryset(self):
        return TrekLink.objects.filter(trek__slug=self.kwargs["trek_slug"]).order_by("kind", "created_at")

    def perform_create(self, serializer):
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        serializer.save(trek=trek)
        # Push: participants learn about the new shared link.
        participants = [
            m.user for m in trek.members.select_related("user").filter(role=TrekMember.Role.PARTICIPANT)
        ]
        notify(
            participants,
            "new_link",
            title=f"🔗 New link: {serializer.instance.label or serializer.instance.kind}",
            body=f"{self.request.user.display_name} added a shared link on {trek.title}.",
            url=f"/trek/{trek.slug}",
            trek_title=trek.title,
        )


class TripHighlightViewSet(UploadThrottleMixin, ModelViewSet):
    """Trip highlights: members read (and can download the files);
    hosts manage. Up to 7 images (50 MB) + 3 videos (100 MB) per trip."""

    serializer_class = TripHighlightSerializer
    parser_classes = [MultiPartParser, FormParser]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "download"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def get_queryset(self):
        return TripHighlight.objects.filter(trek__slug=self.kwargs["trek_slug"])

    @action(detail=True)
    def download(self, request, **kwargs):
        """Members save a highlight, whatever the public toggle says."""
        return highlight_file_response(self.get_object())

    def _validate_media(self, data) -> None:
        image = data.get("image")
        video = data.get("video")
        if image is not None and image.size > TripHighlight.MAX_IMAGE_BYTES:
            raise exceptions.ValidationError(
                {"image": f"Image is too large ({image.size // (1024 * 1024)} MB) — the cap is 50 MB."}
            )
        if video is not None and video.size > TripHighlight.MAX_VIDEO_BYTES:
            raise exceptions.ValidationError(
                {"video": f"Video is too large ({video.size // (1024 * 1024)} MB) — the cap is 100 MB."}
            )

    def perform_create(self, serializer):
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        images = trek.highlights.exclude(image="").count()
        is_video = "video" in serializer.validated_data and serializer.validated_data.get("video")
        if is_video:
            videos = trek.highlights.exclude(video="").count()
            if videos >= TripHighlight.MAX_VIDEO_COUNT:
                raise exceptions.ValidationError(
                    {"video": f"Maximum {TripHighlight.MAX_VIDEO_COUNT} highlight videos per trip."}
                )
        elif images >= TripHighlight.MAX_COUNT:
            raise exceptions.ValidationError(
                {"image": f"Maximum {TripHighlight.MAX_COUNT} highlight images per trip."}
            )
        self._validate_media(serializer.validated_data)
        serializer.save(trek=trek, created_by=self.request.user)

    def perform_update(self, serializer):
        self._validate_media(serializer.validated_data)
        serializer.save()


class TrekInquiryViewSet(
    mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, GenericViewSet
):
    """Pre-join questions to the host.

    - POST: any logged-in non-member asks a question (3-600 chars).
    - GET: hosts see every inquiry for their trek; inquirers see their own.
    - PATCH /{pk}/reply/ {host_reply}: hosts reply (the inquirer sees it on
      the trek page and in their My requests area).

    Questions cannot be edited or deleted: a host must not be able to rewrite
    what the inquirer asked.
    """

    serializer_class = TrekInquirySerializer
    pagination_class = StandardPagination
    filter_backends = [SafeOrderingFilter]
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    def get_serializer_class(self):
        if self.action == "create":
            return TrekInquiryCreateSerializer
        return TrekInquirySerializer

    def get_permissions(self):
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        qs = TrekInquiry.objects.filter(trek=trek).select_related("sender", "sender__profile", "replied_by")
        is_host = TrekMember.objects.filter(
            trek=trek, user=self.request.user, role=TrekMember.Role.HOST
        ).exists()
        if is_host or self.request.user.is_superuser:
            return qs
        return qs.filter(sender=self.request.user)

    def perform_create(self, serializer):
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        if (
            TrekMember.objects.filter(trek=trek, user=self.request.user)
            .exclude(role=TrekMember.Role.LEFT)
            .exists()
        ):
            raise exceptions.ValidationError("You already joined this trip — use the chat tab to message the host.")
        if not trek.is_listed or trek.status in (Trek.Status.DRAFT, Trek.Status.CANCELLED):
            raise exceptions.NotFound("Trek not found.")
        if TrekInquiry.objects.filter(trek=trek, sender=self.request.user, host_reply="").exists():
            raise exceptions.ValidationError("You already have an open question with this host — wait for their reply.")
        inquiry = serializer.save(trek=trek, sender=self.request.user)
        # Push: the host learns about the question instantly.
        hosts = [m.user for m in trek.members.select_related("user").filter(role=TrekMember.Role.HOST)]
        notify(
            hosts,
            "host_question",
            title=f"❓ {self.request.user.display_name} asks",
            body=inquiry.body[:160],
            url=f"/organize/{trek.slug}?tab=requests",
            trek_title=trek.title,
        )

    @action(detail=True, methods=["patch"])
    def reply(self, request, **kwargs):
        """Host replies to an inquiry."""
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        is_host = TrekMember.objects.filter(
            trek=trek, user=request.user, role=TrekMember.Role.HOST
        ).exists()
        if not is_host and not request.user.is_superuser:
            raise exceptions.PermissionDenied("Only the host can reply to inquiries.")
        inquiry = self.get_object()
        reply_text = parse_text(request.data.get("host_reply"), "host_reply", 600)
        if not reply_text:
            raise exceptions.ValidationError({"host_reply": "Write a reply (up to 600 characters)."})

        inquiry.host_reply = reply_text
        inquiry.replied_by = request.user
        inquiry.replied_at = timezone.now()
        inquiry.save(update_fields=["host_reply", "replied_by", "replied_at"])
        # Push: the inquirer gets the answer.
        notify(
            [inquiry.sender],
            "reply_on_my_question",
            title=f"↩ {request.user.display_name} replied",
            body=reply_text[:160],
            url=f"/treks/{trek.slug}",
            trek_title=trek.title,
        )
        return Response(TrekInquirySerializer(inquiry).data)


class AnnouncementViewSet(ModelViewSet):
    """Announcements: members read, hosts create/remove."""

    serializer_class = AnnouncementSerializer
    throttle_classes = SCOPED_THROTTLES
    throttle_scope = "write"
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, SafeOrderingFilter]
    ordering_fields = ("created_at",)

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [permissions.IsAuthenticated(), IsTrekMember()]
        return [permissions.IsAuthenticated(), IsTrekHost()]

    def get_queryset(self):
        return Announcement.objects.filter(trek__slug=self.kwargs["trek_slug"]).select_related(
            "author", "author__profile"
        )

    def perform_create(self, serializer):
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        serializer.save(trek=trek, author=self.request.user)
        # Push: participants hear the broadcast instantly.
        participants = [
            membership.user
            for membership in trek.members.select_related("user").filter(role=TrekMember.Role.PARTICIPANT)
        ]
        notify(
            participants,
            "announcement",
            title=f"📢 {trek.title}",
            body=serializer.instance.body[:160] if serializer.instance else "New announcement from your host.",
            url=f"/trek/{trek.slug}",
            trek_title=trek.title,
        )


class MeTreksView(ListAPIView):
    """GET /api/v1/me/treks/?role=host|participant&state=upcoming|past."""

    serializer_class = MeTrekSerializer

    def get_queryset(self):
        from .models import JoinRequest

        queryset = (
            TrekMember.objects.filter(user=self.request.user)
            # HELD/LEFT members lose workspace access (IsTrekMember) — the
            # dashboard must not tease them with a trip they cannot open.
            .exclude(role__in=[TrekMember.Role.HELD, TrekMember.Role.LEFT])
            .prefetch_related(
                Prefetch(
                    "trek",
                    queryset=with_card_stats(Trek.objects.select_related("created_by", "created_by__profile")),
                )
            )
            .annotate(
                # Open join requests for this trek (pending + waitlisted), so
                # hosts see a badge on their dashboards.
                open_requests=Count(
                    "trek__join_requests",
                    distinct=True,
                    filter=ModelsQ(trek__join_requests__status__in=[JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED]),
                ),
            )
            .order_by("trek__start_date", "id")
        )
        role = self.request.query_params.get("role", "").strip().upper()
        if role in ("HOST", "PARTICIPANT"):
            queryset = queryset.filter(role=role)
        state = self.request.query_params.get("state", "").strip().lower()
        active = ModelsQ(trek__status__in=["PLANNING", "CONFIRMED", "ONGOING"])
        # The status can lag behind: complete_ended_trips waits two days.
        ended = ended_before(timezone.localdate(), "trek__")
        if state == "upcoming":
            queryset = queryset.filter(active).exclude(ended)
        elif state == "past":
            queryset = queryset.filter(
                ModelsQ(trek__status__in=["COMPLETED", "CANCELLED"]) | (active & ended)
            )
        return queryset
