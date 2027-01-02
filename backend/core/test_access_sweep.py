"""Access control over every route under /api/v1/.

The routes come from the URL resolver. A route that is in none of the lists
below is treated as private trip data: anonymous callers and outsiders must be
refused, so a new route cannot slip through without somebody deciding.
"""

from unittest import mock

from rest_framework.test import APITestCase

from core.test_helpers import (
    SECRET,
    FakeRedis,
    TempMediaMixin,
    TripWorld,
    api_routes,
    database_snapshot,
)
from treks.services import create_trek

# Open to anyone, on purpose. Adding a line here publishes a route to the world.
PUBLIC_ROUTES = {
    "GET treks/public/",  # browse listed trips
    "GET treks/public/popular/",  # landing page
    "GET treks/public/{slug}/",  # trip preview; 404 unless the trip is listed
    "POST treks/public/{slug}/share/",  # share counter
    "GET treks/public/{slug}/highlights/{highlight_id}/download/",  # only while highlights are public
    "GET treks/{slug}/reviews/",  # reviews of public and finished trips
    "GET hosts/{user_id}/",  # host page
    "POST auth/register/",
    "POST auth/google/",
    "POST auth/logout/",  # the refresh token is the permission
    "POST auth/password/reset/",  # same answer whether the account exists
    "POST auth/password/reset/confirm/",  # the emailed code is the permission
    "GET notifications/public-key/",  # VAPID public key for the browser
    "GET uptime/",  # status page
    "POST feedback/",  # contact form
    "GET site/",  # notices and paused features
    "POST site/visit/",  # visit counter, always 204
    "POST admin/login/",  # admin panel sign-in
}

# Need a login, then act only on the caller's own data.
ACCOUNT_ROUTES = {
    "GET ",  # DRF API root: route names only
    "GET treks/",  # trips I host
    "POST treks/",  # create a trip
    "GET me/treks/",
    "GET me/host-inbox/",  # only trips the caller hosts
    "GET join-requests/",
    "POST join-requests/",
    "POST join/{code}/",  # the code is the permission
    "GET join-requirements/",
    "GET users/me/",
    "PUT users/me/",
    "PATCH users/me/",
    "POST users/me/password/",
    "GET users/me/delete/",
    "POST users/me/delete/",
    "POST users/me/email/verify/send/",
    "POST users/me/email/verify/",
    "PUT users/me/socials/",
    "GET users/me/links/",
    "POST users/me/links/",
    "GET notifications/",
    "POST notifications/",
    "GET notifications/settings/",
    "PATCH notifications/settings/",
    "POST notifications/subscriptions/",
    "DELETE notifications/subscriptions/",
    "GET connections/",
    "GET connections/requests/",
    "GET connections/suggestions/",
    "GET connections/blocked/",
    "GET connections/summary/",
    "GET connections/chats/",
    "DELETE people/{user_id}/block/",  # lifts only the caller's own block
    # Non-members ask the host before joining; each sees only their own.
    "GET treks/{trek_slug}/inquiries/",
    "POST treks/{trek_slug}/inquiries/",
}

