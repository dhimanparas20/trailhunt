"""Create, edit and delete for the admin panel, one entry per kind of record.

A serializer decides which fields a kind has, and its hooks go through the same
services as the site, so seats, splits, traces and file clean-up stay right.
Never add a kind or field with private messages, medical data, phone numbers or
birth dates. Other people's reviews can be deleted, not rewritten.
"""

from collections.abc import Callable
from dataclasses import dataclass

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as ModelError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from checklists.models import GeneralItem, PersonalItem
from core.crypto import lookup_hash
from expenses.models import Expense, Settlement
from expenses.services import create_expense, update_expense
from interactions.models import Poll, PollOption
from interactions.serializers import PollCreateSerializer
from itinerary.models import ItineraryDay, ItineraryFile
from notifications.services import notify
from qa.models import Question, Reply
from treks.models import Announcement, JoinRequest, Trek, TrekLink, TrekMember, TripHighlight
from treks.requirements import check_gender
from treks.serializers import TrekWriteSerializer
from treks.services import _lock_trek, _seat_member, create_trek, decide_join_request, remove_member
from users.models import ProfileLink, UserProfile
from users.tokens import revoke_sessions

from . import site
from .models import BlockedAddress, SiteAlert

User = get_user_model()
Role = TrekMember.Role
OPEN = (JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED)


def tell_hosts(trek, title: str, reason: str, url: str) -> None:
    hosts = [row.user for row in trek.members.filter(role=Role.HOST).select_related("user")]
    body = reason or "The TrailHunt team made this change."
    notify(hosts, "trip_update", title=title[:120], body=body, url=url, trek_title=trek.title)


# -- the usual way: fields of the model itself -----------------------------------------


def form(model, *names: str) -> type[serializers.ModelSerializer]:
    meta = type("Meta", (), {"model": model, "fields": names, "validators": []})
    return type(f"{model.__name__}Form", (serializers.ModelSerializer,), {"Meta": meta})


def save(row, data: dict):
    for name, value in data.items():
        setattr(row, name, value)
    # Only what was sent is judged: old rows may break newer rules elsewhere.
    row.full_clean(exclude=[f.name for f in row._meta.fields if row.pk and f.name not in data])
    row.save(update_fields=[*data, *(["updated_at"] if hasattr(row, "updated_at") else [])] if row.pk else None)
    return row


def _create(model, author: str = "") -> Callable:
    def run(admin, data: dict):
        return save(model(**({author: admin} if author else {})), data)

    return run


def _update(admin, row, data: dict) -> None:
    save(row, data)


def _delete(admin, row) -> None:
    row.delete()


def _site_update(admin, row, data: dict) -> None:
    save(row, data)
    site.forget()


# -- people -----------------------------------------------------------------------------


class UserForm(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(
        required=False, help_text="Empty: they set one with Forgot password, or use Google.", trim_whitespace=False
    )
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    display_name = serializers.CharField(required=False, allow_blank=True, max_length=120)
    bio = serializers.CharField(required=False, allow_blank=True, max_length=2000, style={"rows": 4})
    city = serializers.CharField(required=False, allow_blank=True, max_length=80)
    state = serializers.CharField(required=False, allow_blank=True, max_length=60)
    gender = serializers.ChoiceField(UserProfile.Gender.choices, required=False, allow_blank=True)
    trekking_experience = serializers.ChoiceField(UserProfile.Experience.choices, required=False, allow_blank=True)
    admin = serializers.BooleanField(required=False, help_text="Full access to this panel and to Django admin.")

    def validate_email(self, value: str) -> str:
        value = value.strip().lower()
        if User.objects.filter(email_hash=lookup_hash(value)).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise ValidationError("An account with this email already exists.")
        return value

    def validate(self, attrs):
        if attrs.get("password"):
            person = self.instance or User(email=attrs.get("email", ""))
            try:
                password_validation.validate_password(attrs["password"], person)
            except ModelError as error:
                raise ValidationError({"password": error.messages}) from None
        return attrs


PROFILE = ("display_name", "bio", "city", "state", "gender", "trekking_experience")


def _user_values(user) -> dict:
    names = {name: getattr(user.profile, name) for name in PROFILE}
    return {"first_name": user.first_name, "last_name": user.last_name, **names, "admin": user.is_superuser}


def _save_person(user, data: dict) -> None:
    own = [name for name in ("email", "first_name", "last_name") if name in data]
    for name in own:
        setattr(user, name, data[name])
    if data.get("password"):
        user.set_password(data["password"])
        own.append("password")
    if "admin" in data:
        user.is_staff = user.is_superuser = data["admin"]
        own += ["is_staff", "is_superuser"]
    if own:
        user.save(update_fields=[*own, *(["email_hash"] if "email" in own else [])])
    about = {name: data[name] for name in PROFILE if name in data}
    if about:
        save(user.profile, about)


def _create_user(admin, data: dict):
    user = User.objects.create_user(email=data["email"], password=data.get("password") or None)
    _save_person(user, {name: value for name, value in data.items() if name not in ("email", "password")})
    return user


def _update_user(admin, user, data: dict) -> None:
    if user.email.endswith("@deleted.invalid"):
        raise ValidationError("This account was deleted. Only its money records are kept.")
    if user.is_staff or user.is_superuser:
        if "email" in data or "password" in data:
            raise ValidationError("The email and password of an admin are changed in Django admin.")
        if data.get("admin") is False and user.pk == admin.pk:
            raise ValidationError("You cannot take away your own admin access.")
    _save_person(user, data)
    if "email" in data or "password" in data:
        revoke_sessions(user)


# -- trips ------------------------------------------------------------------------------


class TripForm(TrekWriteSerializer):
    host = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True), write_only=True)

    class Meta(TrekWriteSerializer.Meta):
        fields = ("host", *(name for name in TrekWriteSerializer.Meta.fields if name != "cover_image"))


