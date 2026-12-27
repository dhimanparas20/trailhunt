"""Connection rules: who sees a profile, who may ask, accept, block and chat.

Views never inline these. Call sites get DRF exceptions with user-facing
messages. ``notify()`` always runs after the atomic block.
"""

from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import exceptions

from notifications.services import notify
from treks.models import JoinRequest, Trek, TrekMember
from users.models import User

from .models import Block, Connection

# Private chat with strangers met on a trip is for adults only.
ADULT_AGE = 18
# How long someone waits before asking again after a "no".
RETRY_AFTER = timedelta(days=30)

_ACTIVE = (TrekMember.Role.HOST, TrekMember.Role.PARTICIPANT)


# --------------------------------- visibility --------------------------------


def is_blocked(a, b) -> bool:
    return Block.objects.filter(Q(blocker=a, blocked=b) | Q(blocker=b, blocked=a)).exists()


def blocked_user_ids(user) -> set[int]:
    """Everyone hidden from ``user``, whichever side pressed block."""
    pairs = Block.objects.filter(Q(blocker=user) | Q(blocked=user)).values_list("blocker_id", "blocked_id")
    return {pk for pair in pairs for pk in pair} - {user.pk}


def common_treks(a, b):
    """Trips both are on right now (held and departed members do not count)."""
    mine = TrekMember.objects.filter(user=a, role__in=_ACTIVE).values("trek_id")
    theirs = TrekMember.objects.filter(user=b, role__in=_ACTIVE).values("trek_id")
    return Trek.objects.filter(pk__in=mine).filter(pk__in=theirs)


def can_view(viewer, target) -> bool:
    """Profiles open only to people with a reason to look: no browsing by id.

    Hosts already have a public page; otherwise it takes a shared trip, a
    connection (in any state), or a trip the viewer hosts that they are on
    hold in or asked to join.
    """
    if not target.is_active:
        return False
    if viewer.pk == target.pk or viewer.is_superuser:
        return True
    if is_blocked(viewer, target):
        return False
    return (
        TrekMember.objects.filter(user=target, role=TrekMember.Role.HOST).exists()
        or common_treks(viewer, target).exists()
        or Connection.objects.between(viewer, target).exists()
        or TrekMember.objects.filter(
            user=target,
            role=TrekMember.Role.HELD,
            trek__members__user=viewer,
            trek__members__role=TrekMember.Role.HOST,
        ).exists()
        or JoinRequest.objects.filter(
            user=target,
            status__in=[JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED, JoinRequest.Status.APPROVED],
            trek__members__user=viewer,
            trek__members__role=TrekMember.Role.HOST,
        ).exists()
    )


# ----------------------------------- state -----------------------------------


def is_minor(user) -> bool:
    age = user.profile.age
    return age is not None and age < ADULT_AGE


def state_for(viewer, target, row: Connection | None) -> dict:
    """What the connect button shows. ``row`` is the pair's Connection, if any."""
    state = {"status": "none", "message": "", "since": None, "retry_at": None}
    if viewer.pk == target.pk:
        state["status"] = "self"
    elif row is None:
        if is_minor(target):
            state["status"] = "unavailable"
    elif row.status == Connection.Status.ACCEPTED:
        state.update(status="connected", since=row.responded_at)
    elif row.status == Connection.Status.PENDING:
        mine = row.requester_id == viewer.pk
        state.update(
            status="sent" if mine else "received", message=row.message, since=row.requested_at
        )
    elif row.requester_id == viewer.pk:
        # I asked and they said no: the button returns after the cooldown.
        retry_at = row.responded_at + RETRY_AFTER
        if retry_at > timezone.now():
            state.update(status="declined", retry_at=retry_at)
    return state


def states_for(viewer, users) -> dict[int, dict]:
    """``state_for`` for many people in two queries; blocked people are "unavailable"."""
    ids = [user.pk for user in users]
    rows = {
        row.receiver_id if row.requester_id == viewer.pk else row.requester_id: row
        for row in Connection.objects.involving(viewer).filter(Q(requester__in=ids) | Q(receiver__in=ids))
    }
    hidden = blocked_user_ids(viewer)
    states = {}
    for user in users:
        states[user.pk] = state_for(viewer, user, rows.get(user.pk))
        if user.pk in hidden:
            states[user.pk]["status"] = "unavailable"
    return states


def connected_ids(user) -> set[int]:
    pairs = Connection.objects.involving(user).accepted().values_list("requester_id", "receiver_id")
    return {pk for pair in pairs for pk in pair} - {user.pk}


# ---------------------------------- actions ----------------------------------


def _require_adult(user) -> None:
    age = user.profile.age
    if age is None:
        raise exceptions.ValidationError(
            {"date_of_birth": "Add your date of birth in your profile first, so we know you're 18 or older."}
        )
    if age < ADULT_AGE:
        raise exceptions.ValidationError({"date_of_birth": f"Connections are for people aged {ADULT_AGE} and over."})


