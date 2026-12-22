"""Interaction API: polls, host↔member direct chat, emoji reactions.

All endpoints are nested under /api/v1/treks/{trek_slug}/… and require
membership. Polls are WhatsApp-style (any member creates, everyone votes);
chat threads are strictly 1:1 between a member and a host.
"""

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import exceptions, permissions, status
from rest_framework.decorators import action, api_view
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from core.permissions import IsTrekMember
from core.throttling import RedisScopedRateThrottle
from notifications.services import notify
from qa.models import Reply
from treks.models import Trek, TrekMember

from .models import DirectMessage, Poll, PollOption, PollVote, Reaction
from .serializers import (
    ConversationSerializer,
    DirectMessageSerializer,
    PollCreateSerializer,
    PollSerializer,
    ReactionSerializer,
    VoteSerializer,
)


def _member(user, trek_slug: str) -> TrekMember:
    """Active membership row, or 403. HELD and LEFT members lose workspace
    access (mirrors ``core.permissions.IsTrekMember``)."""
    membership = (
        TrekMember.objects.filter(trek__slug=trek_slug, user=user)
        .exclude(role__in=[TrekMember.Role.HELD, TrekMember.Role.LEFT])
        .first()
    )
    if membership is None and not user.is_superuser:
        raise exceptions.PermissionDenied("You are not a participant of this trek.")
    return membership


def _is_host(user, trek_slug: str) -> bool:
    return user.is_superuser or TrekMember.objects.filter(
        trek__slug=trek_slug, user=user, role=TrekMember.Role.HOST
    ).exists()


