"""Interactions tests: chat access gates for HELD/LEFT members."""

from core.test_helpers import APITestBase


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
