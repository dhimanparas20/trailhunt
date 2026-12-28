"""Trek business logic: creation, join codes, join requests.

Kept out of views/serializers so rules live in one place (BACKEND.md 21/26):
capacity checks, membership transitions, idempotent joins.
"""

import logging
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import exceptions

# Deferred import: treks is loaded early and notifications depends on it.
from notifications.services import notify  # noqa: E402
from panel.models import TraceEvent
from panel.trace import trace

from .models import JoinRequest, Trek, TrekMember, TrekRemoval, ended_before
from .requirements import check_gender, check_requirements

logger = logging.getLogger(__name__)

# Unambiguous alphabet for human-transcribed join codes.
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 8


def generate_join_code() -> str:
    """Random unique join code (collision-checked)."""
    while True:
        code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))
        if not Trek.objects.filter(join_code=code).exists():
            return code


def generate_slug(title: str) -> str:
    """Stable readable slug with a random suffix, collision-checked."""
    from django.utils.text import slugify

    base = slugify(title)[:80] or "trek"
    while True:
        slug = f"{base}-{secrets.token_hex(3)}"
        if not Trek.objects.filter(slug=slug).exists():
            return slug


@transaction.atomic
def create_trek(user, validated: dict) -> Trek:
    """Create a trek and make the creator its ORGANIZER member."""
    trek = Trek(
        created_by=user,
        join_code=generate_join_code(),
        slug=generate_slug(validated["title"]),
        **validated,
    )
    trek.full_clean(exclude=["slug", "join_code"])
    trek.save()
    TrekMember.objects.create(trek=trek, user=user, role=TrekMember.Role.HOST)
    logger.info("Trek created id=%s by user_id=%s", trek.pk, user.pk)
    return trek


def _lock_trek(**lookup) -> Trek | None:
    """Row-lock the trek so concurrent joins cannot both take the last seat."""
    return Trek.objects.select_for_update().filter(**lookup).first()


def _seat_member(trek: Trek, user) -> TrekMember:
    """Give ``user`` a participant seat, reviving the row of someone who left."""
    TrekRemoval.objects.filter(trek=trek, user=user).delete()
    membership, created = TrekMember.objects.get_or_create(
        trek=trek, user=user, defaults={"role": TrekMember.Role.PARTICIPANT}
    )
    if not created and membership.role == TrekMember.Role.LEFT:
        membership.role = TrekMember.Role.PARTICIPANT
        membership.joined_at = timezone.now()
        membership.left_at = None
        membership.leave_reason = ""
        membership.save(update_fields=["role", "joined_at", "left_at", "leave_reason"])
    return membership


def was_removed(trek: Trek, user) -> bool:
    """A host removed this person and no host has let them back in since."""
    return TrekRemoval.objects.filter(trek=trek, user=user).exists()


@transaction.atomic
def remove_member(membership: TrekMember, removed_by) -> None:
    """Take someone off the trip; from now on they need a host's approval to return."""
    trek, user = membership.trek, membership.user
    # Same lock as joining, so a removal and a join can't interleave.
    _lock_trek(pk=trek.pk)
    revoke_consent(trek, user)
    # Someone who had already left on their own wasn't kicked.
    if membership.role != TrekMember.Role.LEFT:
        TrekRemoval.objects.update_or_create(trek=trek, user=user, defaults={"removed_by": removed_by})
    membership.delete()
    trace(TraceEvent.Kind.REMOVED, user_id=user.pk, trek=trek)
    logger.info("User id=%s removed from trek id=%s by user_id=%s", user.pk, trek.pk, removed_by.pk)


@transaction.atomic
def leave_trek(membership: TrekMember, reason: str) -> list[str]:
    """Someone leaves on their own: the row stays as history, consent ends and
    their share of the group gear needs a new carrier.

    Returns the names of the unpacked items they were carrying.
    """
    from checklists.models import GeneralItem

    trek = membership.trek
    _lock_trek(pk=trek.pk)
    membership.role = TrekMember.Role.LEFT
    membership.left_at = timezone.now()
    membership.leave_reason = reason
    membership.save(update_fields=["role", "left_at", "leave_reason"])
    revoke_consent(trek, membership.user)
    carried = GeneralItem.objects.filter(trek=trek, assigned_to=membership)
    names = list(carried.filter(done=False).values_list("name", flat=True))
    carried.update(assigned_to=None)
    # The reason is host-only (and often medical): never log it.
    logger.info("User id=%s left trek id=%s", membership.user_id, trek.pk)
    return names


