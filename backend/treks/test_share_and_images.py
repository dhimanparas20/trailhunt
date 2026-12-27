import io
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from core.test_helpers import APITestBase
from tasks.image_tasks import backfill_thumbnails_task
from treks.models import Trek
from treks.services import create_trek


def photo(size=(3000, 2000), name="cover.jpg"):
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (31.0, 6.0, 0.0)}  # GPS block
    exif[0x0110] = "Phone camera"
    out = io.BytesIO()
    Image.new("RGB", size, "orange").save(out, "JPEG", exif=exif)
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(), FRONTEND_URL="https://trailhunt.example")
class CoverAndShareTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.trek = create_trek(self.host, {"title": "Rafting <b>", "is_listed": True, "cover_image": photo()})

    def open(self, field):
        with field.open("rb") as handle:
            image = Image.open(handle)
            image.load()
        return image

    def test_uploads_are_resized_and_stripped_of_location(self):
        cover = self.open(self.trek.cover_image)
        self.assertEqual(max(cover.size), 1600)
        self.assertEqual(dict(cover.getexif()), {})
        self.assertEqual(max(self.open(self.trek.cover_thumbnail).size), 640)

    def test_replacing_the_cover_through_the_api_renews_the_thumbnail(self):
        old = self.trek.cover_thumbnail.name
        self.authenticate(self.host)
        url = f"/api/v1/treks/{self.trek.slug}/"
        response = self.client.patch(url, {"cover_image": photo(name="second.jpg")}, format="multipart")
        self.assertEqual(response.status_code, 200)
        self.trek.refresh_from_db()
        self.assertNotEqual(self.trek.cover_thumbnail.name, old)
        self.assertEqual(max(self.open(self.trek.cover_thumbnail).size), 640)

    def test_old_covers_get_thumbnails(self):
        Trek.objects.filter(pk=self.trek.pk).update(cover_thumbnail="")
        self.assertEqual(backfill_thumbnails_task.call_local(), 1)
        self.trek.refresh_from_db()
        self.assertTrue(self.trek.cover_thumbnail)

    def test_preview_has_escaped_trip_details(self):
        html = self.client.get(f"/share/trips/{self.trek.slug}/").content.decode()
        self.assertIn("Rafting &lt;b&gt;", html)
        self.assertNotIn("<b>", html)
        self.assertIn("treks/thumbs/", html)
        self.assertIn(f"https://trailhunt.example/treks/{self.trek.slug}", html)

    def test_hidden_trips_have_no_preview(self):
        for change in ({"is_listed": False}, {"status": "DRAFT"}, {"status": "CANCELLED"}):
            Trek.objects.filter(pk=self.trek.pk).update(is_listed=True, status="PLANNING")
            Trek.objects.filter(pk=self.trek.pk).update(**change)
            self.assertEqual(self.client.get(f"/share/trips/{self.trek.slug}/").status_code, 404, change)
