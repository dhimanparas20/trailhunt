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
