"""Shared test helpers: an authenticated APITestCase base + factories.

Run: uv run python manage.py test --settings=core.settings_test
"""

import io
import re
import tempfile
from dataclasses import dataclass
from decimal import Decimal
from fnmatch import fnmatchcase

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import override_settings
from django.urls import URLResolver, get_resolver
from PIL import Image
from rest_framework.test import APITestCase

from checklists.models import GeneralItem, PersonalItem
from connections.models import ChatMessage
from expenses.models import Settlement
from expenses.services import create_expense
from interactions.models import DirectMessage, Poll, PollOption
from itinerary.models import ItineraryDay, ItineraryFile
from qa.models import Question, Reply
from treks.models import (
    Announcement,
    JoinRequest,
    Trek,
    TrekInquiry,
    TrekLink,
    TrekMember,
    TripHighlight,
)
from treks.services import create_trek
from users.models import HostReview, ProfileLink

User = get_user_model()

DEFAULT_PASSWORD = "TestPass!1234"


def make_user(email: str = "participant@example.com", password: str = DEFAULT_PASSWORD, **extra) -> User:
    return User.objects.create_user(email=email, password=password, **extra)


def png_bytes(size=(8, 8)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "teal").save(out, "PNG")
    return out.getvalue()


class APITestBase(APITestCase):
    """Base with a ready organizer + trek and an authenticate() helper."""

    @classmethod
    def setUpTestData(cls):
        cls.host = make_user("host@example.com")
        cls.participant = make_user("participant@example.com")
        cls.other = make_user("other@example.com")
        cls.trek = create_trek(
            cls.host,
            {
                "title": "Test Trek",
                "description": "A test trek",
                "location": "Himalayas",
                "difficulty": Trek.Difficulty.MODERATE,
                "status": Trek.Status.PLANNING,
                "is_listed": True,
            },
        )

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    @classmethod
    def add_member(cls, user, trek=None, role=TrekMember.Role.PARTICIPANT) -> TrekMember:
        return TrekMember.objects.create(trek=trek or cls.trek, user=user, role=role)


class FakeRedis:
    """In-memory Redis stand-in for throttle/queue tests (no server needed).

    Implements the tiny surface the app uses: get/set/delete/expire/incr,
    pipelines and hashes. Monkeypatch ``core.throttling.get_redis`` (or
    ``core.redis_util.get_redis``) to return one.
    """

    def __init__(self):
        self.store: dict = {}
        self.expires: dict = {}

    # -- basics ---------------------------------------------------------
    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ex=None, nx=False):
        if nx and key in self.store:
            return None
        self.store[key] = value
        return True

    def delete(self, *keys):
        return sum(1 for key in keys if self.store.pop(key, None) is not None)

    def mget(self, keys):
        return [self.store.get(key) for key in keys]

    def sadd(self, key, *values):
        self.store.setdefault(key, set()).update(values)

    def smembers(self, key):
        return set(self.store.get(key, set()))

    def exists(self, key):
        return int(key in self.store)

    def expire(self, key, seconds):
        if key in self.store:
            self.expires[key] = seconds
            return True
        return False

    def incr(self, key):
        self.store[key] = int(self.store.get(key, 0)) + 1
        return self.store[key]

    def ping(self):
        return True

    # -- lists and counters (uptime) --------------------------------------
    def lpush(self, key, *values):
        for value in values:
            self.store.setdefault(key, []).insert(0, value)
        return len(self.store[key])

    def lrange(self, key, start, stop):
        return self.store.get(key, [])[start : stop + 1]

    def ltrim(self, key, start, stop):
        if key in self.store:
            self.store[key] = self.store[key][start : stop + 1]
        return True

    def hincrby(self, key, field, amount=1):
        bucket = self.store.setdefault(key, {})
        bucket[field] = int(bucket.get(field, 0)) + amount
        return bucket[field]

    # -- hashes (executing tracker) --------------------------------------
    def hset(self, key, field=None, value=None, mapping=None):
        bucket = self.store.setdefault(key, {})
        if mapping:
            bucket.update(mapping)
        elif field is not None:
            bucket[field] = value
        return len(bucket)

    def hget(self, key, field):
        return self.store.get(key, {}).get(field)

    def hdel(self, key, *fields):
        bucket = self.store.get(key, {})
        removed = sum(1 for field in fields if bucket.pop(field, None) is not None)
        if not bucket:
            self.store.pop(key, None)
        return removed

    def hgetall(self, key):
        return dict(self.store.get(key, {}))

    # -- admin panel -------------------------------------------------------
    def scan_iter(self, match="*", count=None):
        return iter([key for key in self.store if fnmatchcase(str(key), match)])

    def info(self):
        return {"used_memory": 900, "maxmemory": 1000, "maxmemory_policy": "allkeys-lru", "keyspace_hits": 3}

    # -- pipelines --------------------------------------------------------
    def pipeline(self, transaction=False):
        parent = self
        commands = []

        class _Pipe:
            def __getattr__(self, name):
                def recorder(*args, **kwargs):
                    commands.append((name, args, kwargs))
                    return self

                return recorder

            def execute(self):
                results = []
                for name, args, kwargs in commands:
                    results.append(getattr(parent, name)(*args, **kwargs))
                return results

        return _Pipe()


