"""Treks tests: public browse, create/organize, join codes, join requests."""

import tempfile
from datetime import timedelta
from unittest import mock
from xml.etree import ElementTree

from django.conf import settings
from django.core.files.base import ContentFile
from django.test import override_settings
from django.utils import timezone

from core.test_helpers import APITestBase, FakeRedis, make_user
from itinerary.models import ItineraryDay
from itinerary.tests import png_bytes

from .models import JoinRequest, Trek, TrekDailyInterest, TrekLink, TrekMember, TripHighlight
from .services import create_trek


class PublicBrowseTests(APITestBase):
    def test_public_lists_only_listed_non_draft(self):
        draft = create_trek(self.host, {"title": "Draft Trek", "status": Trek.Status.DRAFT})
        unlisted = create_trek(self.host, {"title": "Unlisted Trek"})
        response = self.client.get("/api/v1/treks/public/")
        self.assertEqual(response.status_code, 200)
        slugs = {item["slug"] for item in response.json()["items"]}
        self.assertIn(self.trek.slug, slugs)
        self.assertNotIn(draft.slug, slugs)
        self.assertNotIn(unlisted.slug, slugs)

    def test_public_filter_and_search(self):
        create_trek(
            self.host,
            {"title": "Hard Expedition", "difficulty": Trek.Difficulty.HARD, "is_listed": True},
        )
        hard = self.client.get("/api/v1/treks/public/", {"difficulty": "HARD"})
        titles = [item["title"] for item in hard.json()["items"]]
        self.assertEqual(titles, ["Hard Expedition"])

        search = self.client.get("/api/v1/treks/public/", {"q": "test trek"})
        self.assertTrue(any(item["slug"] == self.trek.slug for item in search.json()["items"]))

    def test_public_multi_state_filter(self):
        """?state=A&state=B matches treks in either state (checkbox filter)."""
        hp = create_trek(
            self.host,
            {"title": "HP Trek", "state": Trek.IndianState.HIMACHAL_PRADESH, "is_listed": True},
        )
        uk = create_trek(
            self.host,
            {"title": "UK Trek", "state": Trek.IndianState.UTTARAKHAND, "is_listed": True},
        )
        both = self.client.get(
            "/api/v1/treks/public/",
            {"state": [Trek.IndianState.HIMACHAL_PRADESH, Trek.IndianState.UTTARAKHAND]},
        )
        slugs = {item["slug"] for item in both.json()["items"]}
        self.assertEqual(slugs, {hp.slug, uk.slug})

        single = self.client.get("/api/v1/treks/public/", {"state": Trek.IndianState.UTTARAKHAND})
        slugs = {item["slug"] for item in single.json()["items"]}
        self.assertEqual(slugs, {uk.slug})

    def test_public_detail_for_anonymous(self):
        response = self.client.get(f"/api/v1/treks/public/{self.trek.slug}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "Test Trek")
        self.assertNotIn("join_code", response.json())


class TrekManagementTests(APITestBase):
    def test_create_trek_makes_caller_organizer(self):
        self.authenticate(self.participant)
        response = self.client.post(
            "/api/v1/treks/",
            {
                "title": "My First Organized Trek",
                "location": "Manali",
                "difficulty": "EASY",
                "is_listed": False,
            },
        )
        self.assertEqual(response.status_code, 201)
        slug = response.json()["slug"]
        membership = TrekMember.objects.get(trek__slug=slug, user=self.participant)
        self.assertEqual(membership.role, TrekMember.Role.HOST)

    def test_detail_is_member_only(self):
        url = f"/api/v1/treks/{self.trek.slug}/"
        self.authenticate(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

        self.add_member(self.participant)
        self.authenticate(self.participant)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        # Members do not see the join code; hosts do.
        self.assertIsNone(response.json()["join_code"])

        self.authenticate(self.host)
        self.assertIsNotNone(self.client.get(url).json()["join_code"])

    def test_update_requires_organizer(self):
        self.add_member(self.participant)
        self.authenticate(self.participant)
        response = self.client.patch(f"/api/v1/treks/{self.trek.slug}/", {"title": "Nope"})
        self.assertEqual(response.status_code, 403)

        self.authenticate(self.host)
        response = self.client.patch(f"/api/v1/treks/{self.trek.slug}/", {"title": "Renamed Trek"})
        self.assertEqual(response.status_code, 200)
        self.trek.refresh_from_db()
        self.assertEqual(self.trek.title, "Renamed Trek")

    def test_delete_requires_creator(self):
        co_organizer = make_user("co@example.com")
        self.add_member(co_organizer, role=TrekMember.Role.HOST)
        self.authenticate(co_organizer)
        self.assertEqual(self.client.delete(f"/api/v1/treks/{self.trek.slug}/").status_code, 403)
        self.authenticate(self.host)
        self.assertEqual(self.client.delete(f"/api/v1/treks/{self.trek.slug}/").status_code, 204)

    def test_end_date_before_start_rejected(self):
        self.authenticate(self.host)
        response = self.client.patch(
            f"/api/v1/treks/{self.trek.slug}/",
            {"start_date": "2026-03-10", "end_date": "2026-03-01"},
        )
        self.assertEqual(response.status_code, 400)


class JoinViaCodeTests(APITestBase):
    def test_join_auto_and_idempotent(self):
        self.authenticate(self.participant)
        first = self.client.post(f"/api/v1/join/{self.trek.join_code}/")
        second = self.client.post(f"/api/v1/join/{self.trek.join_code}/")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.json()["joined"])
        self.assertTrue(TrekMember.objects.filter(trek=self.trek, user=self.participant).exists())

    def test_join_respects_capacity(self):
        # The organizer already occupies one spot.
        self.trek.max_participants = 2
        self.trek.save(update_fields=["max_participants"])
        self.authenticate(self.participant)
        self.assertEqual(self.client.post(f"/api/v1/join/{self.trek.join_code}/").status_code, 201)
        self.authenticate(self.other)
        self.assertEqual(self.client.post(f"/api/v1/join/{self.trek.join_code}/").status_code, 400)

    def test_join_closed_trek_rejected(self):
        self.trek.status = Trek.Status.COMPLETED
        self.trek.save(update_fields=["status"])
        self.authenticate(self.participant)
        self.assertEqual(self.client.post(f"/api/v1/join/{self.trek.join_code}/").status_code, 400)

    def test_unknown_code_is_404(self):
        self.authenticate(self.participant)
        self.assertEqual(self.client.post("/api/v1/join/ZZZZZZZZ/").status_code, 404)


class JoinRequestTests(APITestBase):
    def test_request_then_approve(self):
        self.authenticate(self.other)
        create = self.client.post(
            "/api/v1/join-requests/", {"trek": self.trek.slug, "message": "please"}, format="json"
        )
        self.assertEqual(create.status_code, 201)

        self.authenticate(self.host)
        request_id = create.json()["id"]
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/join-requests/{request_id}/decide/",
            {"action": "approve"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "APPROVED")
        self.assertTrue(TrekMember.objects.filter(trek=self.trek, user=self.other).exists())

    def test_duplicate_pending_request_rejected(self):
        JoinRequest.objects.create(trek=self.trek, user=self.other)
        self.authenticate(self.other)
        response = self.client.post("/api/v1/join-requests/", {"trek": self.trek.slug}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_decide_is_host_only(self):
        join_request = JoinRequest.objects.create(trek=self.trek, user=self.other)
        self.authenticate(self.participant)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/join-requests/{join_request.pk}/decide/",
            {"action": "approve"},
        )
        self.assertEqual(response.status_code, 403)


class MeTreksTests(APITestBase):
    def test_me_treks_role_filter(self):
        self.add_member(self.participant)
        self.authenticate(self.participant)
        response = self.client.get("/api/v1/me/treks/", {"role": "member"})
        data = response.json()
        rows = data if isinstance(data, list) else data.get("items", data)
        self.assertTrue(all(row["role"] == "PARTICIPANT" for row in rows))

    def test_me_treks_hide_held_membership(self):
        from treks.models import TrekMember

        self.add_member(self.participant, role=TrekMember.Role.HELD)
        self.add_member(self.other)
        self.authenticate(self.other)
        response = self.client.get("/api/v1/me/treks/")
        data = response.json()
        rows = data if isinstance(data, list) else data.get("items", data)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(all(row["role"] != "HELD" for row in rows))

        # The held member themselves must not see the trip either.
        self.authenticate(self.participant)
        response = self.client.get("/api/v1/me/treks/")
        data = response.json()
        rows = data if isinstance(data, list) else data.get("items", data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["trek"]["slug"] for row in rows], [])


