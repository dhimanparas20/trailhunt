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
