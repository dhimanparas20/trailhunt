"""Q&A tests: edit rights (PATCH and PUT), hidden questions, host controls."""

from core.test_helpers import APITestBase
from interactions.models import Reaction

from .models import Question, Reply


class QaPermissionTests(APITestBase):
    def setUp(self):
        self.add_member(self.participant)
        self.add_member(self.other)
        self.question = Question.objects.create(trek=self.trek, author=self.participant, body="When?")
        self.reply = Reply.objects.create(question=self.question, author=self.participant, body="Soon")
        self.url = f"/api/v1/treks/{self.trek.slug}/questions/{self.question.pk}/"
        self.reply_url = f"{self.url}replies/{self.reply.pk}/"

    def test_other_member_cannot_edit_by_patch_or_put(self):
        self.authenticate(self.other)
        for method in (self.client.patch, self.client.put):
            for url in (self.url, self.reply_url):
                self.assertEqual(method(url, {"body": "forged"}).status_code, 403)
        self.question.refresh_from_db()
        self.reply.refresh_from_db()
        self.assertEqual((self.question.body, self.reply.body), ("When?", "Soon"))

    def test_author_can_edit_body(self):
        self.authenticate(self.participant)
        self.assertEqual(self.client.patch(self.url, {"body": "When exactly?"}).status_code, 200)

    def test_host_can_hide_and_mark_answer(self):
        self.authenticate(self.host)
        self.assertTrue(self.client.patch(self.url, {"is_hidden": True}).json()["is_hidden"])
        self.assertTrue(self.client.patch(self.reply_url, {"is_answer": True}).json()["is_answer"])

    def test_participant_cannot_use_host_controls(self):
        self.authenticate(self.participant)
        self.assertEqual(self.client.patch(self.url, {"is_hidden": True}).status_code, 403)
        self.assertEqual(self.client.patch(self.reply_url, {"is_answer": True}).status_code, 403)
        created = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/questions/", {"body": "Q", "reply_policy": "HOSTS_ONLY"}
        )
        self.assertEqual(created.json()["reply_policy"], "MEMBERS")

    def test_replies_of_hidden_question_are_hidden(self):
        Question.objects.filter(pk=self.question.pk).update(is_hidden=True)
        self.authenticate(self.other)
        self.assertEqual(self.client.get(f"{self.url}replies/").json()["items"], [])
        self.assertEqual(self.client.post(f"{self.url}replies/", {"body": "x"}).status_code, 404)

    def test_my_reaction_is_marked_mine(self):
        self.authenticate(self.other)
        self.client.post(
            f"/api/v1/treks/{self.trek.slug}/react/",
            {"target": "reply", "id": self.reply.pk, "emoji": Reaction.Emoji.LIKE},
        )
        rows = self.client.get(self.url).json()["replies"][0]["reactions"]
        self.assertTrue(rows[0]["mine"])

    def test_non_numeric_question_id_is_404(self):
        self.authenticate(self.other)
        url = f"/api/v1/treks/{self.trek.slug}/questions/abc/replies/"
        self.assertEqual(self.client.get(url).status_code, 404)