class MembersTests(APITestBase):
    def test_members_never_expose_emails_or_phones(self):
        self.add_member(self.participant)
        self.authenticate(self.participant)
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/members/")
        payload = str(response.json())
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("@example.com", payload)
        self.assertNotIn("98100", payload)


class WaitlistTests(APITestBase):
    def test_full_trek_waitlists_requests(self):
        self.trek.max_participants = 1  # the host occupies the only seat
        self.trek.save(update_fields=["max_participants"])
        self.authenticate(self.other)
        create = self.client.post("/api/v1/join-requests/", {"trek": self.trek.slug}, format="json")
        self.assertEqual(create.status_code, 201)
        self.assertEqual(create.json()["status"], "WAITLISTED")

        # Approving while full must fail and leave the request open.
        self.authenticate(self.host)
        request_id = create.json()["id"]
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/join-requests/{request_id}/decide/",
            {"action": "approve"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_waitlist_approve_when_seat_frees(self):
        self.trek.max_participants = 2  # host + one seat
        self.trek.save(update_fields=["max_participants"])
        self.add_member(self.participant)
        # Now full: the next request waitlists.
        self.trek.refresh_from_db()
        self.authenticate(self.other)
        create = self.client.post("/api/v1/join-requests/", {"trek": self.trek.slug}, format="json")
        self.assertEqual(create.json()["status"], "WAITLISTED")

        # A participant leaves; the host can approve the waitlisted person.
        TrekMember.objects.get(trek=self.trek, user=self.participant).delete()
        self.authenticate(self.host)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/join-requests/{create.json()["id"]}/decide/",
            {"action": "approve"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "APPROVED")
        self.assertTrue(TrekMember.objects.filter(trek=self.trek, user=self.other).exists())


class DecisionNoteTests(APITestBase):
    def test_host_note_recorded_on_decision(self):
        join_request = JoinRequest.objects.create(trek=self.trek, user=self.other)
        self.authenticate(self.host)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/join-requests/{join_request.pk}/decide/",
            {"action": "approve", "note": "See you at the station"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["decided_note"], "See you at the station")

    def test_my_treks_include_open_request_count_for_hosts(self):
        JoinRequest.objects.create(trek=self.trek, user=self.other)
        JoinRequest.objects.create(trek=self.trek, user=self.participant)
        self.authenticate(self.host)
        response = self.client.get("/api/v1/me/treks/", {"role": "host"})
        rows = response.json()["items"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["open_requests"], 2)


class BrowseFilterTests(APITestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from decimal import Decimal

        # Give the host a searchable public display name (profiles default to
        # a fallback computed at read time, which search cannot see).
        profile = cls.host.profile
        profile.display_name = "TrailHost Paras"
        profile.save(update_fields=["display_name"])

        cls.sikkim = create_trek(
            cls.host,
            {
                "title": "Goecha La Trail",
                "location": "Yuksom, Sikkim",
                "state": "Sikkim",
                "cost_estimate": Decimal("12500.00"),
                "is_listed": True,
            },
        )

    def test_state_filter(self):
        response = self.client.get("/api/v1/treks/public/", {"state": "Sikkim"})
        titles = [item["title"] for item in response.json()["items"]]
        self.assertEqual(titles, ["Goecha La Trail"])

    def test_budget_filter(self):
        # Above the ceiling: excluded.
        response = self.client.get("/api/v1/treks/public/", {"max_cost": "10000"})
        titles = [item["title"] for item in response.json()["items"]]
        self.assertNotIn("Goecha La Trail", titles)
        # Within range: included.
        response = self.client.get("/api/v1/treks/public/", {"min_cost": "10000", "max_cost": "20000"})
        titles = [item["title"] for item in response.json()["items"]]
        self.assertIn("Goecha La Trail", titles)

    def test_search_matches_host_name(self):
        # Search matches the host's public display name.
        response = self.client.get("/api/v1/treks/public/", {"q": "TrailHost"})
        titles = [item["title"] for item in response.json()["items"]]
        self.assertIn("Goecha La Trail", titles)

    def test_cards_expose_rating_summary(self):
        response = self.client.get("/api/v1/treks/public/", {"state": "Sikkim"})
        item = response.json()["items"][0]
        self.assertIsNone(item["avg_rating"])
        self.assertEqual(item["review_count"], 0)

class TrekReviewTests(APITestBase):
    def test_public_list_and_participant_create(self):
        list_url = f"/api/v1/treks/{self.trek.slug}/reviews/"
        # Anonymous visitors can read.
        self.assertEqual(self.client.get(list_url).status_code, 200)

        # Strangers cannot review.
        self.authenticate(self.other)
        denied = self.client.post(list_url, {"rating": "5", "comment": "nice"})
        self.assertEqual(denied.status_code, 403)

        # A participant can; the public card reflects the rating.
        self.add_member(self.participant)
        self.authenticate(self.participant)
        created = self.client.post(list_url, {"rating": "4", "comment": "Solid plan"})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["rating"], 4)

        card = self.client.get(f"/api/v1/treks/public/{self.trek.slug}/").json()
        self.assertEqual(card["avg_rating"], "4.0")
        self.assertEqual(card["review_count"], 1)

        # The trek host replies once.
        review_id = created.json()["id"]
        self.authenticate(self.host)
        reply = self.client.post(f"/api/v1/reviews/{review_id}/reply/", {"reply": "Glad you liked it"})
        self.assertEqual(reply.status_code, 200)
        again = self.client.post(f"/api/v1/reviews/{review_id}/reply/", {"reply": "again"})
        self.assertEqual(again.status_code, 400)


class PublicVisibilityTests(APITestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from .models import Announcement, TrekLink

        cls.add_member(cls.participant)
        TrekLink.objects.create(
            trek=cls.trek, kind=TrekLink.Kind.WHATSAPP,
            label="group", url="https://example.com/wa", is_public=True,
        )
        TrekLink.objects.create(
            trek=cls.trek, kind=TrekLink.Kind.DRIVE,
            label="album", url="https://example.com/drive", is_public=False,
        )
        Announcement.objects.create(trek=cls.trek, author=cls.host, body="Bus at 6.")
        ItineraryDay.objects.create(
            trek=cls.trek, day_number=1, title="Start", description="walk"
        )

    def test_public_detail_shows_host_enabled_sections(self):
        response = self.client.get(f"/api/v1/treks/public/{self.trek.slug}/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["show_itinerary"])
        self.assertEqual(payload["announcements"][0]["body"], "Bus at 6.")
        self.assertEqual(payload["itinerary_days"][0]["title"], "Start")
        # Per-link opt-in: only the public link appears.
        self.assertEqual(len(payload["links"]), 1)
        self.assertEqual(payload["links"][0]["label"], "group")

    def test_toggles_off_hides_sections(self):
        self.authenticate(self.host)
        patch = self.client.patch(
            f"/api/v1/treks/{self.trek.slug}/",
            {
                "show_itinerary": False,
                "show_announcements": False,
                "show_shared_items": False,
                "show_personal_items": False,
            },
            format="json",
        )
        self.assertEqual(patch.status_code, 200)
        detail = self.client.get(f"/api/v1/treks/public/{self.trek.slug}/").json()
        self.assertEqual(detail["itinerary_days"], [])
        self.assertEqual(detail["announcements"], [])
        self.assertEqual(detail["shared_items"], [])
        self.assertEqual(detail["personal_items"], [])

    def test_update_returns_detail_payload(self):
        self.authenticate(self.host)
        response = self.client.patch(
            f"/api/v1/treks/{self.trek.slug}/", {"title": "Renamed"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["title"], "Renamed")
        self.assertIn("cover_image_url", payload)
        self.assertIn("join_code", payload)


class GravatarTests(APITestBase):
    def test_nothing_derived_from_the_email_is_public(self):
        person = make_user("secret.name@example.com")
        self.assertIsNone(person.profile.avatar_url)
        person.profile.display_name = ""
        person.first_name = person.last_name = ""
        self.assertEqual(person.display_name, f"Trekker {person.pk}")

class PublicPackingListPrivacyTests(APITestBase):
    """The public page shows the host's template only — never anyone's own list."""

    def _public_names(self) -> list[str]:
        response = self.client.get(f"/api/v1/treks/public/{self.trek.slug}/")
        self.assertEqual(response.status_code, 200)
        return [item["name"] for item in response.json()["personal_items"]]

    def setUp(self):
        from checklists.models import PersonalItem

        self.add_member(self.participant)
        PersonalItem.objects.create(trek=self.trek, name="Down jacket", created_by=self.host)
        PersonalItem.objects.create(
            trek=self.trek, name="Hidden meds", notes="secret", is_private=True,
            applies_to_all=False, member=self.participant, created_by=self.participant,
        )
        PersonalItem.objects.create(
            trek=self.trek, name="Inhaler for one member", applies_to_all=False,
            member=self.participant, created_by=self.host,
        )

    def test_private_items_never_reach_the_public_page(self):
        self.assertNotIn("Hidden meds", self._public_names())

    def test_only_the_shared_template_is_public(self):
        self.assertEqual(self._public_names(), ["Down jacket"])

    def test_hidden_even_from_the_signed_in_owner_and_host(self):
        for user in (self.participant, self.host):
            self.authenticate(user)
            self.assertNotIn("Hidden meds", self._public_names())


class DepartedMemberTests(APITestBase):
    """HELD/LEFT members: no workspace data, no seat for LEFT, able to rejoin."""

    def _cap(self, seats: int):
        self.trek.max_participants = seats
        self.trek.save(update_fields=["max_participants"])

    def test_detail_is_redacted_but_keeps_role(self):
        from .models import TrekLink

        self.trek.meeting_point = "Secret bus stop"
        self.trek.save(update_fields=["meeting_point"])
        TrekLink.objects.create(trek=self.trek, label="group", url="https://example.com/wa")
        membership = self.add_member(self.participant)
        self.authenticate(self.participant)
        url = f"/api/v1/treks/{self.trek.slug}/"
        self.assertEqual(self.client.get(url).json()["meeting_point"], "Secret bus stop")
        for role in ("HELD", "LEFT"):
            with self.subTest(role=role):
                membership.role = role
                membership.save()
                payload = self.client.get(url).json()
                self.assertEqual(payload["my_role"], role)
                self.assertEqual(payload["meeting_point"], "")
                self.assertEqual(payload["links"], [])
                self.assertEqual(self.client.get(f"{url}summary/").status_code, 403)

    def test_left_member_frees_the_seat(self):
        self._cap(2)
        self.add_member(self.participant, role="LEFT")
        self.authenticate(self.other)
        self.assertEqual(self.client.post(f"/api/v1/join/{self.trek.join_code}/").status_code, 201)

    def test_left_member_can_rejoin_by_code(self):
        membership = self.add_member(self.participant, role="LEFT")
        self.authenticate(self.participant)
        response = self.client.post(f"/api/v1/join/{self.trek.join_code}/")
        self.assertEqual(response.status_code, 201)
        membership.refresh_from_db()
        self.assertEqual(membership.role, "PARTICIPANT")

    def test_left_member_can_request_and_be_approved(self):
        membership = self.add_member(self.participant, role="LEFT")
        self.authenticate(self.participant)
        created = self.client.post("/api/v1/join-requests/", {"trek": self.trek.slug})
        self.assertEqual(created.status_code, 201)
        self.authenticate(self.host)
        self.client.post(
            f"/api/v1/treks/{self.trek.slug}/join-requests/{created.json()['id']}/decide/",
            {"action": "approve"},
        )
        membership.refresh_from_db()
        self.assertEqual(membership.role, "PARTICIPANT")

    def test_held_member_cannot_lift_own_hold(self):
        membership = self.add_member(self.participant, role="HELD")
        self.authenticate(self.participant)
        self.client.post(f"/api/v1/join/{self.trek.join_code}/")
        membership.refresh_from_db()
        self.assertEqual(membership.role, "HELD")

    def test_left_member_cannot_be_promoted_or_demoted_back_in(self):
        self.add_member(self.participant, role="LEFT")
        self.authenticate(self.host)
        for action in ("promote", "demote"):
            response = self.client.post(
                f"/api/v1/treks/{self.trek.slug}/members/{self.participant.pk}/{action}/"
            )
            self.assertEqual(response.status_code, 400, action)

    def test_left_trips_and_members_hidden(self):
        self.add_member(self.participant, role="LEFT")
        self.authenticate(self.participant)
        self.assertEqual(self.client.get("/api/v1/me/treks/").json()["items"], [])
        self.authenticate(self.host)
        url = f"/api/v1/treks/{self.trek.slug}/members/"
        self.assertEqual(self.client.get(url).json()["total"], 1)
        self.assertEqual(self.client.get(url, {"include_left": "true"}).json()["total"], 2)

    def test_leaving_withdraws_health_consent(self):
        self.add_member(self.participant)
        JoinRequest.objects.create(
            trek=self.trek, user=self.participant, share_health_info=True,
            status=JoinRequest.Status.APPROVED,
        )
        health = f"/api/v1/treks/{self.trek.slug}/members/{self.participant.pk}/health/"
        self.authenticate(self.host)
        self.assertEqual(self.client.get(health).status_code, 200)
        self.authenticate(self.participant)
        self.client.post(f"/api/v1/treks/{self.trek.slug}/members/leave/")
        self.authenticate(self.host)
        self.assertEqual(self.client.get(health).status_code, 403)
        # Rejoining by code does not silently restore the old consent.
        self.authenticate(self.participant)
        self.client.post(f"/api/v1/join/{self.trek.join_code}/")
        self.authenticate(self.host)
        self.assertEqual(self.client.get(health).status_code, 403)


class JoinRequestInputTests(APITestBase):
    URL = "/api/v1/join-requests/"

    def test_string_false_is_not_health_consent(self):
        self.authenticate(self.other)
        response = self.client.post(
            self.URL, {"trek": self.trek.slug, "share_health_info": "false"}, format="multipart"
        )
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["share_health_info"])

    def test_bad_input_is_400_not_500(self):
        self.authenticate(self.other)
        for payload in ({"withdraw": "abc"}, {"withdraw": None}, [1, 2]):
            with self.subTest(payload=payload):
                response = self.client.post(self.URL, payload, format="json")
                self.assertEqual(response.status_code, 400)

    def test_withdraw_stamps_decided_at(self):
        row = JoinRequest.objects.create(trek=self.trek, user=self.other)
        self.authenticate(self.other)
        response = self.client.post(self.URL, {"withdraw": row.pk}, format="json")
        self.assertEqual(response.json()["status"], "WITHDRAWN")
        self.assertIsNotNone(response.json()["decided_at"])

    def test_finished_trip_takes_no_requests(self):
        self.trek.status = Trek.Status.COMPLETED
        self.trek.auto_accept = True
        self.trek.save()
        self.authenticate(self.other)
        self.assertEqual(self.client.post(self.URL, {"trek": self.trek.slug}).status_code, 400)
        self.assertFalse(TrekMember.objects.filter(trek=self.trek, user=self.other).exists())

    def test_auto_accept_stamps_decided_at(self):
        self.trek.auto_accept = True
        self.trek.save()
        self.authenticate(self.other)
        response = self.client.post(self.URL, {"trek": self.trek.slug})
        self.assertEqual(response.json()["status"], "APPROVED")
        self.assertIsNotNone(response.json()["decided_at"])

    def test_overlong_decision_note_rejected(self):
        row = JoinRequest.objects.create(trek=self.trek, user=self.other)
        self.authenticate(self.host)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/join-requests/{row.pk}/decide/",
            {"action": "approve", "note": "x" * 241},
        )
        self.assertEqual(response.status_code, 400)


class InquiryTests(APITestBase):
    def setUp(self):
        self.url = f"/api/v1/treks/{self.trek.slug}/inquiries/"

    def _ask(self):
        self.authenticate(self.other)
        return self.client.post(self.url, {"body": "Is it dog friendly?"})

    def test_ask_and_reply(self):
        created = self._ask()
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["body"], "Is it dog friendly?")
        self.authenticate(self.host)
        reply = self.client.patch(f"{self.url}{created.json()['id']}/reply/", {"host_reply": "Yes"})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["host_reply"], "Yes")

    def test_host_cannot_rewrite_or_delete_the_question(self):
        from .models import TrekInquiry

        row = TrekInquiry.objects.create(trek=self.trek, sender=self.other, body="original")
        self.authenticate(self.host)
        self.assertEqual(self.client.patch(f"{self.url}{row.pk}/", {"body": "forged"}).status_code, 405)
        self.assertEqual(self.client.delete(f"{self.url}{row.pk}/").status_code, 405)

    def test_unlisted_trip_not_askable(self):
        self.trek.is_listed = False
        self.trek.save()
        self.assertEqual(self._ask().status_code, 404)


