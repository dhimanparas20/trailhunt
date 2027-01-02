"""People, connections and private chat API (mounted at /api/v1/).

- GET          /people/<id>/                    profile + my connection state
- POST/DELETE  /people/<id>/connect/            ask (or accept) / withdraw or disconnect
- POST         /people/<id>/respond/            {accept: bool}
- POST/DELETE  /people/<id>/block/
- GET          /connections/                    my connections (?q=)
- GET          /connections/requests/?box=      received | sent | declined
- GET          /connections/suggestions/        people from my trips
- GET          /connections/blocked/
- GET          /connections/summary/            badge counters
- GET          /connections/chats/              conversations, newest first
- GET/POST     /connections/chats/<id>/         thread (marks read) / send
- DELETE       /connections/chats/<id>/<msg>/   unsend my message
"""

from django.db.models import Case, Count, F, IntegerField, Max, Q, When
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import exceptions, serializers, status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from core.pagination import StandardPagination
from core.params import parse_bool, parse_int, parse_text
from core.throttling import SCOPED_THROTTLES
from notifications.services import notify, unread_activity
from treks.host_inbox import waiting_count
from treks.models import Trek, TrekMember
from users.host_views import HostLinkSerializer
from users.models import ProfileLink, User

from . import services
from .models import Block, ChatMessage, Connection

# Direct contact details stay with connections (hosts publish theirs anyway).
_CONTACT_KINDS = (ProfileLink.Kind.PHONE, ProfileLink.Kind.WHATSAPP, ProfileLink.Kind.EMAIL)
MAX_SUGGESTIONS = 12
MAX_THREAD = 500


# ----------------------------------- helpers ----------------------------------


def _people():
    return User.objects.select_related("profile")


def person_card(user) -> dict:
    """What any list shows about a person."""
    profile = user.profile
    return {
        "user_id": user.pk,
        "display_name": user.display_name,
        "avatar_url": profile.avatar_url,
        "gender": profile.gender,
        "city": profile.city,
        "state": profile.state,
    }


def _visible_person(request, user_id: int) -> User:
    person = get_object_or_404(_people(), pk=user_id)
    if not services.can_view(request.user, person):
        raise exceptions.NotFound("Profile not found.")
    return person


def _state(viewer, person) -> dict:
    return services.state_for(viewer, person, Connection.objects.between(viewer, person).first())


def _page(request, queryset, render) -> Response:
    paginator = StandardPagination()
    rows = paginator.paginate_queryset(queryset, request)
    return paginator.get_paginated_response(render(rows))


# ----------------------------------- people -----------------------------------


@api_view(["GET"])
def person_view(request, user_id: int):
    viewer = request.user
    person = _visible_person(request, user_id)
    profile = person.profile
    connection = _state(viewer, person)
    memberships = TrekMember.objects.filter(
        user=person, role__in=[TrekMember.Role.HOST, TrekMember.Role.PARTICIPANT]
    ).exclude(trek__status__in=[Trek.Status.DRAFT, Trek.Status.CANCELLED])
    is_host = TrekMember.objects.filter(user=person, role=TrekMember.Role.HOST).exists()

    links = person.public_links.all()
    if not (is_host or connection["status"] in ("connected", "self")):
        links = links.exclude(kind__in=_CONTACT_KINDS)

    is_self = viewer.pk == person.pk
    mutual = (
        []
        if is_self
        else list(_people().filter(pk__in=services.connected_ids(viewer) & services.connected_ids(person))[:50])
    )
    shared = [] if is_self else services.common_treks(viewer, person).order_by("-start_date", "-id")[:6]
    return Response(
        {
            **person_card(person),
            "bio": profile.bio,
            # Under-18s never have their age shown to others.
            "age": profile.age if is_self or (profile.show_age and not services.is_minor(person)) else None,
            "trekking_experience": profile.trekking_experience,
            "is_host": is_host,
            "links": [HostLinkSerializer(link).data for link in links],
            "stats": {
                "trips": memberships.count(),
                "hosted": memberships.filter(role=TrekMember.Role.HOST).count(),
                "connections": len(services.connected_ids(person)),
            },
            "mutual": {"total": len(mutual), "people": [person_card(user) for user in mutual[:3]]},
            "common_treks": [{"slug": trek.slug, "title": trek.title} for trek in shared],
            "joined_at": person.date_joined,
            "connection": connection,
        }
    )