# Trip routes an ordinary participant may use. Everything else under a trip is
# for hosts, so a new host route that forgets the check fails here.
PARTICIPANT_ROUTES = {
    "GET treks/{slug}/",
    "GET treks/{slug}/summary/",
    "GET treks/{slug}/reviews/",
    "POST treks/{slug}/reviews/",
    "GET treks/{trek_slug}/members/",
    "GET treks/{trek_slug}/members/{pk}/",
    "POST treks/{trek_slug}/members/leave/",
    "GET treks/{trek_slug}/links/",
    "GET treks/{trek_slug}/links/{pk}/",
    "GET treks/{trek_slug}/announcements/",
    "GET treks/{trek_slug}/announcements/{pk}/",
    "GET treks/{trek_slug}/highlights/",
    "GET treks/{trek_slug}/highlights/{pk}/",
    "GET treks/{trek_slug}/highlights/{pk}/download/",
    "GET treks/{trek_slug}/inquiries/",
    "GET treks/{trek_slug}/inquiries/{pk}/",  # 404 unless it is their own
    "POST treks/{trek_slug}/inquiries/",
    "GET treks/{trek_slug}/itinerary/days/",
    "GET treks/{trek_slug}/itinerary/days/{pk}/",
    "GET treks/{trek_slug}/itinerary/files/",
    "GET treks/{trek_slug}/itinerary/files/{pk}/",
    "GET treks/{trek_slug}/itinerary/files/{pk}/content/",
    "GET treks/{trek_slug}/itinerary/files/{pk}/download/",
    "GET treks/{trek_slug}/checklist/",
    "PATCH treks/{trek_slug}/checklist/{item_pk}/",
    "GET treks/{trek_slug}/general-items/",
    "GET treks/{trek_slug}/general-items/{pk}/",
    "PATCH treks/{trek_slug}/general-items/{pk}/",  # assignee ticks it off
    "GET treks/{trek_slug}/personal-items/",
    "GET treks/{trek_slug}/personal-items/{pk}/",
    "POST treks/{trek_slug}/personal-items/",  # own private items
    "PUT treks/{trek_slug}/personal-items/{pk}/",
    "PATCH treks/{trek_slug}/personal-items/{pk}/",
    "DELETE treks/{trek_slug}/personal-items/{pk}/",
    "GET treks/{trek_slug}/questions/",
    "POST treks/{trek_slug}/questions/",
    "GET treks/{trek_slug}/questions/{pk}/",
    "PUT treks/{trek_slug}/questions/{pk}/",
    "PATCH treks/{trek_slug}/questions/{pk}/",
    "DELETE treks/{trek_slug}/questions/{pk}/",
    "GET treks/{trek_slug}/questions/{question_pk}/replies/",
    "POST treks/{trek_slug}/questions/{question_pk}/replies/",
    "GET treks/{trek_slug}/questions/{question_pk}/replies/{pk}/",
    "PUT treks/{trek_slug}/questions/{question_pk}/replies/{pk}/",
    "PATCH treks/{trek_slug}/questions/{question_pk}/replies/{pk}/",
    "DELETE treks/{trek_slug}/questions/{question_pk}/replies/{pk}/",
    "GET treks/{trek_slug}/expenses/",
    "POST treks/{trek_slug}/expenses/",
    "GET treks/{trek_slug}/expenses/{pk}/",
    "PATCH treks/{trek_slug}/expenses/{pk}/",  # payer only, checked in the view
    "GET treks/{trek_slug}/expenses/balances/",
    "GET treks/{trek_slug}/expenses/stats/",
    "GET treks/{trek_slug}/settlements/",
    "POST treks/{trek_slug}/settlements/",
    "GET treks/{trek_slug}/settlements/{pk}/",
    "DELETE treks/{trek_slug}/settlements/{pk}/",  # own record only
    "GET treks/{trek_slug}/date-options/",
    "POST treks/{trek_slug}/date-options/{pk}/vote/",
    "GET treks/{trek_slug}/polls/",
    "POST treks/{trek_slug}/polls/",
    "GET treks/{trek_slug}/polls/{pk}/",
    "DELETE treks/{trek_slug}/polls/{pk}/",
    "POST treks/{trek_slug}/polls/{pk}/vote/",
    "POST treks/{trek_slug}/polls/{pk}/close/",
    "POST treks/{trek_slug}/polls/{pk}/reopen/",
    "GET treks/{trek_slug}/chat/",
    "GET treks/{trek_slug}/chat/{user_pk}/",
    "POST treks/{trek_slug}/chat/{user_pk}/",
    "POST treks/{trek_slug}/react/",
}

REFUSED = (403, 404)


def _is_trip_route(route) -> bool:
    return route.template.startswith("treks/{")