class TrekCardTests(APITestBase):
    def test_host_list_counts_every_member(self):
        self.add_member(self.participant)
        self.add_member(self.other)
        self.authenticate(self.host)
        self.assertEqual(self.client.get("/api/v1/treks/").json()["items"][0]["member_count"], 3)
        profile = self.client.get(f"/api/v1/hosts/{self.host.pk}/").json()
        self.assertEqual(profile["treks"][0]["member_count"], 3)

    def test_card_lists_have_constant_query_counts(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def cost(url):
            with CaptureQueriesContext(connection) as captured:
                self.assertEqual(self.client.get(url).status_code, 200)
            return len(captured)

        self.authenticate(self.host)
        urls = ("/api/v1/me/treks/", "/api/v1/treks/public/", f"/api/v1/hosts/{self.host.pk}/")
        before = [cost(url) for url in urls]
        for index in range(4):
            create_trek(self.host, {"title": f"More {index}", "is_listed": True})
        self.assertEqual([cost(url) for url in urls], before)

    def test_upcoming_includes_trips_without_an_end_date(self):
        from datetime import timedelta

        from django.utils import timezone

        self.trek.start_date = timezone.localdate() + timedelta(days=5)
        self.trek.save()
        items = self.client.get("/api/v1/treks/public/", {"upcoming": "true"}).json()["items"]
        self.assertEqual([item["slug"] for item in items], [self.trek.slug])

    def test_trips_with_dates_to_be_decided_stay_upcoming(self):
        items = self.client.get("/api/v1/treks/public/", {"upcoming": "true"}).json()["items"]
        self.assertEqual([item["slug"] for item in items], [self.trek.slug])

        self.authenticate(self.host)
        url = f"/api/v1/treks/{self.trek.slug}/"
        self.client.patch(url, {"start_date": "2030-05-01", "end_date": "2030-05-04"}, format="json")
        response = self.client.patch(url, {"start_date": "", "end_date": ""}, format="multipart")
        self.assertEqual(response.status_code, 200)
        self.trek.refresh_from_db()
        self.assertIsNone(self.trek.start_date)
        self.assertIsNone(self.trek.end_date)

    def test_share_ignores_unlisted_trips(self):
        self.trek.is_listed = False
        self.trek.save()
        self.client.post(f"/api/v1/treks/public/{self.trek.slug}/share/")
        self.trek.refresh_from_db()
        self.assertEqual(self.trek.share_count, 0)

    def test_negative_cost_rejected(self):
        self.authenticate(self.host)
        response = self.client.patch(f"/api/v1/treks/{self.trek.slug}/", {"cost_estimate": "-5"})
        self.assertEqual(response.status_code, 400)

    def test_admin_bulk_reject_survives_decided_rows(self):
        from django.contrib import admin

        from .admin import JoinRequestAdmin

        JoinRequest.objects.create(trek=self.trek, user=self.other, status="APPROVED")
        model_admin = JoinRequestAdmin(JoinRequest, admin.site)
        model_admin.message_user = lambda *args, **kwargs: None
        model_admin.reject_selected(None, JoinRequest.objects.all())


class PopularTreksTests(APITestBase):
    """GET /treks/public/popular/ ranks by recent unique visits and searches."""

    URL = "/api/v1/treks/public/popular/"

    def setUp(self):
        super().setUp()
        patcher = mock.patch("treks.popularity.get_redis", return_value=FakeRedis())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.rival = create_trek(
            self.other, {"title": "Rival Trek", "status": Trek.Status.CONFIRMED, "is_listed": True}
        )

    def _visit(self, trek, browser="A", **params):
        response = self.client.get(f"/api/v1/treks/public/{trek.slug}/", params, HTTP_USER_AGENT=browser)
        self.assertEqual(response.status_code, 200)

    def _popular(self):
        response = self.client.get(self.URL)
        self.assertEqual(response.status_code, 200)
        return [item["title"] for item in response.json()["items"]]

    def test_empty_until_someone_visits(self):
        self.assertEqual(self._popular(), [])

    def test_refreshing_counts_once_and_more_visitors_win(self):
        for _ in range(5):
            self._visit(self.trek)
        self._visit(self.rival, "A")
        self._visit(self.rival, "B")
        self.assertEqual(self._popular(), ["Rival Trek", "Test Trek"])

    def test_opening_from_search_outranks_plain_visits(self):
        self._visit(self.rival, "A")
        self._visit(self.rival, "B")
        self._visit(self.trek, via="search")
        self.assertEqual(self._popular(), ["Test Trek", "Rival Trek"])

    def test_host_cannot_promote_their_own_trek(self):
        self.authenticate(self.host)
        self._visit(self.trek, via="search")
        self.assertEqual(self._popular(), [])

    def test_old_interest_and_closed_or_unlisted_treks_drop_out(self):
        today = timezone.localdate()
        TrekDailyInterest.objects.create(trek=self.trek, day=today - timedelta(days=7), visits=99)
        TrekDailyInterest.objects.create(trek=self.rival, day=today, visits=5)
        self.assertEqual(self._popular(), ["Rival Trek"])
        for change in (
            {"is_listed": False},
            {"status": Trek.Status.CANCELLED},
            {"end_date": today - timedelta(days=1)},
        ):
            with self.subTest(change):
                original = {field: getattr(self.rival, field) for field in change}
                Trek.objects.filter(pk=self.rival.pk).update(**change)
                self.assertEqual(self._popular(), [])
                Trek.objects.filter(pk=self.rival.pk).update(**original)

    def test_page_still_opens_when_the_store_is_down(self):
        with mock.patch("treks.popularity.get_redis", side_effect=ConnectionError):
            self._visit(self.trek)
        self.assertEqual(self._popular(), [])


class HighlightDownloadTests(APITestBase):
    """Highlights stream through the API as attachments."""

    def setUp(self):
        super().setUp()
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)
        self.highlight = TripHighlight.objects.create(
            trek=self.trek, created_by=self.host, image=ContentFile(png_bytes(), name="summit.png")
        )
        self.public_url = f"/api/v1/treks/public/{self.trek.slug}/highlights/{self.highlight.pk}/download/"
        self.member_url = f"/api/v1/treks/{self.trek.slug}/highlights/{self.highlight.pk}/download/"

    def _set_public(self, value):
        Trek.objects.filter(pk=self.trek.pk).update(show_highlights=value)

    def _assert_file(self, response):
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertTrue(b"".join(response.streaming_content).startswith(b"\x89PNG"))

    def test_public_download_follows_the_toggle(self):
        self._set_public(True)
        self._assert_file(self.client.get(self.public_url))
        self._set_public(False)
        self.assertEqual(self.client.get(self.public_url).status_code, 404)

    def test_unlisted_trek_or_foreign_highlight_is_404(self):
        self._set_public(True)
        rival = create_trek(self.other, {"title": "Rival", "status": Trek.Status.PLANNING, "is_listed": True})
        Trek.objects.filter(pk=rival.pk).update(show_highlights=True)
        foreign = f"/api/v1/treks/public/{rival.slug}/highlights/{self.highlight.pk}/download/"
        self.assertEqual(self.client.get(foreign).status_code, 404)
        Trek.objects.filter(pk=self.trek.pk).update(is_listed=False)
        self.assertEqual(self.client.get(self.public_url).status_code, 404)

    def test_member_download_needs_membership_only(self):
        self._set_public(False)
        self.assertEqual(self.client.get(self.member_url).status_code, 401)
        self.authenticate(self.other)
        self.assertEqual(self.client.get(self.member_url).status_code, 403)
        self.add_member(self.participant)
        self.authenticate(self.participant)
        self._assert_file(self.client.get(self.member_url))

    def test_missing_file_is_404(self):
        self._set_public(True)
        self.highlight.image.storage.delete(self.highlight.image.name)
        self.assertEqual(self.client.get(self.public_url).status_code, 404)


