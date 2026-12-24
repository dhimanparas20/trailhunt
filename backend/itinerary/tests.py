"""Itinerary tests: day plan, plan files, permissions and downloads."""

from io import BytesIO
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from core.test_helpers import APITestBase, TempMediaMixin
from treks.services import create_trek

from .models import ItineraryDay, ItineraryFile
from .serializers import MAX_FILE_MB, ItineraryFileSerializer


def png_bytes() -> bytes:
    """A real one-pixel PNG."""
    buffer = BytesIO()
    Image.new("RGB", (1, 1)).save(buffer, "PNG")
    return buffer.getvalue()


class _Base(TempMediaMixin, APITestBase):
    def setUp(self):
        self.member = self.add_member(self.participant)

    def url(self, tail: str, trek=None) -> str:
        return f"/api/v1/treks/{(trek or self.trek).slug}/itinerary/{tail}"


class DayTests(_Base):
    def make_day(self, number=1, **extra):
        return ItineraryDay.objects.create(trek=self.trek, day_number=number, title=f"Day {number}", **extra)

    def test_host_creates_reads_updates_and_deletes(self):
        self.authenticate(self.host)
        created = self.client.post(
            self.url("days/"),
            {"day_number": 1, "title": "Base camp", "description": "**walk**", "distance_km": "7.5"},
        )
        self.assertEqual(created.status_code, 201, created.json())
        pk = created.json()["id"]
        day = ItineraryDay.objects.get(pk=pk)
        self.assertEqual((day.trek, day.title, str(day.distance_km)), (self.trek, "Base camp", "7.5"))

        self.assertEqual(self.client.get(self.url(f"days/{pk}/")).json()["description"], "**walk**")
        updated = self.client.patch(self.url(f"days/{pk}/"), {"title": "Summit", "day_number": 1})
        self.assertEqual(updated.status_code, 200, updated.json())
        day.refresh_from_db()
        self.assertEqual(day.title, "Summit")

        self.assertEqual(self.client.delete(self.url(f"days/{pk}/")).status_code, 204)
        self.assertFalse(ItineraryDay.objects.exists())

    def test_list_is_paginated_in_day_order_with_a_sort_whitelist(self):
        for number in (3, 1, 2):
            self.make_day(number)
        self.authenticate(self.participant)
        body = self.client.get(self.url("days/")).json()
        self.assertEqual([row["day_number"] for row in body["items"]], [1, 2, 3])
        self.assertEqual(body["total"], 3)
        body = self.client.get(self.url("days/?sort=-day_number&page_size=2")).json()
        self.assertEqual([row["day_number"] for row in body["items"]], [3, 2])
        self.assertEqual(body["pages"], 2)

    def test_list_holds_only_this_trips_days(self):
        other = create_trek(self.other, {"title": "Other trip", "location": "Goa"})
        ItineraryDay.objects.create(trek=other, day_number=1, title="Not yours")
        self.make_day(1)
        self.authenticate(self.participant)
        body = self.client.get(self.url("days/")).json()
        self.assertEqual([row["title"] for row in body["items"]], ["Day 1"])

    def test_day_numbers_start_at_one_and_do_not_repeat(self):
        first, second = self.make_day(1), self.make_day(2)
        self.authenticate(self.host)
        for number in (0, -1, 1):
            with self.subTest(number=number):
                response = self.client.post(self.url("days/"), {"day_number": number, "title": "x"})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.patch(self.url(f"days/{second.pk}/"), {"day_number": 1}).status_code, 400)
        self.assertEqual(ItineraryDay.objects.count(), 2)
        self.assertEqual(ItineraryDay.objects.get(pk=first.pk).day_number, 1)

    def test_the_same_day_number_is_fine_on_another_trip(self):
        self.make_day(1)
        other = create_trek(self.host, {"title": "Second trip", "location": "Goa"})
        self.authenticate(self.host)
        response = self.client.post(self.url("days/", other), {"day_number": 1, "title": "x"})
        self.assertEqual(response.status_code, 201)

    def test_day_image_must_be_a_real_small_picture(self):
        self.authenticate(self.host)

        def post(upload):
            return self.client.post(
                self.url("days/"), {"day_number": 1, "title": "x", "image": upload}, format="multipart"
            )

        for upload in (
            SimpleUploadedFile("run.svg", b"<svg onload=alert(1)/>", content_type="image/svg+xml"),
            SimpleUploadedFile("fake.png", b"<html>", content_type="image/png"),
            SimpleUploadedFile("big.png", png_bytes() + b"0" * (5 * 1024 * 1024), content_type="image/png"),
        ):
            with self.subTest(upload.name):
                self.assertEqual(post(upload).status_code, 400)
        response = post(SimpleUploadedFile("ok.png", png_bytes(), content_type="image/png"))
        self.assertEqual(response.status_code, 201, response.json())
        self.assertIn("itinerary/", response.json()["image_url"])

    def test_participant_reads_but_cannot_change(self):
        day = self.make_day(1)
        self.authenticate(self.participant)
        self.assertEqual(self.client.get(self.url(f"days/{day.pk}/")).status_code, 200)
        self.assertEqual(self.client.post(self.url("days/"), {"day_number": 2, "title": "x"}).status_code, 403)
        self.assertEqual(self.client.patch(self.url(f"days/{day.pk}/"), {"title": "x"}).status_code, 403)
        self.assertEqual(self.client.delete(self.url(f"days/{day.pk}/")).status_code, 403)
        self.assertEqual(list(ItineraryDay.objects.values_list("title", flat=True)), ["Day 1"])

    def test_outsider_and_anonymous_get_nothing(self):
        day = self.make_day(1)
        self.assertEqual(self.client.get(self.url("days/")).status_code, 401)
        self.authenticate(self.other)
        self.assertEqual(self.client.get(self.url("days/")).status_code, 403)
        self.assertEqual(self.client.get(self.url(f"days/{day.pk}/")).status_code, 403)

    def test_new_day_tells_participants_only(self):
        self.authenticate(self.host)
        with mock.patch("notifications.services.notify") as notify:
            self.client.post(self.url("days/"), {"day_number": 1, "title": "x"})
        users, event = notify.call_args.args
        self.assertEqual((users, event), ([self.participant], "itinerary_updated"))


