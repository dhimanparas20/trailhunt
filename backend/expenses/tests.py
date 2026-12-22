"""Expenses tests: split math, balances, simplified transfers, settlements."""

from datetime import date
from decimal import Decimal

from core.test_helpers import APITestBase

from .models import Expense, Settlement
from .services import compute_balances, create_expense, simplify_debts


class HeldLeftAccessTests(APITestBase):
    """HELD and LEFT members lose access to the expense workspace."""

    def _shared(self, role: str) -> None:
        self.add_member(self.participant, role=role)
        self.authenticate(self.participant)

    def test_held_member_cannot_read_balances(self):
        self._shared("HELD")
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/expenses/balances/")
        self.assertEqual(response.status_code, 403)

    def test_left_member_cannot_read_balances(self):
        self._shared("LEFT")
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/expenses/balances/")
        self.assertEqual(response.status_code, 403)

    def test_left_member_cannot_read_stats(self):
        self._shared("LEFT")
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/expenses/stats/")
        self.assertEqual(response.status_code, 403)


class EqualSplitTests(APITestBase):
    def test_equal_split_auto_shares_and_exact_cents(self):
        self.add_member(self.participant)
        expense = create_expense(
            self.trek,
            self.host,
            {
                "amount": Decimal("100.00"),
                "split_type": Expense.SplitType.EQUAL,
                "expense_date": date(2026, 3, 1),
            },
        )
        shares = list(expense.shares.order_by("member_id"))
        self.assertEqual(len(shares), 2)  # organizer + participant
        total = sum((Decimal(s.exact_amount) for s in expense.shares.all()), Decimal("0.00"))
        self.assertEqual(total, Decimal("100.00"))
        for share in shares:
            self.assertEqual(Decimal(share.exact_amount), Decimal("50.00"))

    def test_uneven_split_distributes_remainder_cents(self):
        self.add_member(self.participant)
        self.add_member(self.other)
        expense = create_expense(
            self.trek,
            self.host,
            {
                "amount": Decimal("100.01"),
                "split_type": Expense.SplitType.EQUAL,
                "expense_date": date(2026, 3, 1),
            },
        )
        total = sum((Decimal(s.exact_amount) for s in expense.shares.all()), Decimal("0.00"))
        self.assertEqual(total, Decimal("100.01"))
        amounts = sorted(Decimal(s.exact_amount) for s in expense.shares.all())
        self.assertEqual(amounts[0], Decimal("33.33"))
        self.assertEqual(amounts[-1], Decimal("33.34"))


