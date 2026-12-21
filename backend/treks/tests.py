"""Treks tests: public browse, create/organize, join codes, join requests."""

from core.test_helpers import APITestBase, make_user

from .models import JoinRequest, Trek, TrekMember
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