class PollViewSet(ModelViewSet):
    """Polls on a trek: any member can create; creator/hosts can close or delete."""

    throttle_classes = [RedisScopedRateThrottle]
    throttle_scope = "write"
    permission_classes = [permissions.IsAuthenticated, IsTrekMember]
    serializer_class = PollSerializer

    def get_queryset(self):
        return (
            Poll.objects.filter(trek__slug=self.kwargs["trek_slug"])
            .select_related("created_by", "created_by__profile")
            .prefetch_related("options__votes__user__profile")
        )

    def create(self, request, **kwargs):
        serializer = PollCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        trek = get_object_or_404(Trek, slug=self.kwargs["trek_slug"])
        _member(request.user, trek.slug)
        with transaction.atomic():
            poll = Poll.objects.create(
                trek=trek,
                created_by=request.user,
                question=serializer.validated_data["question"].strip(),
                allow_multiple=serializer.validated_data["allow_multiple"],
                is_anonymous=serializer.validated_data["is_anonymous"],
                closes_at=serializer.validated_data.get("closes_at"),
            )
            for order, text in enumerate(serializer.validated_data["options"]):
                PollOption.objects.create(poll=poll, text=text, sort_order=order)
        # Push: everyone else in the crew gets to vote.
        others = [
            membership.user
            for membership in trek.members.select_related("user").exclude(user=request.user)
        ]
        notify(
            others,
            "new_poll",
            title=f"🗳 New poll — {trek.title}",
            body=poll.question[:160],
            url=f"/trek/{trek.slug}/polls",
            trek_title=trek.title,
        )
        return Response(
            PollSerializer(poll, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        poll = self.get_object()
        if not (request.user.is_superuser or poll.created_by_id == request.user.pk or _is_host(request.user, poll.trek.slug)):
            raise exceptions.PermissionDenied("Only the creator or a host can delete this poll.")
        poll.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def vote(self, request, **kwargs):
        """POST {option_ids: [..]} — replaces my votes on this poll."""
        poll = self.get_object()
        _member(request.user, poll.trek.slug)
        if poll.is_effectively_closed:
            raise exceptions.ValidationError({"closed": "This poll is closed."})
        serializer = VoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        option_ids = serializer.validated_data["option_ids"]
        if not poll.allow_multiple and len(option_ids) > 1:
            raise exceptions.ValidationError({"option_ids": "This poll allows one choice only."})
        options = PollOption.objects.filter(poll=poll, id__in=option_ids)
        if options.count() != len(set(option_ids)):
            raise exceptions.ValidationError({"option_ids": "Unknown option in the vote."})
        PollVote.objects.filter(poll=poll, user=request.user).delete()
        for option in options:
            PollVote.objects.create(poll=poll, option=option, user=request.user)
        return Response(PollSerializer(poll, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def close(self, request, **kwargs):
        poll = self.get_object()
        if not (request.user.is_superuser or poll.created_by_id == request.user.pk or _is_host(request.user, poll.trek.slug)):
            raise exceptions.PermissionDenied("Only the creator or a host can close this poll.")
        poll.closed = True
        poll.closes_at = None
        poll.save(update_fields=["closed", "closes_at"])
        return Response(PollSerializer(poll, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def reopen(self, request, **kwargs):
        """POST — creator/hosts reopen a closed poll (clears any deadline)."""
        poll = self.get_object()
        if not (request.user.is_superuser or poll.created_by_id == request.user.pk or _is_host(request.user, poll.trek.slug)):
            raise exceptions.PermissionDenied("Only the creator or a host can reopen this poll.")
        poll.closed = False
        poll.closes_at = None
        poll.save(update_fields=["closed", "closes_at"])
        return Response(PollSerializer(poll, context={"request": request}).data)


@extend_schema(operation_id="trek_chat_conversations")
@api_view(["GET"])
def conversations_view(request, trek_slug: str):
    """GET /treks/{slug}/chat/ — my chat partners + unread counts.

    Members talk to hosts; hosts see one thread per member.
    """
    trek = get_object_or_404(Trek, slug=trek_slug)
    membership = _member(request.user, trek.slug)
    is_host = bool(membership and membership.role == TrekMember.Role.HOST) or request.user.is_superuser

    if is_host:
        partners = (
            TrekMember.objects.filter(trek=trek, role=TrekMember.Role.PARTICIPANT)
            .exclude(user=request.user)
            .select_related("user", "user__profile")
        )
    else:
        partners = (
            TrekMember.objects.filter(trek=trek, role=TrekMember.Role.HOST)
            .select_related("user", "user__profile")
        )

    rows = []
    for partner in partners:
        unread = DirectMessage.objects.filter(
            trek=trek, sender=partner.user, recipient=request.user, read_at__isnull=True
        ).count()
        last = (
            DirectMessage.objects.filter(trek=trek)
            .filter(Q(sender=partner.user, recipient=request.user) | Q(sender=request.user, recipient=partner.user))
            .order_by("-created_at")
            .first()
        )
        rows.append(
            {
                "user": partner.user,
                "unread": unread,
                "last_message": (last.body[:80] if last else ""),
                "last_message_from": (last.sender.display_name.split(" ")[0] if last else ""),
                "last_message_at": (last.created_at if last else None),
            }
        )
    rows.sort(key=lambda row: row["last_message_at"] or timezone.now() - timezone.timedelta(days=365), reverse=True)
    return Response({"items": ConversationSerializer(rows, many=True).data})


@extend_schema(operation_id="trek_chat_thread")
@api_view(["GET", "POST"])
def thread_view(request, trek_slug: str, user_pk: int):
    """GET my thread with a member/host (marks their messages read);
    POST {body} sends them a private message.
    POST {unsend: true, id: N} unsends my own message (any thread)."""
    trek = get_object_or_404(Trek, slug=trek_slug)
    _member(request.user, trek.slug)

    # Unsend must resolve BEFORE the partner lookup — it targets a message,
    # not a thread partner (user_pk can be 0 for unsend calls).
    if request.method == "POST" and str(request.data.get("unsend", "")).lower() in ("true", "1"):
        message = get_object_or_404(
            DirectMessage, trek=trek, pk=int(request.data.get("id", 0)), sender=request.user
        )
        from django.utils import timezone as tz

        message.deleted_at = tz.now()
        message.save(update_fields=["deleted_at"])
        return Response(DirectMessageSerializer(message, context={"request": request}).data)

    partner_membership = get_object_or_404(
        TrekMember.objects.select_related("user", "user__profile"), trek=trek, user_id=user_pk
    )
    me_is_host = _is_host(request.user, trek.slug) and TrekMember.objects.filter(
        trek=trek, user=request.user, role=TrekMember.Role.HOST
    ).exists()
    partner_is_host = partner_membership.role == TrekMember.Role.HOST
    # Threads only exist member↔host: a member cannot DM another member.
    if not (request.user.is_superuser or me_is_host or partner_is_host):
        raise exceptions.PermissionDenied("Direct chat is between a participant and a host only.")

    if request.method == "POST":
        body = str(request.data.get("body", "")).strip()
        if not body or len(body) > 1000:
            raise exceptions.ValidationError({"body": "Write something (up to 1000 characters)."})
        reply_to_id = request.data.get("reply_to")
        reply_to = None
        if reply_to_id is not None:
            reply_to = get_object_or_404(
                DirectMessage, trek=trek, pk=int(reply_to_id)
            )
        message = DirectMessage.objects.create(
            trek=trek,
            sender=request.user,
            recipient=partner_membership.user,
            body=body,
            reply_to=reply_to,
        )
        # Push: the recipient hears from you immediately.
        notify(
            [partner_membership.user],
            "chat_message",
            title=f"💬 {request.user.display_name}",
            body=body[:160],
            url=f"/trek/{trek.slug}/chat",
            trek_title=trek.title,
        )
        return Response(
            DirectMessageSerializer(message, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    thread = DirectMessage.objects.filter(trek=trek).filter(
        Q(sender=request.user, recipient=partner_membership.user)
        | Q(sender=partner_membership.user, recipient=request.user)
    )[:200]
    DirectMessage.objects.filter(
        trek=trek, sender=partner_membership.user, recipient=request.user, read_at__isnull=True
    ).update(read_at=timezone.now())
    return Response(
        {
            "partner": {
                "user_id": partner_membership.user_id,
                "display_name": partner_membership.user.display_name,
                "avatar_url": getattr(partner_membership.user.profile, "avatar_url", None),
            },
            "items": DirectMessageSerializer(thread, many=True, context={"request": request}).data,
        }
    )


@api_view(["POST"])
def toggle_reaction(request, trek_slug: str):
    """POST /treks/{slug}/react/ {target, id, emoji} — toggles my reaction."""
    trek = get_object_or_404(Trek, slug=trek_slug)
    _member(request.user, trek.slug)
    serializer = ReactionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    target_model = Reply if serializer.validated_data["target"] == "reply" else DirectMessage
    content_type = ContentType.objects.get_for_model(target_model)
    target = get_object_or_404(target_model, pk=serializer.validated_data["id"])
    # Replies reach their trek through the question; DMs carry it directly.
    target_trek_id = (
        target.question.trek_id
        if target_model is Reply
        else target.trek_id
    )
    if target_trek_id != trek.pk:
        raise exceptions.ValidationError({"id": "That object belongs to a different trip."})
    reaction, created = Reaction.objects.get_or_create(
        trek=trek,
        user=request.user,
        emoji=serializer.validated_data["emoji"],
        content_type=content_type,
        object_id=target.pk,
    )
    if not created:
        reaction.delete()
    return Response({"removed": not created})