def complete_ended_trips() -> int:
    """Mark active trips COMPLETED two days after their last day (the grace
    covers late returns). Quiet: nobody is notified. Returns how many changed."""
    ended = ended_before(timezone.localdate() - timedelta(days=1))
    count = (
        Trek.objects.filter(status__in=[Trek.Status.PLANNING, Trek.Status.CONFIRMED, Trek.Status.ONGOING])
        .filter(ended)
        .update(status=Trek.Status.COMPLETED, updated_at=timezone.now())
    )
    if count:
        logger.info("Completed %s trips that have ended", count)
    return count


def withdraw_request(user, pk: int) -> bool:
    """Close my own open request; False when it was decided in the meantime."""
    return bool(
        JoinRequest.objects.filter(
            pk=pk, user=user, status__in=[JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED]
        ).update(
            status=JoinRequest.Status.WITHDRAWN,
            decided_at=timezone.now(),
            share_health_info=False,
            share_personal_info=False,
        )
    )


def revoke_consent(trek: Trek, user) -> None:
    """Consent to share safety and personal details ends with the membership; coming back
    later must not silently restore it."""
    JoinRequest.objects.filter(trek=trek, user=user).update(share_health_info=False, share_personal_info=False)


def _record_consent(trek: Trek, user, share_health_info: bool, share_personal_info: bool) -> None:
    """Code joins skip the request, but hosts read consent off one: settle the
    open request if there is one, else keep an approved one as the record."""
    consent = {"share_health_info": share_health_info, "share_personal_info": share_personal_info}
    settled = {"status": JoinRequest.Status.APPROVED, "decided_at": timezone.now()}
    closed = JoinRequest.objects.filter(
        trek=trek, user=user, status__in=[JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED]
    ).update(**{key: True for key, agreed in consent.items() if agreed}, **settled)
    if not closed and any(consent.values()):
        JoinRequest.objects.create(trek=trek, user=user, **consent, **settled)


def join_via_code(
    user, code: str, share_health_info: bool = False, share_personal_info: bool = False
) -> tuple[Trek, bool]:
    """Join via a shared code; auto-join while capacity allows.

    Returns:
        (trek, joined_now) — joined_now is False for an existing member, so
        sharing the link twice is idempotent. LEFT members may rejoin; HELD
        members stay on hold.
    """
    with transaction.atomic():
        trek = _lock_trek(join_code=code.strip().upper())
        if not trek:
            raise exceptions.NotFound("No trek found for this join code.")
        if TrekMember.objects.filter(trek=trek, user=user).exclude(role=TrekMember.Role.LEFT).exists():
            return trek, False
        if was_removed(trek, user):
            raise exceptions.ValidationError(
                "The host removed you from this trip. You can rejoin once a host approves your request."
            )
        if not trek.is_open_for_joining:
            raise exceptions.ValidationError("This trek is not open for joining anymore.")
        if trek.is_full:
            raise exceptions.ValidationError("This trek is full.")
        check_requirements(trek, user, share_health_info, share_personal_info)
        _seat_member(trek, user)
        _record_consent(trek, user, share_health_info, share_personal_info)
    logger.info("User id=%s joined trek id=%s via code", user.pk, trek.pk)
    # Push: hosts learn about their new crew member instantly. (After commit:
    # the worker must be able to see the rows it is sent.)
    hosts = [membership.user for membership in trek.members.select_related("user").filter(role=TrekMember.Role.HOST)]
    notify(
        hosts,
        "new_member",
        title=f"{user.display_name} joined {trek.title}",
        body="Joined via your invite link.",
        url=f"/trek/{trek.slug}/members",
        trek_title=trek.title,
    )
    return trek, True