class TrekMultipartWriteTests(APITestBase):
    """A trek with a cover is sent as multipart: lists arrive as JSON text."""

    def _create(self, cost_includes):
        self.authenticate(self.host)
        return self.client.post(
            "/api/v1/treks/",
            {"title": "Cover Trip", "cost_includes": cost_includes},
            format="multipart",
        )

    def test_cost_includes_as_json_text(self):
        for sent, stored in (('["Travel", "Meals"]', ["Travel", "Meals"]), ("[]", [])):
            with self.subTest(sent):
                response = self._create(sent)
                self.assertEqual(response.status_code, 201, response.content)
                self.assertEqual(response.json()["cost_includes"], stored)


class SitemapTests(APITestBase):
    def test_lists_only_public_trips_and_their_hosts(self):
        public = create_trek(self.host, {"title": "Seen", "status": Trek.Status.PLANNING, "is_listed": True})
        hidden = [
            create_trek(self.other, {"title": "Unlisted", "status": Trek.Status.PLANNING, "is_listed": False}),
            create_trek(self.other, {"title": "Draft", "status": Trek.Status.DRAFT, "is_listed": True}),
            create_trek(self.other, {"title": "Gone", "status": Trek.Status.CANCELLED, "is_listed": True}),
        ]

        response = self.client.get("/sitemap.xml")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/xml; charset=utf-8")
        locs = [node.text for node in ElementTree.fromstring(response.content).iter() if node.tag.endswith("loc")]
        base = settings.FRONTEND_URL
        self.assertEqual(locs[:2], [f"{base}/", f"{base}/treks"])
        self.assertNotIn(f"{base}/login", locs)
        self.assertIn(f"{base}/treks/{public.slug}", locs)
        self.assertIn(f"{base}/host/{self.host.pk}", locs)
        self.assertNotIn(f"{base}/host/{self.other.pk}", locs)
        for trek in hidden:
            self.assertNotIn(f"{base}/treks/{trek.slug}", locs)


