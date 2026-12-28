"""Writes ``TraceEvent`` rows: who joined, left, created or deleted what.

Signals cover every way in (site, panel, Django admin, shell). ``acting`` names
who does it; without it the row says nothing about that.
"""

import logging
from contextlib import contextmanager
from contextvars import ContextVar

from django.contrib.auth import get_user_model
from django.db.models.signals import post_delete, post_save

from .models import TraceEvent

logger = logging.getLogger(__name__)

K = TraceEvent.Kind
_by: ContextVar[str] = ContextVar("trace_by", default="")


@contextmanager
def acting(who: str):
    """Rows written inside carry ``who``. The outermost name wins."""
    token = _by.set(_by.get() or who)
    try:
        yield
    finally:
        _by.reset(token)


def trace(kind: str, *, user_id: int | None = None, trek=None) -> None:
    TraceEvent.objects.create(
        kind=kind,
        user_id=user_id,
        trek_id=trek.pk if trek else None,
        label=trek.title[:160] if trek else "",
        by=_by.get()[:30],
    )


def _user_saved(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        trace(K.SIGNUP, user_id=instance.pk)


def _user_deleted(sender, instance, **kwargs):
    trace(K.ACCOUNT_DELETED, user_id=instance.pk)


def _trek_saved(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        trace(K.TRIP_CREATED, user_id=instance.created_by_id, trek=instance)


def _trek_deleted(sender, instance, **kwargs):
    trace(K.TRIP_DELETED, user_id=instance.created_by_id, trek=instance)


def _member_saved(sender, instance, created, raw=False, update_fields=None, **kwargs):
    if raw:
        return
    # Leaving and coming back are the only saves that touch ``left_at``.
    moved = update_fields is not None and "left_at" in update_fields
    if (created or moved) and instance.role == sender.Role.PARTICIPANT:
        trace(K.JOINED, user_id=instance.user_id, trek=instance.trek)
    elif moved and instance.role == sender.Role.LEFT:
        trace(K.LEFT, user_id=instance.user_id, trek=instance.trek)


def _request_saved(sender, instance, created, raw=False, **kwargs):
    waiting = (sender.Status.PENDING, sender.Status.WAITLISTED)
    if created and not raw and instance.status in waiting:
        trace(K.REQUESTED, user_id=instance.user_id, trek=instance.trek)


def connect() -> None:
    from treks.models import JoinRequest, Trek, TrekMember

    User = get_user_model()
    post_save.connect(_user_saved, sender=User, dispatch_uid="trace.user.saved")
    post_delete.connect(_user_deleted, sender=User, dispatch_uid="trace.user.deleted")
    post_save.connect(_trek_saved, sender=Trek, dispatch_uid="trace.trek.saved")
    post_delete.connect(_trek_deleted, sender=Trek, dispatch_uid="trace.trek.deleted")
    post_save.connect(_member_saved, sender=TrekMember, dispatch_uid="trace.member.saved")
    post_save.connect(_request_saved, sender=JoinRequest, dispatch_uid="trace.request.saved")
