"""The admin panel: who gets in, what it counts, what its buttons do."""

import os
import tempfile
import time
from collections import Counter
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from core.models import Feedback
from core.test_helpers import SECRET, FakeRedis, TempMediaMixin, TripWorld
from notifications.models import Notification
from treks.models import JoinRequest, Trek, TrekMember
from treks.services import create_trek, join_via_code, leave_trek, remove_member
from users import account

from . import cleanup, events, health, site, stats, storage
from .models import AdminLog, AdminSession, BlockedAddress, SiteAlert, SiteEvent, StorageDay, TraceEvent

User = get_user_model()
K = TraceEvent.Kind
PASSWORD = "a-long-test-phrase-1"
PHONE = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36"

OLD = timezone.now() - timedelta(days=9)

_REDIS_USERS = [
    f"{module}.get_redis"
    for module in ("panel.events", "panel.site", "panel.middleware", "panel.health", "panel.views", "panel.cleanup")
]


@override_settings(PANEL_COUNTERS=True, WEBPUSH_DISABLE=False)
class PanelTestBase(APITestCase):
    def setUp(self):
        site.forget()
        self.addCleanup(site.forget)
        self.redis = FakeRedis()
        for target in _REDIS_USERS:
            self.enterContext(mock.patch(target, return_value=self.redis))
        # Notifications are written but never handed to the worker.
        self.enterContext(mock.patch("tasks.notifications_tasks.requeue_notification"))
        self.admin = User.objects.create_superuser(email="boss@example.com", password=PASSWORD)
        self.person = User.objects.create_user(email="walker@example.com", password=PASSWORD)
        self.host = User.objects.create_user(email="host@example.com", password=PASSWORD)

    def sign_in(self, email="boss@example.com", password=PASSWORD):
        return self.client.post("/api/v1/admin/login/", {"email": email, "password": password}, format="json")

    def as_admin(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Panel {self.sign_in().json()['token']}")

    def get(self, path, **params):
        response = self.client.get(f"/api/v1/admin/{path}", params)
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()

    def act(self, path, action, code=200, **data):
        response = self.client.post(f"/api/v1/admin/{path}", {"action": action, **data}, format="json")
        self.assertEqual(response.status_code, code, response.content[:300])
        return response.json()

    def trip(self, title="Hidden Valley", **fields):
        return create_trek(self.host, {"title": title, "is_listed": True, **fields})

    def visit(self, path="/", agent=PHONE, **data):
        return self.client.post(
            "/api/v1/site/visit/", {"path": path, **data}, format="json", headers={"user-agent": agent}
        )


class SignInTests(PanelTestBase):
    def test_only_superusers_with_the_right_password(self):
        staff = User.objects.create_user(email="staff@example.com", password=PASSWORD, is_staff=True)
        answers = [
            self.sign_in(password="wrong"),
            self.sign_in(email="walker@example.com"),
            self.sign_in(email=staff.email),
            self.sign_in(email="nobody@example.com"),
        ]
        self.assertEqual({row.status_code for row in answers}, {403})
        # The same words every time: they must not tell which accounts are admins.
        self.assertEqual(len({row.json()["message"] for row in answers}), 1)
        self.assertEqual(AdminSession.objects.count(), 0)
        self.assertEqual(self.sign_in().status_code, 200)

    def test_token_is_stored_hashed_and_signing_out_ends_it(self):
        token = self.sign_in().json()["token"]
        self.assertNotIn(token, str(AdminSession.objects.values().get()))
        self.client.credentials(HTTP_AUTHORIZATION=f"Panel {token}")
        self.get("me/")
        self.assertEqual(self.client.post("/api/v1/admin/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/v1/admin/me/").status_code, 401)

    def test_a_site_login_never_opens_the_panel(self):
        from rest_framework_simplejwt.tokens import AccessToken

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.admin)}")
        self.assertIn(self.client.get("/api/v1/admin/users/").status_code, (401, 403))
        self.client.credentials()
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get("/api/v1/admin/users/").status_code, 403)

    def test_sessions_end_by_themselves(self):
        self.as_admin()
        now = timezone.now()
        for change in (
            {"last_seen": now - timedelta(hours=3)},
            {"created_at": now - timedelta(hours=13), "last_seen": now},
        ):
            AdminSession.objects.update(created_at=now, last_seen=now)
            self.get("me/")
            AdminSession.objects.update(**change)
            self.assertEqual(self.client.get("/api/v1/admin/me/").status_code, 401)

    def test_losing_rights_or_changing_the_password_ends_the_session(self):
        for change in ("password", "is_superuser", "is_active"):
            with self.subTest(change):
                self.as_admin()
                if change == "password":
                    self.admin.set_password("another-long-phrase-2")
                    self.admin.save()
                else:
                    User.objects.filter(pk=self.admin.pk).update(**{change: False})
                self.assertIn(self.client.get("/api/v1/admin/me/").status_code, (401, 403))
                User.objects.filter(pk=self.admin.pk).update(is_superuser=True, is_active=True)
                self.admin.set_password(PASSWORD)
                self.admin.save()

    @override_settings(LOGIN_GUARD=True)
    def test_guessing_is_locked_out(self):
        with mock.patch("core.login_guard.get_redis", return_value=self.redis):
            codes = [self.sign_in(password=f"wrong-{index}").status_code for index in range(15)]
            self.assertEqual(codes[-1], 429)
            self.assertEqual(self.sign_in().status_code, 429)


