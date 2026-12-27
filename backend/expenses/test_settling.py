"""Corrections stay between the people involved, and every debt can be settled."""

from decimal import Decimal
from unittest import mock

from core.test_helpers import APITestBase, make_user
from treks.models import TrekMember
from treks.services import remove_member

from .models import Expense, Settlement
from .services import compute_balances, create_expense, update_expense


class CorrectionTests(APITestBase):
    def test_a_corrected_equal_split_leaves_later_joiners_out(self):
        self.add_member(self.participant)
        expense = create_expense(self.trek, self.host, {"amount": "100.00", "split_type": "EQUAL"})
        self.add_member(self.other)
        update_expense(expense, self.host, {"amount": Decimal("101.00"), "split_type": "EQUAL"})
        shares = dict(expense.shares.values_list("member_id", "exact_amount"))
        self.assertEqual(shares, {self.host.pk: Decimal("50.50"), self.participant.pk: Decimal("50.50")})

    def test_someone_who_left_keeps_their_part_of_a_correction(self):
        member = self.add_member(self.participant)
        expense = create_expense(self.trek, self.host, {"amount": "100.00", "split_type": "EQUAL"})
        remove_member(member, removed_by=self.host)
        update_expense(expense, self.host, {"amount": Decimal("100.01")})
        self.assertEqual(sum(s.exact_amount for s in expense.shares.all()), Decimal("100.01"))
        self.assertEqual(expense.shares.count(), 2)

    def test_switching_to_equal_covers_the_current_crew(self):
        self.add_member(self.participant)
        shares = [{"user_id": self.host.pk, "exact_amount": "100"}]
        expense = create_expense(self.trek, self.host, {"amount": "100.00", "split_type": "EXACT", "shares": shares})
        update_expense(expense, self.host, {"split_type": Expense.SplitType.EQUAL})
        self.assertEqual(expense.shares.count(), 2)


class SettlingForOthersTests(APITestBase):
    def setUp(self):
        self.debtor = self.add_member(self.participant)
        self.add_member(self.other)
        self.url = f"/api/v1/treks/{self.trek.slug}/settlements/"
        create_expense(self.trek, self.host, {"amount": "90.00", "split_type": "EQUAL"})

    def settle(self, who, **data):
        self.authenticate(who)
        return self.client.post(self.url, {"amount": "30.00", **data}, format="json")

    def net(self, user):
        return next((row["net"] for row in compute_balances(self.trek) if row["user_id"] == user.pk), None)

    def test_a_host_settles_for_someone_who_was_removed(self):
        remove_member(self.debtor, removed_by=self.host)
        response = self.settle(self.host, from_user=self.participant.pk, to_user=self.host.pk)
        self.assertEqual(response.status_code, 201, response.json())
        self.assertEqual(response.json()["from_user"]["user_id"], self.participant.pk)
        self.assertEqual(self.net(self.participant), Decimal("0.00"))
        self.assertEqual(Settlement.objects.get().created_by, self.host)

    def test_a_host_settles_for_someone_who_left(self):
        TrekMember.objects.filter(pk=self.debtor.pk).update(role=TrekMember.Role.LEFT)
        response = self.settle(self.host, from_user=self.participant.pk, to_user=self.host.pk)
        self.assertEqual(response.status_code, 201)

    def test_the_person_paid_may_record_it(self):
        create_expense(self.trek, self.other, {"amount": "90.00", "split_type": "EQUAL", "paid_by_id": self.other.pk})
        response = self.settle(self.other, from_user=self.participant.pk, to_user=self.other.pk)
        self.assertEqual(response.status_code, 201)

    def test_nobody_else_may(self):
        response = self.settle(self.other, from_user=self.participant.pk, to_user=self.host.pk)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Settlement.objects.exists())

    def test_without_from_user_the_caller_pays(self):
        for extra in ({}, {"from_user": None}, {"from_user": self.participant.pk}):
            with self.subTest(extra):
                response = self.settle(self.participant, to_user=self.host.pk, **extra)
                self.assertEqual(response.json()["from_user"]["user_id"], self.participant.pk)

    def test_strangers_and_self_payments_are_refused(self):
        stranger = make_user("stranger@example.com")
        for data in (
            {"from_user": stranger.pk, "to_user": self.host.pk},
            {"to_user": stranger.pk},
            {"to_user": self.host.pk},
            {"from_user": self.participant.pk, "to_user": self.participant.pk},
        ):
            with self.subTest(data):
                self.assertEqual(self.settle(self.host, **data).status_code, 400)

    def test_everyone_but_the_recorder_is_told(self):
        with mock.patch("expenses.views.notify") as notify:
            self.settle(self.host, from_user=self.participant.pk, to_user=self.other.pk)
            self.assertEqual([call.args[0] for call in notify.call_args_list], [[self.other], [self.participant]])
            notify.reset_mock()
            self.settle(self.participant, to_user=self.host.pk)
            self.assertEqual([call.args[0] for call in notify.call_args_list], [[self.host]])


class DeleteTripWithDebtsTests(APITestBase):
    def test_a_trip_with_open_balances_cannot_be_deleted(self):
        self.add_member(self.participant)
        create_expense(self.trek, self.host, {"amount": "100.00", "split_type": "EQUAL"})
        self.authenticate(self.host)
        url = f"/api/v1/treks/{self.trek.slug}/"
        refused = self.client.delete(url)
        self.assertEqual(refused.status_code, 400)
        self.assertIn("Settle every balance", refused.json()["message"])
        Settlement.objects.create(
            trek=self.trek, from_user=self.participant, to_user=self.host, amount="50.00", created_by=self.host
        )
        self.assertEqual(self.client.delete(url).status_code, 204)
