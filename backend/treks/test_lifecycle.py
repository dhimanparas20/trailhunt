"""Trips that end, people who leave, requests that change hands, and safe edits."""

from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from checklists.models import GeneralItem
from core.test_helpers import APITestBase, FakeRedis, TempMediaMixin, make_user
from interactions.models import DirectMessage
from itinerary.models import ItineraryDay
from itinerary.tests import png_bytes

from .models import JoinRequest, Trek, TrekInquiry, TrekMember, TripHighlight
from .services import complete_ended_trips, create_trek
from .views import AnnouncementViewSet, TrekMemberViewSet, join_requirements_view


def day(offset: int):
    return timezone.localdate() + timedelta(days=offset)


class EndedTripTests(APITestBase):
    def set(self, start, end=None, status="CONFIRMED"):
        Trek.objects.filter(pk=self.trek.pk).update(
            start_date=None if start is None else day(start), end_date=None if end is None else day(end), status=status
        )

    def test_joining_stops_after_the_last_day(self):
        for start, end, is_open in ((-3, -1, False), (-1, None, False), (-3, 0, True), (0, None, True), (None, None, True)):
            with self.subTest(start=start, end=end):
                self.set(start, end)
                self.trek.refresh_from_db()
                self.assertEqual(self.trek.is_open_for_joining, is_open)
        self.set(-3, -1)
        self.authenticate(self.other)
        self.assertEqual(self.client.post(f"/api/v1/join/{self.trek.join_code}/").status_code, 400)
        self.assertEqual(self.client.post("/api/v1/join-requests/", {"trek": self.trek.slug}).status_code, 400)
        self.assertFalse(TrekMember.objects.filter(user=self.other).exists())

    def test_dashboard_moves_ended_trips_to_past(self):
        self.authenticate(self.host)
        for start, end, status, state in (
            (-3, -1, "CONFIRMED", "past"), (-1, None, "PLANNING", "past"), (-3, 0, "ONGOING", "upcoming"),
            (None, None, "PLANNING", "upcoming"), (5, 6, "CANCELLED", "past"), (5, 6, "PLANNING", "upcoming"),
        ):
            with self.subTest(start=start, end=end, status=status):
                self.set(start, end, status)
                found = {
                    name: self.client.get(f"/api/v1/me/treks/?state={name}").json()["total"]
                    for name in ("upcoming", "past")
                }
                self.assertEqual(found, {"upcoming": 0, "past": 0} | {state: 1})

    def test_trips_complete_two_days_after_the_last_day(self):
        for start, end, status, after in (
            (-4, -2, "CONFIRMED", "COMPLETED"), (-2, None, "PLANNING", "COMPLETED"), (-9, -5, "ONGOING", "COMPLETED"),
            (-4, -1, "CONFIRMED", "CONFIRMED"), (-9, 1, "ONGOING", "ONGOING"), (None, None, "PLANNING", "PLANNING"),
            (-9, -5, "DRAFT", "DRAFT"), (-9, -5, "CANCELLED", "CANCELLED"),
        ):
            with self.subTest(start=start, end=end, status=status), mock.patch("treks.services.notify") as notify:
                self.set(start, end, status)
                self.assertEqual(complete_ended_trips(), int(status != after))
                self.trek.refresh_from_db()
                self.assertEqual(self.trek.status, after)
                notify.assert_not_called()


class LeavingTests(APITestBase):
    def leave(self, user, **data):
        self.authenticate(user)
        return self.client.post(f"/api/v1/treks/{self.trek.slug}/members/leave/", data, format="json")

    def test_a_co_host_can_leave_but_the_creator_cannot(self):
        member = self.add_member(self.other, role=TrekMember.Role.HOST)
        self.assertEqual(self.leave(self.other).status_code, 200)
        member.refresh_from_db()
        self.assertEqual(member.role, TrekMember.Role.LEFT)
        self.assertEqual(self.leave(self.other).status_code, 403)  # already gone
        self.assertEqual(self.leave(self.host).status_code, 400)

    def test_null_reason_is_no_reason(self):
        member = self.add_member(self.participant)
        self.assertEqual(self.leave(self.participant, reason=None).json()["reason"], "")
        member.refresh_from_db()
        self.assertEqual(member.leave_reason, "")
        self.assertNotIn("None", DirectMessage.objects.get().body)

    def test_their_shared_gear_is_handed_back_and_hosts_are_told(self):
        member, stays = self.add_member(self.participant), self.add_member(self.other)
        for name, carrier, done in (("Tent", member, False), ("Rope", member, True), ("Stove", stays, False)):
            GeneralItem.objects.create(
                trek=self.trek, name=name, assigned_to=carrier, done=done, created_by=self.host
            )
        with mock.patch("treks.views.notify") as notify:
            self.leave(self.participant)
        self.assertEqual(list(GeneralItem.objects.exclude(assigned_to=None).values_list("name", flat=True)), ["Stove"])
        for text in (DirectMessage.objects.get().body, notify.call_args.kwargs["body"]):
            self.assertIn("Needs a new carrier: Tent.", text)