class VisitTests(PanelTestBase):
    def test_a_visit_stores_no_address_and_no_code(self):
        self.assertEqual(self.visit("/join/ABCD2345", first=True, referrer="https://www.google.co.in/x").status_code, 204)
        row = SiteEvent.objects.get()
        self.assertEqual((row.page, row.source, row.device, row.browser), ("Join link", "Google", "Phone", "Chrome"))
        self.assertIsNone(row.user)
        stored = str(SiteEvent.objects.values().get())
        self.assertNotIn("127.0.0.1", stored)
        self.assertNotIn("ABCD2345", stored)

    def test_signed_in_visits_name_the_person_and_go_with_the_account(self):
        self.client.force_authenticate(self.person)
        self.visit("/dashboard")
        self.assertEqual(SiteEvent.objects.get().user, self.person)
        account.delete_account(self.person)
        self.assertFalse(SiteEvent.objects.exists())

    def test_bots_are_not_counted_and_bad_input_is_refused(self):
        self.visit("/", agent="Googlebot/2.1")
        self.visit("/", agent="")
        self.assertFalse(SiteEvent.objects.exists())
        self.assertEqual(self.visit(path=["x"]).status_code, 400)

    def test_only_listed_trips_are_named(self):
        shown, hidden = self.trip(), self.trip("Secret", is_listed=False)
        for trek in (shown, hidden):
            self.visit(f"/treks/{trek.slug}")
        self.assertEqual(list(SiteEvent.objects.order_by("pk").values_list("trek", flat=True)), [shown.pk, None])

    def test_searches_with_contact_details_are_dropped(self):
        for term in ("Kedar  Kantha", "me@example.com", "98765 43210"):
            self.visit(kind="search", term=term, results=0)
        self.assertEqual(list(SiteEvent.objects.values_list("term", flat=True)), ["kedar kantha"])

    def test_the_id_changes_every_day(self):
        self.visit()
        self.visit()
        with mock.patch("panel.events.timezone.localdate", return_value=timezone.localdate() + timedelta(days=1)):
            self.visit()
        ids = list(SiteEvent.objects.order_by("pk").values_list("visitor", flat=True))
        self.assertEqual(ids[0], ids[1])
        self.assertNotEqual(ids[0], ids[2])

    def test_a_dead_store_does_not_break_the_page(self):
        with mock.patch("panel.events.get_redis", side_effect=OSError):
            self.assertEqual(self.visit().status_code, 204)

    def test_page_names(self):
        self.assertEqual(events.page_name("/treks/abc?x=1"), (events.TRIP, "abc"))
        self.assertEqual(events.page_name("/trek/abc/members"), ("Inside a trip", ""))
        self.assertEqual(events.page_name("/nope"), ("Other", ""))


