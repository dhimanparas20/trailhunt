"""Connections: who sees whom, requests, blocks, chat, trip announcements."""

from datetime import date, timedelta
from unittest import mock

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.test_helpers import APITestBase, make_user
from notifications.models import Notification, NotificationPreference
from treks.models import JoinRequest, Trek, TrekMember
from treks.services import create_trek
from users.models import ProfileLink

from .models import Block, ChatMessage, Connection


def set_age(user, years):
    user.profile.date_of_birth = date(timezone.localdate().year - years, 1, 1).isoformat()
    user.profile.save()


class ConnectionsBase(APITestBase):
    """host and participant share a trip; ``other`` is a stranger."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.mate = make_user("mate@example.com")
        for user in (cls.host, cls.participant, cls.other, cls.mate):
            set_age(user, 30)
        cls.add_member(cls.participant)
        cls.add_member(cls.mate)

    def setUp(self):
        patcher = mock.patch("connections.services.notify")
        self.notify = patcher.start()
        self.addCleanup(patcher.stop)

    def _events(self):
        return [(call.args[1], [user.pk for user in call.args[0]]) for call in self.notify.call_args_list]

    def connect(self, a, b, status=Connection.Status.ACCEPTED, **extra):
        now = timezone.now()
        return Connection.objects.create(
            requester=a, receiver=b, status=status, requested_at=now, responded_at=now, **extra
        )

    def ask(self, sender, target, **data):
        self.authenticate(sender)
        return self.client.post(f"/api/v1/people/{target.pk}/connect/", data)

    def respond(self, user, other, accept):
        self.authenticate(user)
        return self.client.post(f"/api/v1/people/{other.pk}/respond/", {"accept": accept})

    def person(self, viewer, target):
        self.authenticate(viewer)
        return self.client.get(f"/api/v1/people/{target.pk}/")


class ProfileVisibilityTests(ConnectionsBase):
    def test_signed_out_and_strangers_get_nothing(self):
        self.assertEqual(self.client.get(f"/api/v1/people/{self.participant.pk}/").status_code, 401)
        self.assertEqual(self.person(self.other, self.participant).status_code, 404)

    def test_trip_mates_see_each_other(self):
        data = self.person(self.participant, self.mate).json()
        self.assertEqual(data["age"], 30)
        self.assertEqual(data["connection"]["status"], "none")
        self.assertEqual([trek["slug"] for trek in data["common_treks"]], [self.trek.slug])
        for secret in ("email", "phone", "date_of_birth", "emergency_contact", "medical_notes"):
            self.assertNotIn(secret, data)

    def test_departed_and_held_members_lose_sight(self):
        for role in (TrekMember.Role.LEFT, TrekMember.Role.HELD):
            with self.subTest(role):
                TrekMember.objects.filter(user=self.participant).update(role=role)
                self.assertEqual(self.person(self.participant, self.mate).status_code, 404)

    def test_host_sees_people_asking_to_join(self):
        JoinRequest.objects.create(trek=self.trek, user=self.other)
        self.assertEqual(self.person(self.host, self.other).status_code, 200)
        self.assertEqual(self.person(self.mate, self.other).status_code, 404)

    def test_host_sees_the_members_they_put_on_hold(self):
        TrekMember.objects.filter(user=self.mate).update(role=TrekMember.Role.HELD)
        self.assertEqual(self.person(self.host, self.mate).status_code, 200)
        TrekMember.objects.filter(user=self.mate).update(role=TrekMember.Role.LEFT)
        self.assertEqual(self.person(self.host, self.mate).status_code, 404)

    def test_age_is_hidden_on_request_and_for_minors(self):
        self.mate.profile.show_age = False
        self.mate.profile.save()
        self.assertIsNone(self.person(self.participant, self.mate).json()["age"])
        self.assertEqual(self.person(self.mate, self.mate).json()["age"], 30)
        self.mate.profile.show_age = True
        set_age(self.mate, 15)
        self.assertIsNone(self.person(self.participant, self.mate).json()["age"])

    def test_contact_links_wait_for_a_connection(self):
        ProfileLink.objects.create(user=self.mate, kind="INSTAGRAM", value="mate")
        ProfileLink.objects.create(user=self.mate, kind="PHONE", value="123")

        def kinds():
            return [link["kind"] for link in self.person(self.participant, self.mate).json()["links"]]

        self.assertEqual(kinds(), ["INSTAGRAM"])
        self.connect(self.participant, self.mate)
        self.assertEqual(kinds(), ["INSTAGRAM", "PHONE"])

    def test_mutual_connections(self):
        self.connect(self.participant, self.host)
        self.connect(self.host, self.mate)
        mutual = self.person(self.participant, self.mate).json()["mutual"]
        self.assertEqual((mutual["total"], mutual["people"][0]["user_id"]), (1, self.host.pk))

    def test_member_list_carries_identity_and_state(self):
        self.mate.profile.gender = "FEMALE"
        self.mate.profile.save()
        self.ask(self.participant, self.mate)
        rows = self.client.get(f"/api/v1/treks/{self.trek.slug}/members/").json()["items"]
        rows = {row["user_id"]: row for row in rows}
        self.assertEqual(rows[self.mate.pk]["gender"], "FEMALE")
        self.assertEqual(rows[self.mate.pk]["connection"]["status"], "sent")
        self.assertEqual(rows[self.participant.pk]["connection"]["status"], "self")
        self.assertTrue(rows[self.host.pk]["is_creator"])
        self.assertFalse(rows[self.mate.pk]["is_creator"])


class RequestFlowTests(ConnectionsBase):
    def test_request_accept(self):
        response = self.ask(self.participant, self.mate, message=" Loved the hike ")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["connection"]["status"], "sent")
        self.assertEqual(self._events(), [("connection_request", [self.mate.pk])])

        # A second tap changes nothing and stays quiet.
        self.ask(self.participant, self.mate)
        self.assertEqual(len(self._events()), 1)

        self.authenticate(self.mate)
        item = self.client.get("/api/v1/connections/requests/").json()["items"][0]
        self.assertEqual((item["user"]["user_id"], item["message"]), (self.participant.pk, "Loved the hike"))
        self.assertEqual(self.client.get("/api/v1/connections/summary/").json()["requests"], 1)

        self.assertEqual(self.respond(self.mate, self.participant, True).json()["connection"]["status"], "connected")
        self.assertEqual(self._events()[-1], ("connection_accepted", [self.participant.pk]))
        for user, friend in ((self.mate, self.participant), (self.participant, self.mate)):
            self.authenticate(user)
            items = self.client.get("/api/v1/connections/").json()["items"]
            self.assertEqual([row["user_id"] for row in items], [friend.pk])

    def test_only_the_receiver_answers(self):
        self.ask(self.participant, self.mate)
        self.assertEqual(self.respond(self.participant, self.mate, True).status_code, 400)
        self.assertEqual(self.respond(self.host, self.participant, True).status_code, 400)
        self.assertEqual(Connection.objects.get().status, Connection.Status.PENDING)

    def test_decline_then_cooldown(self):
        self.ask(self.participant, self.mate)
        self.respond(self.mate, self.participant, False)
        self.assertEqual(self._events()[-1], ("connection_rejected", [self.participant.pk]))
        self.assertEqual(self.person(self.participant, self.mate).json()["connection"]["status"], "declined")
        self.assertEqual(self.ask(self.participant, self.mate).status_code, 400)
        # A decline cannot be erased to skip the wait.
        self.assertEqual(self.client.delete(f"/api/v1/people/{self.mate.pk}/connect/").status_code, 400)
        for user, mine in ((self.participant, True), (self.mate, False)):
            self.authenticate(user)
            items = self.client.get("/api/v1/connections/requests/?box=declined").json()["items"]
            self.assertEqual([row["sent_by_me"] for row in items], [mine])

        # The person who declined may reach out any time.
        self.assertEqual(self.ask(self.mate, self.participant).status_code, 201)
        self.assertEqual(self.person(self.participant, self.mate).json()["connection"]["status"], "received")

    def test_can_ask_again_after_the_cooldown(self):
        row = self.connect(self.participant, self.mate, Connection.Status.REJECTED)
        Connection.objects.filter(pk=row.pk).update(responded_at=timezone.now() - timedelta(days=31))
        self.assertEqual(self.person(self.participant, self.mate).json()["connection"]["status"], "none")
        self.assertEqual(self.ask(self.participant, self.mate).status_code, 201)

    def test_crossing_requests_connect(self):
        self.ask(self.participant, self.mate)
        self.assertEqual(self.ask(self.mate, self.participant).json()["connection"]["status"], "connected")

    def test_withdraw_and_disconnect(self):
        self.ask(self.participant, self.mate)
        # The receiver answers a request, they cannot withdraw it.
        self.authenticate(self.mate)
        self.assertEqual(self.client.delete(f"/api/v1/people/{self.participant.pk}/connect/").status_code, 400)
        self.authenticate(self.participant)
        self.assertEqual(self.client.delete(f"/api/v1/people/{self.mate.pk}/connect/").status_code, 200)
        self.connect(self.participant, self.mate)
        self.assertEqual(self.client.delete(f"/api/v1/people/{self.mate.pk}/connect/").status_code, 200)
        self.assertFalse(Connection.objects.exists())

    def test_strangers_and_self_cannot_be_asked(self):
        self.assertEqual(self.ask(self.other, self.participant).status_code, 404)
        self.assertEqual(self.ask(self.participant, self.participant).status_code, 400)

    def test_adults_only(self):
        self.participant.profile.date_of_birth = ""
        self.participant.profile.save()
        response = self.ask(self.participant, self.mate)
        self.assertEqual(response.status_code, 400)
        self.assertIn("date_of_birth", response.json()["errors"])
        # Without a birth date you can be asked, but not accept.
        self.assertEqual(self.ask(self.mate, self.participant).status_code, 201)
        self.assertEqual(self.respond(self.participant, self.mate, True).status_code, 400)
        self.assertEqual(self.respond(self.participant, self.mate, False).status_code, 200)

        set_age(self.host, 16)
        self.assertEqual(self.ask(self.mate, self.host).status_code, 400)
        self.assertEqual(self.ask(self.host, self.mate).status_code, 400)
        self.assertEqual(self.person(self.mate, self.host).json()["connection"]["status"], "unavailable")

    def test_one_row_per_pair_in_the_database(self):
        self.connect(self.participant, self.mate)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.connect(self.mate, self.participant)

    def test_search_suggestions_and_bad_box(self):
        self.connect(self.participant, self.mate)
        self.authenticate(self.participant)
        self.assertEqual(self.client.get("/api/v1/connections/?q=zzz").json()["total"], 0)
        suggested = self.client.get("/api/v1/connections/suggestions/").json()["items"]
        self.assertEqual([(row["user_id"], row["shared_trips"]) for row in suggested], [(self.host.pk, 1)])
        self.assertEqual(self.client.get("/api/v1/connections/requests/?box=x").status_code, 400)


class BlockTests(ConnectionsBase):
    def test_block_hides_both_ways_and_unblock_restores(self):
        self.connect(self.participant, self.mate)
        ChatMessage.objects.create(sender=self.participant, recipient=self.mate, body="hi")
        self.authenticate(self.mate)
        self.assertEqual(self.client.post(f"/api/v1/people/{self.participant.pk}/block/").status_code, 204)
        self.assertFalse(Connection.objects.exists())

        for viewer, target in ((self.participant, self.mate), (self.mate, self.participant)):
            self.assertEqual(self.person(viewer, target).status_code, 404)
            self.assertEqual(self.ask(viewer, target).status_code, 404)
            self.assertEqual(self.client.get(f"/api/v1/connections/chats/{target.pk}/").status_code, 404)
            self.assertEqual(self.client.get("/api/v1/connections/chats/").json()["total"], 0)
            self.assertEqual(self.client.get("/api/v1/connections/summary/").json()["unread_messages"], 0)
            rows = self.client.get(f"/api/v1/treks/{self.trek.slug}/members/").json()["items"]
            state = next(row["connection"]["status"] for row in rows if row["user_id"] == target.pk)
            self.assertEqual(state, "unavailable")

        self.authenticate(self.mate)
        blocked = self.client.get("/api/v1/connections/blocked/").json()["items"]
        self.assertEqual([row["user_id"] for row in blocked], [self.participant.pk])
        # Only the blocker can lift it.
        self.authenticate(self.participant)
        self.client.delete(f"/api/v1/people/{self.mate.pk}/block/")
        self.assertTrue(Block.objects.exists())
        self.authenticate(self.mate)
        self.client.delete(f"/api/v1/people/{self.participant.pk}/block/")
        self.assertEqual(self.person(self.participant, self.mate).status_code, 200)


class ChatTests(ConnectionsBase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch("connections.views.notify")
        self.chat_notify = patcher.start()
        self.addCleanup(patcher.stop)

    def url(self, user):
        return f"/api/v1/connections/chats/{user.pk}/"

    def send(self, sender, target, body="hello", **extra):
        self.authenticate(sender)
        return self.client.post(self.url(target), {"body": body, **extra})

    def test_only_connections_can_chat(self):
        self.assertEqual(self.send(self.participant, self.mate).status_code, 404)
        self.connect(self.participant, self.mate, Connection.Status.PENDING)
        self.assertEqual(self.send(self.participant, self.mate).status_code, 404)

    def test_conversation(self):
        self.connect(self.participant, self.mate)
        first = self.send(self.participant, self.mate, "first").json()
        self.assertEqual(self.chat_notify.call_args.args[1], "connection_message")
        self.send(self.participant, self.mate, "second")

        self.authenticate(self.mate)
        self.assertEqual(self.client.get("/api/v1/connections/summary/").json()["unread_messages"], 2)
        chat = self.client.get("/api/v1/connections/chats/").json()["items"][0]
        self.assertEqual((chat["unread"], chat["last_message"], chat["last_mine"]), (2, "second", False))
        thread = self.client.get(self.url(self.participant)).json()
        self.assertEqual([row["body"] for row in thread["items"]], ["first", "second"])
        self.assertTrue(thread["can_send"])
        self.assertEqual(self.client.get("/api/v1/connections/summary/").json()["unread_messages"], 0)
        self.assertTrue(self.client.get(self.url(self.participant) + "?limit=1").json()["has_more"])

        reply = self.send(self.mate, self.participant, "yes", reply_to=first["id"]).json()
        self.assertEqual(reply["reply_to"]["body"], "first")
        self.authenticate(self.participant)
        self.assertTrue(self.client.get(self.url(self.mate)).json()["items"][0]["read"])

    def test_unsend_blanks_the_message_and_quotes_of_it(self):
        self.connect(self.participant, self.mate)
        message = self.send(self.participant, self.mate, "oops").json()
        self.send(self.mate, self.participant, "what?", reply_to=message["id"])
        path = f"{self.url(self.mate)}{message['id']}/"
        self.assertEqual(self.client.delete(path).status_code, 404)  # not the sender
        self.authenticate(self.participant)
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertNotIn("oops", str(self.client.get(self.url(self.mate)).json()))

    def test_quotes_stay_inside_the_thread(self):
        self.connect(self.participant, self.mate)
        secret = ChatMessage.objects.create(sender=self.host, recipient=self.mate, body="secret")
        self.assertEqual(self.send(self.participant, self.mate, "x", reply_to=secret.pk).status_code, 404)

    def test_history_survives_a_disconnect_but_is_read_only(self):
        row = self.connect(self.participant, self.mate)
        self.send(self.participant, self.mate)
        row.delete()
        self.assertFalse(self.client.get(self.url(self.mate)).json()["can_send"])
        self.assertEqual(self.send(self.participant, self.mate).status_code, 403)

    def test_empty_and_long_messages_rejected(self):
        self.connect(self.participant, self.mate)
        for body in ("   ", "x" * 2001):
            self.assertEqual(self.send(self.participant, self.mate, body).status_code, 400)


class TripAnnouncementTests(ConnectionsBase):
    def setUp(self):
        super().setUp()
        self.connect(self.host, self.other)
        self.connect(self.mate, self.host)

    def _new_trip_events(self):
        return [event for event in self._events() if event[0] == "connection_new_trip"]

    def _create(self, **data):
        self.authenticate(self.host)
        return self.client.post("/api/v1/treks/", {"title": "New", **data}).json()["slug"]

    def test_listed_trip_reaches_connections_once(self):
        slug = self._create(status="PLANNING", is_listed=True)
        self.assertEqual(self._new_trip_events()[0][0], "connection_new_trip")
        self.assertCountEqual(self._new_trip_events()[0][1], [self.other.pk, self.mate.pk])
        for listed in (False, True):
            self.client.patch(f"/api/v1/treks/{slug}/", {"is_listed": listed})
        self.assertEqual(len(self._new_trip_events()), 1)

    def test_drafts_announce_when_published(self):
        slug = self._create(status="DRAFT", is_listed=True)
        private = self._create(status="PLANNING", is_listed=False)
        self.assertEqual(self._new_trip_events(), [])
        self.client.patch(f"/api/v1/treks/{private}/", {"title": "Still private"})
        self.assertEqual(self._new_trip_events(), [])
        self.client.patch(f"/api/v1/treks/{slug}/", {"status": "PLANNING"})
        self.assertEqual(len(self._new_trip_events()), 1)

    def test_editing_an_old_public_trip_stays_quiet(self):
        old = create_trek(self.host, {"title": "Old", "status": Trek.Status.PLANNING, "is_listed": True})
        self.authenticate(self.host)
        self.client.patch(f"/api/v1/treks/{old.slug}/", {"title": "Old one"})
        self.assertEqual(self._new_trip_events(), [])


class ActivityTests(ConnectionsBase):
    def _row(self, event, user=None):
        return Notification.objects.create(user=user or self.mate, event=event, title=event, body="", url="/")

    def test_feed_skips_chats_muted_events_and_other_people(self):
        self._row("connection_request")
        self._row("new_poll")
        self._row("announcement")
        self._row("connection_message")
        self._row("connection_accepted", self.host)
        NotificationPreference.objects.create(user=self.mate, event="announcement", enabled=False)
        self.authenticate(self.mate)
        feed = self.client.get("/api/v1/notifications/").json()
        self.assertEqual([row["event"] for row in feed["items"]], ["new_poll", "connection_request"])
        self.assertFalse(feed["items"][0]["read"])
        self.assertEqual(self.client.get("/api/v1/connections/summary/").json()["unread_activity"], 1)
        self.client.post("/api/v1/notifications/")
        self.assertEqual(self.client.get("/api/v1/connections/summary/").json()["unread_activity"], 0)
        self.assertTrue(Notification.objects.filter(user=self.host, read_at=None).exists())

    def test_settings_offer_the_connection_group(self):
        self.authenticate(self.mate)
        settings = self.client.get("/api/v1/notifications/settings/").json()
        self.assertIn("connection_new_trip", settings["groups"]["connection"])
        for group in settings["groups"].values():
            for event in group:
                self.assertTrue(settings["labels"][event])