class ExactSplitTests(APITestBase):
    def test_exact_split_sum_mismatch_rejected(self):
        self.add_member(self.participant)
        self.authenticate(self.host)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/expenses/",
            {
                "amount": "100.00",
                "category": "FOOD",
                "split_type": "EXACT",
                "shares": [
                    {"user_id": self.host.pk, "exact_amount": "60.00"},
                    {"user_id": self.participant.pk, "exact_amount": "30.00"},
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_exact_split_valid_sum(self):
        self.add_member(self.participant)
        self.authenticate(self.host)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/expenses/",
            {
                "amount": "100.00",
                "category": "FOOD",
                "split_type": "EXACT",
                "shares": [
                    {"user_id": self.host.pk, "exact_amount": "60.00"},
                    {"user_id": self.participant.pk, "exact_amount": "40.00"},
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)


class BalanceTests(APITestBase):
    def test_balances_and_simplified_transfers(self):
        self.add_member(self.participant)
        self.add_member(self.other)
        # organizer paid 300 for everyone (100 each)
        create_expense(
            self.trek,
            self.host,
            {
                "amount": Decimal("300.00"),
                "split_type": Expense.SplitType.EQUAL,
                "expense_date": date(2026, 3, 1),
            },
        )
        balances = {row["user_id"]: row for row in compute_balances(self.trek)}
        self.assertEqual(balances[self.host.pk]["net"], Decimal("200.00"))
        self.assertEqual(balances[self.participant.pk]["net"], Decimal("-100.00"))
        self.assertEqual(balances[self.other.pk]["net"], Decimal("-100.00"))

        transfers = simplify_debts([dict(row) for row in compute_balances(self.trek)])
        self.assertEqual(len(transfers), 2)
        moved = sum((t["amount"] for t in transfers), Decimal("0.00"))
        self.assertEqual(moved, Decimal("200.00"))

    def test_settlement_adjusts_net(self):
        self.add_member(self.participant)
        create_expense(
            self.trek,
            self.host,
            {
                "amount": Decimal("200.00"),
                "split_type": Expense.SplitType.EQUAL,
                "expense_date": date(2026, 3, 1),
            },
        )
        Settlement.objects.create(
            trek=self.trek, from_user=self.participant, to_user=self.host,
            amount=Decimal("100.00"), created_by=self.participant,
        )
        balances = {row["user_id"]: row for row in compute_balances(self.trek)}
        self.assertEqual(balances[self.participant.pk]["net"], Decimal("0.00"))
        self.assertEqual(balances[self.host.pk]["net"], Decimal("0.00"))

    def test_balances_endpoint_member_only(self):
        self.assertEqual(
            self.client.get(f"/api/v1/treks/{self.trek.slug}/expenses/balances/").status_code, 401
        )

    def test_csv_export_organizer_only(self):
        self.add_member(self.participant)
        create_expense(
            self.trek,
            self.host,
            {
                "amount": Decimal("50.00"),
                "split_type": Expense.SplitType.EQUAL,
                "expense_date": date(2026, 3, 1),
            },
        )
        self.authenticate(self.participant)
        self.assertEqual(
            self.client.get(f"/api/v1/treks/{self.trek.slug}/expenses/export/").status_code, 403
        )
        self.authenticate(self.host)
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/expenses/export/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("TOTAL", response.content.decode())


class WeightSplitTests(APITestBase):
    def test_weight_split_proportional(self):
        self.add_member(self.participant)
        expense = create_expense(
            self.trek,
            self.host,
            {
                "amount": Decimal("300.00"),
                "split_type": Expense.SplitType.WEIGHTS,
                "expense_date": date(2026, 3, 1),
                "shares": [
                    {"user_id": self.host.pk, "weight": 2},
                    {"user_id": self.participant.pk, "weight": 1},
                ],
            },
        )
        from .services import share_amount

        shares = {s.member_id: s for s in expense.shares.all()}
        self.assertEqual(share_amount(expense, shares[self.host.pk]), Decimal("200.00"))
        self.assertEqual(share_amount(expense, shares[self.participant.pk]), Decimal("100.00"))


class LedgerIntegrityTests(APITestBase):
    """Money never disappears: rounding, departures and edits keep nets at zero."""

    def setUp(self):
        self.url = f"/api/v1/treks/{self.trek.slug}/expenses/"

    def _expense(self, amount="100.00", split="EQUAL", shares=None):
        return create_expense(
            self.trek, self.host,
            {"amount": Decimal(amount), "split_type": split, "shares": shares or []},
        )

    def test_weighted_shares_sum_to_the_amount(self):
        self.add_member(self.participant)
        self.add_member(self.other)
        self._expense(split="WEIGHTS", shares=[
            {"user_id": user.pk, "weight": 1} for user in (self.host, self.participant, self.other)
        ])
        self.assertEqual(sum(row["net"] for row in compute_balances(self.trek)), Decimal("0.00"))

    def test_removed_member_keeps_their_debt(self):
        membership = self.add_member(self.participant)
        self._expense()
        membership.delete()
        self.authenticate(self.host)
        data = self.client.get(f"{self.url}balances/").json()
        nets = {row["user"]["user_id"]: row["net"] for row in data["balances"]}
        self.assertEqual(nets, {self.host.pk: "50.00", self.participant.pk: "-50.00"})
        self.assertEqual(len(data["suggested_transfers"]), 1)
        self.assertEqual(self.client.get(f"{self.url}stats/").status_code, 200)

    def test_equal_split_skips_departed_members(self):
        self.add_member(self.participant, role="LEFT")
        self.assertEqual(self._expense().shares.count(), 1)

    def test_editing_text_does_not_touch_shares(self):
        self.add_member(self.participant)
        expense = self._expense()
        self.add_member(self.other)
        self.authenticate(self.host)
        response = self.client.patch(f"{self.url}{expense.pk}/", {"description": "Bus"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(expense.shares.count(), 2)

    def test_partial_patch_of_weighted_expense(self):
        self.add_member(self.participant)
        expense = self._expense(split="WEIGHTS", shares=[
            {"user_id": self.host.pk, "weight": 3}, {"user_id": self.participant.pk, "weight": 1},
        ])
        self.authenticate(self.host)
        response = self.client.patch(f"{self.url}{expense.pk}/", {"amount": "200.00"})
        self.assertEqual(response.status_code, 200)
        amounts = {row["member"]["user_id"]: row["amount"] for row in response.json()["shares"]}
        self.assertEqual(amounts, {self.host.pk: "150.00", self.participant.pk: "50.00"})

    def test_malformed_shares_are_400(self):
        self.authenticate(self.host)
        for split, share in (
            ("WEIGHTS", {"weight": "abc"}), ("WEIGHTS", {"weight": "0"}),
            ("WEIGHTS", {"weight": "99999999999999"}),
            ("EXACT", {"exact_amount": "abc"}), ("EXACT", {"exact_amount": "NaN"}),
            ("EXACT", {"exact_amount": "1e999"}),
        ):
            with self.subTest(split=split, share=share):
                response = self.client.post(self.url, {
                    "amount": "10.00", "split_type": split,
                    "shares": [{"user_id": self.host.pk, **share}],
                }, format="json")
                self.assertEqual(response.status_code, 400)

    def test_put_is_not_a_500(self):
        expense = self._expense()
        self.authenticate(self.host)
        self.assertEqual(self.client.put(f"{self.url}{expense.pk}/", {"amount": "1"}).status_code, 405)

    def test_csv_export_neutralises_formulas(self):
        expense = self._expense()
        Expense.objects.filter(pk=expense.pk).update(description='=HYPERLINK("http://evil")')
        self.authenticate(self.host)
        body = self.client.get(f"{self.url}export/").content.decode()
        self.assertIn("'=HYPERLINK", body)
