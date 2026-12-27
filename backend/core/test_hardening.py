"""Guards added after the December 2026 review: sessions, logins, files, limits."""

import io
from datetime import timedelta
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from core import checks, images, login_guard, maintenance
from core.test_email_features import MailTestCase
from core.test_helpers import DEFAULT_PASSWORD, APITestBase, FakeRedis, make_user, png_bytes
from notifications.models import Notification, PushSubscription
from tasks import email_tasks
from tasks.notifications_tasks import send_notification
from treks.models import JoinRequest, Trek, TrekDailyInterest, TrekMember
from users.models import User
from users.services import get_or_create_google_user

ENDPOINT = "https://push.example.com/1"
GPS = 0x8825


class FakeStoreCase(APITestBase):
    def setUp(self):
        self.store = FakeRedis()
        for target in ("users.tokens.get_redis", "core.login_guard.get_redis", "core.redis_util.get_redis"):
            patcher = mock.patch(target, return_value=self.store)
            patcher.start()
            self.addCleanup(patcher.stop)

    def sign_in(self, user) -> RefreshToken:
        token = RefreshToken.for_user(user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
        return token

    def refresh(self, token):
        return APIClient().post("/api/token/refresh/", {"refresh": str(token)})


def photo(fmt="JPEG", size=(900, 600), **save) -> bytes:
    exif = Image.Exif()
    exif[0x010E] = "SECRET-PLACE"
    exif.get_ifd(GPS)[1] = "N"
    out = io.BytesIO()
    Image.new("RGB", size, "teal").save(out, fmt, exif=exif, **save)
    return out.getvalue()


class SessionTests(FakeStoreCase):
    def test_logout_ends_the_session_and_only_that_browsers_alerts(self):
        token = self.sign_in(self.host)
        for user, endpoint in ((self.host, ENDPOINT), (self.host, ENDPOINT + "/b"), (self.other, ENDPOINT + "/c")):
            PushSubscription.objects.create(user=user, endpoint=endpoint, p256dh="k", auth_key="a")
        payload = {"refresh": str(token), "push_endpoint": ENDPOINT}
        self.assertEqual(APIClient().post("/api/v1/auth/logout/", payload).status_code, 204)
        self.assertEqual(self.refresh(token).status_code, 401)
        self.assertEqual(PushSubscription.objects.count(), 2)
        # Signing out twice, or with a token of nobody, is not an error.
        self.assertEqual(APIClient().post("/api/v1/auth/logout/", payload).status_code, 204)
        self.assertEqual(APIClient().post("/api/v1/auth/logout/", {"refresh": "x"}).status_code, 204)

    def test_a_logout_token_cannot_remove_someone_elses_alerts(self):
        PushSubscription.objects.create(user=self.other, endpoint=ENDPOINT, p256dh="k", auth_key="a")
        payload = {"refresh": str(RefreshToken.for_user(self.host)), "push_endpoint": ENDPOINT}
        APIClient().post("/api/v1/auth/logout/", payload)
        self.assertEqual(PushSubscription.objects.count(), 1)

    def test_a_password_change_ends_older_access_tokens_too(self):
        with mock.patch("rest_framework_simplejwt.tokens.aware_utcnow", return_value=timezone.now() - timedelta(minutes=2)):
            old = self.sign_in(self.host)
        body = {"current_password": DEFAULT_PASSWORD, "new_password": "Another!2345", "new_password_confirm": "Another!2345"}
        fresh = self.client.post("/api/v1/users/me/password/", body).json()
        self.assertEqual(self.client.get("/api/v1/users/me/").status_code, 401)
        self.assertEqual(self.refresh(old).status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {fresh['access']}")
        self.assertEqual(self.client.get("/api/v1/users/me/").status_code, 200)

    def test_refreshing_after_the_account_is_gone_is_401(self):
        user = make_user("gone@example.com")
        token = RefreshToken.for_user(user)
        user.delete()
        self.assertEqual(self.refresh(token).status_code, 401)


class GoogleClaimTests(FakeStoreCase):
    claims = {"email": "victim@example.com", "name": "Real Owner"}

    def test_an_unproven_account_loses_its_password_and_sessions(self):
        squatter = make_user("victim@example.com")
        token = RefreshToken.for_user(squatter)
        PushSubscription.objects.create(user=squatter, endpoint=ENDPOINT, p256dh="k", auth_key="a")
        user, created = get_or_create_google_user(self.claims)
        self.assertEqual((user.pk, created), (squatter.pk, False))
        user.refresh_from_db()
        self.assertFalse(user.has_usable_password())
        self.assertEqual(self.refresh(token).status_code, 401)
        self.assertFalse(user.push_subscriptions.exists())

    def test_admins_keep_their_password(self):
        make_user("victim@example.com", is_staff=True)
        user, _ = get_or_create_google_user(self.claims)
        user.refresh_from_db()
        self.assertTrue(user.has_usable_password())


@override_settings(LOGIN_GUARD=True)
class LoginGuardTests(FakeStoreCase):
    def login(self, password, ip="10.0.0.1"):
        body = {"email": "host@example.com", "password": password}
        return self.client.post("/api/token/", body, REMOTE_ADDR=ip).status_code

    def test_api_login_locks_one_address_not_the_owner(self):
        codes = [self.login("wrong") for _ in range(login_guard.MAX_PER_ADDRESS + 1)]
        self.assertEqual(codes[-2:], [401, 429])
        self.assertEqual(self.login(DEFAULT_PASSWORD), 429)
        self.assertEqual(self.login(DEFAULT_PASSWORD, ip="10.0.0.2"), 200)

    def test_guesses_from_many_addresses_lock_the_account(self):
        with mock.patch.object(login_guard, "MAX_PER_ACCOUNT", 3):
            codes = [self.login("wrong", ip=f"10.0.1.{n}") for n in range(4)]
        self.assertEqual(codes, [401, 401, 401, 429])

    def test_a_right_password_clears_the_count(self):
        for _ in range(3):
            self.login("wrong")
        self.login(DEFAULT_PASSWORD)
        self.assertEqual(self.store.store, {})

    def test_admin_login_is_limited(self):
        body = {"username": "host@example.com", "password": "wrong"}
        for _ in range(login_guard.MAX_PER_ADDRESS):
            self.assertEqual(self.client.post("/admin/login/", body, format="multipart").status_code, 200)
        self.assertEqual(self.client.post("/admin/login/", body, format="multipart").status_code, 429)

    def test_admin_login_still_works(self):
        make_user("boss@example.com", is_staff=True, is_superuser=True)
        body = {"username": "boss@example.com", "password": DEFAULT_PASSWORD, "next": "/admin/"}
        self.assertEqual(self.client.post("/admin/login/", body, format="multipart").status_code, 302)
        self.assertEqual(self.client.get("/admin/login/").status_code, 302)

    def test_admin_can_vouch_for_an_email(self):
        boss = make_user("boss@example.com", is_staff=True, is_superuser=True)
        guest = make_user("guest@example.com")
        self.client.force_login(boss)
        body = {"action": "mark_email_verified", "_selected_action": [guest.pk], "index": 0}
        response = self.client.post("/admin/users/user/", body, format="multipart", follow=True)
        self.assertContains(response, "1 email(s) marked as verified.")
        guest.refresh_from_db()
        boss.refresh_from_db()
        self.assertTrue(guest.email_verified)
        self.assertFalse(boss.email_verified)


class ImageTests(FakeStoreCase):
    def set_cover(self, data, name="IMG at home.jpg"):
        self.authenticate(self.host)
        file = SimpleUploadedFile(name, data, content_type="image/jpeg")
        return self.client.patch(f"/api/v1/treks/{self.trek.slug}/", {"cover_image": file}, format="multipart")

    def stored(self) -> bytes:
        self.trek.refresh_from_db()
        return default_storage.open(self.trek.cover_image.name).read()

    def test_no_format_keeps_its_metadata_or_name(self):
        extra = {"append_images": [Image.new("RGB", (900, 600))]}
        for fmt, save in (("JPEG", {"comment": b"SECRET-PLACE"}), ("PNG", {}), ("WEBP", {}), ("MPO", extra), ("TIFF", {})):
            with self.subTest(fmt=fmt):
                raw = photo(fmt, **({"save_all": True, **save} if fmt == "MPO" else save))
                self.assertIn(b"SECRET-PLACE", raw)
                self.assertEqual(self.set_cover(raw, f"IMG at home.{fmt.lower()}").status_code, 200)
                self.assertNotIn(b"SECRET-PLACE", self.stored())
                self.assertRegex(self.trek.cover_image.name, images.CLEAN_NAME)

    def test_huge_or_broken_images_are_refused(self):
        with mock.patch.object(Image, "MAX_IMAGE_PIXELS", 100_000):
            self.assertEqual(self.set_cover(photo()).status_code, 400)
        self.assertEqual(self.set_cover(photo()[:900]).status_code, 400)

    def test_old_uploads_are_cleaned_once(self):
        name = default_storage.save("covers/IMG_1.jpg", ContentFile(photo()))
        bad = default_storage.save("avatars/broken.jpg", ContentFile(b"nope"))
        Trek.objects.filter(pk=self.trek.pk).update(cover_image=name)
        type(self.host.profile).objects.filter(user=self.host).update(avatar=bad)
        self.assertEqual(images.clean_old_images(), 1)
        self.assertNotIn(b"SECRET-PLACE", self.stored())
        self.assertFalse(default_storage.exists(name))
        self.assertTrue(default_storage.exists(bad))  # kept: it may still be somebody's file
        self.assertEqual(images.clean_old_images(), 0)

    def test_files_go_with_their_row_and_when_replaced(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.set_cover(photo())
        self.trek.refresh_from_db()
        first = [self.trek.cover_image.name, self.trek.cover_thumbnail.name]
        with self.captureOnCommitCallbacks(execute=True):
            self.set_cover(photo())
        self.trek.refresh_from_db()
        second = [self.trek.cover_image.name, self.trek.cover_thumbnail.name]
        self.assertEqual([default_storage.exists(n) for n in first + second], [False, False, True, True])
        with self.captureOnCommitCallbacks(execute=True):
            self.trek.title = "Same photo"
            self.trek.save()
        self.assertTrue(default_storage.exists(second[0]))
        with self.captureOnCommitCallbacks(execute=True):
            self.trek.delete()
        self.assertEqual([default_storage.exists(n) for n in second], [False, False])

    def test_a_shared_file_stays_until_its_last_row(self):
        name = default_storage.save("covers/shared.png", ContentFile(png_bytes()))
        twin = Trek.objects.create(created_by=self.host, title="Twin", slug="twin", join_code="TWINTWIN")
        Trek.objects.filter(pk__in=[twin.pk, self.trek.pk]).update(cover_image=name)
        with self.captureOnCommitCallbacks(execute=True):
            Trek.objects.get(pk=twin.pk).delete()
        self.assertTrue(default_storage.exists(name))


class MediaTypeTests(SimpleTestCase):
    def test_the_extension_decides_the_type(self):
        from core.storage import MediaStorage

        storage = MediaStorage(bucket_name="x")
        page = ContentFile(b"<script>", name="x.html")
        page.content_type = "text/html"
        params = storage._get_write_parameters("itinerary/x.html", page)
        self.assertEqual((params["ContentType"], params["ContentDisposition"]), ("application/octet-stream", "attachment"))
        self.assertEqual(storage._get_write_parameters("a/x.md", page)["ContentType"], "text/plain; charset=utf-8")
        self.assertEqual(storage._get_write_parameters("a/x.jpg", page)["ContentType"], "image/jpeg")

    def test_every_accepted_video_plays(self):
        from core.storage import CONTENT_TYPES
        for extension in (".mp4", ".m4v", ".mov", ".webm"):
            self.assertTrue(CONTENT_TYPES[extension].startswith("video/"), extension)


class PushLimitTests(FakeStoreCase):
    def register(self, endpoint):
        body = {"endpoint": endpoint, "keys": {"p256dh": "k", "auth": "a"}}
        return self.client.post("/api/v1/notifications/subscriptions/", body, format="json").status_code

    def test_only_ten_browsers_and_only_push_services(self):
        self.authenticate(self.host)
        self.assertEqual(self.register("https://attacker.example.net/x"), 400)
        self.assertEqual(self.register("https://evilpush.example.com.attacker.net/x"), 400)
        for number in range(12):
            self.assertEqual(self.register(f"{ENDPOINT}{number}"), 201)
        left = set(PushSubscription.objects.values_list("endpoint", flat=True))
        self.assertEqual(left, {f"{ENDPOINT}{number}" for number in range(2, 12)})

    def test_two_workers_send_once(self):
        row = Notification.objects.create(user=self.host, event="poll", title="x")

        def other_worker_first(*args, **kwargs):
            Notification.objects.filter(pk=row.pk).update(attempts=1)
            return row

        with (
            mock.patch("notifications.services.deliver_notification") as deliver,
            mock.patch("django.db.models.query.QuerySet.first", side_effect=other_worker_first),
        ):
            result = send_notification.call_local(row.pk)
        self.assertEqual(result["status"], "taken")
        deliver.assert_not_called()


class MailLimitTests(MailTestCase):
    def setUp(self):
        super().setUp()
        self.verify(self.host)

    def alert(self, title="Hello", event="announcement", detail="", url="/trek/x"):
        email_tasks.send_alert_email.call_local(self.host.pk, event, title, detail, url, "")

    def test_repeats_and_daily_limit(self):
        self.alert("Asks", "connection_request")
        self.alert("Asks", "connection_request")
        self.assertEqual(len(self.outbox), 1)
        with mock.patch.object(email_tasks, "ALERTS_PER_USER_PER_DAY", 3):
            for number in range(6):
                self.alert(f"News {number}")
        self.assertEqual(len(self.outbox), 3)

    @override_settings(ALERT_EMAILS_PER_DAY=2)
    def test_everyone_together_has_a_limit(self):
        for number in range(5):
            self.alert(f"News {number}")
        self.assertEqual(len(self.outbox), 2)

    def test_a_failed_send_can_be_retried(self):
        with mock.patch("core.mail.deliver", side_effect=OSError), self.assertRaises(OSError):
            self.alert()
        self.alert()
        self.assertEqual(len(self.outbox), 1)


class VisibilityTests(FakeStoreCase):
    def test_a_rejected_or_withdrawn_request_no_longer_opens_the_profile(self):
        request = JoinRequest.objects.create(trek=self.trek, user=self.other)
        self.authenticate(self.host)
        url = f"/api/v1/people/{self.other.pk}/"
        for status, code in (("PENDING", 200), ("WAITLISTED", 200), ("REJECTED", 404), ("WITHDRAWN", 404)):
            JoinRequest.objects.filter(pk=request.pk).update(status=status)
            self.assertEqual(self.client.get(url).status_code, code, status)

    def test_someone_on_hold_can_leave(self):
        membership = self.add_member(self.other, role=TrekMember.Role.HELD)
        self.authenticate(self.other)
        self.assertEqual(self.client.post(f"/api/v1/treks/{self.trek.slug}/members/leave/", {}).status_code, 200)
        membership.refresh_from_db()
        self.assertEqual(membership.role, TrekMember.Role.LEFT)

    def test_unlisted_finished_trips_stay_private(self):
        Trek.objects.filter(pk=self.trek.pk).update(status=Trek.Status.COMPLETED, is_listed=False)
        self.assertEqual(self.client.get(f"/api/v1/hosts/{self.host.pk}/").json()["treks"], [])
        self.assertEqual(self.client.get(f"/api/v1/treks/{self.trek.slug}/reviews/").status_code, 404)
        self.authenticate(self.host)
        self.assertEqual(self.client.get(f"/api/v1/treks/{self.trek.slug}/reviews/").status_code, 200)


class MaintenanceTests(FakeStoreCase):
    def test_old_rows_go_and_one_failure_does_not_stop_the_rest(self):
        old = timezone.now() - timedelta(days=100)
        for status in ("FAILED", "PENDING"):
            row = Notification.objects.create(user=self.host, event="poll", title="x", status=status)
            Notification.objects.filter(pk=row.pk).update(created_at=old)
        TrekDailyInterest.objects.create(trek=self.trek, day=old.date())
        TrekDailyInterest.objects.create(trek=self.trek, day=timezone.localdate())
        steps = {"broken": mock.Mock(side_effect=ValueError), **maintenance.STEPS}
        with mock.patch.object(maintenance, "STEPS", steps):
            self.assertEqual(maintenance.run(), ["broken"])
        self.assertEqual(list(Notification.objects.values_list("status", flat=True)), ["PENDING"])
        self.assertEqual(TrekDailyInterest.objects.count(), 1)


class LeakedSecretTests(SimpleTestCase):
    def test_only_the_setting_is_named(self):
        import hashlib

        digest = hashlib.sha256(b"leaked-value").hexdigest()[:20]
        with mock.patch.dict(checks._LEAKED, {"DJANGO_SECRET_KEY": digest}), override_settings(SECRET_KEY="leaked-value"):
            found = [str(w) for w in checks.leaked_secrets() if "DJANGO_SECRET_KEY" in str(w)]
        self.assertEqual(len(found), 1)
        self.assertNotIn("leaked-value", found[0])


class DemoAccountTests(APITestBase):
    def test_demo_accounts_lock_except_admins_and_proven_owners(self):
        from importlib import import_module

        from django.apps import apps

        demo = make_user("meera@trailhunt.in")
        admin = make_user("paras@trailhunt.in", is_staff=True)
        owner = make_user("isha@trailhunt.in")
        User.objects.filter(pk=owner.pk).update(verified_email_hash=owner.email_hash)
        import_module("users.migrations.0010_lock_demo_accounts").lock(apps, None)
        for user, usable in ((demo, False), (admin, True), (owner, True), (self.host, True)):
            user.refresh_from_db()
            self.assertEqual(user.has_usable_password(), usable, user.email)


class PublicPagesTests(APITestBase):
    def test_robots_allows_the_api_the_app_needs(self):
        body = self.client.get("/robots.txt").content.decode()
        self.assertIn("Disallow: /admin/", body)
        self.assertNotIn("Disallow: /api/v1", body)