# ----------------------------------------------------------------------------
# A trip with one of everything, for the sweeps over the whole API
# ----------------------------------------------------------------------------

# Every piece of members-only text carries this, so a response can be searched.
SECRET = "SECRETMARK"


# Each person gets their own birth date, so a match names its owner.
_BIRTH_DAYS = {"host": 1, "participant": 2, "buddy": 3, "held": 4, "left": 5, "outsider": 6, "applicant": 7}


def pii_for(tag: str) -> dict:
    """Recognisable values for every field nobody else may read."""
    return {
        "email": f"zzmail-{tag}@pii.example",
        "phone": f"ZZPHONE-{tag}",
        "emergency_contact": f"ZZSOS-{tag}",
        "allergies": f"ZZALLERGY-{tag}",
        "medications": f"ZZMEDS-{tag}",
        "medical_notes": f"ZZNOTES-{tag}",
        "blood_group": f"ZZBLOOD-{tag}",
        "date_of_birth": f"1987-03-{_BIRTH_DAYS[tag]:02d}",
    }


def pii_user(tag: str) -> User:
    values = pii_for(tag)
    user = make_user(values.pop("email"))
    profile = user.profile
    profile.display_name = f"Person {tag}"
    profile.gender = "FEMALE"
    for field, value in values.items():
        setattr(profile, field, value)
    profile.save()
    return user


class TempMediaMixin:
    """Uploads go to a throwaway directory, never to ``backend/media``."""

    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.TemporaryDirectory()
        cls._media_override = override_settings(MEDIA_ROOT=cls._media.name)
        cls._media_override.enable()
        try:
            super().setUpClass()
        except Exception:
            cls._media_override.disable()
            cls._media.cleanup()
            raise

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._media_override.disable()
        cls._media.cleanup()