def _create_trip(admin, data: dict):
    trek = create_trek(data.pop("host"), data)
    tell_hosts(trek, f"A trip was created for you: {trek.title}", "You are its host.", f"/organize/{trek.slug}")
    return trek


def _update_trip(admin, trek, data: dict) -> None:
    TrekWriteSerializer().update(trek, data)
    tell_hosts(trek, "The TrailHunt team edited your trip", "", f"/organize/{trek.slug}")


def _role() -> serializers.ChoiceField:
    return serializers.ChoiceField([(Role.HOST, "Host"), (Role.PARTICIPANT, "Participant")])


class MemberForm(form(TrekMember, "trek", "user", "role")):
    role = _role()


def _keep_a_host(member) -> None:
    others = TrekMember.objects.filter(trek=member.trek_id, role=Role.HOST).exclude(pk=member.pk)
    if member.role == Role.HOST and not others.exists():
        raise ValidationError("This is the trip's only host. Make someone else host first.")


def _add_member(admin, data: dict):
    trek, user = _lock_trek(pk=data["trek"].pk), data["user"]
    if TrekMember.objects.filter(trek=trek, user=user).exclude(role=Role.LEFT).exists():
        raise ValidationError({"user": "This person is already on the trip."})
    if trek.is_full:
        raise ValidationError("This trip is full.")
    check_gender(trek, user)
    if trek.gender_policy != Trek.GenderPolicy.ANY and not user.profile.gender:
        raise ValidationError("They haven't set their gender, and this trip needs it.")
    member = _seat_member(trek, user)
    if member.role != data["role"]:
        member.role = data["role"]
        member.save(update_fields=["role"])
    JoinRequest.objects.filter(trek=trek, user=user, status__in=OPEN).update(
        status=JoinRequest.Status.APPROVED, decided_at=timezone.now()
    )
    notify([user], "trip_update", title=f"You were added to {trek.title}"[:120], body="Open the trip to see the plan.",
           url=f"/trek/{trek.slug}", trek_title=trek.title)  # fmt: skip
    return member


def _change_role(admin, member, data: dict) -> None:
    _lock_trek(pk=member.trek_id)
    member.refresh_from_db()
    if member.role not in (Role.HOST, Role.PARTICIPANT):
        raise ValidationError("This person left or is on hold.")
    if data.get("role") == Role.PARTICIPANT:
        _keep_a_host(member)
    save(member, data)


def _remove(admin, member) -> None:
    _lock_trek(pk=member.trek_id)
    _keep_a_host(member)
    remove_member(member, admin)


class RequestForm(serializers.Serializer):
    decision = serializers.ChoiceField([("approve", "Approve"), ("decline", "Decline")])
    note = serializers.CharField(required=False, allow_blank=True, max_length=200, help_text="Shown to the person.")