@transaction.atomic
def request_join(
    user,
    trek: Trek,
    message: str,
    share_health_info: bool = False,
    share_personal_info: bool = False,
    via_code: bool = False,
) -> JoinRequest:
    """Ask to join a listed trek — pending, or waitlisted when the trek is full.

    Auto-accept trips: the request is approved instantly (the member joins
    right away) as long as there is a seat; the host still gets a push.
    Someone a host removed always waits for a decision. With the join code
    (``via_code``) they can ask on a private trek too.
    """
    trek = _lock_trek(pk=trek.pk)
    removed = trek is not None and was_removed(trek, user)
    if trek is None or not (trek.is_listed or (via_code and removed)):
        raise exceptions.NotFound("No trek found.")
    if TrekMember.objects.filter(trek=trek, user=user).exclude(role=TrekMember.Role.LEFT).exists():
        raise exceptions.ValidationError("You are already a participant of this trek.")
    if not trek.is_open_for_joining:
        raise exceptions.ValidationError("This trek is not open for joining anymore.")
    if JoinRequest.objects.filter(
        trek=trek, user=user, status__in=[JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED]
    ).exists():
        raise exceptions.ValidationError("Your join request is already open with this host.")
    check_requirements(trek, user, share_health_info, share_personal_info)
    status = JoinRequest.Status.WAITLISTED if trek.is_full else JoinRequest.Status.PENDING
    # Auto-accept: approve immediately when there is room.
    auto_accepted = trek.auto_accept and not removed and status == JoinRequest.Status.PENDING
    if auto_accepted:
        status = JoinRequest.Status.APPROVED
        _seat_member(trek, user)
    request_obj = JoinRequest.objects.create(
        trek=trek,
        user=user,
        message=message.strip(),
        status=status,
        share_health_info=share_health_info,
        share_personal_info=share_personal_info,
        decided_at=timezone.now() if auto_accepted else None,
    )
    logger.info(
        "Join request created id=%s trek_id=%s user_id=%s status=%s",
        request_obj.pk,
        trek.pk,
        user.pk,
        status,
    )
    return request_obj


def decide_join_request(join_request: JoinRequest, approve: bool, note: str = "") -> JoinRequest:
    """Host decides an open request (PENDING or WAITLISTED).

    Approving a waitlisted request requires an open seat. ``note`` is the
    host's optional comment shown with the decision.
    """
    with transaction.atomic():
        trek = _lock_trek(pk=join_request.trek_id)
        # Re-read under the lock: a co-host or the requester may have closed it.
        join_request = (
            JoinRequest.objects.select_for_update(of=("self",))
            .select_related("trek", "user")
            .get(pk=join_request.pk)
        )
        if join_request.status not in (JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED):
            raise exceptions.ValidationError("This join request was already decided.")
        if approve:
            if trek.is_full:
                raise exceptions.ValidationError("This trek is full — free a seat before approving.")
            # The profile or the trip may have changed since they asked.
            check_gender(trek, join_request.user)
            if trek.gender_policy != Trek.GenderPolicy.ANY and not join_request.user.profile.gender:
                raise exceptions.ValidationError("They haven't set their gender, and this trip needs it.")
            _seat_member(trek, join_request.user)
        join_request.status = JoinRequest.Status.APPROVED if approve else JoinRequest.Status.REJECTED
        join_request.decided_note = note.strip()
        join_request.decided_at = timezone.now()
        if not approve:
            join_request.share_health_info = join_request.share_personal_info = False
        join_request.save(
            update_fields=["status", "decided_note", "decided_at", "share_health_info", "share_personal_info"]
        )
    logger.info("Join request %s id=%s", join_request.status.lower(), join_request.pk)
    if approve:
        # Push: tell the new participant they're in.
        notify(
            [join_request.user],
            "request_approved",
            title=f"You're in — {trek.title}",
            body=note.strip()[:100] or "The host approved your join request.",
            url=f"/trek/{trek.slug}",
            trek_title=trek.title,
        )
    return join_request
