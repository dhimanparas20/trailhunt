"""Chat, polls and Q&A cost the same number of queries however busy the trip is."""

from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.test_helpers import APITestBase, make_user
from qa.models import Question, Reply

from .models import DirectMessage, Poll, PollOption, PollVote, Reaction


class QueryCountTests(APITestBase):
    def setUp(self):
        self.add_member(self.participant)
        self.base = f"/api/v1/treks/{self.trek.slug}"

    def cost(self, path):
        ContentType.objects.get_for_model(DirectMessage), ContentType.objects.get_for_model(Reply)
        with CaptureQueriesContext(connection, ) as queries:
            response = self.client.get(f"{self.base}/{path}")
        self.assertEqual(response.status_code, 200)
        return len(queries), response.json()

    def assert_flat(self, path, add):
        add()
        few, _ = self.cost(path)
        for _ in range(4):
            add()
        many, body = self.cost(path)
        self.assertLessEqual(many, few)
        return body

    def react(self, target, user, emoji="LIKE"):
        Reaction.objects.create(trek=self.trek, user=user, emoji=emoji, target=target)

    def test_thread(self):
        self.authenticate(self.host)

        def add():
            first = DirectMessage.objects.create(
                trek=self.trek, sender=self.participant, recipient=self.host, body="hi"
            )
            second = DirectMessage.objects.create(
                trek=self.trek, sender=self.host, recipient=self.participant, body="yo", reply_to=first
            )
            self.react(first, self.host)
            self.react(first, self.participant)
            self.react(second, self.participant, "HEART")

        items = self.assert_flat(f"chat/{self.participant.pk}/", add)["items"]
        self.assertEqual(len(items), 10)
        self.assertEqual(items[0]["reactions"], [{"emoji": "LIKE", "count": 2, "mine": True}])
        self.assertEqual(items[1]["reactions"], [{"emoji": "HEART", "count": 1, "mine": False}])
        self.assertEqual(items[0]["sender"]["user_id"], self.participant.pk)
        self.assertEqual(items[1]["reply_preview"]["sender"], self.participant.display_name)

    def test_conversations(self):
        self.authenticate(self.host)
        people = []

        def add():
            person = make_user(f"p{len(people)}@example.com", first_name=f"P{len(people)}")
            people.append(person)
            self.add_member(person)
            for body in ("old", "newest"):
                DirectMessage.objects.create(trek=self.trek, sender=person, recipient=self.host, body=body)

        self.assert_flat("chat/", add)
        DirectMessage.objects.create(trek=self.trek, sender=self.host, recipient=people[0], body="mine")
        DirectMessage.objects.filter(sender=people[1]).update(read_at="2026-01-01T00:00:00Z")
        rows = {row["user"]["user_id"]: row for row in self.cost("chat/")[1]["items"]}
        self.assertEqual(next(iter(rows)), people[0].pk)  # latest first
        self.assertEqual((rows[people[0].pk]["last_message"], rows[people[0].pk]["unread"]), ("mine", 2))
        self.assertEqual(rows[people[0].pk]["last_message_from"], self.host.display_name.split(" ")[0])
        self.assertEqual((rows[people[1].pk]["last_message"], rows[people[1].pk]["unread"]), ("newest", 0))
        self.assertEqual(rows[people[1].pk]["last_message_from"], "P1")
        self.assertEqual(rows[self.participant.pk]["last_message"], "")

    def test_polls(self):
        self.authenticate(self.participant)

        def add():
            poll = Poll.objects.create(trek=self.trek, created_by=self.host, question="?")
            for text in ("a", "b"):
                option = PollOption.objects.create(poll=poll, text=text)
            for user in (self.host, self.participant):
                PollVote.objects.create(poll=poll, option=option, user=user)

        items = self.assert_flat("polls/", add)
        items = items["items"] if isinstance(items, dict) else items
        self.assertEqual(items[0]["my_votes"], [items[0]["options"][1]["id"]])
        self.assertEqual([len(option["votes"]) for option in items[0]["options"]], [0, 2])

    def test_a_changed_vote_shows_in_the_answer(self):
        poll = Poll.objects.create(trek=self.trek, created_by=self.host, question="?")
        first, second = (PollOption.objects.create(poll=poll, text=text) for text in "ab")
        self.authenticate(self.participant)
        for option in (first, second):
            data = self.client.post(f"{self.base}/polls/{poll.pk}/vote/", {"option_ids": [option.pk]}).json()
            self.assertEqual(data["my_votes"], [option.pk])
            self.assertEqual({o["id"]: len(o["votes"]) for o in data["options"]}[option.pk], 1)

    def test_questions(self):
        question = Question.objects.create(trek=self.trek, author=self.participant, body="?")
        self.authenticate(self.participant)

        def add():
            self.react(Reply.objects.create(question=question, author=self.host, body="!"), self.participant)

        body = self.assert_flat("questions/", add)
        self.assertEqual(body["items"][0]["replies"][0]["reactions"], [{"emoji": "LIKE", "count": 1, "mine": True}])
        self.assert_flat(f"questions/{question.pk}/replies/", add)

    def test_reactions_stay_with_their_own_kind(self):
        """A reply and a message can have the same id."""
        question = Question.objects.create(trek=self.trek, author=self.participant, body="?")
        Reply.objects.create(pk=900, question=question, author=self.host, body="!")
        message = DirectMessage.objects.create(
            pk=900, trek=self.trek, sender=self.host, recipient=self.participant, body="hi"
        )
        self.react(message, self.participant)
        self.authenticate(self.participant)
        self.assertEqual(self.cost("questions/")[1]["items"][0]["replies"][0]["reactions"], [])

    def test_a_null_message_is_refused(self):
        self.authenticate(self.participant)
        for body in (None, "", "  ", "x" * 1001):
            response = self.client.post(f"{self.base}/chat/{self.host.pk}/", {"body": body}, format="json")
            self.assertEqual(response.status_code, 400)
        self.assertFalse(DirectMessage.objects.exists())