def _decide(admin, row, data: dict) -> None:
    if "decision" not in data:
        raise ValidationError({"decision": "Choose approve or decline."})
    decide_join_request(row, data["decision"] == "approve", data.get("note", ""))


# -- polls and money ----------------------------------------------------------------------


class PollForm(PollCreateSerializer):
    trek = serializers.PrimaryKeyRelatedField(queryset=Trek.objects.all())
    closed = serializers.BooleanField(required=False)


def _create_poll(admin, data: dict):
    options = data.pop("options")
    poll = save(Poll(created_by=admin), data)
    PollOption.objects.bulk_create(PollOption(poll=poll, text=text, sort_order=at) for at, text in enumerate(options))
    return poll


def _create_expense(admin, data: dict):
    payer = data.pop("paid_by")
    split = {"paid_by_id": payer.pk, "split_type": Expense.SplitType.EQUAL}
    return create_expense(data.pop("trek"), admin, {**data, **split})


def _update_expense(admin, row, data: dict) -> None:
    if payer := data.pop("paid_by", None):
        data["paid_by_id"] = payer.pk
    update_expense(row, admin, data)


# -- the list -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Kind:
    label: str
    one: str
    form: type[serializers.Serializer]
    rows: Callable
    title: Callable
    search: tuple[str, ...] = ()
    person: str = ""  # the attribute that holds whose it is
    trip: str = "trek"
    once: tuple[str, ...] = ()  # only chosen when creating
    later: tuple[str, ...] = ()  # only changed afterwards
    at: str = "created_at"
    create: Callable | None = None
    update: Callable | None = _update
    delete: Callable | None = _delete
    values: Callable | None = None
    note: str = ""


def _plain(label: str, one: str, model, title: str, *fields: str, author: str = "", **more) -> Kind:
    """A trip's own content: every listed field, created by the admin."""
    options = {"rows": model.objects.all, "title": lambda row: getattr(row, title), "once": ("trek",),
               "search": (title, "trek__title"), "create": _create(model, author), "person": author}  # fmt: skip
    return Kind(label, one, form(model, "trek", *fields), **{**options, **more})


