"""Money invariants over many generated cases (fixed seed, so failures repeat).

Whatever is spent, split, edited, repaid or whoever leaves: every expense is
covered to the cent, the balances add up to zero and the suggested transfers
clear them.
"""

import random
from decimal import Decimal

from rest_framework import exceptions

from core.test_helpers import APITestBase, make_user
from treks.models import TrekMember
from treks.services import create_trek

from .models import Expense, Settlement
from .services import _allocate, compute_balances, create_expense, simplify_debts, update_expense

SEED = 20260101
ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def money(cents: int) -> Decimal:
    return Decimal(cents).scaleb(-2)


def random_cents(rng: random.Random) -> int:
    # Tiny sums (fewer cents than people) up to large ones.
    return rng.choice((rng.randint(1, 9), rng.randint(10, 10_000), rng.randint(10_000, 5_000_000)))


class AllocateTests(APITestBase):
    def test_parts_sum_to_the_amount_and_stay_within_a_cent(self):
        rng = random.Random(SEED)
        for case in range(3000):
            cents = random_cents(rng)
            weights = [rng.randint(1, 1000) for _ in range(rng.randint(1, 30))]
            parts = _allocate(money(cents), weights)
            with self.subTest(case=case, cents=cents, weights=weights):
                self.assertEqual(sum(parts), money(cents))
                for part, weight in zip(parts, weights, strict=True):
                    exact = Decimal(cents) * weight / sum(weights) / 100
                    self.assertLess(abs(part - exact), CENT)
                    self.assertGreaterEqual(part, ZERO)


class SimplifyDebtsTests(APITestBase):
    def test_transfers_settle_everyone(self):
        rng = random.Random(SEED)
        for case in range(1000):
            nets = [rng.randint(-100_000, 100_000) for _ in range(rng.randint(1, 20))]
            nets.append(-sum(nets))
            rows = [{"user_id": index, "net": money(net)} for index, net in enumerate(nets)]
            left = {row["user_id"]: row["net"] for row in rows}
            transfers = simplify_debts(rows)
            with self.subTest(case=case):
                for transfer in transfers:
                    self.assertGreater(transfer["amount"], ZERO)
                    left[transfer["from_user_id"]] += transfer["amount"]
                    left[transfer["to_user_id"]] -= transfer["amount"]
                self.assertEqual(set(left.values()), {ZERO})
                self.assertLess(len(transfers), len(nets))


class LedgerTests(APITestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.crew = [make_user(f"crew{index}@example.com") for index in range(7)]

    def new_trip(self, rng):
        trek = create_trek(self.host, {"title": "Ledger", "location": "Goa"})
        people = rng.sample(self.crew, rng.randint(1, len(self.crew)))
        for user in people:
            self.add_member(user, trek=trek)
        return trek, [self.host, *people]

    def shares_for(self, rng, split_type, cents, people):
        if split_type == Expense.SplitType.EQUAL:
            return []
        chosen = rng.sample(people, rng.randint(1, len(people)))
        if split_type == Expense.SplitType.WEIGHTS:
            return [{"user_id": user.pk, "weight": rng.randint(1, 1000)} for user in chosen]
        cuts = sorted(rng.randint(0, cents) for _ in range(len(chosen) - 1))
        parts = [high - low for low, high in zip([0, *cuts], [*cuts, cents], strict=True)]
        return [{"user_id": user.pk, "exact_amount": str(money(part))} for user, part in zip(chosen, parts, strict=True)]

    def spend(self, rng, trek, payer, people):
        cents = random_cents(rng)
        split_type = rng.choice(Expense.SplitType.values)
        return create_expense(
            trek,
            payer,
            {
                "amount": money(cents),
                "split_type": split_type,
                "shares": self.shares_for(rng, split_type, cents, people),
            },
        )

    def assert_balanced(self, trek):
        for expense in trek.expenses.prefetch_related("shares"):
            covered = sum((share.exact_amount for share in expense.shares.all()), ZERO)
            self.assertEqual(covered, expense.amount, f"{expense.split_type} expense not covered")
        rows = compute_balances(trek)
        self.assertEqual(sum((row["net"] for row in rows), ZERO), ZERO)
        left = {row["user_id"]: row["net"] for row in rows}
        for transfer in simplify_debts([dict(row) for row in rows]):
            left[transfer["from_user_id"]] += transfer["amount"]
            left[transfer["to_user_id"]] -= transfer["amount"]
        self.assertEqual(set(left.values()), {ZERO})

    def test_balances_sum_to_zero_through_spending_edits_repayments_and_departures(self):
        rng = random.Random(SEED)
        for case in range(80):
            trek, people = self.new_trip(rng)
            expenses = [self.spend(rng, trek, rng.choice(people), people) for _ in range(rng.randint(1, 8))]

            for _ in range(rng.randint(0, 3)):
                payer, payee = rng.choice(people), rng.choice(people)
                if payer != payee:
                    Settlement.objects.create(
                        trek=trek, from_user=payer, to_user=payee, amount=money(random_cents(rng)), created_by=payer
                    )

            # Somebody leaves, somebody else is removed altogether.
            gone = rng.sample(people[1:], min(2, len(people) - 1))
            if gone:
                TrekMember.objects.filter(trek=trek, user=gone[0]).update(role=TrekMember.Role.LEFT)
            if len(gone) > 1:
                TrekMember.objects.filter(trek=trek, user=gone[1]).delete()

            for expense in rng.sample(expenses, min(3, len(expenses))):
                change = {"amount": money(random_cents(rng))}
                if expense.split_type == Expense.SplitType.EXACT:
                    change["split_type"] = Expense.SplitType.EQUAL
                update_expense(expense, self.host, change)

            with self.subTest(case=case):
                self.assert_balanced(trek)

    def test_exact_shares_that_miss_the_total_by_a_cent_are_refused(self):
        """A cent nobody owes leaves the ledger permanently out of balance."""
        self.add_member(self.participant)
        for first, second in (("50.00", "49.99"), ("50.00", "50.01"), ("33.333", "66.66")):
            with self.subTest(shares=(first, second)):
                Expense.objects.all().delete()
                try:
                    create_expense(
                        self.trek,
                        self.host,
                        {
                            "amount": Decimal("100.00"),
                            "split_type": Expense.SplitType.EXACT,
                            "shares": [
                                {"user_id": self.host.pk, "exact_amount": first},
                                {"user_id": self.participant.pk, "exact_amount": second},
                            ],
                        },
                    )
                except exceptions.ValidationError:
                    continue
                self.assert_balanced(self.trek)

    def test_balances_endpoint_reports_the_same_zero_sum(self):
        rng = random.Random(SEED + 1)
        trek, people = self.new_trip(rng)
        for _ in range(12):
            self.spend(rng, trek, rng.choice(people), people)
        self.authenticate(self.host)
        body = self.client.get(f"/api/v1/treks/{trek.slug}/expenses/balances/").json()
        self.assertEqual(sum((Decimal(row["net"]) for row in body["balances"]), ZERO), ZERO)