class JoinRequirementTests(APITestBase):
    """The host's two switches bind join requests and join codes alike."""

    BOTH = {"share_health_info": True, "share_personal_info": True}

    def setUp(self):
        self.authenticate(self.other)

    def _require(self, **flags):
        Trek.objects.filter(pk=self.trek.pk).update(**flags)

    def _fill(self, user=None, **changes):
        user = user or self.other
        user.first_name = changes.pop("first_name", "Asha")
        user.save()
        values = {
            "gender": "OTHER", "date_of_birth": "1995-05-05", "city": "Pune", "state": "Maharashtra",
            "trekking_experience": "BEGINNER", "allergies": "None", "medications": "None",
            "medical_notes": "None", "emergency_contact": "Friend, 000",
            "fitness_ratings": {"strength": 5, "endurance": 5, "altitude": 5}, **changes,
        }
        for key, value in values.items():
            setattr(user.profile, key, value)
        user.profile.save()

    def _code(self, data=None):
        return self.client.post(f"/api/v1/join/{self.trek.join_code}/", data or {}, format="json")

    def _ask(self, data=None):
        return self.client.post("/api/v1/join-requests/", {"trek": self.trek.slug, **(data or {})}, format="json")

    def _missing(self):
        return self.client.get("/api/v1/join-requirements/", {"code": self.trek.join_code}).json()["missing"]

    def test_no_switches_nothing_changes(self):
        self.assertEqual(self._missing(), [])
        self.assertEqual(self._code().status_code, 201)
        self.assertFalse(JoinRequest.objects.exists())

    def test_agreement_is_needed_for_both_ways_in(self):
        self._require(require_personal_info=True, require_health_info=True)
        self._fill()
        for join in (self._code, self._ask):
            self.assertEqual(join().status_code, 400)
            self.assertEqual(join({"share_health_info": True}).status_code, 400)
            self.assertEqual(join({"share_personal_info": True}).status_code, 400)
        self.assertEqual(self._ask(self.BOTH).status_code, 201)

    def test_missing_details_block_both_ways_in(self):
        self._require(require_personal_info=True, require_health_info=True)
        self._fill(gender="", allergies=" ", fitness_ratings={"strength": 5})
        self.assertEqual(set(self._missing()), {"gender", "allergies", "fitness_ratings"})
        for join in (self._code, self._ask):
            response = join(self.BOTH)
            self.assertEqual(response.status_code, 400)
            self.assertIn("gender", response.json()["message"])
        self.assertFalse(TrekMember.objects.filter(trek=self.trek, user=self.other).exists())

    def test_each_switch_asks_only_for_its_own_fields(self):
        self._require(require_personal_info=True)
        self.assertEqual(self._missing(), ["first_name", "gender", "date_of_birth", "city", "state"])
        self._require(require_personal_info=False, require_health_info=True)
        self.assertNotIn("gender", self._missing())
        self.assertIn("emergency_contact", self._missing())

    def test_code_join_lets_the_host_see_what_was_shared(self):
        self._require(require_personal_info=True)
        self._fill()
        self.assertEqual(self._code(self.BOTH | {"share_health_info": False}).status_code, 201)
        self.authenticate(self.host)
        body = self.client.get(f"/api/v1/treks/{self.trek.slug}/members/{self.other.pk}/health/").json()
        self.assertEqual(body["personal"]["full_name"], "Asha")
        self.assertEqual(body["personal"]["gender"], "OTHER")
        self.assertFalse(body["consented"])
        self.assertNotIn("allergies", body)

    def test_code_join_settles_an_open_request(self):
        self.assertEqual(self._ask({"share_health_info": True}).status_code, 201)
        self.assertEqual(self._code().status_code, 201)
        request = JoinRequest.objects.get(trek=self.trek, user=self.other)
        self.assertEqual(request.status, JoinRequest.Status.APPROVED)
        self.assertTrue(request.share_health_info)

    def test_members_are_unaffected_but_coming_back_is_not(self):
        self.add_member(self.other)
        self._require(require_personal_info=True)
        self.assertEqual(self._code().status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/treks/{self.trek.slug}/").status_code, 200)
        self.client.post(f"/api/v1/treks/{self.trek.slug}/members/leave/")
        self.assertEqual(self._code().status_code, 400)

    def test_leaving_ends_both_consents(self):
        self._require(require_personal_info=True, require_health_info=True)
        self._fill()
        self._code(self.BOTH)
        self.client.post(f"/api/v1/treks/{self.trek.slug}/members/leave/")
        self.assertFalse(JoinRequest.objects.filter(share_personal_info=True).exists())
        self.assertFalse(JoinRequest.objects.filter(share_health_info=True).exists())

    def test_requests_show_personal_details_only_when_agreed(self):
        self._fill()
        self._ask()
        self.authenticate(self.host)
        url = f"/api/v1/treks/{self.trek.slug}/join-requests/"
        self.assertIsNone(self.client.get(url).json()["items"][0]["personal"])
        JoinRequest.objects.update(share_personal_info=True)
        self.assertEqual(self.client.get(url).json()["items"][0]["personal"]["city"], "Pune")

    def test_requirements_need_a_listed_trek_or_a_code(self):
        self._require(is_listed=False)
        self.assertEqual(
            self.client.get("/api/v1/join-requirements/", {"trek": self.trek.slug}).status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/v1/join-requirements/", {"code": self.trek.join_code}).status_code, 200
        )
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get("/api/v1/join-requirements/").status_code, 401)

    def test_host_can_set_the_switch(self):
        self.authenticate(self.host)
        response = self.client.patch(
            f"/api/v1/treks/{self.trek.slug}/", {"require_personal_info": True}, format="json"
        )
        self.assertTrue(response.json()["require_personal_info"])

    def test_edit_form_can_read_the_seat_limit_back(self):
        Trek.objects.filter(pk=self.trek.pk).update(max_participants=9)
        self.authenticate(self.host)
        self.assertEqual(self.client.get(f"/api/v1/treks/{self.trek.slug}/").json()["max_participants"], 9)