class JoinRequestRuleTests(APITestBase):
    def ask(self, status="PENDING", user=None, **extra):
        return JoinRequest.objects.create(
            trek=self.trek, user=user or self.participant, status=status,
            share_health_info=True, share_personal_info=True, **extra,
        )

    def test_open_requests_come_first(self):
        for index, status in enumerate(("APPROVED", "WAITLISTED", "REJECTED", "PENDING", "WITHDRAWN")):
            self.ask(status, make_user(f"asks{index}@example.com"))
        self.authenticate(self.host)
        rows = self.client.get(f"/api/v1/treks/{self.trek.slug}/join-requests/").json()["items"]
        self.assertEqual(
            [row["status"] for row in rows], ["PENDING", "WAITLISTED", "WITHDRAWN", "REJECTED", "APPROVED"]
        )

    def test_personal_details_show_only_while_they_are_needed(self):
        self.authenticate(self.host)
        request = self.ask()
        url = f"/api/v1/treks/{self.trek.slug}/join-requests/{request.pk}/"
        for status in JoinRequest.Status.values:
            JoinRequest.objects.filter(pk=request.pk).update(status=status)
            with self.subTest(status):
                shown = self.client.get(url).json()["personal"] is not None
                self.assertEqual(shown, status in ("PENDING", "WAITLISTED", "APPROVED"))

    def test_rejecting_and_withdrawing_end_the_consent(self):
        rejected, withdrawn, approved = (
            self.ask(user=user) for user in (self.participant, self.other, make_user("third@example.com"))
        )
        self.authenticate(self.host)
        for request, action in ((rejected, "reject"), (approved, "approve")):
            self.client.post(
                f"/api/v1/treks/{self.trek.slug}/join-requests/{request.pk}/decide/", {"action": action}
            )
        self.authenticate(self.other)
        response = self.client.post("/api/v1/join-requests/", {"withdraw": withdrawn.pk})
        self.assertEqual(response.json()["status"], "WITHDRAWN")
        for request, kept in ((rejected, False), (withdrawn, False), (approved, True)):
            request.refresh_from_db()
            self.assertEqual((request.share_health_info, request.share_personal_info), (kept, kept))

    def test_withdrawing_cannot_undo_an_approval_made_meanwhile(self):
        request = self.ask()
        self.authenticate(self.participant)
        # The view read the request as open; the host approves before it writes.
        JoinRequest.objects.filter(pk=request.pk).update(status="APPROVED")
        with mock.patch("treks.views.get_object_or_404", return_value=request):
            response = self.client.post("/api/v1/join-requests/", {"withdraw": request.pk})
        self.assertEqual(response.status_code, 400)
        request.refresh_from_db()
        self.assertEqual(request.status, "APPROVED")

    def test_a_null_reply_to_an_inquiry_is_refused(self):
        inquiry = TrekInquiry.objects.create(trek=self.trek, sender=self.other, body="Is it hard?")
        self.authenticate(self.host)
        url = f"/api/v1/treks/{self.trek.slug}/inquiries/{inquiry.pk}/reply/"
        self.assertEqual(self.client.patch(url, {"host_reply": None}, format="json").status_code, 400)
        inquiry.refresh_from_db()
        self.assertEqual(inquiry.host_reply, "")


