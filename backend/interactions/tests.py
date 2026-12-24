"""Interactions tests: chat access gates for HELD/LEFT members + reactions."""

from core.test_helpers import APITestBase

from .models import DirectMessage, Reaction


class ReactionEmojiTests(APITestBase):
    def test_smile_and_party_emojis_toggle(self):
        """The FE bar sends SMILE/PARTY — the react endpoint must accept them."""
        self.add_member(self.participant)
        message = DirectMessage.objects.create(
            trek=self.trek, sender=self.host, recipient=self.participant, body="hello"
        )
        self.authenticate(self.participant)
        for emoji in (Reaction.Emoji.SMILE, Reaction.Emoji.PARTY):
            with self.subTest(emoji=emoji):
                response = self.client.post(
                    f"/api/v1/treks/{self.trek.slug}/react/",
                    {"target": "message", "id": message.pk, "emoji": emoji},
                )
                self.assertEqual(response.status_code, 200)
                self.assertTrue(
                    Reaction.objects.filter(
                        user=self.participant, emoji=emoji, object_id=message.pk
                    ).exists()
                )


class ChatAccessTests(APITestBase):
    """HELD and LEFT members keep their row but cannot use chat/reactions."""

    def _gated(self, role: str) -> int:
        self.add_member(self.participant, role=role)
        self.authenticate(self.participant)
        return self.client.get(
            f"/api/v1/treks/{self.trek.slug}/chat/{self.host.pk}/"
        ).status_code

    def test_held_member_cannot_read_chat(self):
        self.assertEqual(self._gated("HELD"), 403)

    def test_left_member_cannot_read_chat(self):
        self.assertEqual(self._gated("LEFT"), 403)

    def test_left_member_cannot_post_chat(self):
        self.add_member(self.participant, role="LEFT")
        self.authenticate(self.participant)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/chat/{self.host.pk}/",
            {"body": "hello?"},
        )
        self.assertEqual(response.status_code, 403)


class PrivateMessageIsolationTests(APITestBase):
    """A message is visible only to its two parties."""

    def setUp(self):
        self.add_member(self.participant)
        self.add_member(self.other)
        self.secret = DirectMessage.objects.create(
            trek=self.trek, sender=self.other, recipient=self.host, body="my private problem"
        )
        self.base = f"/api/v1/treks/{self.trek.slug}"

    def test_cannot_quote_someone_elses_message(self):
        self.authenticate(self.participant)
        response = self.client.post(
            f"{self.base}/chat/{self.host.pk}/", {"body": "hi", "reply_to": self.secret.pk}
        )
        self.assertEqual(response.status_code, 404)

    def test_can_quote_own_thread(self):
        self.authenticate(self.other)
        response = self.client.post(
            f"{self.base}/chat/{self.host.pk}/", {"body": "hi", "reply_to": self.secret.pk}
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["reply_preview"]["body"], "my private problem")

    def test_cannot_react_to_someone_elses_message(self):
        self.authenticate(self.participant)
        response = self.client.post(
            f"{self.base}/react/", {"target": "message", "id": self.secret.pk, "emoji": "LIKE"}
        )
        self.assertEqual(response.status_code, 404)

    def test_unsent_text_is_gone_from_previews(self):
        DirectMessage.objects.create(
            trek=self.trek, sender=self.host, recipient=self.other, body="ok", reply_to=self.secret
        )
        self.authenticate(self.other)
        self.client.post(f"{self.base}/chat/0/", {"unsend": True, "id": self.secret.pk})
        thread = self.client.get(f"{self.base}/chat/{self.host.pk}/")
        self.assertNotIn("private problem", str(thread.json()))
        DirectMessage.objects.exclude(pk=self.secret.pk).delete()
        self.assertNotIn("private problem", str(self.client.get(f"{self.base}/chat/").json()))

    def test_bad_ids_are_400(self):
        self.authenticate(self.other)
        for payload in ({"unsend": True, "id": "x"}, {"body": "hi", "reply_to": "x"}):
            response = self.client.post(f"{self.base}/chat/{self.host.pk}/", payload)
            self.assertEqual(response.status_code, 400)