class TraceTests(PanelTestBase):
    def kinds(self, **filters):
        return list(TraceEvent.objects.filter(**filters).order_by("pk").values_list("kind", flat=True))

    def test_a_persons_way_through_the_site(self):
        trek = self.trip()
        pk = self.person.pk
        join_via_code(self.person, trek.join_code)
        leave_trek(TrekMember.objects.get(trek=trek, user=self.person), "")
        join_via_code(self.person, trek.join_code)
        remove_member(TrekMember.objects.get(trek=trek, user=self.person), self.host)
        account.delete_account(self.person)
        self.assertEqual(
            self.kinds(user_id=pk), [K.SIGNUP, K.JOINED, K.LEFT, K.JOINED, K.REMOVED, K.ACCOUNT_DELETED]
        )
        self.assertEqual(TraceEvent.objects.filter(user_id=pk).last().by, "")
        self.assertEqual(TraceEvent.objects.filter(kind=K.ACCOUNT_DELETED).get().by, "the person")

    def test_an_emptied_account_counts_as_deleted_once(self):
        from decimal import Decimal

        from expenses.services import create_expense

        trek = self.trip()
        join_via_code(self.person, trek.join_code)
        create_expense(trek, self.host, {"amount": Decimal("90"), "split_type": "EQUAL", "description": "fuel"})
        account.delete_account(self.person)
        self.assertTrue(User.objects.filter(pk=self.person.pk).exists())
        self.assertEqual(self.kinds(user_id=self.person.pk).count(K.ACCOUNT_DELETED), 1)

    def test_trips_and_requests(self):
        trek = self.trip()
        JoinRequest.objects.create(trek=trek, user=self.person)
        pk = trek.pk
        trek.delete()
        self.assertEqual(self.kinds(trek_id=pk), [K.TRIP_CREATED, K.REQUESTED, K.TRIP_DELETED])

    def test_a_name_is_never_kept(self):
        self.person.profile.display_name = SECRET
        self.person.profile.save()
        account.delete_account(self.person)
        self.assertNotIn(SECRET, str(list(TraceEvent.objects.values())))

    def test_sign_ins_are_traced(self):
        self.client.post("/api/token/", {"email": "walker@example.com", "password": PASSWORD}, format="json")
        self.assertEqual(self.kinds(user_id=self.person.pk), [K.SIGNUP, K.LOGIN])

    def test_the_trace_list_still_shows_deleted_accounts(self):
        pk = self.person.pk
        account.delete_account(self.person)
        self.as_admin()
        items = self.get("trace/", user=pk)["items"]
        self.assertEqual([row["kind"] for row in items], [K.ACCOUNT_DELETED, K.SIGNUP])
        self.assertEqual(items[0]["user"], {"id": pk, "name": None})
        self.assertEqual(len(self.get("trace/", kind="ACCOUNT_DELETED")["items"]), 1)


