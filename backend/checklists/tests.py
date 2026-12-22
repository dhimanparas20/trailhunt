"""Checklists tests: my checklist, toggles, grouping, host edits."""

from core.test_helpers import APITestBase, make_user

from .models import GeneralItem, ItemCompletion, PersonalItem


class HeldLeftAccessTests(APITestBase):
    """HELD and LEFT members keep their row but lose workspace access."""

    def test_held_member_cannot_read_checklist(self):
        self.add_member(self.participant, role="HELD")
        self.authenticate(self.participant)
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/checklist/")
        self.assertEqual(response.status_code, 403)

    def test_left_member_cannot_read_checklist(self):
        self.add_member(self.participant, role="LEFT")
        self.authenticate(self.participant)
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/checklist/")
        self.assertEqual(response.status_code, 403)

    def test_left_member_cannot_toggle_items(self):
        item = PersonalItem.objects.create(
            trek=self.trek, name="Torch", category=PersonalItem.Category.OTHER,
            applies_to_all=True, created_by=self.host,
        )
        self.add_member(self.participant, role="LEFT")
        self.authenticate(self.participant)
        response = self.client.patch(
            f"/api/v1/treks/{self.trek.slug}/checklist/{item.pk}/", {"checked": True}
        )
        self.assertEqual(response.status_code, 403)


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

    def test_member_creates_only_private_items(self):
        """Members may add their own private packing items — and nothing else."""
        self.add_member(self.participant)
        self.authenticate(self.participant)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/personal-items/",
            {"name": "My secret snack"},
        )
        self.assertEqual(response.status_code, 201, response.content)
        item = PersonalItem.objects.get(name="My secret snack")
        self.assertTrue(item.is_private)
        self.assertEqual(item.member, self.participant)
        self.assertEqual(item.created_by, self.participant)

        # They cannot touch the host's applies-to-all templates.
        template = PersonalItem.objects.create(
            trek=self.trek,
            name="Host template",
            applies_to_all=True,
            created_by=self.host,
        )
        response = self.client.delete(
            f"/api/v1/treks/{self.trek.slug}/personal-items/{template.pk}/"
        )
        self.assertEqual(response.status_code, 403)

    def test_private_items_are_invisible_to_hosts(self):
        self.add_member(self.participant)
        PersonalItem.objects.create(
            trek=self.trek,
            name="Hidden meds",
            category=PersonalItem.Category.MEDS,
            applies_to_all=False,
            is_private=True,
            member=self.participant,
            created_by=self.participant,
        )
        # The host list excludes members' private items…
        self.authenticate(self.host)
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/personal-items/?page_size=100")
        names = [row["name"] for row in response.data["items"]]
        self.assertNotIn("Hidden meds", names)
        # …and the member still sees their own.
        self.authenticate(self.participant)
        response = self.client.get(f"/api/v1/treks/{self.trek.slug}/personal-items/?page_size=100")
        names = [row["name"] for row in response.data["items"]]
        self.assertIn("Hidden meds", names)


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


class SharedItemAssignmentTests(APITestBase):
    def test_host_assigns_by_user_id(self):

        membership = self.add_member(self.participant)
        self.authenticate(self.host)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/general-items/",
            {"name": "Stove", "category": "GEAR", "quantity": "1", "assigned_to": self.participant.pk},
        )
        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["assigned_to_name"], self.participant.display_name)
        item = GeneralItem.objects.get(pk=payload["id"])
        self.assertEqual(item.assigned_to, membership)

    def test_assigning_non_member_rejected(self):
        stranger = make_user("stranger@example.com")
        self.authenticate(self.host)
        response = self.client.post(
            f"/api/v1/treks/{self.trek.slug}/general-items/",
            {"name": "Ghost item", "category": "GEAR", "assigned_to": stranger.pk},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("assigned_to", str(response.json()))


class PrivacyAndInputTests(APITestBase):
    def setUp(self):
        self.membership = self.add_member(self.participant)
        self.base = f"/api/v1/treks/{self.trek.slug}"

    def test_host_manages_own_private_items(self):
        self.authenticate(self.host)
        created = self.client.post(f"{self.base}/personal-items/", {"name": "Mine", "is_private": True})
        self.assertEqual(created.status_code, 201)
        rows = self.client.get(f"{self.base}/personal-items/").json()["items"]
        self.assertIn("Mine", [row["name"] for row in rows])
        url = f"{self.base}/personal-items/{created.json()['id']}/"
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_host_cannot_plant_private_item_on_a_member(self):
        self.authenticate(self.host)
        created = self.client.post(
            f"{self.base}/personal-items/",
            {"name": "X", "is_private": True, "member": self.participant.pk},
        )
        self.assertEqual(created.json()["member"], self.host.pk)

    def test_string_false_unticks(self):
        item = PersonalItem.objects.create(trek=self.trek, name="Torch", created_by=self.host)
        shared = GeneralItem.objects.create(
            trek=self.trek, name="Tent", created_by=self.host, assigned_to=self.membership
        )
        self.authenticate(self.participant)
        ticked = self.client.patch(f"{self.base}/checklist/{item.pk}/", {"checked": "false"})
        self.assertFalse(ticked.json()["checked"])
        done = self.client.patch(f"{self.base}/general-items/{shared.pk}/", {"done": "false"})
        self.assertFalse(done.json()["done"])

    def test_departed_members_leave_progress_and_assignment(self):
        self.membership.role = "LEFT"
        self.membership.save()
        self.authenticate(self.host)
        rows = self.client.get(f"{self.base}/checklist/progress/").json()["items"]
        self.assertEqual([row["user_id"] for row in rows], [self.host.pk])
        response = self.client.post(
            f"{self.base}/general-items/", {"name": "Pot", "assigned_to": self.participant.pk}
        )
        self.assertEqual(response.status_code, 400)