class ThreadTests(APITestBase):
    def test_long_thread_shows_latest_messages(self):
        self.add_member(self.participant)
        DirectMessage.objects.bulk_create(
            DirectMessage(trek=self.trek, sender=self.host, recipient=self.participant, body=f"m{i}")
            for i in range(205)
        )
        self.authenticate(self.participant)
        items = self.client.get(f"/api/v1/treks/{self.trek.slug}/chat/{self.host.pk}/").json()["items"]
        self.assertEqual(len(items), 200)
        self.assertEqual(items[-1]["body"], "m204")

    def test_goodbye_message_reaches_the_hosts_inbox(self):
        self.add_member(self.participant)
        self.authenticate(self.participant)
        self.client.post(f"/api/v1/treks/{self.trek.slug}/members/leave/", {"reason": "sick"})
        self.authenticate(self.host)
        rows = self.client.get(f"/api/v1/treks/{self.trek.slug}/chat/").json()["items"]
        self.assertEqual([row["user"]["user_id"] for row in rows], [self.participant.pk])
        self.assertEqual(rows[0]["unread"], 1)

    def test_expired_poll_is_not_counted_open(self):
        from datetime import timedelta

        from django.utils import timezone

        from .models import Poll

        Poll.objects.create(
            trek=self.trek, created_by=self.host, question="?",
            closes_at=timezone.now() - timedelta(minutes=1),
        )
        self.authenticate(self.host)
        data = self.client.get(f"/api/v1/treks/{self.trek.slug}/summary/").json()
        self.assertEqual(data["open_polls"], 0)
        self.assertIsNone(data["newest_poll_at"])


class ChatPartnerTests(APITestBase):
    """Whoever opens the chat tab can always reach the hosts."""

    def _partners(self, user):
        self.authenticate(user)
        rows = self.client.get(f"/api/v1/treks/{self.trek.slug}/chat/").json()["items"]
        return [(row["user"]["user_id"], row["is_host"]) for row in rows]

    def test_super_admin_who_joined_sees_the_host(self):
        self.participant.is_superuser = True
        self.participant.save()
        self.add_member(self.participant)
        self.add_member(self.other)
        self.assertEqual(self._partners(self.participant), [(self.host.pk, True), (self.other.pk, False)])

    def test_co_hosts_see_each_other_and_participants(self):
        self.add_member(self.other, role="HOST")
        self.add_member(self.participant)
        self.assertEqual(self._partners(self.host), [(self.other.pk, True), (self.participant.pk, False)])

    def test_participants_see_only_hosts(self):
        self.add_member(self.participant)
        self.add_member(self.other)
        self.assertEqual(self._partners(self.participant), [(self.host.pk, True)])


class PollSettingsTests(APITestBase):
    """Who can start polls, and what the public page shows of polls and people."""

    def setUp(self):
        self.add_member(self.participant)

    def _create(self, user):
        self.authenticate(user)
        payload = {"question": "Dinner?", "options": ["Dal", "Momos"]}
        return self.client.post(f"/api/v1/treks/{self.trek.slug}/polls/", payload, format="json")

    def _set(self, **flags):
        self.authenticate(self.host)
        response = self.client.patch(f"/api/v1/treks/{self.trek.slug}/", flags, format="json")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def _public(self):
        self.client.force_authenticate(user=None)
        return self.client.get(f"/api/v1/treks/public/{self.trek.slug}/").json()

    def test_host_can_keep_polls_to_hosts(self):
        old = self._create(self.participant)
        self.assertEqual(old.status_code, 201)
        self.assertFalse(self._set(allow_member_polls=False)["allow_member_polls"])
        self.assertEqual(self._create(self.participant).status_code, 400)
        self.assertEqual(self._create(self.host).status_code, 201)
        # The poll made earlier still works and still belongs to its creator.
        base = f"/api/v1/treks/{self.trek.slug}/polls/{old.json()['id']}/"
        self.authenticate(self.participant)
        option = old.json()["options"][0]["id"]
        self.assertEqual(self.client.post(f"{base}vote/", {"option_ids": [option]}, format="json").status_code, 200)
        self.assertEqual(self.client.post(f"{base}close/").status_code, 200)

    def test_polls_and_members_are_hidden_until_the_host_shows_them(self):
        poll = self._create(self.participant).json()
        self.client.post(
            f"/api/v1/treks/{self.trek.slug}/polls/{poll['id']}/vote/",
            {"option_ids": [poll["options"][0]["id"]]}, format="json",
        )
        data = self._public()
        self.assertEqual((data["polls"], data["members"]), ([], []))
        self.add_member(self.other, role="HELD")
        self._set(show_polls=True, show_members=True)
        data = self._public()
        self.assertEqual([option["votes"] for option in data["polls"][0]["options"]], [1, 0])
        self.assertEqual(set(data["polls"][0]), {"id", "question", "closed", "options"})
        self.assertEqual([person["is_host"] for person in data["members"]], [True, False])
        self.assertEqual(set(data["members"][0]), {"display_name", "avatar_url", "gender", "is_host"})