class EditTests(TempMediaMixin, APITestBase):
    def setUp(self):
        self.authenticate(self.host)
        self.url = f"/api/v1/treks/{self.trek.slug}/"

    def photo(self):
        return SimpleUploadedFile("cover.png", png_bytes(), content_type="image/png")

    def test_an_edit_keeps_what_changed_since_it_was_read(self):
        from .serializers import TrekWriteSerializer

        stale = Trek.objects.get(pk=self.trek.pk)
        Trek.objects.filter(pk=self.trek.pk).update(start_date=day(9), view_count=7)
        serializer = TrekWriteSerializer(stale, data={"title": "New title"}, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        self.trek.refresh_from_db()
        self.assertEqual((self.trek.title, self.trek.start_date, self.trek.view_count), ("New title", day(9), 7))

    def test_cover_and_thumbnail_are_saved_together_and_cleared_together(self):
        response = self.client.patch(self.url, {"cover_image": self.photo()}, format="multipart")
        self.assertEqual(response.status_code, 200, response.json())
        self.trek.refresh_from_db()
        self.assertTrue(self.trek.cover_image and self.trek.cover_thumbnail)
        self.assertEqual(self.client.patch(self.url, {"cover_image": None}, format="json").status_code, 200)
        self.trek.refresh_from_db()
        self.assertFalse(self.trek.cover_image or self.trek.cover_thumbnail)

    def test_cover_size_limit(self):
        big = SimpleUploadedFile("big.png", png_bytes() + b"0" * (5 * 1024 * 1024), content_type="image/png")
        response = self.client.patch(self.url, {"cover_image": big}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertIn("cover_image", response.json()["errors"])

    def test_videos_must_be_videos(self):
        url = f"{self.url}highlights/"
        for name, content, status in (
            ("a.mp4", b"<html><script>alert(1)", 400),
            ("a.webm", b"\x00\x00\x00\x18ftypmp42", 400),
            ("a.mp4", b"\x00\x00\x00\x18ftypmp42rest", 201),
            ("a.MOV", b"\x00\x00\x00\x14ftypqt  rest", 201),
            ("a.webm", b"\x1a\x45\xdf\xa3rest", 201),
        ):
            with self.subTest(name=name, content=content):
                response = self.client.post(url, {"video": SimpleUploadedFile(name, content)}, format="multipart")
                self.assertEqual(response.status_code, status, response.json())
        with TripHighlight.objects.first().video.open("rb") as handle:
            self.assertEqual(handle.read(), b"\x00\x00\x00\x18ftypmp42rest")  # stored from the first byte

    def test_highlight_download_closes_its_file(self):
        self.client.post(
            f"{self.url}highlights/", {"video": SimpleUploadedFile("a.webm", b"\x1a\x45\xdf\xa3rest")}, format="multipart"
        )
        response = self.client.get(f"{self.url}highlights/{TripHighlight.objects.get().pk}/download/")
        close = response._resource_closers[0]
        self.assertFalse(close.__self__.closed)
        close()  # not response.close(): its signal also closes the test's Postgres connection
        self.assertTrue(close.__self__.closed)


class HostListTests(APITestBase):
    def test_same_queries_for_one_trip_or_many(self):
        self.authenticate(self.host)

        def cost():
            with CaptureQueriesContext(connection) as queries:
                body = self.client.get("/api/v1/treks/").json()
            return len(queries), body["items"]

        few, _ = cost()
        for number in range(5):
            trek = create_trek(self.host, {"title": f"Trip {number}"})
            ItineraryDay.objects.create(trek=trek, day_number=1, title="x")
            ItineraryDay.objects.create(trek=trek, day_number=2, title="y")
            self.add_member(self.participant, trek)
        many, items = cost()
        self.assertEqual(len(items), 6)
        self.assertLessEqual(many, few)
        newest = items[0]
        self.assertEqual((newest["my_role"], newest["is_host"], newest["member_count"]), ("HOST", True, 2))
        self.assertEqual(newest["counts"], {"days": 2, "general_items": 0, "questions": 0, "expenses": 0})
        self.assertTrue(newest["join_url"].endswith(newest["join_code"]))
        # The list and the detail page agree.
        self.assertEqual(self.client.get(f"/api/v1/treks/{newest['slug']}/").json(), newest)

    def test_summary_is_a_plain_lookup(self):
        self.authenticate(self.host)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get(f"/api/v1/treks/{self.trek.slug}/summary/").status_code, 200)
        self.assertLessEqual(len(queries), 7)
        self.assertNotIn("AVG", " ".join(query["sql"] for query in queries))


class ThrottleScopeTests(APITestBase):
    def test_scopes_are_set(self):
        for view in (AnnouncementViewSet, TrekMemberViewSet):
            self.assertEqual(view.throttle_scope, "write")
        self.assertTrue(join_requirements_view.cls.throttle_safe_methods)

    def test_member_changes_and_announcements_are_limited(self):
        self.add_member(self.participant)
        self.authenticate(self.host)
        base = f"/api/v1/treks/{self.trek.slug}"
        for path, data in ((f"members/{self.participant.pk}/hold/", {}), ("announcements/", {"body": "Hi"})):
            with (
                self.subTest(path),
                mock.patch("core.throttling.get_redis", return_value=FakeRedis()),
                mock.patch(
                    "core.throttling.RedisThrottle.get_rate", lambda _, scope: (1 if scope == "write" else 99, 60)
                ),
            ):
                self.assertLess(self.client.post(f"{base}/{path}", data).status_code, 300)
                self.assertEqual(self.client.post(f"{base}/{path}", data).status_code, 429)
