"""Nobody's contact, birth date or medical data reaches anyone else.

Every person carries recognisable values (``pii_for``); every GET route under
/api/v1/ is called by every kind of viewer and the responses are searched.
"""

from unittest import mock

from rest_framework.test import APITestCase

from connections.models import Connection
from core.test_helpers import FakeRedis, TempMediaMixin, TripWorld, api_routes, pii_for
from treks.models import JoinRequest, TrekMember
from users.models import ProfileLink

PEOPLE = ("host", "participant", "buddy", "held", "left", "outsider", "applicant")

# What a host sees once someone has agreed to share safety details.
HEALTH_FIELDS = (
    "allergies",
    "medications",
    "medical_notes",
    "blood_group",
    "phone",
    "emergency_contact",
)


class _World(TempMediaMixin, APITestCase):
    @classmethod
    def setUpTestData(cls):
        # Listed with every section public: the widest the API ever opens.
        cls.world = TripWorld(listed=True)

    def setUp(self):
        fake = FakeRedis()
        for target in ("core.throttling.get_redis", "core.uptime.get_redis", "core.redis_util.get_redis"):
            patcher = mock.patch(target, return_value=fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def get(self, viewer: str | None, url: str):
        self.client.force_authenticate(user=getattr(self.world, viewer) if viewer else None)
        response = self.client.get(url)
        if response.streaming:
            return response, b"".join(response.streaming_content).decode(errors="replace")
        return response, response.content.decode(errors="replace")


class NoPrivateDataInAnyResponseTests(_World):
    def _leaks(self, viewer: str | None, route, overrides: dict) -> tuple[list[str], int]:
        url = route.url(self.world.url_values(), **overrides)
        response, body = self.get(viewer, url)
        self.assertLess(response.status_code, 500, f"{route.key} as {viewer}")
        found = []
        for owner in PEOPLE:
            if owner == viewer:
                continue
            for field, value in pii_for(owner).items():
                # The one allowed case: a host reading consented safety details.
                allowed = (
                    viewer == "host"
                    and owner == "participant"
                    and route.template == "treks/{trek_slug}/members/{pk}/health/"
                    and field in HEALTH_FIELDS
                )
                if value in body and not allowed:
                    found.append(f"{route.key} shows {owner}'s {field} to {viewer or 'anonymous'}")
        return found, response.status_code

    def test_every_get_route_as_every_viewer(self):
        leaks, answered = [], 0
        for route in api_routes():
            if route.method != "GET":
                continue
            # Routes that name a person are tried against several people.
            targets = [{}]
            if "{user_id}" in route.template:
                targets = [{"user_id": getattr(self.world, name).pk} for name in PEOPLE]
            elif route.template.startswith("treks/{trek_slug}/members/{pk}"):
                targets = [{"pk": getattr(self.world, name).pk} for name in PEOPLE]
            elif "{user_pk}" in route.template:
                targets = [{"user_pk": getattr(self.world, name).pk} for name in ("host", "buddy")]
            for viewer in (None, *PEOPLE):
                for overrides in targets:
                    found, status = self._leaks(viewer, route, overrides)
                    leaks += found
                    answered += status == 200
        self.assertEqual(sorted(set(leaks)), [])
        # Guard against a crawl that only ever met refusals.
        self.assertGreater(answered, 200)

    def test_owner_sees_their_own_values_so_the_search_can_find_them(self):
        response, body = self.get("buddy", "/api/v1/users/me/")
        self.assertEqual(response.status_code, 200)
        for field, value in pii_for("buddy").items():
            with self.subTest(field):
                self.assertIn(value, body)

    def test_named_surfaces_answer_and_stay_clean(self):
        """The four places the rules are about really are returning people."""
        slug = self.world.trek.slug
        for viewer, url, name in (
            ("participant", f"/api/v1/treks/{slug}/members/", "Person buddy"),
            ("participant", f"/api/v1/people/{self.world.buddy.pk}/", "Person buddy"),
            (None, f"/api/v1/treks/public/{slug}/", "Person buddy"),
            (None, f"/api/v1/hosts/{self.world.host.pk}/", "Person host"),
        ):
            with self.subTest(url=url):
                response, body = self.get(viewer, url)
                self.assertEqual(response.status_code, 200)
                self.assertIn(name, body)
                self.assertNotIn("zzmail-", body)
                self.assertNotIn("ZZ", body.replace(slug, ""))
                self.assertNotIn("1987-03-", body)

    def test_public_member_list_has_no_ids(self):
        response, _ = self.get(None, f"/api/v1/treks/public/{self.world.trek.slug}/")
        members = response.json()["members"]
        self.assertTrue(members)
        for person in members:
            self.assertEqual(set(person), {"display_name", "avatar_url", "gender", "is_host"})


class HealthDetailsConsentTests(_World):
    def url(self, name="participant"):
        return f"/api/v1/treks/{self.world.trek.slug}/members/{getattr(self.world, name).pk}/health/"

    def test_host_sees_exactly_the_consented_details(self):
        response, body = self.get("host", self.url())
        self.assertEqual(response.status_code, 200)
        data = response.json()
        for field in HEALTH_FIELDS:
            self.assertEqual(data[field], pii_for("participant")[field], field)
        self.assertNotIn("zzmail-", body)
        self.assertNotIn(pii_for("participant")["date_of_birth"], body)

    def test_nobody_but_a_host_may_ask(self):
        for viewer, status in ((None, 401), ("buddy", 403), ("participant", 403), ("outsider", 403), ("held", 403)):
            with self.subTest(viewer=viewer):
                self.assertEqual(self.get(viewer, self.url())[0].status_code, status)

    def test_without_consent_the_host_gets_nothing(self):
        response, body = self.get("host", self.url("buddy"))
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("ZZ", body)

    def test_personal_only_consent_leaves_medical_fields_out(self):
        JoinRequest.objects.create(
            trek=self.world.trek, user=self.world.buddy, status="APPROVED", share_personal_info=True
        )
        response, body = self.get("host", self.url("buddy"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["consented"])
        for field in HEALTH_FIELDS:
            self.assertNotIn(field, response.json())
        self.assertNotIn("ZZ", body)

    def test_consent_on_a_request_that_was_not_approved_does_not_count(self):
        for status in ("PENDING", "REJECTED", "WITHDRAWN"):
            with self.subTest(status):
                JoinRequest.objects.filter(user=self.world.buddy).delete()
                JoinRequest.objects.create(
                    trek=self.world.trek, user=self.world.buddy, status=status, share_health_info=True
                )
                self.assertEqual(self.get("host", self.url("buddy"))[0].status_code, 403)

    def test_a_member_who_left_is_no_longer_shared(self):
        TrekMember.objects.filter(trek=self.world.trek, user=self.world.participant).update(role="LEFT")
        response, body = self.get("host", self.url())
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("ZZ", body)


class ContactLinkTests(_World):
    """Phone, WhatsApp and email links: connections and hosts only."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for kind in ("PHONE", "WHATSAPP", "EMAIL"):
            ProfileLink.objects.create(user=cls.world.buddy, kind=kind, value=f"CONTACT-{kind}")

    def people(self, viewer):
        response, body = self.get(viewer, f"/api/v1/people/{self.world.buddy.pk}/")
        self.assertEqual(response.status_code, 200)
        return body

    def connect(self, status):
        Connection.objects.create(
            requester=self.world.participant,
            receiver=self.world.buddy,
            status=status,
            requested_at="2026-01-01T00:00:00Z",
            responded_at="2026-01-02T00:00:00Z" if status != "PENDING" else None,
        )

    def test_trip_mate_who_is_not_connected_does_not_see_them(self):
        self.assertNotIn("CONTACT-", self.people("participant"))

    def test_pending_or_declined_request_does_not_unlock_them(self):
        for status in ("PENDING", "REJECTED"):
            with self.subTest(status):
                Connection.objects.all().delete()
                self.connect(status)
                self.assertNotIn("CONTACT-", self.people("participant"))

    def test_accepted_connection_sees_them(self):
        self.connect("ACCEPTED")
        body = self.people("participant")
        for kind in ("PHONE", "WHATSAPP", "EMAIL"):
            self.assertIn(f"CONTACT-{kind}", body)

    def test_stranger_cannot_open_the_profile(self):
        for viewer, status in ((None, 401), ("outsider", 404)):
            with self.subTest(viewer=viewer):
                response, body = self.get(viewer, f"/api/v1/people/{self.world.buddy.pk}/")
                self.assertEqual(response.status_code, status)
                self.assertNotIn("CONTACT-", body)


class MembersOnlyContentStaysPrivateTests(_World):
    def test_public_preview_never_has_private_items_or_private_links(self):
        response, body = self.get(None, f"/api/v1/treks/public/{self.world.trek.slug}/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("private pills", body)
        self.assertNotIn("SECRETMARK group", body)
        for hidden in ("inquiry", "request", "trip message", "private chat", "question", "fuel", "paid"):
            self.assertNotIn(f"SECRETMARK {hidden}", body)

    def test_private_packing_item_is_hidden_from_hosts_and_trip_mates(self):
        slug = self.world.trek.slug
        urls = (f"/api/v1/treks/{slug}/personal-items/", f"/api/v1/treks/{slug}/checklist/")
        for viewer in ("host", "participant"):
            for url in urls:
                with self.subTest(viewer=viewer, url=url):
                    self.assertNotIn("private pills", self.get(viewer, url)[1])
        self.assertIn("private pills", self.get("buddy", urls[0])[1])