class NumbersTests(PanelTestBase):
    def test_growth_counts_each_step(self):
        self.trip()
        TraceEvent.objects.create(kind=K.TRIP_CREATED, at=timezone.now() - timedelta(days=40))
        self.as_admin()
        for by, slots in (("day", 30), ("week", 12), ("month", 12)):
            with self.subTest(by):
                answer = self.get("growth/", by=by)
                self.assertEqual(len(answer["rows"]), slots)
                self.assertEqual(answer["rows"][-1]["trip_created"], 1)
                self.assertEqual(answer["rows"][-1]["signup"], 3)
                self.assertEqual(answer["totals"]["trip_created"], 1 if by == "day" else 2)
        self.assertEqual(answer["mix"]["people"]["all"], 3)
        self.assertEqual(answer["mix"]["people"]["hosted"], 1)

    def test_overview_counts_and_compares(self):
        trek = self.trip()
        for path in ("/", "/treks", f"/treks/{trek.slug}"):
            self.visit(path, first=path == "/", load_ms=900)
        self.visit("/", agent="Mozilla/5.0 (Windows NT 10.0) Firefox/130.0")
        SiteEvent.objects.create(kind="VIEW", visitor="old", created_at=timezone.now() - timedelta(days=7))
        self.as_admin()
        for days in stats.RANGES:
            with self.subTest(days):
                answer = self.get("overview/", days=days)
                self.assertEqual(len(answer["series"]), 24 if days == 1 else days)
        answer = self.get("overview/", days=7)
        self.assertEqual(answer["numbers"]["visitors"], {"now": 2, "before": 1})
        self.assertEqual(sum(row["views"] for row in answer["series"]), 4)
        self.assertEqual(answer["online"], 2)
        self.assertEqual(answer["load_ms"], 900)
        funnel = answer["funnel"]
        self.assertEqual((funnel["visited"], funnel["looked"], funnel["opened"], funnel["joined"]), (2, 1, 1, 0))
        self.assertEqual(answer["funnel_by_device"]["Phone"]["opened"], 1)
        self.assertEqual(answer["trips"][0]["name"], trek.title)

    def test_visitors_activity_and_searches(self):
        self.client.force_authenticate(self.person)
        self.visit("/")
        self.client.force_authenticate(None)
        self.visit(kind="search", term="spiti", results=0)
        self.visit(kind="search", term="spiti", results=4)
        self.as_admin()
        visitor = self.get("visitors/", days=1)["items"][0]
        self.assertEqual((visitor["views"], visitor["searches"]), (1, 2))
        self.assertEqual(visitor["user"]["id"], self.person.pk)
        self.assertEqual(len(self.get("activity/", visitor=visitor["visitor"])["items"]), 3)
        self.assertEqual(len(self.get("activity/", user=self.person.pk)["items"]), 1)
        answer = self.get("searches/", days=1, empty=1)
        self.assertEqual((answer["items"][0]["searches"], answer["items"][0]["empty"]), (2, 1))
        self.assertEqual(answer["numbers"]["empty"], 1)

    def test_lists_do_not_query_per_row(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.as_admin()

        def count(path):
            with CaptureQueriesContext(connection) as queries:
                self.get(path)
            return len(queries)

        paths = ("users/", "trips/", "trace/", "activity/", "visitors/", "log/", "overview/", "growth/")
        self.trip("One")
        self.client.force_authenticate(self.person)
        self.visit("/")
        self.client.force_authenticate(None)
        self.as_admin()
        self.get("overview/")  # loads the kept switches
        before = {path: count(path) for path in paths}
        for index in range(6):
            user = User.objects.create_user(email=f"extra{index}@example.com", password=None)
            create_trek(user, {"title": f"Trip {index}", "is_listed": True})
            SiteEvent.objects.create(kind="VIEW", visitor=f"v{index}", user=user)
            AdminLog.objects.create(actor=self.admin, action="x")
        self.assertEqual({path: count(path) for path in paths}, before)


class PeopleTests(PanelTestBase):
    def setUp(self):
        super().setUp()
        self.as_admin()
        self.path = f"users/{self.person.pk}/"

    def test_list_masks_addresses_and_finds_by_the_whole_one(self):
        rows = self.get("users/")["items"]
        self.assertNotIn("walker@example.com", str(rows))
        self.assertEqual([row["id"] for row in self.get("users/", q="Walker@example.com")["items"]], [self.person.pk])
        self.assertEqual(self.get("users/", q="walker@")["items"], [])

    def test_private_details_are_never_sent(self):
        profile = self.person.profile
        profile.phone, profile.medical_conditions, profile.birth_date = "9876501234", SECRET, "1990-04-05"
        profile.save()
        text = str(self.get(self.path))
        for private in ("9876501234", SECRET, "1990-04-05"):
            self.assertNotIn(private, text)

    def test_disable_signs_out_and_enable_brings_back(self):
        self.act(self.path, "disable", reason="spam")
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_active)
        login = {"email": "walker@example.com", "password": PASSWORD}
        self.assertEqual(self.client.post("/api/token/", login, format="json").status_code, 401)
        self.act(self.path, "enable")
        self.person.refresh_from_db()
        self.assertTrue(self.person.is_active)
        self.assertEqual(AdminLog.objects.filter(kind="user", object_id=self.person.pk).count(), 2)

    def test_verify_email(self):
        self.act(self.path, "verify_email")
        self.person.refresh_from_db()
        self.assertTrue(self.person.email_verified)

    def test_delete_needs_the_word_and_says_who_did_it(self):
        self.act(self.path, "delete", code=400)
        self.assertTrue(User.objects.filter(pk=self.person.pk).exists())
        self.act(self.path, "delete", confirm="DELETE")
        self.assertFalse(User.objects.filter(pk=self.person.pk).exists())
        self.assertEqual(TraceEvent.objects.get(kind=K.ACCOUNT_DELETED).by, "an admin")

    def test_admin_accounts_are_out_of_reach(self):
        other = User.objects.create_superuser(email="second@example.com", password=PASSWORD)
        for pk in (self.admin.pk, other.pk):
            for action in ("disable", "delete", "clear_profile"):
                self.act(f"users/{pk}/", action, code=400, confirm="DELETE")
        self.assertEqual(User.objects.filter(is_superuser=True, is_active=True).count(), 2)

    def test_unknown_actions_are_refused(self):
        for action in ("", "nope", "__init__", "delete_account"):
            self.act(self.path, action, code=400)


