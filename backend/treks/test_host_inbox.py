"""The host inbox: what waits for an answer across every trip someone runs."""

from datetime import timedelta

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core.test_helpers import APITestBase, make_user
from qa.models import Question, Reply

from .models import JoinRequest, Trek, TrekInquiry, TrekMember
from .services import create_trek

URL = "/api/v1/me/host-inbox/"


class HostInboxTests(APITestBase):
    def setUp(self):
        self.second = create_trek(self.host, {"title": "Second trip", "is_listed": True, "max_participants": 1})
        self.authenticate(self.host)

    def ask(self, user, trek=None, **extra):
        return JoinRequest.objects.create(trek=trek or self.trek, user=user, **extra)

    def inbox(self):
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def count(self):
        return self.client.get("/api/v1/connections/summary/").json()["hosting"]

    def test_requests_of_every_trip_in_one_list(self):
        self.ask(self.other, self.second, status=JoinRequest.Status.WAITLISTED)
        self.ask(self.participant, message="Hello")
        body = self.inbox()
        self.assertEqual(
            [(row["display_name"] != "", row["trek_slug"], row["trek_is_full"]) for row in body["requests"]],
            [(True, self.trek.slug, False), (True, self.second.slug, True)],
        )
        self.assertEqual((body["requests_total"], self.count()), (2, 2))

    def test_deciding_takes_it_off_the_list(self):
        row = self.ask(self.participant)
        url = f"/api/v1/treks/{self.trek.slug}/join-requests/{row.pk}/decide/"
        self.assertEqual(self.client.post(url, {"action": "approve"}).status_code, 200)
        self.assertEqual((self.inbox()["requests"], self.count()), ([], 0))

    def test_questions_leave_once_a_host_answers(self):
        self.add_member(self.participant)
        question = Question.objects.create(trek=self.trek, author=self.participant, body="Which bus?")
        Question.objects.create(trek=self.trek, author=self.host, body="Who has a tent?")
        Question.objects.create(trek=self.trek, author=self.participant, body="spam", is_hidden=True)
        inquiry = TrekInquiry.objects.create(trek=self.trek, sender=self.other, body="Is it steep?")
        # Another participant replying is not the host's answer.
        Reply.objects.create(question=question, author=self.participant, body="Anyone?")
        body = self.inbox()
        self.assertEqual(
            [(row["kind"], row["body"]) for row in body["questions"]],
            [("TRIP", "Which bus?"), ("JOINING", "Is it steep?")],
        )
        self.assertEqual((body["questions_total"], self.count()), (2, 2))
        base = f"/api/v1/treks/{self.trek.slug}"
        self.client.post(f"{base}/questions/{question.pk}/replies/", {"body": "The 6 AM one"})
        self.client.patch(f"{base}/inquiries/{inquiry.pk}/reply/", {"host_reply": "A little"})
        self.assertEqual((self.inbox()["questions"], self.count()), ([], 0))

    def test_only_hosts_see_it(self):
        self.ask(self.other)
        self.add_member(self.participant)
        for user in (self.participant, self.other, make_user("admin@example.com", is_superuser=True)):
            self.authenticate(user)
            self.assertEqual((self.inbox()["requests"], self.count()), ([], 0))
        co_host = make_user("cohost@example.com")
        self.add_member(co_host, role=TrekMember.Role.HOST)
        self.authenticate(co_host)
        self.assertEqual((len(self.inbox()["requests"]), self.count()), (1, 1))
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(URL).status_code, 401)

    def test_finished_and_cancelled_trips_stay_out(self):
        self.ask(self.participant)
        self.ask(self.other, self.second)
        Trek.objects.filter(pk=self.trek.pk).update(status=Trek.Status.CANCELLED)
        past = timezone.localdate() - timedelta(days=1)
        Trek.objects.filter(pk=self.second.pk).update(start_date=past, end_date=past)
        self.assertEqual((self.inbox()["requests"], self.count()), ([], 0))

    def test_same_queries_for_one_row_or_many(self):
        def cost():
            with CaptureQueriesContext(connection) as queries:
                self.inbox()
            return len(queries)

        def add(number):
            user = make_user(f"many{number}@example.com")
            trek = create_trek(self.host, {"title": f"Trip {number}", "max_participants": 5})
            self.ask(user, trek)
            Question.objects.create(trek=trek, author=user, body="?")
            TrekInquiry.objects.create(trek=trek, sender=user, body="Why?")

        add(0)
        few = cost()
        for number in range(1, 5):
            add(number)
        self.assertLessEqual(cost(), few)