class TripWorld:
    """A trip holding one object of every kind the API can address by id."""

    def __init__(self, *, listed: bool = False):
        self.host = pii_user("host")
        self.participant = pii_user("participant")
        self.buddy = pii_user("buddy")
        self.held = pii_user("held")
        self.left = pii_user("left")
        self.outsider = pii_user("outsider")
        self.applicant = pii_user("applicant")

        public = dict.fromkeys(
            (
                "show_itinerary",
                "show_announcements",
                "show_shared_items",
                "show_personal_items",
                "show_highlights",
                "show_polls",
                "show_members",
            ),
            listed,
        )
        self.trek = create_trek(
            self.host,
            {
                "title": "Ridge Walk",
                "description": "Two days on the ridge",
                "location": "Himalayas",
                "status": Trek.Status.PLANNING,
                "is_listed": listed,
                "meeting_point": f"{SECRET} meeting point",
                **public,
            },
        )
        self.members = {}
        for name, role in (
            ("participant", TrekMember.Role.PARTICIPANT),
            ("buddy", TrekMember.Role.PARTICIPANT),
            ("held", TrekMember.Role.HELD),
            ("left", TrekMember.Role.LEFT),
        ):
            self.members[name] = TrekMember.objects.create(trek=self.trek, user=getattr(self, name), role=role)
        self._fill()

    def _fill(self) -> None:
        trek, host, buddy = self.trek, self.host, self.buddy
        self.day = ItineraryDay.objects.create(
            trek=trek, day_number=1, title=f"{SECRET} day", description=f"{SECRET} route"
        )
        self.file = ItineraryFile.objects.create(
            trek=trek, title=f"{SECRET} plan", file=ContentFile(f"{SECRET} body".encode(), "plan.md"), uploaded_by=host
        )
        self.link = TrekLink.objects.create(
            trek=trek, label=f"{SECRET} group", url=f"https://chat.example/{SECRET}"
        )
        self.highlight = TripHighlight.objects.create(
            trek=trek,
            image=ContentFile(png_bytes(), "view.png"),
            caption=f"{SECRET} caption",
            created_by=host,
        )
        self.announcement = Announcement.objects.create(trek=trek, author=host, body=f"{SECRET} announcement")
        self.inquiry = TrekInquiry.objects.create(trek=trek, sender=self.applicant, body=f"{SECRET} inquiry")
        self.join_request = JoinRequest.objects.create(trek=trek, user=self.applicant, message=f"{SECRET} request")
        self.general_item = GeneralItem.objects.create(trek=trek, name=f"{SECRET} stove", created_by=host)
        self.personal_item = PersonalItem.objects.create(
            trek=trek, name=f"{SECRET} boots", applies_to_all=True, created_by=host
        )
        self.private_item = PersonalItem.objects.create(
            trek=trek,
            name=f"{SECRET} private pills",
            applies_to_all=False,
            is_private=True,
            member=buddy,
            created_by=buddy,
        )
        # The participant agreed to show the hosts their safety details.
        JoinRequest.objects.create(
            trek=trek, user=self.participant, status=JoinRequest.Status.APPROVED, share_health_info=True
        )
        self.question = Question.objects.create(trek=trek, author=buddy, body=f"{SECRET} question")
        self.reply = Reply.objects.create(question=self.question, author=host, body=f"{SECRET} reply")
        self.expense = create_expense(
            trek, host, {"amount": Decimal("90.00"), "split_type": "EQUAL", "description": f"{SECRET} fuel"}
        )
        self.settlement = Settlement.objects.create(
            trek=trek, from_user=buddy, to_user=host, amount=Decimal("10.00"), note=f"{SECRET} paid", created_by=buddy
        )
        self.poll = Poll.objects.create(trek=trek, created_by=host, question=f"{SECRET} poll")
        PollOption.objects.create(poll=self.poll, text=f"{SECRET} option")
        self.message = DirectMessage.objects.create(
            trek=trek, sender=buddy, recipient=host, body=f"{SECRET} trip message"
        )
        self.review = HostReview.objects.create(trek=trek, author=buddy, rating=4, comment=f"{SECRET} review")
        self.profile_link = ProfileLink.objects.create(
            user=buddy, kind=ProfileLink.Kind.WEBSITE, value=f"https://example.com/{SECRET}"
        )
        self.chat_message = ChatMessage.objects.create(sender=buddy, recipient=host, body=f"{SECRET} private chat")
        from datetime import timedelta

        from django.utils import timezone

        from core.models import Feedback
        from panel.models import AdminSession, BlockedAddress, SiteAlert
        from treks.models import DateOption

        self.feedback = Feedback.objects.create(name="Asker", email="a@example.com", subject=SECRET, content=SECRET)
        self.alert = SiteAlert.objects.create(title="Notice")
        self.block = BlockedAddress.objects.create(
            address="203.0.113.9", address_hash="x" * 64, until=timezone.now() + timedelta(days=1)
        )
        self.admin_session = AdminSession.objects.create(user=host, token_hash="y" * 64, auth_hash="z")
        self.date_option = DateOption.objects.create(trek=self.trek, start_date="2031-01-01", end_date="2031-01-02")

    def url_values(self) -> dict:
        """The id to put in a URL, keyed by the path segment in front of it."""
        return {
            "join-requests": self.join_request.pk,
            "members": self.participant.pk,
            "links": self.link.pk,
            "highlights": self.highlight.pk,
            "announcements": self.announcement.pk,
            "date-options": self.date_option.pk,
            "inquiries": self.inquiry.pk,
            "days": self.day.pk,
            "files": self.file.pk,
            "general-items": self.general_item.pk,
            "personal-items": self.personal_item.pk,
            "checklist": self.personal_item.pk,
            "questions": self.question.pk,
            "replies": self.reply.pk,
            "expenses": self.expense.pk,
            "settlements": self.settlement.pk,
            "polls": self.poll.pk,
            "chat": self.buddy.pk,
            "people": self.buddy.pk,
            "chats": self.buddy.pk,
            "hosts": self.host.pk,
            "reviews": self.review.pk,
            "join": self.trek.join_code,
            "message_id": self.chat_message.pk,
            "treks": self.trek.slug,
            "public": self.trek.slug,
            # admin panel
            "users": self.buddy.pk,
            "trips": self.trek.pk,
            "photos": self.highlight.pk,
            "feedback": self.feedback.pk,
            "alerts": self.alert.pk,
            "blocks": self.block.pk,
            "sessions": self.admin_session.pk,
            "records": "days",
            "name": self.day.pk,
        }