class ContentTests(TempMediaMixin, PanelTestBase):
    def setUp(self):
        super().setUp()
        self.as_admin()
        self.world = TripWorld()
        self.trek = self.world.trek

    def test_trip_actions_tell_the_hosts(self):
        path = f"trips/{self.trek.pk}/"
        self.assertTrue(self.get(path)["unsettled"])
        self.act(path, "unlist", reason="Wrong place")
        self.trek.refresh_from_db()
        self.assertFalse(self.trek.is_listed)
        self.act(path, "status", status="CANCELLED")
        self.act(path, "status", code=400, status="NOPE")
        self.trek.refresh_from_db()
        self.assertEqual(self.trek.status, "CANCELLED")
        self.assertEqual(Notification.objects.filter(user=self.world.host, event="trip_update").count(), 2)
        self.act(path, "delete", code=400)
        self.act(path, "delete", confirm="DELETE")
        self.assertFalse(Trek.objects.filter(pk=self.trek.pk).exists())

    def test_reviews_photos_and_feedback(self):
        self.assertEqual(len(self.get("reviews/")["items"]), 1)
        self.act(f"reviews/{self.world.review.pk}/", "delete")
        self.assertEqual(self.get("reviews/")["items"], [])

        Trek.objects.filter(pk=self.trek.pk).update(is_listed=True, show_highlights=False)
        self.assertEqual(self.get("photos/")["items"], [])  # private to the trip
        self.act_missing(f"photos/{self.world.highlight.pk}/")
        Trek.objects.filter(pk=self.trek.pk).update(show_highlights=True)
        self.assertEqual(len(self.get("photos/")["items"]), 1)
        self.act(f"photos/{self.world.highlight.pk}/", "delete")

        path = f"feedback/{self.world.feedback.pk}/"
        self.act(path, "done")
        self.assertEqual(self.get("feedback/", state="new")["items"], [])
        self.act(path, "reopen")
        self.act(path, "delete")
        self.assertFalse(Feedback.objects.exists())

    def act_missing(self, path):
        self.act(path, "delete", code=404)


