import tempfile

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import override_settings

from checklists.models import PersonalItem
from connections.models import ChatMessage
from core.test_helpers import APITestBase
from expenses.models import Expense, ExpenseShare
from expenses.services import compute_balances
from treks.models import Trek, TrekMember
from treks.services import create_trek
from users.models import User

URL = "/api/v1/users/me/delete/"


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class AccountDeletionTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.leaver = self.participant
        self.password = "Long-Walk-Home-42"
        self.leaver.set_password(self.password)
        self.leaver.save()
        self.own = create_trek(self.leaver, {"title": "Mine"})
        self.add_member(self.other, trek=self.own)
        ChatMessage.objects.create(sender=self.leaver, recipient=self.host, body="hello")
        PersonalItem.objects.create(
            trek=self.trek, name="Socks", member=self.leaver, created_by=self.leaver, applies_to_all=False
        )

    def delete(self, **body):
        self.authenticate(self.leaver)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(URL, body or {"password": self.password}, format="json")

    def spend(self, trek, payer, *members):
        expense = Expense.objects.create(trek=trek, paid_by=payer, created_by=payer, amount=100 * len(members))
        for member in members:
            ExpenseShare.objects.create(expense=expense, member=member)
        return expense

    def test_preview_names_the_trips_that_will_go(self):
        self.authenticate(self.leaver)
        data = self.client.get(URL).json()
        self.assertEqual(data, {"needs_password": True, "hosted_trips": [{"title": "Mine", "other_people": 1}]})

    def test_wrong_password_and_anonymous_are_refused(self):
        self.assertEqual(self.delete(password="nope").status_code, 400)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.post(URL, {}).status_code, 401)
        self.assertTrue(User.objects.filter(pk=self.leaver.pk, is_active=True).exists())

    def test_google_accounts_confirm_by_typing(self):
        self.leaver.set_unusable_password()
        self.leaver.save()
        self.assertEqual(self.delete(confirm="yes").status_code, 400)
        self.assertEqual(self.delete(confirm="DELETE").status_code, 204)

    def test_account_without_money_records_is_removed(self):
        self.own.cover_image.save("mine.jpg", ContentFile(b"x"), save=False)
        Trek.objects.filter(pk=self.own.pk).update(cover_image=self.own.cover_image.name)
        name = self.own.cover_image.name
        pk = self.leaver.pk
        self.assertEqual(self.delete().status_code, 204)
        self.assertFalse(User.objects.filter(pk=pk).exists())
        self.assertFalse(Trek.objects.filter(pk=self.own.pk).exists())
        self.assertTrue(Trek.objects.filter(pk=self.trek.pk).exists())
        self.assertFalse(ChatMessage.objects.exists())
        self.assertFalse(default_storage.exists(name))

    def test_shared_money_records_stay_and_the_account_is_emptied(self):
        self.spend(self.trek, self.host, self.host, self.leaver)
        email = self.leaver.email
        self.assertEqual(self.delete().status_code, 204)
        gone = User.objects.get(pk=self.leaver.pk)
        self.assertFalse(gone.is_active)
        self.assertNotEqual(gone.email, email)
        self.assertEqual(gone.display_name, "Deleted traveller")
        self.assertFalse(gone.has_usable_password())
        self.assertFalse(TrekMember.objects.filter(user=gone).exists())
        self.assertFalse(PersonalItem.objects.filter(member=gone).exists())
        self.assertFalse(ChatMessage.objects.exists())
        self.assertFalse(Trek.objects.filter(pk=self.own.pk).exists())
        self.assertEqual(sum(row["net"] for row in compute_balances(self.trek)), 0)
        self.assertEqual(ExpenseShare.objects.count(), 2)

    def test_a_cohosted_trip_survives_and_changes_owner(self):
        TrekMember.objects.filter(trek=self.own, user=self.other).update(role=TrekMember.Role.HOST)
        self.assertEqual(self.delete().status_code, 204)
        self.own.refresh_from_db()
        self.assertEqual(self.own.created_by_id, self.other.pk)