KINDS = {
    "users": Kind(
        "Users", "user", UserForm, User.objects.all, lambda row: row.display_name, trip="", at="date_joined",
        search=("profile__display_name", "first_name", "last_name"), create=_create_user, update=_update_user,
        delete=None, values=_user_values,
        note="A new address or password signs the person out everywhere. A new address has to be verified again.",
    ),
    "trips": Kind(
        "Trips", "trip", TripForm, Trek.objects.all, lambda row: row.title, trip="", person="created_by",
        search=("title", "location"), once=("host",), create=_create_trip, update=_update_trip, delete=None,
        note="The hosts are told about the change.",
    ),
    "members": Kind(
        "Members", "member", MemberForm, TrekMember.objects.all, lambda row: f"{row.user.display_name} · {row.get_role_display()}",
        person="user", search=("user__profile__display_name", "trek__title"), at="joined_at", once=("trek", "user"),
        create=_add_member, update=_change_role, delete=_remove,
        note="Someone you remove needs a host's approval to come back.",
    ),
    "requests": Kind(
        "Join requests", "join request", RequestForm, lambda: JoinRequest.objects.filter(status__in=OPEN),
        lambda row: f"{row.user.display_name} · {row.get_status_display()}", person="user",
        search=("user__profile__display_name", "trek__title"), update=_decide, delete=None, values=lambda row: {},
        note="Usually the host decides. Approving gives the person a seat.",
    ),
    "days": _plain("Itinerary days", "day", ItineraryDay, "title", "day_number", "date", "title", "description",
                   "altitude_m", "distance_km", "stay", "notes", at=""),
    "files": _plain("Itinerary files", "file", ItineraryFile, "title", "title", person="uploaded_by",
                    at="uploaded_at", create=None),
    "shared-items": _plain("Shared items", "shared item", GeneralItem, "name", "name", "category", "quantity",
                           "notes", "done", author="created_by"),
    "personal-items": _plain(
        "Packing list", "packing item", PersonalItem, "name", "name", "category", "notes", author="created_by",
        rows=lambda: PersonalItem.objects.filter(applies_to_all=True, is_private=False),
        note="Only what a host asks everyone to pack. People's own items stay private."),
    "links": _plain("Trip links", "link", TrekLink, "label", "kind", "label", "url", "is_public"),
    "announcements": _plain("Announcements", "announcement", Announcement, "body", "body", author="author",
                            note="Nobody is notified."),
    "questions": _plain("Questions", "question", Question, "body", "body", "is_hidden", author="author"),
    "replies": Kind(
        "Replies", "reply", form(Reply, "question", "body", "is_answer"), Reply.objects.all, lambda row: row.body,
        person="author", trip="question.trek", search=("body", "question__trek__title"), once=("question",),
        create=_create(Reply, "author"),
    ),
    "polls": Kind(
        "Polls", "poll", PollForm, Poll.objects.all, lambda row: row.question, person="created_by",
        search=("question", "trek__title"), once=("trek", "options", "allow_multiple", "is_anonymous"),
        later=("closed",), create=_create_poll,
    ),
    "expenses": Kind(
        "Expenses", "expense",
        form(Expense, "trek", "paid_by", "amount", "category", "description", "notes", "expense_date"),
        Expense.objects.all, lambda row: f"{row.description or row.get_category_display()} · {row.amount}",
        person="paid_by", search=("description", "trek__title"), once=("trek",), create=_create_expense,
        update=_update_expense, note="A new expense is split equally between everyone on the trip. Balances change at once.",
    ),
    "settlements": Kind(
        "Settlements", "settlement", form(Settlement, "note"), Settlement.objects.all,
        lambda row: f"{row.from_user.display_name} paid {row.to_user.display_name} {row.amount}", person="from_user",
        search=("note", "trek__title"), note="Deleting one makes the debt open again.",
    ),
    "photos": Kind(
        "Highlights", "highlight", form(TripHighlight, "caption"),
        lambda: TripHighlight.objects.filter(trek__is_listed=True, trek__show_highlights=True),
        lambda row: row.caption or ("Photo" if row.image else "Video"), person="created_by",
        search=("caption", "trek__title"), note="Only photos and videos anyone can already see.",
    ),
    "profile-links": Kind(
        "Profile links", "profile link", form(ProfileLink, "label"),
        lambda: ProfileLink.objects.exclude(kind__in=("PHONE", "WHATSAPP", "EMAIL")),
        lambda row: f"{row.get_kind_display()} · {row.label or 'no label'}", person="user", trip="",
        search=("label", "user__profile__display_name"), note="Phone numbers and addresses are left out.",
    ),
    "notices": Kind(
        "Notices", "notice", form(SiteAlert, "level", "title", "body", "ends_at"), SiteAlert.objects.all,
        lambda row: row.title, trip="", search=("title",), update=_site_update, delete=None,
        note="Changed on the site at once. Nobody is notified again.",
    ),
    "blocks": Kind(
        "Blocked addresses", "blocked address", form(BlockedAddress, "reason", "until"), BlockedAddress.objects.all,
        lambda row: row.reason or f"Block #{row.pk}", trip="", search=("reason",), update=_site_update, delete=None,
    ),
}  # fmt: skip


# -- what the screens need ----------------------------------------------------------------------

_TYPES = (
    (serializers.BooleanField, "bool"),
    (serializers.ChoiceField, "choice"),
    (serializers.DateTimeField, "datetime"),
    (serializers.DateField, "date"),
    (serializers.IntegerField, "number"),
    (serializers.DecimalField, "decimal"),
    ((serializers.ListField, serializers.JSONField), "lines"),
)
_REFS = {User: "user", Trek: "trip", Question: "question"}


def _default(form_class, name: str, field):
    """What a new row starts with, so the form can show it."""
    if not isinstance(field, serializers.ModelSerializer) and field.default not in (serializers.empty, None):
        return field.default
    model = getattr(getattr(form_class, "Meta", None), "model", None)
    if model is None or isinstance(field, serializers.PrimaryKeyRelatedField):
        return None
    column = model._meta.get_field(name)
    return column.default if column.has_default() and not callable(column.default) else None