class SiteRulesTests(PanelTestBase):
    def test_pausing_stops_new_accounts_trips_and_joins(self):
        trek = self.trip()
        self.as_admin()
        self.act("overview/", "pause", signups=True, trips=True, joins=True, message="Back at noon")
        self.client.credentials()
        self.assertEqual(self.client.get("/api/v1/site/").json()["paused"]["message"], "Back at noon")
        form = {"email": "new@example.com", "password": PASSWORD, "display_name": "New"}
        answer = self.client.post("/api/v1/auth/register/", form, format="json")
        self.assertEqual((answer.status_code, answer.json()["message"]), (503, "Back at noon"))
        self.client.force_authenticate(self.person)
        for path, data in (
            ("treks/", {"title": "New"}),
            (f"join/{trek.join_code}/", {}),
            ("join-requests/", {"trek": trek.slug}),
        ):
            self.assertEqual(self.client.post(f"/api/v1/{path}", data, format="json").status_code, 503, path)

    def test_notices(self):
        self.as_admin()
        self.act("alerts/", "post", code=400, title="")
        self.act("alerts/", "post", title="Snow", body="Road closed", level="WARNING", hours=2, notify=True)
        self.assertEqual(self.client.get("/api/v1/site/").json()["alerts"][0]["title"], "Snow")
        self.assertEqual(Notification.objects.filter(event="site_news").count(), 3)
        self.act(f"alerts/{SiteAlert.objects.get().pk}/", "end")
        self.assertEqual(self.client.get("/api/v1/site/").json()["alerts"], [])

    def test_blocking_an_address(self):
        self.as_admin()
        self.act("blocks/", "block", code=400, address="nonsense")
        self.act("blocks/", "block", code=400, address="127.0.0.1")  # own address
        self.act("blocks/", "block", address="203.0.113.7", hours=1, reason="scraping")
        self.assertNotIn("203.0.113.7", str(BlockedAddress.objects.values_list("address_hash").get()))
        with mock.patch("panel.middleware.client_ip", return_value="203.0.113.7"):
            self.assertEqual(self.client.get("/api/v1/treks/public/").status_code, 403)
            self.get("me/")  # the panel itself stays open
        self.act(f"blocks/{BlockedAddress.objects.get().pk}/", "lift")
        with mock.patch("panel.middleware.client_ip", return_value="203.0.113.7"):
            self.assertEqual(self.client.get("/api/v1/treks/public/").status_code, 200)

    def test_refused_addresses_are_listed_and_stored_encrypted(self):
        site.note_refused("203.0.113.8", "limit")
        site.note_refused("203.0.113.8", "login")
        self.assertNotIn("203.0.113.8", str(self.redis.store))
        self.as_admin()
        self.assertEqual(self.get("blocks/")["refused"], [{"address": "203.0.113.8", "limit": 1, "login": 1}])


