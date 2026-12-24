"""Deleting an account and everything that belongs to it.

Trips the person hosts alone go with them. In trips that carry on, money records
(expenses, shares, settlements) must stay or everyone else's balances would stop
adding up, so such an account is emptied and renamed "Deleted traveller" instead
of removed. Everything else is deleted either way.
"""

import logging
import secrets

from django.apps import apps
from django.core.files.storage import default_storage
from django.db import models, transaction
from django.db.models import Count, Q

from expenses.models import Expense, ExpenseShare, Settlement
from treks.models import Trek, TrekMember
from users.models import User, UserProfile

logger = logging.getLogger("users.account")

LEDGER = (Expense, ExpenseShare, Settlement)


def sole_hosted_treks(user):
    mine = TrekMember.objects.filter(user=user, role=TrekMember.Role.HOST).values("trek_id")
    others = TrekMember.objects.filter(role=TrekMember.Role.HOST).exclude(user=user).values("trek_id")
    return Trek.objects.filter(pk__in=mine).exclude(pk__in=others)


def preview(user) -> dict:
    treks = sole_hosted_treks(user).annotate(
        others=Count("members", filter=~Q(members__user=user), distinct=True)
    )
    return {
        "needs_password": user.has_usable_password(),
        "hosted_trips": [{"title": trek.title, "other_people": trek.others} for trek in treks.order_by("title")],
    }


def _file_fields():
    for model in apps.get_models():
        for field in model._meta.concrete_fields:
            if isinstance(field, models.FileField):
                yield model, field.name


def _files_of(queryset) -> set[str]:
    names = [f.name for f in queryset.model._meta.concrete_fields if isinstance(f, models.FileField)]
    return {value for row in queryset.values_list(*names) for value in row if value} if names else set()


def _delete_unused_files(names: set[str]) -> None:
    for name in names:
        if any(model._base_manager.filter(**{field: name}).exists() for model, field in _file_fields()):
            continue
        try:
            default_storage.delete(name)
        except Exception:  # the account is gone already; a stray file is only logged
            logger.warning("Could not delete an uploaded file", exc_info=True)


def _trek_files(treks) -> set[str]:
    from itinerary.models import ItineraryDay, ItineraryFile
    from treks.models import TripHighlight
    from users.models import HostReviewImage

    ids = list(treks.values_list("pk", flat=True))
    return (
        _files_of(Trek.objects.filter(pk__in=ids))
        | _files_of(TripHighlight.objects.filter(trek_id__in=ids))
        | _files_of(ItineraryDay.objects.filter(trek_id__in=ids))
        | _files_of(ItineraryFile.objects.filter(trek_id__in=ids))
        | _files_of(HostReviewImage.objects.filter(review__trek_id__in=ids))
    )


def _relations():
    """Every foreign key that points at a user, including the unnamed ones."""
    for rel in User._meta.get_fields(include_hidden=True):
        if rel.auto_created and (rel.one_to_many or rel.one_to_one):
            yield rel.related_model, rel.field


@transaction.atomic
def delete_account(user) -> None:
    from users.models import HostReviewImage

    user = User.objects.select_for_update().get(pk=user.pk)
    doomed = sole_hosted_treks(user)
    files = _trek_files(doomed)
    files |= _files_of(UserProfile.objects.filter(user=user))
    files |= _files_of(HostReviewImage.objects.filter(Q(review__author=user) | Q(review__host=user)))
    Trek.objects.filter(pk__in=list(doomed.values_list("pk", flat=True))).delete()

    # Trips that carry on pass to another host, or "created_by" would delete them.
    for trek in Trek.objects.filter(created_by=user):
        heir = (
            TrekMember.objects.filter(trek=trek, role=TrekMember.Role.HOST).exclude(user=user).first()
            or TrekMember.objects.filter(trek=trek).exclude(user=user).first()
        )
        if heir:
            Trek.objects.filter(pk=trek.pk).update(created_by=heir.user_id)

    keep_ledger = (
        Expense.objects.filter(Q(paid_by=user) | Q(shares__member=user)).exists()
        or Settlement.objects.filter(Q(from_user=user) | Q(to_user=user)).exists()
    )
    if keep_ledger:
        _empty(user)
    else:
        user.delete()
    transaction.on_commit(lambda: _delete_unused_files(files))


def _empty(user: User) -> None:
    for model, field in _relations():
        if model in LEDGER:
            continue
        rows = model._base_manager.filter(**{field.name: user})
        if field.remote_field.on_delete is models.SET_NULL:
            rows.update(**{field.name: None})
        else:
            rows.delete()
    UserProfile.objects.create(user=user, display_name="Deleted traveller")
    user.groups.clear()
    user.user_permissions.clear()
    user.email = f"deleted-{user.pk}-{secrets.token_hex(8)}@deleted.invalid"
    user.verified_email_hash = ""
    user.first_name = user.last_name = ""
    user.is_active = False
    user.last_login = None
    user.set_unusable_password()
    user.save()
