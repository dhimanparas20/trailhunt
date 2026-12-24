"""Users tests: register, encryption at rest, auth, me, password, Google."""

from datetime import date, timedelta
from unittest import mock

from django.db import connection
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from core.crypto import lookup_hash
from core.test_helpers import DEFAULT_PASSWORD, APITestBase, make_user

from .models import User, years_between


def raw_column(table: str, column: str, pk: int) -> str:
    """Read a column straight from the database (skips field decryption)."""
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {column} FROM {table} WHERE id = %s", [pk])
        row = cursor.fetchone()
    return row[0] if row else ""


class RegisterTests(APITestBase):
    def test_register_creates_user_tokens_and_encrypted_email(self):
        payload = {
            "email": "new@example.com",
            "password": DEFAULT_PASSWORD,
            "password_confirm": DEFAULT_PASSWORD,
            "first_name": "New",
            "display_name": "Newbie",
            "date_of_birth": "1995-05-20",
        }
        response = self.client.post("/api/v1/auth/register/", payload)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertIn("access", data)
        self.assertIn("refresh", data)
        self.assertEqual(data["email"], "new@example.com")

        user = User.objects.get(email_hash=lookup_hash("new@example.com"))
        self.assertEqual(user.email, "new@example.com")
        # At rest the column is ciphertext.
        stored = raw_column("users_user", "email", user.pk)
        self.assertNotEqual(stored, "new@example.com")
        self.assertNotIn("new@example.com", stored)

    def test_register_accepts_optional_gender(self):
        payload = {
            "email": "gendered@example.com",
            "password": DEFAULT_PASSWORD,
            "password_confirm": DEFAULT_PASSWORD,
            "display_name": "G",
            "gender": "FEMALE",
            "date_of_birth": "1995-05-20",
        }
        response = self.client.post("/api/v1/auth/register/", payload)
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email_hash=lookup_hash("gendered@example.com"))
        self.assertEqual(user.profile.gender, "FEMALE")

        # Still optional — blank/omitted stays UNSET.
        payload2 = {
            "email": "ungendered@example.com",
            "date_of_birth": "1995-05-20",
            "password": DEFAULT_PASSWORD,
            "password_confirm": DEFAULT_PASSWORD,
        }
        response2 = self.client.post("/api/v1/auth/register/", payload2)
        self.assertEqual(response2.status_code, 201)
        user2 = User.objects.get(email_hash=lookup_hash("ungendered@example.com"))
        self.assertEqual(user2.profile.gender, "")

    def test_me_patch_updates_gender(self):
        self.authenticate(self.host)
        response = self.client.patch(
            "/api/v1/users/me/", {"profile": {"gender": "OTHER"}}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.host.profile.refresh_from_db()
        self.assertEqual(self.host.profile.gender, "OTHER")
        # And it reads back through the private serializer.
        me = self.client.get("/api/v1/users/me/").json()
        self.assertEqual(me["profile"]["gender"], "OTHER")

    def test_register_duplicate_email_rejected(self):
        self.client.post(
            "/api/v1/auth/register/",
            {
                "email": "dup@example.com",
                "date_of_birth": "1995-05-20",
                "password": DEFAULT_PASSWORD,
                "password_confirm": DEFAULT_PASSWORD,
            },
        )
        response = self.client.post(
            "/api/v1/auth/register/",
            {
                "email": "DUP@example.com",
                "date_of_birth": "1995-05-20",
                "password": DEFAULT_PASSWORD,
                "password_confirm": DEFAULT_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_register_password_mismatch(self):
        response = self.client.post(
            "/api/v1/auth/register/",
            {"email": "a@example.com", "password": "onepass123", "password_confirm": "otherpass123"},
        )
        self.assertEqual(response.status_code, 400)

    def test_login_with_email_and_password(self):
        response = self.client.post(
            "/api/token/", {"email": "host@example.com", "password": DEFAULT_PASSWORD}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.json())


class MeTests(APITestBase):
    def test_me_requires_auth(self):
        self.assertEqual(self.client.get("/api/v1/users/me/").status_code, 401)

    def test_me_returns_own_data(self):
        self.authenticate(self.participant)
        response = self.client.get("/api/v1/users/me/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["email"], "participant@example.com")
        self.assertIn("profile", data)

    def test_me_patch_updates_profile_and_encrypts_phone(self):
        self.authenticate(self.participant)
        response = self.client.patch(
            "/api/v1/users/me/",
            {"profile": {"display_name": "Trail Blazer", "phone": "+91 98100 00000"}},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.participant.profile.refresh_from_db()
        self.assertEqual(self.participant.profile.phone, "+91 98100 00000")
        stored = raw_column("users_userprofile", "phone", self.participant.profile.pk)
        self.assertNotIn("98100", stored)

    def test_me_cannot_touch_protected_fields(self):
        self.authenticate(self.participant)
        response = self.client.patch(
            "/api/v1/users/me/",
            {"is_staff": True, "email": "hacker@example.com"},
            format="json",
        )
        self.participant.refresh_from_db()
        self.assertFalse(self.participant.is_staff)
        self.assertEqual(self.participant.email, "participant@example.com")
        self.assertEqual(response.status_code, 200)


class PasswordTests(APITestBase):
    def test_change_password(self):
        self.authenticate(self.participant)
        response = self.client.post(
            "/api/v1/users/me/password/",
            {
                "current_password": DEFAULT_PASSWORD,
                "new_password": "BrandNew!456",
                "new_password_confirm": "BrandNew!456",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.participant.refresh_from_db()
        self.assertTrue(self.participant.check_password("BrandNew!456"))

    def test_change_password_wrong_current(self):
        self.authenticate(self.participant)
        response = self.client.post(
            "/api/v1/users/me/password/",
            {"current_password": "nope", "new_password": "BrandNew!456", "new_password_confirm": "BrandNew!456"},
        )
        self.assertEqual(response.status_code, 400)


class GoogleAuthTests(APITestBase):
    def test_google_auth_creates_and_reuses_user(self):
        claims = {
            "email": "googler@example.com",
            "email_verified": True,
            "name": "Google Trekker",
            "iss": "https://accounts.google.com",
        }
        with mock.patch("users.services.verify_google_id_token", return_value=claims):
            first = self.client.post("/api/v1/auth/google/", {"credential": "tok"})
            second = self.client.post("/api/v1/auth/google/", {"credential": "tok"})
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertIn("access", first.json())

    def test_google_auth_rejects_bad_token(self):
        with mock.patch("users.services.verify_google_id_token", return_value=None):
            response = self.client.post("/api/v1/auth/google/", {"credential": "bad"})
        self.assertEqual(response.status_code, 400)


class CryptoTests(APITestBase):
    def test_lookup_hash_normalizes_and_is_purpose_bound(self):
        self.assertEqual(lookup_hash("  A@B.COM "), lookup_hash("a@b.com"))
        self.assertNotEqual(lookup_hash("a@b.com"), lookup_hash("a@b.com", purpose="reset"))


class HostProfileTests(APITestBase):
    def test_host_profile_is_public(self):
        response = self.client.get(f"/api/v1/hosts/{self.host.pk}/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["display_name"], self.host.display_name)
        self.assertGreaterEqual(payload["stats"]["treks_hosted"], 1)
        self.assertFalse(payload["can_review"])  # anonymous caller
        self.assertFalse(payload["is_my_profile"])

        # A non-host user has no public host profile.
        other = make_user("notahost@example.com")
        self.assertEqual(self.client.get(f"/api/v1/hosts/{other.pk}/").status_code, 404)

    def test_profile_links_crud_and_encrypted_at_rest(self):
        self.authenticate(self.host)
        create = self.client.post(
            "/api/v1/users/me/links/",
            {"kind": "INSTAGRAM", "label": "My insta", "value": "@trailhunt"},
            format="json",
        )
        self.assertEqual(create.status_code, 201)
        link_id = create.json()["id"]
        self.assertEqual(create.json()["value"], "@trailhunt")

        # At rest the value is ciphertext.
        stored = raw_column("users_profilelink", "value", link_id)
        self.assertNotIn("trailhunt", stored)

        listing = self.client.get("/api/v1/users/me/links/")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.json()["items"]), 1)

        delete = self.client.delete(f"/api/v1/users/me/links/{link_id}/")
        self.assertEqual(delete.status_code, 204)

    def test_only_participants_can_review_and_host_can_reply(self):
        from .models import HostReview

        self.add_member(self.participant)
        # Someone who never joined this host's trek cannot review.
        stranger = make_user("stranger@example.com")
        self.authenticate(stranger)
        denied = self.client.post(
            f"/api/v1/hosts/{self.host.pk}/reviews/",
            {"rating": "5", "comment": "great"},
        )
        self.assertEqual(denied.status_code, 403)

        # A participant can; the host profile shows the rating; host replies once.
        self.authenticate(self.participant)
        created = self.client.post(
            f"/api/v1/hosts/{self.host.pk}/reviews/",
            {"rating": "5", "comment": "Ran a tight, warm crew.", "is_anonymous": "false"},
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["rating"], 5)

        profile = self.client.get(f"/api/v1/hosts/{self.host.pk}/")
        self.assertEqual(profile.json()["stats"]["avg_rating"], "5.0")
        self.assertEqual(profile.json()["stats"]["review_count"], 1)
        self.assertTrue(profile.json()["can_review"])  # still a participant; editing allowed

        review_id = created.json()["id"]
        self.authenticate(self.host)
        reply = self.client.post(f"/api/v1/reviews/{review_id}/reply/", {"reply": "Thank you!"})
        self.assertEqual(reply.status_code, 200)
        second = self.client.post(f"/api/v1/reviews/{review_id}/reply/", {"reply": "again"})
        self.assertEqual(second.status_code, 400)
        self.assertTrue(HostReview.objects.get(pk=review_id).host_reply)

    def test_review_images_upload_and_list(self):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        self.add_member(self.participant)
        buffer = io.BytesIO()
        Image.new("RGB", (16, 16), color=(45, 212, 191)).save(buffer, format="PNG")
        image = SimpleUploadedFile("review.png", buffer.getvalue(), content_type="image/png")

        self.authenticate(self.participant)
        response = self.client.post(
            f"/api/v1/hosts/{self.host.pk}/reviews/",
            {"rating": "4", "comment": "photos attached", "images": image},
            format="multipart",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(response.json()["images"]), 1)

    def test_review_with_trek_slug_and_bad_uploads(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from .models import HostReview

        self.add_member(self.participant)
        self.authenticate(self.participant)
        url = f"/api/v1/hosts/{self.host.pk}/reviews/"
        script = SimpleUploadedFile("x.svg", b"<svg onload='alert(1)'/>", content_type="image/svg+xml")
        rejected = self.client.post(url, {"rating": "4", "images": script}, format="multipart")
        self.assertEqual(rejected.status_code, 400)
        self.assertFalse(HostReview.objects.exists())  # nothing half-saved

        created = self.client.post(url, {"rating": "4", "trek": self.trek.slug})
        self.assertEqual(created.status_code, 201)

    def test_script_links_rejected(self):
        self.authenticate(self.host)
        response = self.client.post(
            "/api/v1/users/me/links/", {"kind": "WEBSITE", "value": " JavaScript:alert(1)"}
        )
        self.assertEqual(response.status_code, 400)

    def test_unlisted_trek_reviews_are_member_only(self):
        self.trek.is_listed = False
        self.trek.save()
        url = f"/api/v1/treks/{self.trek.slug}/reviews/"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.authenticate(self.host)
        self.assertEqual(self.client.get(url).status_code, 200)


class SessionSecurityTests(APITestBase):
    def test_password_change_revokes_old_refresh_tokens(self):
        login = self.client.post(
            "/api/token/", {"email": "participant@example.com", "password": DEFAULT_PASSWORD}
        ).json()
        self.authenticate(self.participant)
        changed = self.client.post("/api/v1/users/me/password/", {
            "current_password": DEFAULT_PASSWORD,
            "new_password": "BrandNew!456", "new_password_confirm": "BrandNew!456",
        }).json()
        old = self.client.post("/api/token/refresh/", {"refresh": login["refresh"]})
        new = self.client.post("/api/token/refresh/", {"refresh": changed["refresh"]})
        self.assertEqual((old.status_code, new.status_code), (401, 200))

    def test_google_refuses_disabled_accounts(self):
        self.participant.is_active = False
        self.participant.save()
        claims = {"email": "participant@example.com", "email_verified": True, "name": "P"}
        with mock.patch("users.services.verify_google_id_token", return_value=claims):
            response = self.client.post("/api/v1/auth/google/", {"credential": "tok"})
        self.assertEqual(response.status_code, 400)

    def test_long_names_fit_the_display_name_column(self):
        response = self.client.post("/api/v1/auth/register/", {
            "email": "long@example.com", "date_of_birth": "1995-05-20",
            "password": DEFAULT_PASSWORD, "password_confirm": DEFAULT_PASSWORD,
            "first_name": "a" * 150, "last_name": "b" * 150,
        })
        self.assertEqual(response.status_code, 201)
        self.assertLessEqual(len(response.json()["profile"]["display_name"]), 120)


class UserAdminTests(APITestBase):
    def setUp(self):
        from .models import User

        self.admin_user = User.objects.create_superuser(email="root@example.com", password="x")
        self.client.force_login(self.admin_user)

    def test_duplicate_email_is_a_form_error(self):
        response = self.client.post(
            "/admin/users/user/add/",
            {"email": "HOST@example.com", "password1": "Trail-pass-91", "password2": "Trail-pass-91",
             "profile-TOTAL_FORMS": "0", "profile-INITIAL_FORMS": "0"},
            format="multipart",
        )
        self.assertContains(response, "already exists")

    def test_export_has_no_password_hashes(self):
        from .admin import UserResource

        headers = UserResource().export().headers
        self.assertIn("email", headers)
        self.assertNotIn("password", headers)
        self.assertNotIn("email_hash", headers)


class AgeTests(APITestBase):
    def _set(self, value):
        return self.client.patch("/api/v1/users/me/", {"profile": {"date_of_birth": value}}, format="json")

    def _years_ago(self, years):
        today = timezone.localdate()
        return today.replace(year=today.year - years, day=min(today.day, 28))

    def test_register_needs_a_date_of_birth(self):
        payload = {"email": "a@example.com", "password": DEFAULT_PASSWORD, "password_confirm": DEFAULT_PASSWORD}
        response = self.client.post("/api/v1/auth/register/", payload)
        self.assertEqual(response.status_code, 400)
        self.assertIn("date_of_birth", response.json()["errors"])
        response = self.client.post(
            "/api/v1/auth/register/", {**payload, "date_of_birth": self._years_ago(30).isoformat()}
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["profile"]["age"], 30)

    def test_google_users_add_it_later_and_can_clear_it(self):
        self.authenticate(self.host)
        self.assertIsNone(self.client.get("/api/v1/users/me/").json()["profile"]["age"])
        response = self._set(self._years_ago(25).isoformat())
        self.assertEqual(response.json()["profile"]["age"], 25)
        stored = raw_column("users_userprofile", "date_of_birth", self.host.profile.pk)
        self.assertNotIn(str(self._years_ago(25)), stored)
        self.assertIsNone(self._set(None).json()["profile"]["age"])

    def test_multipart_save_from_the_profile_form(self):
        self.authenticate(self.host)
        born = self._years_ago(25).isoformat()
        data = {"profile.date_of_birth": born, "profile.show_age": "false"}
        profile = self.client.patch("/api/v1/users/me/", data, format="multipart").json()["profile"]
        self.assertEqual((profile["date_of_birth"], profile["show_age"]), (born, False))
        cleared = self.client.patch("/api/v1/users/me/", {"profile.date_of_birth": ""}, format="multipart")
        self.assertEqual(cleared.status_code, 200, cleared.content)
        self.assertIsNone(cleared.json()["profile"]["date_of_birth"])

    def test_impossible_and_underage_dates_rejected(self):
        self.authenticate(self.host)
        for value in ("2999-01-01", "1850-01-01", self._years_ago(10).isoformat(), "nonsense"):
            with self.subTest(value):
                response = self._set(value)
                self.assertEqual(response.status_code, 400)
                self.assertNotIn("ErrorDetail", response.json()["message"])

    def test_birthday_boundary(self):
        self.assertEqual(years_between(date(2000, 6, 15), date(2020, 6, 14)), 19)
        self.assertEqual(years_between(date(2000, 6, 15), date(2020, 6, 15)), 20)
        self.assertEqual(years_between(date(2000, 2, 29), date(2021, 2, 28)), 20)


class SocialLinksTests(APITestBase):
    URL = "/api/v1/users/me/socials/"

    def setUp(self):
        self.authenticate(self.host)

    def _values(self):
        return {link.kind: link.value for link in self.host.public_links.all()}

    def test_put_creates_updates_and_removes(self):
        response = self.client.put(self.URL, {"LINKEDIN": "https://www.linkedin.com/in/me", "TIKTOK": "@me"})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self._values(), {"LINKEDIN": "https://www.linkedin.com/in/me", "TIKTOK": "@me"})
        self.client.put(self.URL, {"LINKEDIN": "", "TIKTOK": "tiktok.com/@you"})
        self.assertEqual(self._values(), {"TIKTOK": "https://tiktok.com/@you"})

    def test_links_must_stay_on_their_site(self):
        for value in (
            "https://evil.com/in/me",
            "https://linkedin.com.evil.com/x",
            "https://linkedin.com@evil.com/x",
            "https://evil.com\\.linkedin.com/x",
            "https://evil.com?.linkedin.com/",
            "javascript:alert(1)",
            "two words",
        ):
            with self.subTest(value):
                response = self.client.put(self.URL, {"LINKEDIN": value})
                self.assertEqual(response.status_code, 400)
                self.assertIn("LINKEDIN", response.json()["errors"])
                single = self.client.post("/api/v1/users/me/links/", {"kind": "LINKEDIN", "value": value})
                self.assertEqual(single.status_code, 400)
        self.assertEqual(self._values(), {})

    def test_unknown_site_rejected(self):
        self.assertEqual(self.client.put(self.URL, {"PHONE": "123"}).status_code, 400)


class ClockDriftTests(APITestBase):
    """The server clock may step back between issuing a token and using it."""

    def _me(self, issued_ahead_seconds):
        token = AccessToken.for_user(self.host)
        token["iat"] = int((timezone.now() + timedelta(seconds=issued_ahead_seconds)).timestamp())
        return self.client.get("/api/v1/users/me/", headers={"Authorization": f"Bearer {token}"})

    def test_small_jumps_keep_a_fresh_login_working(self):
        self.assertEqual(self._me(25).status_code, 200)

    def test_bad_tokens_get_a_readable_message(self):
        response = self._me(600)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["message"], "Your session has expired. Please sign in again.")
        wrong = self.client.post("/api/token/", {"email": "host@example.com", "password": "nope"})
        self.assertFalse(wrong.json()["message"].startswith("detail"))
