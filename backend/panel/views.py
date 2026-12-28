"""The admin panel's API, under /api/v1/admin/.

Every view inherits ``PanelView``: only a live panel session of a superuser gets
in. Reads are GET; a change is a POST with an ``action`` and is written to the
admin log. Private messages, medical data, phone numbers and birth dates are
never part of an answer.
"""

import ipaddress
import logging
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from core import jobs, uptime
from core.crypto import decrypt_text, lookup_hash
from core.models import Feedback
from core.pagination import StandardPagination
from core.params import parse_bool, parse_int, parse_text
from core.redis_util import get_redis
from core.throttling import SCOPED_THROTTLES, RedisScopedRateThrottle, client_ip
from expenses.services import compute_balances
from notifications.models import PushSubscription
from notifications.services import notify
from treks.models import JoinRequest, Trek, TrekMember, TripHighlight
from users import account
from users.email_services import mark_verified
from users.models import HostReview
from users.tokens import revoke_sessions

from . import cleanup, events, health, records, site, stats, storage
from .audit import audit
from .auth import IsPanelAdmin, PanelAuthentication, live_sessions, sign_in
from .models import AdminLog, AdminSession, BlockedAddress, SiteAlert, SiteEvent, SiteSettings, TraceEvent
from .records import tell_hosts
from .trace import acting

logger = logging.getLogger(__name__)

User = get_user_model()
Role = TrekMember.Role
IN_TRIP = (Role.HOST, Role.PARTICIPANT, Role.HELD)


class PanelView(APIView):
    authentication_classes = [PanelAuthentication]
    permission_classes = [IsPanelAdmin]
    schema = None  # not part of the public API docs

    def days(self) -> int:
        value = self.request.query_params.get("days", "7")
        return int(value) if value in {str(days) for days in stats.RANGES} else 7

    def q(self) -> str:
        return parse_text(self.request.query_params.get("q"), "q", 100).strip()

    def page(self, rows, shape):
        """One page of ``rows`` in the usual envelope, each through ``shape``."""
        paginator = StandardPagination()
        items = paginator.paginate_queryset(rows, self.request, view=self)
        return paginator.get_paginated_response([shape(row) for row in items])

    def act(self, target=None):
        """Run ``do_<action>`` for a POST. The method returns the answer's message."""
        name = parse_text(self.request.data.get("action"), "action", 40)
        method = getattr(self, f"do_{name}", None) if name.isidentifier() else None
        if method is None:
            raise ValidationError({"action": "Unknown action."})
        with acting("an admin"):
            message = method(target) if target is not None else method()
        return Response({"message": message})

    def confirm(self, word: str) -> None:
        if self.request.data.get("confirm") != word:
            raise ValidationError({"confirm": f"Type {word} to confirm."})


# -- session --------------------------------------------------------------------


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = SCOPED_THROTTLES
    throttle_scope = "auth"
    schema = None

    def post(self, request):
        email = parse_text(request.data.get("email"), "email", 254)
        password = parse_text(request.data.get("password"), "password", 256)
        token, session = sign_in(request, email, password)
        AdminLog.objects.create(actor=session.user, action="Signed in to the panel", detail=session.device)
        return Response({"token": token, "name": session.user.display_name})


class LogoutView(PanelView):
    def post(self, request):
        request.auth.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(PanelView):
    """Who is signed in, and the counts on the menu."""

    def get(self, request):
        return Response({"name": request.user.display_name, "waiting": stats.attention(), "online": stats.online()})


# -- numbers --------------------------------------------------------------------


class OverviewView(PanelView):
    def get(self, request):
        return Response({**stats.overview(self.days()), "switches": site.switches()})

    def post(self, request):
        return self.act()

    def do_pause(self):
        """Save the switches. What is paused shows as a notice on the site."""
        data = self.request.data
        row, _ = SiteSettings.objects.get_or_create(pk=1)
        row.signups_paused = parse_bool(data.get("signups", False), "signups")
        row.trips_paused = parse_bool(data.get("trips", False), "trips")
        row.joins_paused = parse_bool(data.get("joins", False), "joins")
        row.message = parse_text(data.get("message"), "message", 300).strip()
        row.save()
        site.forget()
        paused = [name for name in ("signups", "trips", "joins") if site.switches()[name]]
        audit(self.request, "Changed the switches", detail=f"Paused: {', '.join(paused) or 'nothing'}")
        return "Saved. The site follows within 15 seconds."