class SystemTests(PanelTestBase):
    def test_report_counts_requests_by_route_pattern(self):
        trek = self.trip()
        self.client.get(f"/api/v1/treks/public/{trek.slug}/")
        self.as_admin()
        with mock.patch("panel.health._get"):
            answer = self.get("system/")
        today = answer["requests"][-1]
        self.assertGreaterEqual(today["all"], 1)
        self.assertIsNotNone(today["most"])
        self.assertTrue(any("public" in row["route"] for row in answer["routes"]))
        self.assertNotIn(trek.slug, str(answer["routes"]))
        self.assertEqual(len(answer["store"]["warnings"]), 3)
        self.assertEqual(answer["store"]["hits"], 3)
        self.assertTrue(answer["sessions"][0]["current"])

    def test_report_survives_a_dead_store(self):
        self.as_admin()
        with mock.patch("panel.health._get"), mock.patch("panel.health.get_redis", side_effect=OSError):
            answer = self.get("system/")
        self.assertFalse(answer["store"]["ok"])
        self.assertIsNone(answer["now"]["store"])

    def test_samples_are_kept(self):
        with mock.patch("panel.health._get", side_effect=OSError):
            health.keep_sample()
        row = health.samples()[0]
        self.assertIsNone(row["website"])
        self.assertIsNotNone(row["database"])

    def test_errors_are_kept_without_their_message(self):
        from core.alerts import report

        try:
            raise ValueError(SECRET)
        except ValueError as error:
            report(error, where="GET somewhere")
        self.assertEqual(health.errors()[0]["error"], "builtins.ValueError")
        self.assertNotIn(SECRET, str(self.redis.store))
        self.as_admin()
        self.act("system/", "clear_errors")
        self.assertEqual(health.errors(), [])

    def test_sign_out_everyone(self):
        login = {"email": "walker@example.com", "password": PASSWORD}
        refresh = self.client.post("/api/token/", login, format="json").json()["refresh"]
        self.sign_in()
        self.as_admin()
        self.act("system/", "sign_out_everyone", code=400)
        self.act("system/", "sign_out_everyone", confirm="SIGN OUT")
        answer = self.client.post("/api/token/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(answer.status_code, 401)
        self.assertEqual(AdminSession.objects.count(), 1)
        self.get("me/")

    def test_jobs(self):
        self.as_admin()
        self.assertIn("notifications", self.get("jobs/"))
        row = Notification.objects.create(user=self.person, event="trip_update", title="x", body="x")
        self.act("jobs/", "cancel_notification", pk=row.pk)
        row.refresh_from_db()
        self.assertEqual(row.status, Notification.Status.SKIPPED)
        self.act("jobs/", "nope", code=400)
        self.assertEqual(AdminLog.objects.filter(action__startswith="Job queue").count(), 1)


class StorageTests(PanelTestBase):
    def test_measure_groups_files_and_finds_unused_ones(self):
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder, DJANGO_USE_S3=False):
            for name, size in (("covers/a.jpg", 10), ("covers/b.jpg", 30), ("avatars/c.webp", 5)):
                path = Path(folder) / name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(b"x" * size)
            # "covers" is an old folder: known because a trip still uses it.
            Trek.objects.filter(pk=self.trip().pk).update(cover_image="covers/a.jpg")
            self.as_admin()
            self.act("storage/", "measure")
            answer = self.get("storage/")
        self.assertEqual((answer["files"], answer["bytes"]), (3, 45))
        self.assertEqual(answer["detail"]["folders"][0], {"name": "covers", "files": 2, "bytes": 40})
        self.assertEqual(answer["detail"]["unused"], {"files": 2, "bytes": 35})
        self.assertEqual(StorageDay.objects.count(), 1)

    def test_app_files_beside_the_uploads_in_a_bucket_are_one_row(self):
        listing = [
            ("treks/covers/a.jpg", 10, OLD),
            ("treks/covers/left.jpg", 7, OLD),
            ("avatars/b.webp", 5, OLD),
            ("vendor/adminlte/css/x.css", 100, OLD),
            ("admin/js/y.js", 50, OLD),
        ]
        Trek.objects.filter(pk=self.trip().pk).update(cover_image="treks/covers/a.jpg")
        User.objects.get(pk=self.person.pk).profile.__class__.objects.filter(user=self.person).update(
            avatar="avatars/b.webp"
        )
        with override_settings(DJANGO_USE_S3=True), mock.patch.object(storage, "_bucket_files", return_value=listing):
            detail = storage.measure().detail
        self.assertEqual(
            [(row["name"], row["bytes"]) for row in detail["folders"]],
            [("App files (styles, scripts)", 150), ("treks/covers", 17), ("avatars", 5)],
        )
        self.assertEqual(detail["unused"], {"files": 1, "bytes": 7})
        self.assertEqual(len(detail["largest"]), 3)

    def test_an_unreachable_bucket_is_an_answer_not_a_crash(self):
        self.as_admin()
        with mock.patch.object(storage, "measure", side_effect=OSError):
            self.act("storage/", "measure", code=400)