class AccessSweepTests(TempMediaMixin, APITestCase):
    @classmethod
    def setUpTestData(cls):
        # A private, unlisted trip: nothing about it may be visible outside.
        cls.world = TripWorld(listed=False)

    def setUp(self):
        fake = FakeRedis()
        for target in ("core.throttling.get_redis", "core.uptime.get_redis", "core.redis_util.get_redis"):
            patcher = mock.patch(target, return_value=fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.routes = api_routes()
        self.values = self.world.url_values()

    def call(self, route, data=None, **overrides):
        url = route.url(self.values, **overrides)
        if route.method == "GET":
            return self.client.get(url)
        return getattr(self.client, route.method.lower())(url, data or {}, format="json")

    def private_routes(self):
        return [r for r in self.routes if r.key not in PUBLIC_ROUTES | ACCOUNT_ROUTES]

    def body(self, response) -> str:
        if response.streaming:
            return b"".join(response.streaming_content).decode(errors="replace")
        return response.content.decode(errors="replace")

    def test_resolver_walk_finds_the_api(self):
        keys = {route.key for route in self.routes}
        self.assertGreater(len(keys), 100)
        self.assertIn("GET treks/{trek_slug}/itinerary/files/{pk}/download/", keys)
        self.assertIn("POST treks/{trek_slug}/members/{pk}/hold/", keys)
        self.assertIn("DELETE connections/chats/{user_id}/{message_id}/", keys)

    def test_lists_name_only_routes_that_exist(self):
        keys = {route.key for route in self.routes}
        for name, listed in (
            ("PUBLIC_ROUTES", PUBLIC_ROUTES),
            ("ACCOUNT_ROUTES", ACCOUNT_ROUTES),
            ("PARTICIPANT_ROUTES", PARTICIPANT_ROUTES),
        ):
            with self.subTest(name):
                self.assertEqual(sorted(listed - keys), [], f"{name} has routes that no longer exist")

    def test_anonymous_is_refused_everywhere_but_the_public_list(self):
        before = database_snapshot()
        wrong = []
        for route in self.routes:
            if route.key in PUBLIC_ROUTES:
                continue
            status = self.call(route).status_code
            if status != 401:
                wrong.append(f"{route.key} -> {status}")
        self.assertEqual(wrong, [], "Anonymous callers were not turned away")
        self.assertEqual(database_snapshot(), before)

    def test_public_and_account_routes_show_nothing_of_a_private_trip(self):
        for viewer in (None, self.world.outsider):
            self.client.force_authenticate(user=viewer)
            for route in self.routes:
                if route.method != "GET" or route.key not in PUBLIC_ROUTES | ACCOUNT_ROUTES:
                    continue
                with self.subTest(route=route.key, viewer="outsider" if viewer else "anonymous"):
                    response = self.call(route)
                    if viewer is None and route.key not in PUBLIC_ROUTES:
                        self.assertEqual(response.status_code, 401)
                        continue
                    self.assertLess(response.status_code, 500)
                    self.assertNotIn(SECRET, self.body(response))

    def _refused(self, viewer, skip=()):
        self.client.force_authenticate(user=viewer)
        before = database_snapshot()
        wrong = []
        for route in self.private_routes():
            if route.key in skip:
                continue
            response = self.call(route)
            if response.status_code not in REFUSED:
                wrong.append(f"{route.key} -> {response.status_code}")
        self.assertEqual(wrong, [], "These routes did not refuse the caller")
        self.assertEqual(database_snapshot(), before, "A refused call changed the database")

    def test_outsider_is_refused(self):
        self._refused(self.world.outsider)

    def test_held_member_loses_every_trip_route(self):
        self._refused(
            self.world.held,
            skip={
                "GET treks/{slug}/",  # blanked card, checked below
                "POST treks/{trek_slug}/members/leave/",  # a held member may still leave
            },
        )

    def test_left_member_loses_every_trip_route(self):
        self._refused(
            self.world.left,
            skip={
                "GET treks/{slug}/",  # blanked card, checked below
            },
        )

    def test_held_and_left_get_only_the_blanked_trip_card(self):
        for viewer in (self.world.held, self.world.left):
            self.client.force_authenticate(user=viewer)
            with self.subTest(viewer=viewer.display_name):
                response = self.client.get(f"/api/v1/treks/{self.world.trek.slug}/")
                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertNotIn(SECRET, self.body(response))
                self.assertIsNone(data["join_code"])
                self.assertIsNone(data["join_url"])
                self.assertEqual((data["meeting_point"], data["links"], data["highlights"]), ("", [], []))
                self.assertEqual(set(data["counts"].values()), {0})

    def test_held_and_left_see_none_of_the_trip_through_account_routes(self):
        for viewer in (self.world.held, self.world.left):
            self.client.force_authenticate(user=viewer)
            for route in self.routes:
                if route.method == "GET" and route.key in ACCOUNT_ROUTES:
                    with self.subTest(route=route.key, viewer=viewer.display_name):
                        self.assertNotIn(SECRET, self.body(self.call(route)))

    def test_participant_is_refused_on_host_routes(self):
        self.client.force_authenticate(user=self.world.participant)
        before = database_snapshot()
        wrong = []
        for route in self.private_routes():
            if not _is_trip_route(route) or route.key in PARTICIPANT_ROUTES:
                continue
            status = self.call(route).status_code
            if status not in REFUSED:
                wrong.append(f"{route.key} -> {status}")
        self.assertEqual(wrong, [], "A participant got past a host-only route")
        self.assertEqual(database_snapshot(), before)

    def test_positive_control_host_reaches_the_objects_the_sweep_uses(self):
        """A 403/404 above only means something if the URL points at a real thing."""
        self.client.force_authenticate(user=self.world.host)
        for route in self.private_routes():
            if route.method != "GET" or not _is_trip_route(route):
                continue
            with self.subTest(route=route.key):
                self.assertEqual(self.call(route).status_code, 200)

    def test_host_of_another_trip_cannot_reach_these_objects_through_their_own(self):
        """Swapping in your own slug must not open someone else's objects."""
        other = create_trek(self.world.outsider, {"title": "Outsider trip", "location": "Goa"})
        self.client.force_authenticate(user=self.world.outsider)
        before = database_snapshot()
        wrong = []
        checked = 0
        for route in self.private_routes():
            ids_after_slug = route.template.startswith("treks/{trek_slug}/") and route.template.count("{") > 1
            if not ids_after_slug:
                continue
            checked += 1
            # A valid body, so validation cannot answer before the lookup does.
            response = self.call(route, {"body": "hello"}, trek_slug=other.slug)
            # A list under someone else's parent may answer, but must be empty.
            if response.status_code == 200 and route.method == "GET" and route.template.endswith("/replies/"):
                self.assertEqual(response.json()["items"], [])
                continue
            if response.status_code not in REFUSED:
                wrong.append(f"{route.key} -> {response.status_code}")
        self.assertGreater(checked, 20)
        self.assertEqual(wrong, [], "Objects of one trip were reachable through another")
        self.assertEqual(database_snapshot(), before)