@api_view(["POST", "DELETE"])
@throttle_classes(SCOPED_THROTTLES)
def connect_view(request, user_id: int):
    person = _visible_person(request, user_id)
    if request.method == "DELETE":
        services.remove_connection(request.user, person)
        return Response({"connection": _state(request.user, person)})
    message = parse_text(request.data.get("message"), "message", 200)
    services.request_connection(request.user, person, message)
    return Response({"connection": _state(request.user, person)}, status=status.HTTP_201_CREATED)


connect_view.cls.throttle_scope = "connect"


@api_view(["POST"])
@throttle_classes(SCOPED_THROTTLES)
def respond_view(request, user_id: int):
    person = _visible_person(request, user_id)
    services.respond(request.user, person, accept=parse_bool(request.data.get("accept"), "accept"))
    return Response({"connection": _state(request.user, person)})


respond_view.cls.throttle_scope = "write"


@api_view(["POST", "DELETE"])
@throttle_classes(SCOPED_THROTTLES)
def block_view(request, user_id: int):
    if request.method == "DELETE":
        Block.objects.filter(blocker=request.user, blocked_id=user_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    # Someone who already blocked me is hidden, and answers 404 like a stranger.
    services.block(request.user, _visible_person(request, user_id))
    return Response(status=status.HTTP_204_NO_CONTENT)


block_view.cls.throttle_scope = "write"


# --------------------------------- connections --------------------------------


@api_view(["GET"])
def connections_view(request):
    people = _people().filter(pk__in=services.connected_ids(request.user), is_active=True)
    term = parse_text(request.query_params.get("q"), "q", 80)
    if term:
        people = people.filter(profile__display_name__icontains=term)
    return _page(
        request, people.order_by("profile__display_name", "pk"), lambda rows: [person_card(user) for user in rows]
    )


@api_view(["GET"])
def requests_view(request):
    me = request.user
    box = request.query_params.get("box", "received")
    rows = Connection.objects.select_related("requester__profile", "receiver__profile")
    if box == "received":
        rows = rows.filter(receiver=me, status=Connection.Status.PENDING, requester__is_active=True)
    elif box == "sent":
        rows = rows.filter(requester=me, status=Connection.Status.PENDING, receiver__is_active=True)
    elif box == "declined":
        rows = rows.involving(me).filter(status=Connection.Status.REJECTED).order_by("-responded_at", "-id")
    else:
        raise serializers.ValidationError({"box": "Use received, sent or declined."})
    return _page(
        request,
        rows,
        lambda page: [
            {
                "user": person_card(row.other(me)),
                "message": row.message,
                "requested_at": row.requested_at,
                "responded_at": row.responded_at,
                "sent_by_me": row.requester_id == me.pk,
                "connection": services.state_for(me, row.other(me), row),
            }
            for row in page
        ],
    )


@api_view(["GET"])
def suggestions_view(request):
    """People from my trips I have no history with yet, most shared trips first."""
    me = request.user
    active = [TrekMember.Role.HOST, TrekMember.Role.PARTICIPANT]
    known = {pk for pair in Connection.objects.involving(me).values_list("requester_id", "receiver_id") for pk in pair}
    people = (
        _people()
        .filter(
            is_active=True,
            trek_memberships__role__in=active,
            trek_memberships__trek__in=TrekMember.objects.filter(user=me, role__in=active).values("trek_id"),
        )
        .exclude(pk__in=known | services.blocked_user_ids(me) | {me.pk})
        .annotate(shared_trips=Count("trek_memberships__trek", distinct=True))
        .order_by("-shared_trips", "-pk")[: MAX_SUGGESTIONS * 2]
    )
    items = [
        {**person_card(user), "shared_trips": user.shared_trips} for user in people if not services.is_minor(user)
    ]
    return Response({"items": items[:MAX_SUGGESTIONS]})


@api_view(["GET"])
def blocked_view(request):
    rows = Block.objects.filter(blocker=request.user).select_related("blocked__profile")
    return _page(request, rows, lambda page: [person_card(row.blocked) for row in page])


@api_view(["GET"])
def summary_view(request):
    me = request.user
    return Response(
        {
            "requests": Connection.objects.filter(
                receiver=me, status=Connection.Status.PENDING, requester__is_active=True
            ).count(),
            "unread_messages": ChatMessage.objects.filter(recipient=me, read_at__isnull=True)
            .exclude(sender__in=services.blocked_user_ids(me))
            .count(),
            "unread_activity": unread_activity(me),
            "hosting": waiting_count(me),
        }
    )


# ------------------------------------ chat ------------------------------------


def _thread(a, b):
    return ChatMessage.objects.filter(Q(sender=a, recipient=b) | Q(sender=b, recipient=a))


def _message(message: ChatMessage, me) -> dict:
    quoted = message.reply_to
    return {
        "id": message.pk,
        "mine": message.sender_id == me.pk,
        "body": message.visible_body,
        "deleted": message.deleted_at is not None,
        "reply_to": (
            {"id": quoted.pk, "mine": quoted.sender_id == me.pk, "body": quoted.visible_body[:120]} if quoted else None
        ),
        "read": message.read_at is not None,
        "created_at": message.created_at,
    }


@api_view(["GET"])
def chats_view(request):
    me = request.user
    rows = (
        ChatMessage.objects.filter(Q(sender=me) | Q(recipient=me))
        .annotate(
            partner=Case(When(sender=me, then=F("recipient_id")), default=F("sender_id"), output_field=IntegerField())
        )
        .exclude(partner__in=services.blocked_user_ids(me))
        .values("partner")
        .annotate(last=Max("id"), unread=Count("id", filter=Q(recipient=me, read_at__isnull=True)))
        .order_by("-last")
    )

    def render(page):
        people = {user.pk: user for user in _people().filter(pk__in=[row["partner"] for row in page])}
        last = ChatMessage.objects.in_bulk([row["last"] for row in page])
        return [
            {
                "user": person_card(people[row["partner"]]),
                "unread": row["unread"],
                "last_message": last[row["last"]].visible_body[:80],
                "last_deleted": last[row["last"]].deleted_at is not None,
                "last_mine": last[row["last"]].sender_id == me.pk,
                "last_at": last[row["last"]].created_at,
            }
            for row in page
        ]

    return _page(request, rows, render)


@api_view(["GET", "POST"])
@throttle_classes(SCOPED_THROTTLES)
def chat_view(request, user_id: int):
    """GET ?limit= the latest messages, oldest first. POST {body, reply_to?}."""
    me = request.user
    person = get_object_or_404(_people(), pk=user_id)
    thread = _thread(me, person)
    can_send = services.can_message(me, person)
    # Disconnected people keep reading their history; a block hides it.
    if services.is_blocked(me, person) or not (can_send or thread.exists()):
        raise exceptions.NotFound("Chat not found.")

    if request.method == "POST":
        if not can_send:
            raise exceptions.PermissionDenied("You can only message people you're connected with.")
        body = parse_text(request.data.get("body"), "body", 2000)
        if not body:
            raise serializers.ValidationError({"body": "Write something first."})
        reply_to = None
        if request.data.get("reply_to") is not None:
            # Same thread only: a quote would leak other people's messages.
            reply_to = get_object_or_404(thread, pk=parse_int(request.data["reply_to"], "reply_to"))
        message = ChatMessage.objects.create(sender=me, recipient=person, body=body, reply_to=reply_to)
        notify(
            [person],
            "connection_message",
            title=f"💬 {me.display_name}",
            body=body[:160],
            url=f"/connections/chat/{me.pk}",
        )
        return Response(_message(message, me), status=status.HTTP_201_CREATED)

    limit = parse_int(request.query_params.get("limit", 50), "limit")
    limit = min(max(limit, 1), MAX_THREAD)
    latest = list(thread.select_related("reply_to").order_by("-id")[: limit + 1])
    thread.filter(recipient=me, read_at__isnull=True).update(read_at=timezone.now())
    return Response(
        {
            "partner": person_card(person),
            "can_send": can_send,
            "has_more": len(latest) > limit and limit < MAX_THREAD,
            "items": [_message(message, me) for message in reversed(latest[:limit])],
        }
    )


chat_view.cls.throttle_scope = "chat"


@api_view(["DELETE"])
def unsend_view(request, user_id: int, message_id: int):
    message = get_object_or_404(ChatMessage, pk=message_id, sender=request.user, recipient_id=user_id)
    if message.deleted_at is None:
        message.deleted_at = timezone.now()
        message.save(update_fields=["deleted_at"])
    return Response(_message(message, request.user))