def _event(row: SiteEvent) -> dict:
    return {
        "id": row.pk,
        "at": row.created_at,
        "kind": row.kind,
        "visitor": row.visitor,
        "user": _person(row.user) if row.user else None,
        "page": row.page,
        "trip": {"id": row.trek_id, "title": row.trek.title} if row.trek else None,
        "term": row.term,
        "results": row.results,
        "source": row.source,
        "device": row.device,
        "browser": row.browser,
        "system": row.system,
    }


class VisitorsView(PanelView):
    def get(self, request):
        rows = stats.visitors(self.days())
        if device := parse_text(request.query_params.get("device"), "device", 10):
            rows = rows.filter(device=device)
        answer = self.page(rows, dict)
        ids = {row["user"] for row in answer.data["items"] if row["user"]}
        names = {user.pk: _person(user) for user in User.objects.filter(pk__in=ids).select_related("profile")}
        for row in answer.data["items"]:
            row["user"] = names.get(row["user"])
        return answer

    def post(self, request):
        return self.act()

    def do_reset(self):
        self.confirm("RESET")
        count, _ = SiteEvent.objects.all().delete()
        audit(self.request, "Deleted all visit and search records", detail=f"{count} records")
        return "All visit and search records are deleted."


class ActivityView(PanelView):
    """Single events, newest first; ``?visitor=`` for one visitor's day."""

    def get(self, request):
        rows = SiteEvent.objects.select_related("trek", "user__profile")
        if visitor := parse_text(request.query_params.get("visitor"), "visitor", 16):
            rows = rows.filter(visitor=visitor)
        if user := parse_text(request.query_params.get("user"), "user", 18):
            rows = rows.filter(user=parse_int(user, "user"))
        if (kind := request.query_params.get("kind")) in SiteEvent.Kind.values:
            rows = rows.filter(kind=kind)
        return self.page(rows, _event)


class GrowthView(PanelView):
    """Accounts, trips, joins and posts per day, week or month."""

    def get(self, request):
        by = request.query_params.get("by")
        return Response(stats.growth(by if by in stats.STEPS else "day"))


class TraceView(PanelView):
    """Accounts and trips over time, deleted ones included."""

    def get(self, request):
        rows = TraceEvent.objects.all()
        params = request.query_params
        if (kind := params.get("kind")) in TraceEvent.Kind.values:
            rows = rows.filter(kind=kind)
        if user := parse_text(params.get("user"), "user", 18):
            rows = rows.filter(user_id=parse_int(user, "user"))
        answer = self.page(rows, lambda row: row)
        rows = answer.data["items"]
        people = User.objects.filter(pk__in={row.user_id for row in rows if row.user_id}).select_related("profile")
        names = {user.pk: user.display_name for user in people}
        trips = set(Trek.objects.filter(pk__in={row.trek_id for row in rows if row.trek_id}).values_list("pk", flat=True))
        answer.data["items"] = [
            {
                "id": row.pk,
                "kind": row.kind,
                "at": row.at,
                "by": row.by,
                "user": {"id": row.user_id, "name": names.get(row.user_id)} if row.user_id else None,
                "trip": {"id": row.trek_id, "title": row.label, "exists": row.trek_id in trips} if row.trek_id else None,
            }
            for row in rows
        ]
        return answer


class SearchesView(PanelView):
    def get(self, request):
        params = request.query_params
        rows = stats.searches(
            self.days(), q=self.q(), only_empty=params.get("empty") == "1", sort=params.get("sort", "searches")
        )
        answer = self.page(rows, dict)
        answer.data["numbers"] = stats.search_numbers(self.days())
        return answer


# -- people ---------------------------------------------------------------------


def _masked(email: str) -> str:
    name, _, host = (email or "").partition("@")
    return f"{name[:2]}***@{host}" if host else ""


def _person(user) -> dict:
    return {"id": user.pk, "name": user.display_name}


