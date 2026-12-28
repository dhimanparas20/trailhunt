"""Create, edit and delete in the admin panel."""

from django.contrib.auth import get_user_model
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from checklists.models import PersonalItem
from core.test_helpers import SECRET, TempMediaMixin, TripWorld
from expenses.models import Expense
from expenses.services import compute_balances
from interactions.models import Poll
from notifications.models import Notification
from treks.models import JoinRequest, Trek, TrekMember, TrekRemoval
from treks.services import join_via_code

from . import records
from .models import AdminLog, SiteAlert
from .tests import PASSWORD, PanelTestBase

User = get_user_model()


class RecordTests(TempMediaMixin, PanelTestBase):
    def setUp(self):
        super().setUp()
        self.trek = self.trip()
        self.as_admin()

    def create(self, name, /, code=200, confirm=None, **values):
        return self.act(f"records/{name}/", "create", code=code, values=values, confirm=confirm)

    def update(self, name, pk, /, code=200, confirm=None, **values):
        return self.act(f"records/{name}/{pk}/", "update", code=code, values=values, confirm=confirm)

    def remove(self, name, pk, code=200, confirm="DELETE"):
        return self.act(f"records/{name}/{pk}/", "delete", code=code, confirm=confirm)

    def test_only_a_panel_session_gets_in(self):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.admin).access_token}")
        for path in ("records/", "records/users/", f"records/users/{self.person.pk}/", "cleanup/", "cleanup/files/"):
            self.assertIn(self.client.get(f"/api/v1/admin/{path}").status_code, (401, 403), path)
            self.assertIn(self.client.post(f"/api/v1/admin/{path}", {}).status_code, (401, 403, 405), path)

    def test_every_kind_lists_and_opens_without_private_text(self):
        """TripWorld marks what must stay private with SECRET; a trip's own content is allowed."""
        world = TripWorld(listed=True)
        kinds = self.get("records/")["kinds"]
        self.assertEqual({kind["key"] for kind in kinds}, set(records.KINDS))
        opened = 0
        for kind in kinds:
            for row in self.get(f"records/{kind['key']}/", q="")["items"]:
                values = self.get(f"records/{kind['key']}/{row['id']}/")["values"]
                self.assertFalse(set(values) - {field["name"] for field in kind["fields"]}, kind["key"])
                opened += 1
        self.assertGreater(opened, 15)
        fields = {field["name"] for kind in kinds for field in kind["fields"]}
        self.assertFalse(
            fields & {"phone", "emergency_contact", "date_of_birth", "allergies", "medications", "medical_notes",
                      "blood_group", "message", "leave_reason", "address"})  # fmt: skip
        self.get(f"records/personal-items/{world.personal_item.pk}/")
        private = self.client.get(f"/api/v1/admin/records/personal-items/{world.private_item.pk}/")
        self.assertEqual(private.status_code, 404)
        self.assertNotIn(world.participant.email, str(self.get(f"records/users/{world.participant.pk}/")))
        self.assertNotIn(f"{SECRET} request", str(self.get("records/requests/")))

    def test_simple_records_from_start_to_end(self):
        trip = self.trek.pk
        for name, new, change in (
            ("days", {"day_number": 1, "title": "Walk in"}, {"title": "Walk out", "distance_km": "7.5"}),
            ("shared-items", {"name": "Stove", "category": "GEAR"}, {"done": True}),
            ("personal-items", {"name": "Boots", "category": "CLOTHING"}, {"notes": "Broken in"}),
            ("links", {"kind": "OTHER", "label": "Map", "url": "https://example.com/m"}, {"is_public": True}),
            ("announcements", {"body": "Meet at six"}, {"body": "Meet at seven"}),
            ("questions", {"body": "Is there water?"}, {"is_hidden": True}),
        ):
            with self.subTest(name):
                self.create(name, code=400, **new)  # no trip
                self.create(name, trek=trip, **new)
                row = self.get(f"records/{name}/", trip=trip)["items"][0]
                self.assertEqual(row["trip"]["id"], trip)
                self.update(name, row["id"], **change)
                values = self.get(f"records/{name}/{row['id']}/")["values"]
                self.assertLessEqual(change.items(), values.items())
                self.update(name, row["id"], code=400, trek=self.trek.pk)  # a record never changes trip
                self.update(name, row["id"], code=400, created_by=1)
                self.update(name, row["id"], code=400)
                self.remove(name, row["id"], code=400, confirm="")
                self.remove(name, row["id"])
                self.assertEqual(self.get(f"records/{name}/", trip=trip)["total"], 0)
        self.assertEqual(AdminLog.objects.filter(action__startswith="Created a record").count(), 6)
        self.assertEqual(AdminLog.objects.filter(action__startswith="Deleted a record").count(), 6)

    def test_bad_values_are_refused_with_the_field(self):
        self.create("days", trek=self.trek.pk, day_number=1, title="One")
        again = self.create("days", code=400, trek=self.trek.pk, day_number=1, title="Two")
        self.assertIn("already exists", str(again))
        self.assertIn("url", self.create("links", code=400, trek=self.trek.pk, label="x", url="javascript:1")["errors"])
        self.assertEqual(self.client.get("/api/v1/admin/records/secrets/").status_code, 404)
        self.act("records/days/", "create", code=400, values="nope")

    def test_users(self):
        self.create("users", code=400, email="walker@example.com")
        self.create("users", code=400, email="new@example.com", password="123")
        self.create("users", email="new@example.com", password=PASSWORD, first_name="New", city="Pune")
        user = User.objects.get(first_name="New")
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual((user.profile.city, user.is_superuser, user.email_verified), ("Pune", False, False))
        session = RefreshToken.for_user(user)
        self.update("users", user.pk, display_name="Newer", gender="FEMALE")
        user = User.objects.get(pk=user.pk)
        self.assertEqual((user.display_name, user.profile.gender), ("Newer", "FEMALE"))
        self.assertFalse(BlacklistedToken.objects.filter(token__jti=session["jti"]).exists())
        self.update("users", user.pk, email="moved@example.com", password=PASSWORD + "2")
        user = User.objects.get(pk=user.pk)
        self.assertEqual(user.email, "moved@example.com")
        self.assertTrue(user.check_password(PASSWORD + "2"))
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=session["jti"]).exists())
        self.assertNotIn("moved@example.com", str(list(AdminLog.objects.values())))
        self.assertNotIn(PASSWORD, str(list(AdminLog.objects.values())))
        self.remove("users", user.pk, code=400)  # deleting an account has its own page

    def test_admin_access_needs_a_typed_word(self):
        pk = self.person.pk
        self.create("users", code=400, email="b2@example.com", admin=True)
        self.update("users", pk, code=400, admin=True)
        self.update("users", pk, confirm="ADMIN", admin=True)
        self.assertTrue(User.objects.get(pk=pk).is_superuser)
        self.update("users", pk, code=400, password=PASSWORD + "9")
        self.update("users", pk, code=400, admin=False)
        self.update("users", pk, confirm="ADMIN", admin=False)
        person = User.objects.get(pk=pk)
        self.assertFalse(person.is_superuser or person.is_staff)
        self.update("users", self.admin.pk, code=400, confirm="ADMIN", admin=False)
        self.assertTrue(User.objects.get(pk=self.admin.pk).is_superuser)

    def test_trips(self):
        self.create("trips", host=self.person.pk, title="Admin made", max_participants=2, cost_includes=["Tents"])
        trek = Trek.objects.get(title="Admin made")
        self.assertEqual((trek.created_by_id, trek.cost_includes), (self.person.pk, ["Tents"]))
        self.assertTrue(TrekMember.objects.filter(trek=trek, user=self.person, role="HOST").exists())
        self.update("trips", trek.pk, code=400, start_date="2027-02-02", end_date="2027-02-01")
        self.update("trips", trek.pk, code=400, host=self.host.pk)
        self.update("trips", trek.pk, start_date="2027-02-02", end_date="2027-02-03", is_listed=True)
        trek.refresh_from_db()
        self.assertEqual((str(trek.start_date), trek.is_listed, trek.title), ("2027-02-02", True, "Admin made"))
        self.assertEqual(Notification.objects.filter(user=self.person).count(), 2)

    def test_members_keep_the_trip_rules(self):
        trip = self.trek.pk
        self.create("members", trek=trip, user=self.person.pk, role="PARTICIPANT")
        self.create("members", code=400, trek=trip, user=self.person.pk, role="HOST")
        member = TrekMember.objects.get(trek=trip, user=self.person)
        host = TrekMember.objects.get(trek=trip, user=self.host)
        self.update("members", host.pk, code=400, role="PARTICIPANT")
        self.remove("members", host.pk, code=400)
        self.update("members", member.pk, code=400, role="LEFT")
        self.update("members", member.pk, role="HOST")
        self.update("members", host.pk, role="PARTICIPANT")
        self.remove("members", host.pk)
        self.assertTrue(TrekRemoval.objects.filter(trek=trip, user=self.host).exists())
        Trek.objects.filter(pk=trip).update(max_participants=1)
        self.create("members", code=400, trek=trip, user=self.host.pk, role="PARTICIPANT")
        Trek.objects.filter(pk=trip).update(max_participants=None, gender_policy="FEMALE")
        self.create("members", code=400, trek=trip, user=self.host.pk, role="PARTICIPANT")

    def test_join_requests_are_decided(self):
        yes = JoinRequest.objects.create(trek=self.trek, user=self.person)
        no = JoinRequest.objects.create(trek=self.trek, user=User.objects.create_user(email="n@example.com"))
        self.update("requests", yes.pk, code=400, note="hello")
        self.update("requests", yes.pk, decision="approve")
        self.update("requests", no.pk, decision="decline", note="Full")
        no.refresh_from_db()
        self.assertEqual((no.status, no.decided_note), ("REJECTED", "Full"))
        self.assertTrue(TrekMember.objects.filter(trek=self.trek, user=self.person).exists())
        self.assertEqual(self.get("records/requests/")["total"], 0)

    def test_money_still_adds_up(self):
        join_via_code(self.person, self.trek.join_code)
        self.create("expenses", code=400, trek=self.trek.pk, paid_by=self.admin.pk, amount="100")
        self.create("expenses", trek=self.trek.pk, paid_by=self.host.pk, amount="100", description="Fuel")
        row = Expense.objects.get()
        self.update("expenses", row.pk, amount="301", paid_by=self.person.pk)
        nets = {entry["net"] for entry in compute_balances(self.trek)}
        self.assertEqual(sum(nets), 0)
        self.assertEqual(sum(share.exact_amount for share in row.shares.all()), 301)
        self.remove("expenses", row.pk)
        self.assertFalse(any(entry["net"] for entry in compute_balances(self.trek)))

    def test_polls_replies_and_notices(self):
        self.create("polls", code=400, trek=self.trek.pk, question="When?", options=["One"])
        self.create("polls", trek=self.trek.pk, question="When?", options=["One", "Two"], is_anonymous=True)
        poll = Poll.objects.get()
        self.assertEqual([option.text for option in poll.options.all()], ["One", "Two"])
        self.assertIsNone(self.get("records/polls/")["items"][0]["person"])
        self.update("polls", poll.pk, code=400, options=["A", "B"])
        self.update("polls", poll.pk, closed=True)
        poll.refresh_from_db()
        self.assertTrue(poll.closed)
        self.create("questions", trek=self.trek.pk, body="Water?")
        question = self.get("records/questions/")["items"][0]["id"]
        self.create("replies", question=question, body="Yes", is_answer=True)
        self.assertEqual(self.get("records/replies/", trip=self.trek.pk)["total"], 1)
        notice = SiteAlert.objects.create(title="Old")
        self.update("notices", notice.pk, title="New", ends_at=None)
        self.assertEqual(self.client.get("/api/v1/site/").json()["alerts"][0]["title"], "New")
        self.create("notices", code=400, title="x")
        self.assertFalse(PersonalItem.objects.exists())