class FileTests(_Base):
    def upload(self, name="plan.md", content=b"# Plan", title="Plan", **kwargs):
        return self.client.post(
            self.url("files/", kwargs.get("trek")),
            {"title": title, "file": SimpleUploadedFile(name, content)},
            format="multipart",
        )

    def stored(self, name="plan.md", content=b"# Plan") -> ItineraryFile:
        self.authenticate(self.host)
        response = self.upload(name, content)
        self.assertEqual(response.status_code, 201, response.json())
        return ItineraryFile.objects.get(pk=response.json()["id"])

    def test_upload_records_kind_uploader_and_size(self):
        self.authenticate(self.host)
        for name, kind in (("a.md", "MARKDOWN"), ("b.MARKDOWN", "MARKDOWN"), ("c.PDF", "PDF")):
            with self.subTest(name):
                response = self.upload(name, b"12345")
                self.assertEqual(response.status_code, 201, response.json())
                data = response.json()
                self.assertEqual((data["kind"], data["size_bytes"]), (kind, 5))
                self.assertNotIn("file", data)  # no public media URL
        self.assertEqual(set(ItineraryFile.objects.values_list("uploaded_by", flat=True)), {self.host.pk})

    def test_only_markdown_and_pdf_within_the_size_cap(self):
        self.authenticate(self.host)
        for name in ("run.exe", "page.html", "plan.md.exe", "picture.svg", "noextension"):
            with self.subTest(name):
                self.assertEqual(self.upload(name).status_code, 400)
        too_big = self.upload("big.pdf", b"0" * (MAX_FILE_MB * 1024 * 1024 + 1))
        self.assertEqual(too_big.status_code, 400)
        self.assertFalse(ItineraryFile.objects.exists())

    def test_cap_of_files_per_trip(self):
        self.authenticate(self.host)
        for index in range(ItineraryFileSerializer.MAX_FILES):
            self.assertEqual(self.upload(f"{index}.md").status_code, 201)
        self.assertEqual(self.upload("extra.md").status_code, 400)
        self.assertEqual(ItineraryFile.objects.count(), ItineraryFileSerializer.MAX_FILES)
        # A full trip can still rename what it has.
        first = ItineraryFile.objects.first()
        self.assertEqual(self.client.patch(self.url(f"files/{first.pk}/"), {"title": "New"}).status_code, 200)

    def test_host_renames_and_deletes(self):
        item = self.stored()
        self.assertEqual(self.client.patch(self.url(f"files/{item.pk}/"), {"title": "Final"}).status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.title, "Final")
        self.assertEqual(self.client.delete(self.url(f"files/{item.pk}/")).status_code, 204)
        self.assertFalse(ItineraryFile.objects.exists())

    def test_list_filters_by_kind(self):
        self.stored("a.md")
        self.stored("b.pdf", b"%PDF-1.4")
        self.authenticate(self.participant)
        body = self.client.get(self.url("files/?kind=PDF")).json()
        self.assertEqual([row["filename"] for row in body["items"]], ["b.pdf"])

    def test_participant_reads_markdown_and_downloads(self):
        item = self.stored("route.md", "# Route ✓".encode())
        self.authenticate(self.participant)
        content = self.client.get(self.url(f"files/{item.pk}/content/")).json()
        self.assertEqual((content["content"], content["filename"]), ("# Route ✓", "route.md"))

        response = self.client.get(self.url(f"files/{item.pk}/download/"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/markdown")
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="route.md"')
        self.assertEqual(b"".join(response.streaming_content), "# Route ✓".encode())

    def test_pdf_downloads_but_has_no_inline_content(self):
        item = self.stored("map.pdf", b"%PDF-1.4 data")
        self.authenticate(self.participant)
        self.assertEqual(self.client.get(self.url(f"files/{item.pk}/content/")).status_code, 400)
        response = self.client.get(self.url(f"files/{item.pk}/download/"))
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4 data")

    def test_file_missing_on_disk_is_404_not_a_crash(self):
        item = self.stored()
        item.file.storage.delete(item.file.name)
        self.assertEqual(self.client.get(self.url(f"files/{item.pk}/content/")).status_code, 404)
        self.assertEqual(self.client.get(self.url(f"files/{item.pk}/download/")).status_code, 404)

    def test_participant_cannot_upload_rename_or_delete(self):
        item = self.stored()
        self.authenticate(self.participant)
        self.assertEqual(self.upload().status_code, 403)
        self.assertEqual(self.client.patch(self.url(f"files/{item.pk}/"), {"title": "x"}).status_code, 403)
        self.assertEqual(self.client.delete(self.url(f"files/{item.pk}/")).status_code, 403)
        self.assertEqual(list(ItineraryFile.objects.values_list("title", flat=True)), ["Plan"])

    def test_nobody_outside_the_trip_can_download(self):
        item = self.stored()
        for user, status in ((None, 401), (self.other, 403)):
            self.authenticate(user)
            for tail in ("", "content/", "download/"):
                with self.subTest(user=user, tail=tail):
                    self.assertEqual(self.client.get(self.url(f"files/{item.pk}/{tail}")).status_code, status)

    def test_a_file_cannot_be_fetched_through_another_trip(self):
        item = self.stored()
        other = create_trek(self.other, {"title": "Other trip", "location": "Goa"})
        self.authenticate(self.other)
        for tail in ("", "content/", "download/"):
            with self.subTest(tail=tail):
                self.assertEqual(self.client.get(self.url(f"files/{item.pk}/{tail}", other)).status_code, 404)

    def test_upload_tells_participants_only(self):
        self.authenticate(self.host)
        with mock.patch("notifications.services.notify") as notify:
            self.upload()
        users, event = notify.call_args.args
        self.assertEqual((users, event), ([self.participant], "new_document"))