class UsersView(PanelView):
    SORTS = {
        "newest": ("-date_joined", "-pk"),
        "active": ("-last_login", "-pk"),
        "name": ("profile__display_name", "pk"),
        "trips": ("-hosted", "-pk"),
    }
    FILTERS = {
        "admins": Q(is_superuser=True) | Q(is_staff=True),
        "disabled": Q(is_active=False),
    }

    def get(self, request):
        rows = User.objects.select_related("profile").annotate(
            hosted=Count("trek_memberships", filter=Q(trek_memberships__role=Role.HOST)),
            joined=Count("trek_memberships", filter=Q(trek_memberships__role=Role.PARTICIPANT)),
        )
        q = self.q()
        if "@" in q:
            rows = rows.filter(email_hash=lookup_hash(q))  # encrypted: only the whole address matches
        elif q.lstrip("#").isdigit():
            rows = rows.filter(pk=int(q.lstrip("#")[:18]))
        elif q:
            rows = rows.filter(
                Q(profile__display_name__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
            )
        if (wanted := request.query_params.get("filter")) in self.FILTERS:
            rows = rows.filter(self.FILTERS[wanted])
        rows = rows.order_by(*self.SORTS.get(request.query_params.get("sort"), self.SORTS["newest"]))
        return self.page(rows, self.shape)

    @staticmethod
    def shape(user) -> dict:
        # last_login is empty for people who only ever used Google.
        return {
            **_person(user),
            "avatar_url": user.profile.avatar_url,
            "email": _masked(user.email),
            "verified": user.email_verified,
            "admin": user.is_superuser or user.is_staff,
            "active": user.is_active,
            "joined_at": user.date_joined,
            "last_login": user.last_login,
            "hosted": user.hosted,
            "joined": user.joined,
        }


class UserView(PanelView):
    def get(self, request, pk: int):
        user = get_object_or_404(User.objects.select_related("profile"), pk=pk)
        memberships = user.trek_memberships.filter(role__in=IN_TRIP).select_related("trek").order_by("-joined_at")
        return Response(
            {
                **_person(user),
                "avatar_url": user.profile.avatar_url,
                "bio": user.profile.bio,
                "place": ", ".join(filter(None, [user.profile.city, user.profile.state])),
                "email": user.email,
                "verified": user.email_verified,
                "admin": user.is_superuser or user.is_staff,
                "active": user.is_active,
                "has_password": user.has_usable_password(),
                "joined_at": user.date_joined,
                "last_login": user.last_login,
                "push_browsers": PushSubscription.objects.filter(user=user).count(),
                "requests": JoinRequest.objects.filter(user=user).count(),
                "reviews": HostReview.objects.filter(author=user).count(),
                "trips": [
                    {
                        "id": row.trek_id,
                        "title": row.trek.title,
                        "slug": row.trek.slug,
                        "status": row.trek.status,
                        "role": row.role,
                    }
                    for row in memberships[:30]
                ],
                # Trips only this person hosts: deleting the account deletes them.
                "sole_host_of": account.preview(user)["hosted_trips"],
                "log": [_log(row) for row in AdminLog.objects.filter(kind="user", object_id=pk)[:10]],
                "protected": self.protected(user),
            }
        )

    def protected(self, user) -> bool:
        return user.pk == self.request.user.pk or user.is_superuser or user.is_staff

    def post(self, request, pk: int):
        return self.act(get_object_or_404(User.objects.select_related("profile"), pk=pk))

    def _change(self, user, action: str, detail: str = "") -> None:
        audit(self.request, action, kind="user", object_id=user.pk, detail=detail)

    def _not_admin(self, user) -> None:
        if self.protected(user):
            raise ValidationError("Admin accounts are managed in Django admin.")

    def do_verify_email(self, user):
        mark_verified(user)
        self._change(user, "Marked email as verified")
        return "Email marked as verified."

    def do_sign_out(self, user):
        revoke_sessions(user)
        self._change(user, "Signed the user out everywhere")
        return "Signed out on every device."

    def do_disable(self, user):
        self._not_admin(user)
        User.objects.filter(pk=user.pk).update(is_active=False)
        revoke_sessions(user)
        self._change(user, "Disabled the account", parse_text(self.request.data.get("reason"), "reason", 200))
        return "The account is disabled and signed out."

    def do_enable(self, user):
        self._not_admin(user)
        if user.email.endswith("@deleted.invalid"):
            raise ValidationError("This account was deleted. Only its money records are kept.")
        User.objects.filter(pk=user.pk).update(is_active=True)
        self._change(user, "Enabled the account")
        return "The account works again."

    def do_clear_profile(self, user):
        self._not_admin(user)
        profile = user.profile
        profile.bio = ""
        profile.avatar = None
        profile.save(update_fields=["bio", "avatar", "updated_at"])
        self._change(user, "Removed the photo and bio")
        return "Photo and bio removed."

    def do_delete(self, user):
        self._not_admin(user)
        self.confirm("DELETE")
        pk = user.pk
        account.delete_account(user)
        audit(self.request, "Deleted the account", kind="user", object_id=pk)
        return "The account is deleted."


# -- trips ------------------------------------------------------------------------


class TripsView(PanelView):
    SORTS = {
        "newest": ("-created_at", "-pk"),
        "views": ("-view_count", "-pk"),
        "people": ("-people", "-pk"),
        "start": ("start_date", "pk"),
    }

    def get(self, request):
        rows = Trek.objects.select_related("created_by__profile").annotate(
            people=Count("members", filter=Q(members__role__in=IN_TRIP))
        )
        if q := self.q():
            rows = rows.filter(
                Q(title__icontains=q) | Q(location__icontains=q) | Q(created_by__profile__display_name__icontains=q)
            )
        if (state := request.query_params.get("status")) in Trek.Status.values:
            rows = rows.filter(status=state)
        if (listed := request.query_params.get("listed")) in ("0", "1"):
            rows = rows.filter(is_listed=listed == "1")
        rows = rows.order_by(*self.SORTS.get(request.query_params.get("sort"), self.SORTS["newest"]))
        return self.page(rows, self.shape)

    @staticmethod
    def shape(trek) -> dict:
        return {
            "id": trek.pk,
            "title": trek.title,
            "slug": trek.slug,
            "location": trek.location,
            "status": trek.status,
            "listed": trek.is_listed,
            "host": _person(trek.created_by),
            "start_date": trek.start_date,
            "people": trek.people,
            "max_people": trek.max_participants,
            "views": trek.view_count,
            "shares": trek.share_count,
            "created_at": trek.created_at,
        }


class TripView(PanelView):
    def get(self, request, pk: int):
        trek = get_object_or_404(
            Trek.objects.select_related("created_by__profile").annotate(
                people=Count("members", filter=Q(members__role__in=IN_TRIP))
            ),
            pk=pk,
        )
        hosts = trek.members.filter(role=Role.HOST).select_related("user__profile")
        waiting = trek.join_requests.filter(status__in=[JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED])
        return Response(
            {
                **TripsView.shape(trek),
                "description": trek.description[:1500],
                "end_date": trek.end_date,
                "hosts": [_person(row.user) for row in hosts],
                "waiting": waiting.count(),
                "reviews": trek.reviews.count(),
                "highlights": trek.highlights.count(),
                "expenses": trek.expenses.count(),
                "unsettled": any(row["net"] for row in compute_balances(trek)),
                "log": [_log(row) for row in AdminLog.objects.filter(kind="trip", object_id=pk)[:10]],
            }
        )

    def post(self, request, pk: int):
        return self.act(get_object_or_404(Trek, pk=pk))

    def _reason(self) -> str:
        return parse_text(self.request.data.get("reason"), "reason", 180).strip()

    def do_unlist(self, trek):
        Trek.objects.filter(pk=trek.pk).update(is_listed=False, updated_at=timezone.now())
        reason = self._reason()
        tell_hosts(trek, "Your trip is no longer listed publicly", reason, f"/organize/{trek.slug}")
        audit(self.request, "Unlisted the trip", kind="trip", object_id=trek.pk, detail=reason)
        return "The trip is off the public list. Its hosts were told."

    def do_list(self, trek):
        Trek.objects.filter(pk=trek.pk).update(is_listed=True, updated_at=timezone.now())
        audit(self.request, "Listed the trip", kind="trip", object_id=trek.pk)
        return "The trip is on the public list."

    def do_status(self, trek):
        new = self.request.data.get("status")
        if new not in Trek.Status.values:
            raise ValidationError({"status": "Unknown status."})
        old = trek.status
        Trek.objects.filter(pk=trek.pk).update(status=new, updated_at=timezone.now())
        if new != old:
            tell_hosts(trek, f"Your trip is now {Trek.Status(new).label}", self._reason(), f"/organize/{trek.slug}")
            audit(self.request, "Changed the trip's status", kind="trip", object_id=trek.pk, detail=f"{old} to {new}")
        return f"Status is now {Trek.Status(new).label}."

    def do_delete(self, trek):
        self.confirm("DELETE")
        pk, reason = trek.pk, self._reason()
        tell_hosts(trek, "Your trip was removed", reason, "/organize")
        trek.delete()
        audit(self.request, "Deleted the trip", kind="trip", object_id=pk, detail=reason)
        return "The trip and everything in it is deleted."


# -- content ----------------------------------------------------------------------


class ReviewsView(PanelView):
    def get(self, request):
        rows = HostReview.objects.select_related("author__profile", "host__profile", "trek").prefetch_related("images")
        if q := self.q():
            rows = rows.filter(Q(comment__icontains=q) | Q(host_reply__icontains=q))
        if (rating := request.query_params.get("rating", "")) in tuple("12345"):
            rows = rows.filter(rating=int(rating))
        return self.page(rows.order_by("-created_at", "-pk"), self.shape)

    @staticmethod
    def shape(review) -> dict:
        return {
            "id": review.pk,
            "rating": review.rating,
            "comment": review.comment,
            "reply": review.host_reply,
            "anonymous": review.is_anonymous,
            "author": _person(review.author),
            "about": review.host.display_name if review.host else review.trek.title,
            "images": [row.image.url for row in review.images.all()],
            "created_at": review.created_at,
        }


class ReviewView(PanelView):
    def post(self, request, pk: int):
        return self.act(get_object_or_404(HostReview, pk=pk))

    def do_delete(self, review):
        pk = review.pk
        review.delete()
        audit(self.request, "Deleted a review", kind="review", object_id=pk)
        return "The review is deleted."

    def do_clear_reply(self, review):
        HostReview.objects.filter(pk=review.pk).update(host_reply="")
        audit(self.request, "Removed the reply to a review", kind="review", object_id=review.pk)
        return "The reply is removed."


class PhotosView(PanelView):
    """Highlights of trips that show them to the public."""

    def get(self, request):
        rows = TripHighlight.objects.filter(trek__is_listed=True, trek__show_highlights=True).select_related(
            "trek", "created_by__profile"
        )
        return self.page(rows.order_by("-created_at", "-pk"), self.shape)

    @staticmethod
    def shape(row) -> dict:
        return {
            "id": row.pk,
            "image": row.image.url if row.image else None,
            "video": row.video.url if row.video else None,
            "caption": row.caption,
            "trip": {"id": row.trek_id, "title": row.trek.title},
            "author": _person(row.created_by),
            "created_at": row.created_at,
        }


class PhotoView(PanelView):
    def post(self, request, pk: int):
        public = TripHighlight.objects.filter(trek__is_listed=True, trek__show_highlights=True)
        return self.act(get_object_or_404(public, pk=pk))

    def do_delete(self, row):
        pk = row.pk
        row.delete()
        audit(self.request, "Deleted a trip photo or video", kind="photo", object_id=pk)
        return "Deleted."


class FeedbackListView(PanelView):
    def get(self, request):
        rows = Feedback.objects.all()
        if (state := request.query_params.get("state")) in ("new", "done"):
            rows = rows.filter(is_read=state == "done")
        if q := self.q():
            rows = rows.filter(Q(subject__icontains=q) | Q(content__icontains=q) | Q(name__icontains=q))
        return self.page(rows.order_by("-created_at", "-pk"), self.shape)

    @staticmethod
    def shape(row) -> dict:
        return {
            "id": row.pk,
            "name": row.name,
            "email": row.email,
            "subject": row.subject,
            "content": row.content,
            "done": row.is_read,
            "created_at": row.created_at,
        }


class FeedbackView(PanelView):
    def post(self, request, pk: int):
        return self.act(get_object_or_404(Feedback, pk=pk))

    def _set(self, row, done: bool) -> None:
        Feedback.objects.filter(pk=row.pk).update(is_read=done)
        audit(self.request, "Marked feedback as " + ("done" if done else "new"), kind="feedback", object_id=row.pk)

    def do_done(self, row):
        self._set(row, True)
        return "Marked as done."

    def do_reopen(self, row):
        self._set(row, False)
        return "Marked as new."

    def do_delete(self, row):
        pk = row.pk
        row.delete()
        audit(self.request, "Deleted feedback", kind="feedback", object_id=pk)
        return "The feedback is deleted."


# -- notices ----------------------------------------------------------------------


class AlertsView(PanelView):
    def get(self, request):
        return self.page(SiteAlert.objects.all(), self.shape)

    @staticmethod
    def shape(row) -> dict:
        return {
            "id": row.pk,
            "level": row.level,
            "title": row.title,
            "body": row.body,
            "ends_at": row.ends_at,
            "live": row.ends_at is None or row.ends_at > timezone.now(),
            "notified": row.notified,
            "created_at": row.created_at,
        }

    def post(self, request):
        return self.act()

    def do_post(self):
        data = self.request.data
        title = parse_text(data.get("title"), "title", 80).strip()
        body = parse_text(data.get("body"), "body", 300).strip()
        level = data.get("level", SiteAlert.Level.INFO)
        hours = parse_int(data.get("hours", 24), "hours")
        if not title:
            raise ValidationError({"title": "Write a title."})
        if level not in SiteAlert.Level.values:
            raise ValidationError({"level": "Unknown level."})
        if not 0 <= hours <= 24 * 90:
            raise ValidationError({"hours": "Choose up to 90 days."})
        people = list(User.objects.filter(is_active=True)) if parse_bool(data.get("notify", False), "notify") else []
        alert = SiteAlert.objects.create(
            level=level,
            title=title,
            body=body,
            ends_at=timezone.now() + timedelta(hours=hours) if hours else None,
            notified=len(people),
        )
        site.forget()
        notify(people, "site_news", title=title, body=body or "Open TrailHunt to read more.", url="/dashboard")
        audit(self.request, "Posted a notice", kind="alert", object_id=alert.pk, detail=title)
        return "The notice is on the site." + (f" {len(people)} people are being notified." if people else "")


class AlertView(PanelView):
    def post(self, request, pk: int):
        return self.act(get_object_or_404(SiteAlert, pk=pk))

    def do_end(self, alert):
        SiteAlert.objects.filter(pk=alert.pk).update(ends_at=timezone.now())
        site.forget()
        audit(self.request, "Ended a notice", kind="alert", object_id=alert.pk, detail=alert.title)
        return "The notice has ended."

    def do_delete(self, alert):
        pk, title = alert.pk, alert.title
        alert.delete()
        site.forget()
        audit(self.request, "Deleted a notice", kind="alert", object_id=pk, detail=title)
        return "The notice is deleted."


# -- limits -------------------------------------------------------------------------


class BlocksView(PanelView):
    """Blocked addresses, and the ones that ran into a limit lately."""

    def get(self, request):
        rows = BlockedAddress.objects.filter(until__gt=timezone.now())
        answer = self.page(rows, self.shape)
        answer.data["refused"] = self.refused()
        answer.data["own"] = client_ip(request)
        return answer

    @staticmethod
    def shape(row) -> dict:
        return {
            "id": row.pk,
            "address": row.address,
            "reason": row.reason,
            "until": row.until,
            "created_at": row.created_at,
        }

    @staticmethod
    def refused() -> list[dict]:
        today = timezone.localdate()
        people: dict[str, dict] = {}
        try:
            for day in (today - timedelta(days=1), today):
                who = get_redis().hgetall(f"{site.REFUSED_ADDRESSES}:{day.isoformat()}")
                counts = get_redis().hgetall(f"{site.REFUSED_COUNTS}:{day.isoformat()}")
                for field, count in counts.items():
                    key, _, why = field.partition(":")
                    if key in who:
                        row = people.setdefault(key, {"address": decrypt_text(who[key]), "limit": 0, "login": 0})
                        row[why] = row.get(why, 0) + int(count)
        except Exception:  # noqa: BLE001 — the store is down; System says so
            return []
        return sorted(people.values(), key=lambda row: -(row["limit"] + row["login"]))[:30]

    def post(self, request):
        return self.act()

    def do_block(self):
        data = self.request.data
        try:
            address = str(ipaddress.ip_address(parse_text(data.get("address"), "address", 60).strip()))
        except ValueError:
            raise ValidationError({"address": "This is not an internet address."}) from None
        hours = parse_int(data.get("hours", 24), "hours")
        if not 1 <= hours <= 24 * 30:
            raise ValidationError({"hours": "Choose between an hour and 30 days."})
        if address == client_ip(self.request):
            raise ValidationError({"address": "This is your own address."})
        row, _ = BlockedAddress.objects.update_or_create(
            address_hash=site.address_hash(address),
            defaults={
                "address": address,
                "reason": parse_text(data.get("reason"), "reason", 120).strip(),
                "until": timezone.now() + timedelta(hours=hours),
            },
        )
        site.forget()
        audit(self.request, "Blocked an address", kind="block", object_id=row.pk, detail=f"For {hours} hours")
        return "Blocked. It takes effect within 15 seconds."


class BlockView(PanelView):
    def post(self, request, pk: int):
        return self.act(get_object_or_404(BlockedAddress, pk=pk))

    def do_lift(self, row):
        pk = row.pk
        row.delete()
        site.forget()
        audit(self.request, "Unblocked an address", kind="block", object_id=pk)
        return "The address can use TrailHunt again."


# -- jobs and system ------------------------------------------------------------------


class JobsView(PanelView):
    def get(self, request):
        return Response(jobs.snapshot())

    def post(self, request):
        action = parse_text(request.data.get("action"), "action", 40)
        level, message = jobs.run_action(
            action,
            task_id=parse_text(request.data.get("task_id"), "task_id", 64).strip(),
            pk=str(request.data.get("pk") or ""),
            by=f"user_id={request.user.pk}",
        )
        if level == "error":
            raise ValidationError(message)
        audit(request, f"Job queue: {action.replace('_', ' ')}", detail=message)
        return Response({"message": message})


class SystemView(PanelView):
    def get(self, request):
        sessions = live_sessions().select_related("user__profile")
        return Response(
            {
                **health.report(),
                "sessions": [
                    {
                        "id": row.pk,
                        "name": row.user.display_name,
                        "device": row.device,
                        "created_at": row.created_at,
                        "last_seen": row.last_seen,
                        "current": row.pk == request.auth.pk,
                    }
                    for row in sessions
                ],
            }
        )

    def post(self, request):
        return self.act()

    def _queue(self, task) -> None:
        try:
            task()
        except Exception:  # noqa: BLE001
            raise ValidationError("The job queue does not answer. Nothing was started.") from None

    def do_backup(self):
        from core import backups
        from tasks.backup_tasks import nightly_backup_task

        if not backups.configured():
            raise ValidationError("No backup storage is set up on this server.")
        self._queue(nightly_backup_task)
        audit(self.request, "Started a backup")
        return "The backup is running. Look again in a few minutes."

    def do_cleanup(self):
        from tasks.maintenance_tasks import nightly_maintenance_task

        self._queue(nightly_maintenance_task)
        audit(self.request, "Started the clean-up")
        return "The clean-up is running."

    def do_check(self):
        get_redis().delete(uptime._LOCK)
        uptime.check_if_due()
        audit(self.request, "Checked the site's parts")
        return "Checked. The results are on the status page."

    def do_clear_errors(self):
        health.clear_errors()
        audit(self.request, "Cleared the error list")
        return "The error list is empty."

    def do_test_notification(self):
        notify(
            [self.request.user], "site_news", title="Test notification", body="Notifications work.", url="/dashboard"
        )
        audit(self.request, "Sent a test notification")
        return "Sent to the browsers where you turned notifications on."

    def do_sign_out_everyone(self):
        self.confirm("SIGN OUT")
        people = User.objects.filter(outstandingtoken__blacklistedtoken=None, outstandingtoken__isnull=False).distinct()
        count = 0
        for user in people.iterator():
            revoke_sessions(user)
            count += 1
        AdminSession.objects.exclude(pk=self.request.auth.pk).delete()
        audit(self.request, "Signed everyone out", detail=f"{count} accounts")
        return f"{count} accounts are signed out. You stay signed in here."


class StorageView(PanelView):
    def get(self, request):
        return Response(storage.answer())

    def post(self, request):
        return self.act()

    def do_measure(self):
        try:
            row = storage.measure()
        except Exception:  # noqa: BLE001 — bucket unreachable or listing not allowed
            logger.warning("Storage could not be measured", exc_info=True)
            raise ValidationError("The storage could not be listed. The key may lack the list permission.") from None
        audit(self.request, "Measured the storage")
        return f"Measured {row.files} files."


class CleanupView(PanelView):
    def get(self, request):
        return Response(cleanup.answer())

    def post(self, request):
        return self.act()

    def do_clean(self):
        name = parse_text(self.request.data.get("task"), "task", 20)
        task = cleanup.TASKS.get(name)
        if task is None:
            raise ValidationError({"task": "Unknown clean-up."})
        days = self.request.data.get("days") if task.keep else 0
        if task.keep and (type(days) is not int or days not in task.keep):
            raise ValidationError({"days": "Choose one of the listed ages."})
        if task.word:
            self.confirm(cleanup.WORD)
        message = cleanup.run(name, days)
        older = f"Older than {days} days: " if days else ""
        audit(self.request, f"{cleanup.LOGGED_AS}{task.name}", detail=older + message)
        return message


class UnusedFilesView(PanelView):
    """Look before deleting: the largest unused uploads, with a link to each."""

    def get(self, request):
        rows = cleanup.unused_files()
        return Response(
            {
                "files": len(rows),
                "bytes": sum(row["bytes"] for row in rows),
                "items": [{**row, "url": default_storage.url(row["name"])} for row in rows[:100]],
            }
        )


class SessionView(PanelView):
    def post(self, request, pk: int):
        return self.act(get_object_or_404(AdminSession, pk=pk))

    def do_end(self, session):
        pk = session.pk
        session.delete()
        audit(self.request, "Ended an admin session", kind="session", object_id=pk)
        return "The session has ended."


def _log(row: AdminLog) -> dict:
    return {
        "id": row.pk,
        "at": row.created_at,
        "by": row.actor.display_name if row.actor else "Deleted account",
        "action": row.action,
        "kind": row.kind,
        "object_id": row.object_id,
        "detail": row.detail,
    }


class RecordsView(PanelView):
    """Every kind of record and the fields its form has."""

    def get(self, request):
        return Response({"kinds": [records.describe(name) for name in records.KINDS]})


class RecordKindView(PanelView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.name = kwargs["name"]
        if self.name not in records.KINDS:
            raise NotFound("Unknown kind of record.")

    def allowed(self, what: str) -> None:
        if getattr(records.KINDS[self.name], what) is None:
            raise ValidationError({"action": "This cannot be done here."})

    def confirm_admin(self, new: bool) -> None:
        """Giving or taking full access is never one click."""
        sent = self.request.data.get("values")
        if self.name != "users" or not isinstance(sent, dict) or "admin" not in sent:
            return
        if not new or sent["admin"] is not False:
            self.confirm("ADMIN")

    def log(self, action: str, pk: int, detail: str = "") -> None:
        one = records.KINDS[self.name].one
        audit(self.request, f"{action} a record: {one}", kind=one, object_id=pk, detail=detail)

    def get(self, request, name: str):
        query = request.query_params
        trip, user = (parse_int(query[key], key) if query.get(key) else None for key in ("trip", "user"))
        return self.page(records.find(name, self.q(), trip, user), lambda row: records.shape(name, row))

    def post(self, request, name: str):
        return self.act()

    def do_create(self):
        self.allowed("create")
        self.confirm_admin(new=True)
        row = records.write(self.name, self.request.user, self.request.data.get("values"))
        self.log("Created", row.pk)
        return "Created."


class RecordView(RecordKindView):
    def row(self, pk: int):
        return get_object_or_404(records.KINDS[self.name].rows(), pk=pk)

    def get(self, request, name: str, pk: int):
        return Response({"id": pk, "values": records.values(name, self.row(pk))})

    def post(self, request, name: str, pk: int):
        return self.act(self.row(pk))

    def do_create(self, row):
        raise ValidationError({"action": "Unknown action."})

    def do_update(self, row):
        self.allowed("update")
        self.confirm_admin(new=False)
        pk, sent = row.pk, self.request.data.get("values")
        records.write(self.name, self.request.user, sent, row)
        self.log("Changed", pk, ", ".join(sorted(sent)))  # which fields, never what they hold
        return "Saved."

    def do_delete(self, row):
        self.allowed("delete")
        self.confirm("DELETE")
        pk = row.pk
        records.remove(self.name, self.request.user, row)
        self.log("Deleted", pk)
        return "Deleted."


class LogView(PanelView):
    def get(self, request):
        rows = AdminLog.objects.select_related("actor__profile")
        if q := self.q():
            rows = rows.filter(Q(action__icontains=q) | Q(detail__icontains=q))
        return self.page(rows, _log)


# -- public side ------------------------------------------------------------------------


class SiteView(APIView):
    """GET /api/v1/site/: notices and switches every page shows."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    schema = None

    def get(self, request):
        return Response({"alerts": site.alerts(), "paused": site.switches()})


class VisitView(APIView):
    """POST /api/v1/site/visit/: count a page view or a search. Always 204."""

    permission_classes = [permissions.AllowAny]
    throttle_classes = [RedisScopedRateThrottle]
    throttle_scope = "visit"
    schema = None

    def post(self, request):
        data = request.data
        if data.get("kind") == "search":
            term = events.clean_term(parse_text(data.get("term"), "term", 200))
            results = parse_int(data.get("results", 0), "results")
            if term and 0 <= results <= 1_000_000:
                events.record(request, SiteEvent.Kind.SEARCH, term=term, results=results)
        else:
            page, slug = events.page_name(parse_text(data.get("path"), "path", 300))
            trek = Trek.objects.filter(slug=slug, is_listed=True).first() if slug else None
            source, load_ms = "", None
            if parse_bool(data.get("first", False), "first"):
                source = events.source_name(
                    parse_text(data.get("referrer"), "referrer", 500), parse_text(data.get("campaign"), "campaign", 100)
                )
                took = parse_int(data.get("load_ms") or 0, "load_ms")
                load_ms = took if 0 < took <= 120_000 else None  # a tab left in the background is no measure
            events.record(request, SiteEvent.Kind.VIEW, page=page, trek=trek, source=source, load_ms=load_ms)
        return Response(status=status.HTTP_204_NO_CONTENT)
