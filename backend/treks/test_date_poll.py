from datetime import timedelta

from django.utils import timezone

from core.test_helpers import APITestBase
from treks.models import DateOption, TrekMember


def day(offset: int) -> str:
    return (timezone.localdate() + timedelta(days=offset)).isoformat()


class DatePollTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.add_member(self.other)
        self.url = f"/api/v1/treks/{self.trek.slug}/date-options/"

    def propose(self, start=10, end=12, user=None):
        self.authenticate(user or self.host)
        return self.client.post(self.url, {"start_date": day(start), "end_date": day(end)}, format="json")

    def option(self):
        self.assertEqual(self.propose().status_code, 201)
        return DateOption.objects.get()

    def test_only_hosts_manage(self):
        self.assertEqual(self.propose(user=self.other).status_code, 403)
        option = self.option()
        self.authenticate(self.other)
        self.assertEqual(self.client.post(f"{self.url}{option.pk}/choose/").status_code, 403)
        self.assertEqual(self.client.delete(f"{self.url}{option.pk}/").status_code, 403)

    def test_bad_ranges_are_refused(self):
        self.assertEqual(self.propose(start=12, end=10).status_code, 400)
        self.assertEqual(self.propose(start=-3, end=2).status_code, 400)
        self.option()
        self.assertEqual(self.propose().status_code, 400)

    def test_members_vote_and_unvote(self):
        option = self.option()
        self.authenticate(self.other)
        url = f"{self.url}{option.pk}/vote/"
        self.assertEqual(self.client.post(url).json()["items"][0]["votes"], 1)
        self.assertEqual(self.client.post(url).json()["items"][0]["votes"], 0)

    def test_votes_of_people_who_left_do_not_count(self):
        option = self.option()
        option.voters.add(self.other)
        TrekMember.objects.filter(trek=self.trek, user=self.other).update(role=TrekMember.Role.LEFT)
        self.assertEqual(self.client.get(self.url).json()["items"][0]["votes"], 0)

    def test_choosing_sets_the_dates_and_closes_the_poll(self):
        option = self.option()
        self.assertEqual(self.client.post(f"{self.url}{option.pk}/choose/").status_code, 200)
        self.trek.refresh_from_db()
        self.assertEqual((self.trek.start_date.isoformat(), self.trek.end_date.isoformat()), (day(10), day(12)))
        self.assertFalse(DateOption.objects.exists())
        self.assertEqual(self.propose(start=20, end=21).status_code, 400)

    def test_another_trips_option_cannot_be_used(self):
        from treks.services import create_trek

        option = self.option()
        mine = create_trek(self.other, {"title": "Mine"})
        self.authenticate(self.other)
        base = f"/api/v1/treks/{mine.slug}/date-options/{option.pk}/"
        for response in (self.client.post(base + "choose/"), self.client.post(base + "vote/"), self.client.delete(base)):
            self.assertEqual(response.status_code, 404)