_PARAM = re.compile(r"\(\?P<(\w+)>[^)]*\)|<(?:\w+:)?(\w+)>")


@dataclass(frozen=True)
class Route:
    """One method on one URL under /api/v1/, as ``GET treks/{trek_slug}/links/``."""

    method: str
    template: str

    @property
    def key(self) -> str:
        return f"{self.method} {self.template}"

    def url(self, values: dict, **overrides) -> str:
        """Fill the placeholders from ``TripWorld.url_values()``."""
        names = self.template.split("/")
        parts = list(names)
        for index, part in enumerate(names):
            if not (part.startswith("{") and part.endswith("}")):
                continue
            name = part[1:-1]
            if name in overrides:
                parts[index] = str(overrides[name])
                continue
            before = names[index - 1] if index else ""
            if before == "{name}":
                before = "name"  # records/{name}/{pk}/
            elif before.startswith("{"):
                # chats/{user_id}/{message_id}/ — the only id that follows an id.
                before = name
            if before not in values:
                raise AssertionError(f"Teach TripWorld.url_values() how to fill {name!r} in {self.template!r}")
            parts[index] = str(values[before])
        return "/api/v1/" + "/".join(parts)


def _walk(patterns, prefix: str = ""):
    for pattern in patterns:
        piece = str(pattern.pattern).removeprefix("^").removesuffix("$")
        if isinstance(pattern, URLResolver):
            yield from _walk(pattern.url_patterns, prefix + piece)
        else:
            yield prefix + piece, pattern.callback


def _methods(callback) -> list[str]:
    view = callback.cls
    actions = getattr(callback, "actions", None)
    names = actions if actions else [name for name in view.http_method_names if hasattr(view, name)]
    return sorted({n.upper() for n in names if n in view.http_method_names and n not in ("options", "head")})


def api_routes() -> list[Route]:
    """Every method of every route under /api/v1/, read from the URL resolver.

    Raises on anything it cannot understand, so a new route is never skipped.
    """
    routes = {}
    for path, callback in _walk(get_resolver().url_patterns):
        if not path.startswith("api/v1/"):
            continue
        if "format" in path:  # DRF's ".json" twins of a route listed without it
            continue
        template = _PARAM.sub(lambda m: "{%s}" % (m[1] or m[2]), path.removeprefix("api/v1/"))
        if re.search(r"[\\\[\]()?^$*+|<>]", template):
            raise AssertionError(f"api_routes() cannot read the URL pattern {path!r}")
        if not hasattr(callback, "cls"):
            raise AssertionError(f"{path!r} is not a DRF view; the access sweep cannot check it")
        for method in _methods(callback):
            routes[(method, template)] = Route(method, template)
    return [routes[key] for key in sorted(routes)]


def database_snapshot() -> dict:
    """Every row of every project table, to prove a refused call wrote nothing."""
    project = ("core", "users", "treks", "itinerary", "checklists", "qa", "expenses",
               "interactions", "connections", "notifications", "panel")
    return {
        model._meta.label: list(model._default_manager.order_by("pk").values())
        for model in apps.get_models()
        if model._meta.app_label in project
    }