def request_connection(sender, target, message: str = "") -> Connection:
    """Ask to connect. If they already asked me, this accepts instead."""
    if sender.pk == target.pk:
        raise exceptions.ValidationError("You can't connect with yourself.")
    _require_adult(sender)
    if is_minor(target):
        raise exceptions.ValidationError("This person isn't accepting connections.")

    now = timezone.now()
    with transaction.atomic():
        row = Connection.objects.select_for_update().between(sender, target).first()
        if row is None:
            try:
                with transaction.atomic():
                    row = Connection.objects.create(
                        requester=sender, receiver=target, message=message, requested_at=now
                    )
            except IntegrityError:
                # Both pressed Connect at the same moment; theirs landed first.
                raise exceptions.ValidationError("Something just changed. Please try again.") from None
            outcome = "requested"
        elif row.status == Connection.Status.ACCEPTED:
            return row
        elif row.status == Connection.Status.PENDING:
            if row.requester_id == sender.pk:
                return row
            _set_status(row, Connection.Status.ACCEPTED)
            outcome = "accepted"
        else:
            if row.requester_id == sender.pk and row.responded_at + RETRY_AFTER > now:
                raise exceptions.ValidationError(
                    f"They declined your last request. You can ask again after {row.responded_at + RETRY_AFTER:%d %b %Y}."
                )
            row.requester, row.receiver = sender, target
            row.status = Connection.Status.PENDING
            row.message = message
            row.requested_at = now
            row.responded_at = None
            row.save()
            outcome = "requested"

    if outcome == "accepted":
        _notify_accepted(row)
    else:
        notify(
            [target],
            "connection_request",
            title=f"👋 {sender.display_name} wants to connect",
            body=message or "Open their profile to accept or decline.",
            url="/connections?tab=requests",
        )
    return row


def respond(user, other, *, accept: bool) -> Connection:
    """Accept or decline the pending request ``other`` sent me."""
    if accept:
        _require_adult(user)
    with transaction.atomic():
        row = (
            Connection.objects.select_for_update()
            .filter(requester=other, receiver=user, status=Connection.Status.PENDING)
            .first()
        )
        if row is None:
            raise exceptions.ValidationError("This request is no longer waiting for an answer.")
        _set_status(row, Connection.Status.ACCEPTED if accept else Connection.Status.REJECTED)
    if accept:
        _notify_accepted(row)
    else:
        notify(
            [other],
            "connection_rejected",
            title=f"{user.display_name} declined your request",
            body="No hard feelings. There are plenty more people on the trail.",
            url="/connections?tab=requests&box=declined",
        )
    return row


def _set_status(row: Connection, status: str) -> None:
    row.status = status
    row.responded_at = timezone.now()
    row.save(update_fields=["status", "responded_at"])


def _notify_accepted(row: Connection) -> None:
    notify(
        [row.requester],
        "connection_accepted",
        title=f"🤝 You're connected with {row.receiver.display_name}",
        body="They accepted your request. Say hello!",
        url=f"/connections/chat/{row.receiver_id}",
    )


def remove_connection(user, other) -> None:
    """Withdraw my pending request or disconnect. A decline cannot be erased."""
    deleted, _ = (
        Connection.objects.between(user, other)
        .filter(Q(status=Connection.Status.ACCEPTED) | Q(status=Connection.Status.PENDING, requester=user))
        .delete()
    )
    if not deleted:
        raise exceptions.ValidationError("There is nothing to remove.")


def block(user, other) -> None:
    if user.pk == other.pk:
        raise exceptions.ValidationError("You can't block yourself.")
    with transaction.atomic():
        Block.objects.get_or_create(blocker=user, blocked=other)
        Connection.objects.between(user, other).delete()


def can_message(user, other) -> bool:
    return (
        other.is_active
        and not is_minor(user)
        and not is_minor(other)
        and Connection.objects.between(user, other).accepted().exists()
    )


# ------------------------------- trip announcements ---------------------------


def announce_trip(trek: Trek) -> None:
    """Tell the creator's connections about a newly public trip, once per trip."""
    claimed = Trek.objects.filter(
        pk=trek.pk,
        announced_at__isnull=True,
        is_listed=True,
        status__in=[Trek.Status.PLANNING, Trek.Status.CONFIRMED],
    ).update(announced_at=timezone.now())
    if not claimed:
        return
    aboard = trek.members.values("user_id")
    audience = User.objects.filter(pk__in=connected_ids(trek.created_by), is_active=True).exclude(pk__in=aboard)
    notify(
        list(audience.select_related("profile")),
        "connection_new_trip",
        title=f"🏔 {trek.created_by.display_name} posted a new trip",
        body=" · ".join(part for part in (trek.title, trek.location) if part),
        url=f"/treks/{trek.slug}",
        trek_title=trek.title,
    )