class CleanupTests(PanelTestBase):
    def setUp(self):
        super().setUp()
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=folder, DJANGO_USE_S3=False))
        self.folder = Path(folder)
        self.as_admin()

    def file(self, name, size=10, days=9):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        os.utime(path, (time.time() - days * 86400,) * 2)
        return path

    def clean(self, task, code=200, **data):
        return self.act("cleanup/", "clean", code=code, task=task, **data)

    def test_only_old_unused_uploads_are_deleted(self):
        used, unused = self.file("treks/covers/used.jpg"), self.file("treks/covers/unused.jpg", 30)
        fresh, foreign = self.file("treks/covers/fresh.jpg", days=0), self.file("vendor/app.css")
        Trek.objects.filter(pk=self.trip().pk).update(cover_image="treks/covers/used.jpg")
        listed = self.get("cleanup/files/")
        self.assertEqual((listed["files"], listed["items"][0]["name"]), (1, "treks/covers/unused.jpg"))
        self.clean("files", code=400)
        self.assertTrue(unused.exists())
        self.assertIn("1 files deleted", self.clean("files", confirm="DELETE")["message"])
        self.assertEqual([path.exists() for path in (used, unused, fresh, foreign)], [True, False, True, True])
        self.assertEqual(self.get("cleanup/")["done"][0]["name"], "unused uploads")

    def test_files_of_another_database_are_never_deleted(self):
        """A local copy pointed at the live bucket would find everything unused."""
        kept = self.file("treks/covers/live.jpg")
        self.clean("files", code=400, confirm="DELETE")
        Trek.objects.filter(pk=self.trip().pk).update(cover_image="treks/covers/only-here.jpg")
        self.clean("files", code=400, confirm="DELETE")
        self.assertTrue(kept.exists())

    def test_old_rows_go_and_recent_ones_stay(self):
        now = timezone.now()
        for days in (100, 40, 1):
            row = SiteEvent.objects.create(kind=SiteEvent.Kind.VIEW)
            SiteEvent.objects.filter(pk=row.pk).update(created_at=now - timedelta(days=days))
        waiting, sent = (
            Notification.objects.create(user=self.person, event="chat", title="x", status=status)
            for status in (Notification.Status.PENDING, Notification.Status.SENT)
        )
        Notification.objects.update(created_at=now - timedelta(days=400))
        self.assertEqual([row["count"] for row in self.get("cleanup/")["older"]["visits"]], [1, 2, 2])
        self.clean("visits", code=400, days=30)
        for days in (None, 0, 5, "30", True):
            self.clean("visits", code=400, days=days, confirm="DELETE")
        self.clean("visits", days=30, confirm="DELETE")
        self.assertEqual(SiteEvent.objects.count(), 1)
        self.clean("notifications", days=365, confirm="DELETE")
        self.assertEqual(list(Notification.objects.values_list("pk", flat=True)), [waiting.pk])
        self.assertIn("Older than 30 days: 2 rows", AdminLog.objects.get(action="Clean-up: visits").detail)
        self.assertFalse(Notification.objects.filter(pk=sent.pk).exists())

    def test_expired_sessions_go_and_live_ones_stay(self):
        live, old = RefreshToken.for_user(self.person), RefreshToken.for_user(self.person)
        OutstandingToken.objects.filter(jti=old["jti"]).update(expires_at=timezone.now() - timedelta(days=1))
        self.assertEqual(self.get("cleanup/")["expired"], 1)
        self.clean("expired")
        self.assertEqual(list(OutstandingToken.objects.values_list("jti", flat=True)), [live["jti"]])
        self.get("me/")

    def test_limits_are_reset_and_other_keys_stay(self):
        self.redis.store.update({"throttle:join:a:1": 9, "login:pair:b": 9, "otp:verify:c": 1, "other-app:x": 1})
        self.assertEqual(self.get("cleanup/")["store"]["limits"], 2)
        self.clean("limits")
        self.assertNotIn("throttle:join:a:1", self.redis.store)
        self.assertNotIn("login:pair:b", self.redis.store)
        self.assertIn("otp:verify:c", self.redis.store)
        self.assertIn("other-app:x", self.redis.store)

    def test_the_rest_answers_and_is_logged(self):
        with mock.patch.object(cleanup, "_queue") as queue:
            for task in ("thumbnails", "optimise"):
                self.clean(task)
        self.assertEqual(queue.call_count, 2)
        self.redis.store.update(dict.fromkeys(cleanup.SAVED, "x"))
        self.clean("saved")
        self.assertFalse(set(cleanup.SAVED) & set(self.redis.store))
        self.clean("memory", code=400)  # the stand-in store has no such command
        self.clean("nope", code=400)
        self.assertEqual(AdminLog.objects.filter(action__startswith="Clean-up").count(), 3)


class PastEventsTests(PanelTestBase):
    """The first release fills the trace with what the tables already hold."""

    def test_accounts_trips_and_joins_are_filled_in(self):
        from importlib import import_module

        from django.apps import apps

        TripWorld()
        TraceEvent.objects.all().delete()
        import_module("panel.migrations.0002_past_events").fill(apps, None)
        kinds = Counter(TraceEvent.objects.values_list("kind", flat=True))
        self.assertEqual(kinds["SIGNUP"], User.objects.count())
        self.assertEqual(kinds["TRIP_CREATED"], Trek.objects.count())
        self.assertEqual(kinds["JOINED"], TrekMember.objects.exclude(role="HOST").count())
        self.assertGreater(kinds["JOINED"], 0)
