"""Plan files and day photos: real content only, unguessable names, cheap lists."""

import re
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext

from core.test_helpers import APITestBase, FakeRedis, TempMediaMixin
from itinerary.tests import png_bytes

from .models import RANDOM_NAME, ItineraryDay, ItineraryFile
from .services import randomise_old_file_names


class PlanUploadTests(TempMediaMixin, APITestBase):
    def setUp(self):
        self.authenticate(self.host)
        self.base = f"/api/v1/treks/{self.trek.slug}/itinerary"

    def upload(self, name, content):
        data = {"title": "Plan", "file": SimpleUploadedFile(name, content)}
        return self.client.post(f"{self.base}/files/", data, format="multipart")

    def old_file(self, name="itinerary/secret-plan.pdf", content=b"%PDF-1.4 old") -> ItineraryFile:
        """A row as the previous release wrote it: own name, no size."""
        row = ItineraryFile.objects.create(
            trek=self.trek, title="Old", uploaded_by=self.host, file=ContentFile(b"x", name="x.pdf")
        )
        storage = row.file.storage
        if not storage.exists(name):
            storage.save(name, ContentFile(content))
        ItineraryFile.objects.filter(pk=row.pk).update(file=name, original_name="", size=None)
        row.refresh_from_db()
        return row

    def test_content_must_match_the_extension(self):
        for name, content in (("a.pdf", b"<html><script>"), ("a.pdf", b""), ("b.md", b"MZ\x00\x01 program")):
            with self.subTest(name=name, content=content):
                self.assertEqual(self.upload(name, content).status_code, 400)
        for name, content in (("a.pdf", b"%PDF-1.7"), ("b.pdf", b"\xef\xbb\xbf%PDF-1.4"), ("c.md", "# ✓".encode())):
            with self.subTest(name=name, content=content):
                self.assertEqual(self.upload(name, content).status_code, 201)

    def test_stored_name_is_random_and_the_download_keeps_its_own(self):
        data = self.upload("Kedarkantha plan.pdf", b"%PDF-1.7 whole file").json()
        row = ItineraryFile.objects.get(pk=data["id"])
        self.assertRegex(row.file.name, RANDOM_NAME)
        self.assertEqual((data["filename"], data["size_bytes"]), ("Kedarkantha plan.pdf", 19))
        self.assertNotIn(row.file.name.rsplit("/", 1)[-1], str(data))
        response = self.client.get(f"{self.base}/files/{row.pk}/download/")
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="Kedarkantha plan.pdf"')
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.7 whole file")

    def test_replacing_the_file_updates_name_kind_and_size(self):
        pk = self.upload("a.pdf", b"%PDF-1.7").json()["id"]
        data = self.client.patch(
            f"{self.base}/files/{pk}/", {"file": SimpleUploadedFile("b.md", b"# Hi")}, format="multipart"
        ).json()
        self.assertEqual((data["filename"], data["kind"], data["size_bytes"]), ("b.md", "MARKDOWN", 4))

    def test_day_photos_get_random_names(self):
        photo = SimpleUploadedFile("beach.png", png_bytes(), content_type="image/png")
        response = self.client.post(
            f"{self.base}/days/", {"day_number": 1, "title": "x", "image": photo}, format="multipart"
        )
        self.assertEqual(response.status_code, 201)
        self.assertRegex(ItineraryDay.objects.get().image.name, RANDOM_NAME)

    def test_download_closes_its_file(self):
        pk = self.upload("a.pdf", b"%PDF-1.7").json()["id"]
        response = self.client.get(f"{self.base}/files/{pk}/download/")
        close = response._resource_closers[0]
        self.assertFalse(close.__self__.closed)
        close()  # not response.close(): its signal also closes the test's Postgres connection
        self.assertTrue(close.__self__.closed)

    def test_list_does_not_ask_storage_or_query_per_file(self):
        self.upload("0.md", b"x")
        url = f"{self.base}/files/"
        with CaptureQueriesContext(connection) as few:
            self.client.get(url)
        count = len(few)
        for number in range(1, 6):
            self.upload(f"{number}.md", b"x")
        with (
            self.assertNumQueries(count),
            mock.patch("django.core.files.storage.FileSystemStorage.size") as size,
        ):
            self.assertEqual(self.client.get(url).json()["total"], 6)
        size.assert_not_called()

    def test_only_uploads_spend_the_upload_budget(self):
        rates = {"anon": "99/min", "user": "99/min", "upload": "1/min", "write": "99/min"}
        day = ItineraryDay.objects.create(trek=self.trek, day_number=1, title="x")
        with (
            mock.patch("core.throttling.get_redis", return_value=FakeRedis()),
            mock.patch("core.throttling.RedisThrottle.get_rate", lambda _, scope: (int(rates[scope][:-4]), 60)),
        ):
            self.assertEqual(self.upload("a.md", b"x").status_code, 201)
            self.assertEqual(self.upload("b.md", b"x").status_code, 429)
            edited = self.client.patch(f"{self.base}/days/{day.pk}/", {"title": "y"}, format="json")
            self.assertEqual(edited.status_code, 200)

    # -- moving files from before random names --------------------------------
    def test_old_files_move_once_and_keep_their_download_name(self):
        row = self.old_file()
        second = self.old_file("itinerary/second.pdf")
        storage = row.file.storage
        # Day photos wait for the job that also removes their metadata.
        day = ItineraryDay.objects.create(trek=self.trek, day_number=1, title="x")
        ItineraryDay.objects.filter(pk=day.pk).update(image="itinerary/beach.png")
        recent = ItineraryFile.objects.get(pk=self.upload("new.md", b"x").json()["id"])

        self.assertEqual(randomise_old_file_names(1), 1)
        self.assertEqual(randomise_old_file_names(10), 1)
        self.assertEqual(randomise_old_file_names(10), 0)

        name = recent.file.name
        for item in (row, second, day, recent):
            item.refresh_from_db()
        self.assertRegex(row.file.name, RANDOM_NAME)
        self.assertRegex(second.file.name, RANDOM_NAME)
        self.assertEqual(day.image.name, "itinerary/beach.png")
        self.assertEqual(recent.file.name, name)
        self.assertEqual((row.filename, row.size), ("secret-plan.pdf", 12))
        with row.file.open("rb") as handle:
            self.assertEqual(handle.read(), b"%PDF-1.4 old")
        self.assertFalse(storage.exists("itinerary/secret-plan.pdf"))

    def test_a_missing_file_does_not_hold_up_the_rest(self):
        lost, kept = self.old_file("itinerary/lost.pdf"), self.old_file("itinerary/kept.pdf")
        lost.file.storage.delete("itinerary/lost.pdf")
        with self.assertLogs("itinerary.services", "WARNING"):
            self.assertEqual(randomise_old_file_names(1), 1)
        lost.refresh_from_db()
        kept.refresh_from_db()
        self.assertEqual(lost.file.name, "itinerary/lost.pdf")
        self.assertRegex(kept.file.name, RANDOM_NAME)

    def test_a_file_two_rows_share_survives_until_both_moved(self):
        first, second = self.old_file("itinerary/same.pdf"), self.old_file("itinerary/same.pdf")
        self.assertEqual(randomise_old_file_names(1), 1)
        self.assertTrue(first.file.storage.exists("itinerary/same.pdf"))
        self.assertEqual(randomise_old_file_names(1), 1)
        self.assertFalse(first.file.storage.exists("itinerary/same.pdf"))
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertNotEqual(first.file.name, second.file.name)

    def test_a_file_replaced_during_the_move_wins(self):
        row = self.old_file()
        storage = row.file.storage
        real_save = storage.save

        def save_then_replace(name, content, max_length=None):
            saved = real_save(name, content, max_length)
            ItineraryFile.objects.filter(pk=row.pk).update(file="itinerary/newer.pdf")
            return saved

        with mock.patch("django.core.files.storage.FileSystemStorage.save", side_effect=save_then_replace):
            self.assertEqual(randomise_old_file_names(1), 0)
        row.refresh_from_db()
        self.assertEqual(row.file.name, "itinerary/newer.pdf")
        left = [name for name in storage.listdir("itinerary")[1] if re.match(RANDOM_NAME, f"itinerary/{name}")]
        self.assertEqual(len(left), 1)  # only the file old_file() itself uploaded
