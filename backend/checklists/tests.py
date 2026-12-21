"""Checklists tests: my checklist, toggles, grouping, host edits."""

from core.test_helpers import APITestBase

from .models import GeneralItem, ItemCompletion, PersonalItem


class MyChecklistTests(APITestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.for_all = PersonalItem.objects.create(
            trek=cls.trek, name="Down jacket", category=PersonalItem.Category.CLOTHING,
            created_by=cls.host,
        )
        cls.for_participant = PersonalItem.objects.create(
            trek=cls.trek, name="Camera", category=PersonalItem.Category.ELECTRONICS,
            applies_to_all=False, member=cls.participant, created_by=cls.host,
        )
        cls.for_other = PersonalItem.objects.create(
            trek=cls.trek, name="Someone else's item", category=PersonalItem.Category.OTHER,
            applies_to_all=False, member=cls.other, created_by=cls.host,
        )

    def test_checklist_requires_membership(self):
        self.authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/v1/treks/{self.trek.slug}/checklist/").status_code, 403)

    def test_checklist_shows_only_my_items(self):
        self.add_member(self.participant)
        self.authenticate(self.participant)
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/checklist/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        names = {item["name"] for item in payload["items"]}
        self.assertIn("Down jacket", names)
        self.assertIn("Camera", names)
        self.assertNotIn("Someone else's item", names)

    def test_toggle_is_upsert(self):
        self.add_member(self.participant)
        self.authenticate(self.participant)
        url = f"/api/v1/treks/{self.trek.slug}/checklist/{self.for_all.pk}/"
        first = self.client.patch(url, {"checked": True}, format="json")
        self.client.patch(url, {"checked": True}, format="json")
        third = self.client.patch(url, {"checked": False}, format="json")
        self.assertEqual(first.status_code, 200)
        self.assertTrue(first.json()["checked"])
        self.assertFalse(third.json()["checked"])
        self.assertEqual(ItemCompletion.objects.filter(item=self.for_all, user=self.participant).count(), 1)

    def test_group_by_category(self):
        self.add_member(self.participant)
        self.authenticate(self.participant)
        response = self.client.get(
            f"/api/v1/treks/{self.trek.slug}/checklist/", {"group_by": "category"}
        )
        payload = response.json()
        self.assertEqual(payload["grouped_by"], "category")
        categories = {group["category"] for group in payload["items"]}
        self.assertIn(PersonalItem.Category.CLOTHING, categories)
        for group in payload["items"]:
            self.assertIn("packed", group)
            self.assertIn("total", group)


class HostManagementTests(APITestBase):
    def test_personal_items_require_member_when_not_for_all(self):
        self.authenticate(self.host)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/personal-items/",
            {"name": "Thing", "applies_to_all": False},
        )
        self.assertEqual(response.status_code, 400)

    def test_organizer_can_create_for_all(self):
        self.authenticate(self.host)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/personal-items/",
            {"name": "Water bottle", "category": "OTHER"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            PersonalItem.objects.filter(trek=self.trek, name="Water bottle", applies_to_all=True).exists()
        )

    def test_member_cannot_manage_personal_items(self):
        self.add_member(self.participant)
        self.authenticate(self.participant)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/personal-items/",
            {"name": "Sneaky item"},
        )
        self.assertEqual(response.status_code, 403)


class GeneralItemTests(APITestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.participant_membership = cls.add_member(cls.participant)
        cls.item = GeneralItem.objects.create(
            trek=cls.trek, name="Tent", category=GeneralItem.Category.GEAR,
            assigned_to=cls.participant_membership, created_by=cls.host,
        )

    def test_assignee_can_toggle_done(self):
        self.authenticate(self.participant)
        response = self.client.patch(
            f"/api/v1/treks/{self.trek.slug}/general-items/{self.item.pk}/", {"done": True}
        )
        self.assertEqual(response.status_code, 200)
        self.item.refresh_from_db()
        self.assertTrue(self.item.done)
        self.assertEqual(self.item.done_by, self.participant)

    def test_other_member_cannot_toggle(self):
        self.add_member(self.other)
        self.authenticate(self.other)
        response = self.client.patch(
            f"/api/v1/treks/{self.trek.slug}/general-items/{self.item.pk}/", {"done": True}
        )
        self.assertEqual(response.status_code, 403)

    def test_my_assignments_show_in_checklist(self):
        self.authenticate(self.participant)
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/checklist/")
        general = response.json()["general_items"]
        self.assertEqual(len(general), 1)
        self.assertEqual(general[0]["name"], "Tent")