class GenderCountTests(APITestBase):
    def test_counts_match_on_lists_and_detail(self):
        for user, gender in ((self.host, "MALE"), (self.participant, "FEMALE"), (self.other, "")):
            user.profile.gender = gender
            user.profile.save()
        self.add_member(self.participant)
        self.add_member(self.other)
        gone = make_user("gone@example.com")
        gone.profile.gender = "OTHER"
        gone.profile.save()
        self.add_member(gone, role="LEFT")
        TrekLink.objects.create(trek=self.trek, label="A", url="https://a.example")
        TrekLink.objects.create(trek=self.trek, label="B", url="https://b.example")
        expected = {"male": 1, "female": 1, "other": 0, "unset": 1}
        listed = self.client.get("/api/v1/treks/public/").json()["items"][0]
        self.assertEqual(listed["gender_counts"], expected)
        self.assertEqual(sum(expected.values()), listed["member_count"])
        detail = self.client.get(f"/api/v1/treks/public/{self.trek.slug}/").json()
        self.assertEqual(detail["gender_counts"], expected)
        self.authenticate(self.participant)
        mine = self.client.get(f"/api/v1/treks/{self.trek.slug}/").json()
        self.assertEqual(mine["gender_counts"], expected)


class RemovedMemberTests(APITestBase):
    """Kicked people can't use the join code again until a host approves them."""

    def setUp(self):
        Trek.objects.filter(pk=self.trek.pk).update(is_listed=False)
        self.add_member(self.participant)
        self.authenticate(self.host)
        url = f"/api/v1/treks/{self.trek.slug}/members/{self.participant.pk}/"
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.authenticate(self.participant)

    def _code(self):
        return self.client.post(f"/api/v1/join/{self.trek.join_code}/", {}, format="json")

    def _ask(self, **data):
        return self.client.post(
            "/api/v1/join-requests/", {"code": self.trek.join_code, **data}, format="json"
        )

    def _decide(self, action):
        self.authenticate(self.host)
        base = f"/api/v1/treks/{self.trek.slug}/join-requests/"
        row = self.client.get(base).json()["items"][0]
        response = self.client.post(f"{base}{row['id']}/decide/", {"action": action}, format="json")
        self.authenticate(self.participant)
        self.assertEqual(response.status_code, 200)
        return row

    def _on_trip(self):
        return self.trek.members.filter(user=self.participant).exists()

    def test_code_is_refused_and_says_why(self):
        response = self._code()
        self.assertEqual(response.status_code, 400)
        self.assertIn("removed you", response.json()["message"])
        self.assertFalse(self._on_trip())
        data = self.client.get(f"/api/v1/join-requirements/?code={self.trek.join_code}").json()
        self.assertTrue(data["removed"])
        self.assertFalse(data["request_open"])

    def test_approval_lets_them_back_and_restores_the_code(self):
        self.assertEqual(self._ask(message="Sorry!").status_code, 201)
        self.assertEqual(self._code().status_code, 400)
        self.assertTrue(self._decide("approve")["was_removed"])
        self.assertTrue(self._on_trip())
        # Leaving on their own later is not a removal: the code works again.
        self.client.post(f"/api/v1/treks/{self.trek.slug}/members/leave/", {}, format="json")
        self.assertEqual(self._code().status_code, 201)

    def test_rejection_keeps_the_block(self):
        self._ask()
        self._decide("reject")
        self.assertEqual(self._code().status_code, 400)
        self.assertEqual(self._ask().status_code, 201)

    def test_auto_accept_does_not_bypass_the_host(self):
        Trek.objects.filter(pk=self.trek.pk).update(is_listed=True, auto_accept=True)
        self.assertTrue(self.client.get(f"/api/v1/treks/public/{self.trek.slug}/").json()["removed_me"])
        response = self.client.post("/api/v1/join-requests/", {"trek": self.trek.slug}, format="json")
        self.assertEqual(response.json()["status"], "PENDING")
        self.assertFalse(self._on_trip())

    def test_others_still_join_by_code_and_cannot_request_a_private_trip(self):
        self.authenticate(self.other)
        self.assertEqual(self._ask().status_code, 404)
        self.assertEqual(self._code().status_code, 201)


