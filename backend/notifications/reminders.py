"""Trip reminders: what is still unpacked or unpaid a few days before a start.

One reminder per person and trip, ever (``TripReminder``). The window is
"starts within TRIP_REMINDER_DAYS", so a missed run is caught up and late
joiners still hear about it. Trips without dates get none.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from checklists.models import GeneralItem, ItemCompletion, PersonalItem
from core import alerts
from expenses.services import compute_balances
from treks.models import Trek, active_users

from .models import TripReminder
from .services import notify

logger = logging.getLogger(__name__)


def unpacked_count(trek, user) -> int:
    """My unticked packing items plus shared items I still have to bring."""
    mine = PersonalItem.objects.filter(Q(applies_to_all=True, is_private=False) | Q(member=user), trek=trek)
    ticked = ItemCompletion.objects.filter(user=user, checked=True).values("item_id")
    carried = GeneralItem.objects.filter(trek=trek, assigned_to__user=user, done=False)
    return mine.exclude(pk__in=ticked).count() + carried.count()


def _body(unpacked: int, owed, currency: str) -> str:
    parts = []
    if unpacked:
        parts.append(f"{unpacked} item{'s' if unpacked != 1 else ''} still to pack")
    if owed:
        parts.append(f"{currency} {owed} still to settle")
    return " and ".join(parts) + "."


def send_trip_reminders(today=None) -> int:
    """Send what is due; returns how many people were reminded."""
    today = today or timezone.localdate()
    treks = Trek.objects.filter(
        status__in=[Trek.Status.PLANNING, Trek.Status.CONFIRMED],
        start_date__gt=today,
        start_date__lte=today + timedelta(days=settings.TRIP_REMINDER_DAYS),
    )
    sent = 0
    for trek in treks:
        try:
            sent += _remind(trek, today)
        except Exception as exc:  # one broken trip must not silence the others
            logger.exception("Reminders failed for trek_id=%s", trek.pk)
            alerts.report(exc, where="trip reminders")
    logger.info("Trip reminders sent=%s", sent)
    return sent


def _remind(trek, today) -> int:
    sent = 0
    owed = {row["user_id"]: -row["net"] for row in compute_balances(trek) if row["net"] < 0}
    done = set(TripReminder.objects.filter(trek=trek).values_list("user_id", flat=True))
    days = (trek.start_date - today).days
    for user in active_users(trek):
        if user.pk in done or not user.is_active:
            continue
        unpacked, debt = unpacked_count(trek, user), owed.get(user.pk)
        if not (unpacked or debt):
            continue
        # Claim first: two overlapping runs cannot both send.
        claim, created = TripReminder.objects.get_or_create(trek=trek, user=user)
        if not created:
            continue
        try:
            notify(
                [user],
                "trip_reminder",
                title=f"⏰ {trek.title} starts {'tomorrow' if days == 1 else f'in {days} days'}",
                body=_body(unpacked, debt, trek.currency),
                url=f"/trek/{trek.slug}/{'checklist' if unpacked else 'expenses'}",
                trek_title=trek.title,
            )
        except Exception:
            claim.delete()
            raise
        sent += 1
    return sent