def _field(name: str, field, default) -> dict:
    kind = next((text for cls, text in _TYPES if isinstance(field, cls)), "text")
    if isinstance(field, serializers.PrimaryKeyRelatedField):
        kind = _REFS[field.queryset.model]
    elif name == "password":
        kind = "password"
    elif kind == "text" and (field.style.get("base_template") == "textarea.html" or "rows" in field.style):
        kind = "long"
    label = str(field.label or name.replace("_", " ")).removesuffix(" m").removesuffix(" km")
    return {
        "name": name,
        "label": {"Trek": "Trip", "Is listed": "Listed publicly", "Altitude": "Altitude (m)", "Distance": "Distance (km)"}.get(
            label[:1].upper() + label[1:], label[:1].upper() + label[1:]
        ),
        "type": kind,
        "required": field.required,
        "default": default,
        "empty": bool(field.allow_null or getattr(field, "allow_blank", False)),
        "help": str(field.help_text or ""),
        "max": getattr(field, "max_length", None) if kind in ("text", "long") else None,
        "choices": [{"value": value, "label": str(text)} for value, text in field.choices.items()]
        if kind == "choice"
        else None,
    }


def describe(name: str) -> dict:
    kind = KINDS[name]
    return {
        "key": name,
        "label": kind.label,
        "one": kind.one,
        "note": kind.note,
        "count": kind.rows().count(),
        "create": kind.create is not None,
        "update": kind.update is not None,
        "delete": kind.delete is not None,
        "once": kind.once,
        "later": kind.later,
        "fields": [_field(at, field, _default(kind.form, at, field)) for at, field in kind.form().fields.items()],
    }


def _reach(row, path: str):
    for part in path.split(".") if path else ():
        row = getattr(row, part, None)
    return row if path else None


def shape(name: str, row) -> dict:
    kind = KINDS[name]
    trip, person = _reach(row, kind.trip), _reach(row, kind.person)
    # An anonymous poll stays anonymous here too.
    hidden = getattr(row, "is_anonymous", False)
    return {
        "id": row.pk,
        "title": str(kind.title(row))[:160] or f"#{row.pk}",
        "trip": {"id": trip.pk, "title": trip.title} if trip else None,
        "person": {"id": person.pk, "name": person.display_name} if person and not hidden else None,
        "at": getattr(row, kind.at) if kind.at else None,
    }


def find(name: str, q: str, trip: int | None, user: int | None):
    kind = KINDS[name]
    rows = kind.rows().order_by("-pk")
    paths = [path.replace(".", "__") for path in (kind.trip, kind.person) if path]
    rows = rows.select_related(*paths, *([f"{paths[-1]}__profile"] if kind.person else []))
    if trip is not None:
        rows = rows.filter(**{kind.trip.replace(".", "__"): trip}) if kind.trip else rows.none()
    if user is not None:
        rows = rows.filter(**{kind.person: user}) if kind.person else rows.none()
    if q.lstrip("#").isdigit():
        return rows.filter(pk=int(q.lstrip("#")[:18]))
    if q:
        wanted = Q()
        for path in kind.search:
            wanted |= Q(**{f"{path}__icontains": q})
        rows = rows.filter(wanted)
    return rows


def values(name: str, row) -> dict:
    kind = KINDS[name]
    if kind.values:
        return kind.values(row)
    fields = [at for at, field in kind.form().fields.items() if at not in kind.once and not field.write_only]
    return {at: value for at, value in kind.form(row).to_representation(row).items() if at in fields} if not isinstance(
        row, Poll
    ) else {at: getattr(row, at) for at in fields}


def _checked(kind: Kind, sent, row=None) -> dict:
    if not isinstance(sent, dict):
        raise ValidationError({"values": "Send the fields as an object."})
    barred = set(sent) & set(kind.once if row else kind.later)
    unknown = set(sent) - set(kind.form().fields)
    if barred or unknown:
        raise ValidationError({name: "This cannot be set here." for name in barred | unknown})
    checked = kind.form(row, data=sent, partial=row is not None)
    checked.is_valid(raise_exception=True)
    data = dict(checked.validated_data)
    if row is not None:  # defaults are for new rows
        data = {name: value for name, value in data.items() if name in sent}
        if not data:
            raise ValidationError("Nothing was changed.")
    return data


def write(name: str, admin, sent, row=None):
    """Create, or change ``row``. Returns the row."""
    kind = KINDS[name]
    data = _checked(kind, sent, row)
    try:
        with transaction.atomic():
            if row is None:
                return kind.create(admin, data)
            kind.update(admin, row, data)
            return row
    except ModelError as error:
        raise ValidationError(error.message_dict if hasattr(error, "error_dict") else error.messages) from None


def remove(name: str, admin, row) -> None:
    with transaction.atomic():
        KINDS[name].delete(admin, row)