class GenderPolicyTests(APITestBase):
    """Women-only and men-only trips, public or private."""

    def setUp(self):
        self.authenticate(self.other)

    def _policy(self, policy="FEMALE", **extra):
        Trek.objects.filter(pk=self.trek.pk).update(gender_policy=policy, **extra)

    def _gender(self, gender):
        self.other.profile.gender = gender
        self.other.profile.save()

    def _code(self):
        return self.client.post(f"/api/v1/join/{self.trek.join_code}/", {}, format="json")

    def _ask(self):
        return self.client.post("/api/v1/join-requests/", {"trek": self.trek.slug}, format="json")

    def test_private_trip_by_code(self):
        self._policy(is_listed=False)
        for gender in ("MALE", "OTHER"):
            self._gender(gender)
            response = self._code()
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()["message"], "This trip is women only.")
        self._gender("FEMALE")
        self.assertEqual(self._code().status_code, 201)

    def test_public_trip_by_request_and_auto_accept(self):
        self._policy("MALE", auto_accept=True)
        self._gender("FEMALE")
        self.assertEqual(self._ask().status_code, 400)
        self._gender("MALE")
        self.assertEqual(self._ask().json()["status"], "APPROVED")

    def test_unset_gender_is_asked_for(self):
        self._policy()
        self.assertEqual(self._code().status_code, 400)
        data = self.client.get(f"/api/v1/join-requirements/?code={self.trek.join_code}").json()
        self.assertEqual(data["missing"], ["gender"])
        self.assertFalse(data["gender_blocked"])
        self._gender("MALE")
        data = self.client.get(f"/api/v1/join-requirements/?code={self.trek.join_code}").json()
        self.assertTrue(data["gender_blocked"])

    def test_host_cannot_approve_the_wrong_gender(self):
        self._gender("MALE")
        self.assertEqual(self._ask().status_code, 201)
        self._policy()
        self.authenticate(self.host)
        pk = self.trek.join_requests.get().pk
        url = f"/api/v1/treks/{self.trek.slug}/join-requests/{pk}/decide/"
        self.assertEqual(self.client.post(url, {"action": "approve"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {"action": "reject"}, format="json").status_code, 200)

    def test_host_sets_it_and_existing_members_stay(self):
        self._gender("MALE")
        self.add_member(self.other)
        self.authenticate(self.host)
        url = f"/api/v1/treks/{self.trek.slug}/"
        self.assertEqual(self.client.patch(url, {"gender_policy": "NOPE"}, format="json").status_code, 400)
        data = self.client.patch(url, {"gender_policy": "FEMALE"}, format="json").json()
        self.assertEqual(data["gender_policy"], "FEMALE")
        self.authenticate(self.other)
        self.assertEqual(self.client.get(url).json()["my_role"], "PARTICIPANT")
