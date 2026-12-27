"""Google sign-in. Google's verifier is mocked; no network."""

from unittest import mock

from core.test_helpers import APITestBase, make_user

from .models import User
from .services import get_or_create_google_user, verify_google_id_token

VERIFY = "google.oauth2.id_token.verify_oauth2_token"
CLAIMS = {
    "iss": "https://accounts.google.com",
    "email": "g.person@example.com",
    "email_verified": True,
    "name": "Gina van Person",
}


class VerifyTokenTests(APITestBase):
    def test_passes_the_audience_to_the_verifier_and_returns_the_claims(self):
        for issuer in ("https://accounts.google.com", "accounts.google.com"):
            with self.subTest(issuer), mock.patch(VERIFY, return_value={**CLAIMS, "iss": issuer}) as verify:
                claims = verify_google_id_token("token", audience=["client-1"])
            self.assertEqual(claims["email"], CLAIMS["email"])
            self.assertEqual(verify.call_args.args[0], "token")
            self.assertEqual(verify.call_args.kwargs["audience"], ["client-1"])

    def test_no_client_id_configured_never_calls_the_verifier(self):
        with mock.patch(VERIFY, return_value=CLAIMS) as verify, self.assertLogs("users.services", "WARNING"):
            self.assertIsNone(verify_google_id_token("token", audience=[]))
        verify.assert_not_called()

    def test_bad_signature_or_expiry_is_rejected(self):
        with mock.patch(VERIFY, side_effect=ValueError("expired")), self.assertLogs("users.services", "WARNING"):
            self.assertIsNone(verify_google_id_token("token", audience=["c"]))

    def test_wrong_issuer_or_unverified_email_is_rejected(self):
        for change in (
            {"iss": "https://evil.example"},
            {"iss": None},
            {"email_verified": False},
            {"email_verified": None},
        ):
            with self.subTest(change), mock.patch(VERIFY, return_value={**CLAIMS, **change}):
                with self.assertLogs("users.services", "WARNING"):
                    self.assertIsNone(verify_google_id_token("token", audience=["c"]))


class GetOrCreateTests(APITestBase):
    def test_new_user_has_no_password_and_a_split_name(self):
        user, created = get_or_create_google_user({**CLAIMS, "email": " G.Person@Example.com "})
        self.assertTrue(created)
        self.assertEqual((user.email, user.first_name, user.last_name), ("g.person@example.com", "Gina", "van Person"))
        self.assertEqual(user.profile.display_name, "Gina van Person")
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_existing_account_is_reused_whatever_the_case_and_left_alone(self):
        existing = make_user("g.person@example.com", first_name="Old")
        existing.verified_email_hash = existing.email_hash
        existing.save()
        user, created = get_or_create_google_user({**CLAIMS, "email": "G.PERSON@example.com"})
        self.assertFalse(created)
        self.assertEqual(user.pk, existing.pk)
        user.refresh_from_db()
        self.assertEqual(user.first_name, "Old")
        self.assertTrue(user.has_usable_password())

    def test_missing_and_very_long_names(self):
        user, _ = get_or_create_google_user({"email": "noname@example.com"})
        self.assertEqual((user.first_name, user.last_name), ("", ""))
        user, _ = get_or_create_google_user({"email": "long@example.com", "name": "a" * 400 + " " + "b" * 400})
        self.assertEqual((len(user.first_name), len(user.last_name), len(user.profile.display_name)), (150, 150, 120))


class GoogleEndpointTests(APITestBase):
    URL = "/api/v1/auth/google/"

    def post(self, claims, **settings_change):
        with self.settings(GOOGLE_CLIENT_IDS=["client-1"], **settings_change):
            with mock.patch(VERIFY, return_value=claims):
                return self.client.post(self.URL, {"credential": "token"})

    def test_sign_up_then_sign_in(self):
        first = self.post(CLAIMS)
        self.assertEqual(first.status_code, 201, first.json())
        self.assertTrue(first.json()["access"] and first.json()["refresh"])
        second = self.post(CLAIMS)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["id"], first.json()["id"])

    def test_refusals_create_no_account_and_give_no_token(self):
        users = User.objects.count()
        for claims in ({**CLAIMS, "email_verified": False}, {**CLAIMS, "email": ""}):
            with self.subTest(claims=claims):
                response = self.post(claims)
                self.assertEqual(response.status_code, 400)
                self.assertNotIn("access", response.json())
        self.assertEqual(User.objects.count(), users)
