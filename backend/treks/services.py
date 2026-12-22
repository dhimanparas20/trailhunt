"""Trek business logic: creation, join codes, join requests.

Kept out of views/serializers so rules live in one place (BACKEND.md 21/26):
capacity checks, membership transitions, idempotent joins.
"""

import logging
import secrets

from django.db import transaction
from django.utils import timezone
from rest_framework import exceptions

# Deferred import: treks is loaded early and notifications depends on it.
from notifications.services import notify  # noqa: E402

from .models import JoinRequest, Trek, TrekMember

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


def join_via_code(user, code: str) -> tuple[Trek, bool]:
    """Join via a shared code; auto-join while capacity allows.

    Returns:
        (trek, joined_now) — joined_now is False for an existing member, so
        sharing the link twice is idempotent.
    """
    trek = Trek.objects.filter(join_code=code.strip().upper()).first()
    if not trek:
        raise exceptions.NotFound("No trek found for this join code.")
    if TrekMember.objects.filter(trek=trek, user=user).exists():
        return trek, False
    if not trek.is_open_for_joining:
        raise exceptions.ValidationError("This trek is not open for joining anymore.")
    if trek.is_full:
        raise exceptions.ValidationError("This trek is full.")

    TrekMember.objects.create(trek=trek, user=user, role=TrekMember.Role.PARTICIPANT)
    logger.info("User id=%s joined trek id=%s via code", user.pk, trek.pk)
    # Push: hosts learn about their new crew member instantly.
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


def request_join(user, trek: Trek, message: str, share_health_info: bool = False) -> JoinRequest:
    """Ask to join a listed trek — pending, or waitlisted when the trek is full.

    Auto-accept trips: the request is approved instantly (the member joins
    right away) as long as there is a seat; the host still gets a push.
    """
    if TrekMember.objects.filter(trek=trek, user=user).exists():
        raise exceptions.ValidationError("You are already a participant of this trek.")
    if not trek.is_listed:
        raise exceptions.NotFound("No trek found.")
    if JoinRequest.objects.filter(
        trek=trek, user=user, status__in=[JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED]
    ).exists():
        raise exceptions.ValidationError("Your join request is already open with this host.")
    # Host may mandate fitness/medical sharing before accepting requests.
    if trek.require_health_info and not share_health_info:
        raise exceptions.ValidationError(
            "This host requires sharing your fitness & medical details — "
            "tick the consent box in the join form to proceed."
        )
    status = JoinRequest.Status.WAITLISTED if trek.is_full else JoinRequest.Status.PENDING
    request_obj = JoinRequest.objects.create(
        trek=trek,
        user=user,
        message=message.strip(),
        status=status,
        share_health_info=share_health_info,
    )
    logger.info(
        "Join request created id=%s trek_id=%s user_id=%s status=%s",
        request_obj.pk,
        trek.pk,
        user.pk,
        status,
    )
    # Auto-accept: approve immediately when there is room.
    if trek.auto_accept and status == JoinRequest.Status.PENDING:
        TrekMember.objects.get_or_create(
            trek=trek, user=user, defaults={"role": TrekMember.Role.PARTICIPANT}
        )
        request_obj.status = JoinRequest.Status.APPROVED
        request_obj.save(update_fields=["status", "decided_at"])
        logger.info("Auto-accepted: user_id=%s joined trek_id=%s instantly", user.pk, trek.pk)
    return request_obj


def decide_join_request(join_request: JoinRequest, approve: bool, note: str = "") -> JoinRequest:
    """Host decides an open request (PENDING or WAITLISTED).

    Approving a waitlisted request requires an open seat. ``note`` is the
    host's optional comment shown with the decision.
    """
    if join_request.status not in (JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED):
        raise exceptions.ValidationError("This join request was already decided.")
    if approve:
        trek = join_request.trek
        if trek.is_full:
            raise exceptions.ValidationError("This trek is full — free a seat before approving.")
        TrekMember.objects.get_or_create(
            trek=trek,
            user=join_request.user,
            defaults={"role": TrekMember.Role.PARTICIPANT},
        )
        join_request.status = JoinRequest.Status.APPROVED
        logger.info("Join request approved id=%s", join_request.pk)
        # Push: tell the new participant they're in.
        notify(
            [join_request.user],
            "request_approved",
            title=f"You're in — {trek.title}",
            body=note.strip()[:100] or "The host approved your join request.",
            url=f"/trek/{trek.slug}",
            trek_title=trek.title,
        )
    else:
        join_request.status = JoinRequest.Status.REJECTED
        logger.info("Join request rejected id=%s", join_request.pk)
    join_request.decided_note = note.strip()
    join_request.decided_at = timezone.now()
    join_request.save(update_fields=["status", "decided_note", "decided_at"])
    return join_request
