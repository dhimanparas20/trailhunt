"""Email, one-time codes, alerts and reminders: every rule, no real mail."""

import re
import time
from datetime import timedelta
from decimal import Decimal
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.conf import settings
from django.core import mail as outbox_module
from django.test import override_settings
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from checklists.models import GeneralItem, ItemCompletion, PersonalItem
from core import alerts, otp
from core.test_helpers import DEFAULT_PASSWORD, APITestBase, FakeRedis, make_user
from expenses.services import create_expense
from notifications.models import MASTER, Notification, NotificationPreference, TripReminder
from notifications.reminders import send_trip_reminders
from notifications.services import EVENTS, email_recipients, notify
from tasks.huey_app import huey
from treks.models import Trek, TrekMember

RESET = "/api/v1/auth/password/reset/"
CONFIRM = "/api/v1/auth/password/reset/confirm/"
SEND = "/api/v1/users/me/email/verify/send/"
VERIFY = "/api/v1/users/me/email/verify/"
SETTINGS = "/api/v1/notifications/settings/"
NEW_PASSWORD = "Fresh-Trail-9182"


class ClockRedis(FakeRedis):
    """FakeRedis whose keys really expire, on a clock the test moves."""

    def __init__(self):
        super().__init__()
        self.now = time.time()
        self.deadlines: dict = {}

    def _drop_expired(self):
        for key, deadline in list(self.deadlines.items()):
            if deadline <= self.now:
                self.store.pop(key, None)
                del self.deadlines[key]

    def set(self, key, value, ex=None, nx=False):
        self._drop_expired()
        done = super().set(key, value, ex=ex, nx=nx)
        if done and ex:
            self.deadlines[key] = self.now + ex
        return done

    def get(self, key):
        self._drop_expired()
        return super().get(key)


@override_settings(EMAIL_ENABLED=True)
class MailTestCase(APITestBase):
    """Email on, tasks run inline, one fake store for codes and limits."""

    def setUp(self):
        self.store = ClockRedis()
        # Just after the top of an hour, so hourly windows do not roll mid-test.
        self.store.now = (int(self.store.now) // 3600) * 3600 + 10
        for target in ("core.otp.get_redis", "core.alerts.get_redis", "core.redis_util.get_redis"):
            self._patch(target, return_value=self.store)
        self._patch("core.otp.time.time", side_effect=lambda: self.store.now)
        # Delivery runs inline here; on Postgres it would close the test's connection.
        self._patch("notifications.services.close_old_connections")
        was_immediate = huey.immediate
        huey.immediate = True
        self.addCleanup(setattr, huey, "immediate", was_immediate)

    def _patch(self, target, **kwargs):
        patcher = mock.patch(target, **kwargs)
        patcher.start()
        self.addCleanup(patcher.stop)

    @property
    def outbox(self):
        return outbox_module.outbox

    def code(self) -> str:
        return re.search(r"Your code: (\d{6})", self.outbox[-1].body)[1]

    def verify(self, user):
        user.verified_email_hash = user.email_hash
        user.save()
        return user


def other_code(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


class PasswordResetTests(MailTestCase):
    def ask(self, email="participant@example.com"):
        return self.client.post(RESET, {"email": email})

    def confirm(self, code, password=NEW_PASSWORD, email="participant@example.com", again=None):
        return self.client.post(
            CONFIRM,
            {"email": email, "code": code, "new_password": password, "new_password_confirm": again or password},
        )

    def test_full_reset_changes_password_signs_out_and_verifies(self):
        refresh = RefreshToken.for_user(self.participant)
        self.assertEqual(self.ask(" Participant@Example.com ").status_code, 200)
        message = self.outbox[-1]
        self.assertEqual(message.to, ["participant@example.com"])
        self.assertIn("password reset", message.subject)
        html, mime = message.alternatives[0]
        self.assertEqual(mime, "text/html")
        self.assertIn(self.code(), html)

        self.assertEqual(self.confirm(self.code()).status_code, 200)
        self.participant.refresh_from_db()
        self.assertTrue(self.participant.check_password(NEW_PASSWORD))
        self.assertTrue(self.participant.email_verified)
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists())
        self.assertEqual(self.client.post("/api/token/refresh/", {"refresh": str(refresh)}).status_code, 401)

    def test_unknown_address_answers_exactly_like_a_known_one(self):
        known, unknown = self.ask(), self.ask("nobody@example.com")
        self.assertEqual((known.status_code, known.json()), (unknown.status_code, unknown.json()))
        self.assertEqual(len(self.outbox), 1)
        for email in ("participant@example.com", "nobody@example.com"):
            self.assertEqual(self.ask(email).status_code, 429)  # the same cooldown
        wrong, nobody = self.confirm("000000"), self.confirm("000000", email="nobody@example.com")
        self.assertEqual((wrong.status_code, wrong.json()), (nobody.status_code, nobody.json()))
        weak = [self.confirm("000000", password="123", email=e) for e in ("participant@example.com", "x@example.com")]
        self.assertEqual(weak[0].json(), weak[1].json())

    def test_inactive_account_gets_nothing(self):
        type(self.participant).objects.filter(pk=self.participant.pk).update(is_active=False)
        self.assertEqual(self.ask().status_code, 200)
        self.assertEqual(self.outbox, [])

    def test_code_is_stored_hashed_and_expires(self):
        self.ask()
        code = self.code()
        self.assertNotIn(code, [str(v) for v in self.store.store.values()])
        self.assertNotIn("participant@example.com", " ".join(self.store.store))
        self.store.now += otp.TTL_SECONDS + 1
        self.assertEqual(self.confirm(code).status_code, 400)

    def test_five_wrong_guesses_burn_the_code(self):
        self.ask()
        code = self.code()
        for _ in range(otp.MAX_ATTEMPTS):
            self.assertEqual(self.confirm(other_code(code)).status_code, 400)
        self.assertEqual(self.confirm(code).status_code, 400)
        self.participant.refresh_from_db()
        self.assertTrue(self.participant.check_password(DEFAULT_PASSWORD))

    def test_code_works_once(self):
        self.ask()
        code = self.code()
        self.assertEqual(self.confirm(code).status_code, 200)
        self.assertEqual(self.confirm(code, password="Another-Trail-5566").status_code, 400)

    def test_resend_cooldown_and_hourly_cap(self):
        self.ask()
        first = self.code()
        blocked = self.ask()
        self.assertEqual(blocked.status_code, 429)
        self.assertGreater(int(blocked["Retry-After"]), 0)
        for _ in range(otp.MAX_SENDS_PER_HOUR - 1):
            self.store.now += otp.COOLDOWN_SECONDS + 1
            self.assertEqual(self.ask().status_code, 200)
        self.store.now += otp.COOLDOWN_SECONDS + 1
        self.assertEqual(self.ask().status_code, 429)
        self.assertEqual(len(self.outbox), otp.MAX_SENDS_PER_HOUR)
        if first != self.code():
            self.assertEqual(self.confirm(first).status_code, 400)  # replaced

    def test_password_rules_and_a_rejected_password_keeps_the_code(self):
        self.ask()
        code = self.code()
        self.assertIn("new_password_confirm", self.confirm(code, again="different").json()["errors"])
        self.assertIn("new_password", self.confirm(code, password="password").json()["errors"])
        self.assertIn("new_password", self.confirm(code, password="participant@example").json()["errors"])
        self.assertEqual(self.confirm(code).status_code, 200)

    def test_a_reset_code_does_not_verify_and_the_reverse(self):
        self.ask()
        reset_code = self.code()
        self.authenticate(self.participant)
        self.assertEqual(self.client.post(VERIFY, {"code": reset_code}).status_code, 400)

    def test_bad_input(self):
        for body in ({}, {"email": "nonsense"}, {"email": ["a@b.co"]}):
            self.assertEqual(self.client.post(RESET, body).status_code, 400)

    def test_without_mail_settings_it_says_unavailable(self):
        with override_settings(EMAIL_ENABLED=False):
            response = self.ask()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["message"], "Email is not available on this server.")
        self.assertEqual(self.outbox, [])

    def test_store_down_fails_closed(self):
        with mock.patch("core.otp.get_redis", side_effect=ConnectionError):
            self.assertEqual(self.ask().status_code, 503)
            self.assertEqual(self.confirm("123456").status_code, 503)


class VerificationTests(MailTestCase):
    def register(self, email="new@example.com"):
        return self.client.post(
            "/api/v1/auth/register/",
            {
                "email": email,
                "password": NEW_PASSWORD,
                "password_confirm": NEW_PASSWORD,
                "display_name": "New Walker",
                "date_of_birth": "1990-01-01",
            },
        )

    def test_signup_sends_a_code_then_welcome_after_verifying(self):
        response = self.register()
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["email_verified"])
        self.assertTrue(response.json()["email_available"])
        # Nothing user-typed reaches an unproven address.
        self.assertEqual(len(self.outbox), 1)
        self.assertNotIn("New Walker", self.outbox[0].body + self.outbox[0].alternatives[0][0])
        code = self.code()

        self.authenticate(type(self.participant).objects.get(pk=response.json()["id"]))
        self.assertEqual(self.client.post(VERIFY, {"code": other_code(code)}).status_code, 400)
        self.assertEqual(self.client.post(VERIFY, {"code": code}).status_code, 200)
        self.assertTrue(self.client.get("/api/v1/users/me/").json()["email_verified"])
        self.assertEqual(self.outbox[-1].subject, "Welcome to TrailHunt")
        self.assertIn("New Walker", self.outbox[-1].body)
        # Again: already verified, no second welcome, no new code.
        self.assertEqual(self.client.post(VERIFY, {"code": code}).status_code, 200)
        self.assertEqual(self.client.post(SEND).status_code, 200)
        self.assertEqual(len(self.outbox), 2)

    def test_signup_works_without_mail_and_without_the_store(self):
        with override_settings(EMAIL_ENABLED=False):
            response = self.register()
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["email_available"])
        with mock.patch("core.otp.get_redis", side_effect=ConnectionError):
            self.assertEqual(self.register("second@example.com").status_code, 201)
        self.assertEqual(self.outbox, [])

    def test_resend_has_a_cooldown_and_needs_a_login(self):
        self.assertEqual(self.client.post(SEND).status_code, 401)
        self.authenticate(self.participant)
        self.assertEqual(self.client.post(SEND).status_code, 200)
        self.assertEqual(self.client.post(SEND).status_code, 429)

    def test_verify_send_unavailable_without_mail(self):
        self.authenticate(self.participant)
        with override_settings(EMAIL_ENABLED=False):
            self.assertEqual(self.client.post(SEND).status_code, 503)

    def test_changing_the_address_unverifies_it(self):
        user = self.verify(self.participant)
        user.email = "moved@example.com"
        user.save()
        self.assertFalse(user.email_verified)

    def test_google_sign_in_is_verified_and_welcomed_once(self):
        claims = {"email": "g@example.com", "email_verified": True, "name": "Gee"}
        with mock.patch("users.services.verify_google_id_token", return_value=claims):
            first = self.client.post("/api/v1/auth/google/", {"credential": "x"})
            again = self.client.post("/api/v1/auth/google/", {"credential": "x"})
        self.assertEqual((first.status_code, again.status_code), (201, 200))
        self.assertTrue(first.json()["email_verified"])
        self.assertEqual([m.subject for m in self.outbox], ["Welcome to TrailHunt"])

    def test_older_google_accounts_are_verified_and_nobody_else(self):
        google, password, demo, gone, boss = (
            make_user(f"{name}@{host}")
            for name, host in (
                ("older-google", "example.com"),
                ("typed", "example.com"),
                ("arjun", "trailhunt.in"),
                ("gone", "example.com"),
                ("boss", "example.com"),
            )
        )
        for user in (google, demo, gone, boss):
            user.set_unusable_password()
            user.is_active = user is not gone
            user.is_staff = user is boss
            user.save()
        import_module("users.migrations.0011_verify_google_accounts").verify(apps, None)
        for user in (google, password, demo, gone, boss):
            user.refresh_from_db()
        self.assertTrue(google.email_verified)
        self.assertEqual([user.email_verified for user in (password, demo, gone, boss)], [False] * 4)

    def test_existing_users_are_not_blocked(self):
        self.authenticate(self.participant)
        self.assertEqual(self.client.get("/api/v1/me/treks/").status_code, 200)


class PreferenceTests(MailTestCase):
    def test_defaults(self):
        self.authenticate(self.participant)
        data = self.client.get(SETTINGS).json()
        self.assertTrue(data["email_master"])
        self.assertFalse(data["email_events"]["chat_message"])
        self.assertFalse(data["email_events"]["connection_message"])
        self.assertTrue(data["email_events"]["announcement"])
        self.assertTrue(data["email_events"]["trip_reminder"])
        self.assertTrue(data["events"]["chat_message"])
        self.assertIn("trip_reminder", data["groups"]["participant"])
        self.assertIn("trip_reminder", data["groups"]["host"])
        self.assertTrue(data["email_available"])
        self.assertFalse(data["email_verified"])

    def test_push_and_email_toggle_independently(self):
        self.authenticate(self.participant)
        data = self.client.patch(SETTINGS, {"announcement": False}).json()
        self.assertEqual((data["events"]["announcement"], data["email_events"]["announcement"]), (False, True))
        data = self.client.patch(SETTINGS, {"email": {"new_poll": True, "master": False}}).json()
        self.assertEqual((data["events"]["new_poll"], data["email_events"]["new_poll"]), (True, True))
        self.assertEqual((data["master"], data["email_master"]), (True, False))
        data = self.client.patch(SETTINGS, {"email": {"announcement": False}}).json()
        self.assertEqual((data["events"]["announcement"], data["email_events"]["announcement"]), (False, False))

    def test_bad_input_writes_nothing(self):
        self.authenticate(self.participant)
        for body in ({"email": {"bogus": True}}, {"email": True}, {"new_poll": False, "email": {"new_poll": "maybe"}}):
            self.assertEqual(self.client.patch(SETTINGS, body).status_code, 400, body)
        self.assertEqual(NotificationPreference.objects.count(), 0)


class EmailAlertTests(MailTestCase):
    def send(self, event="announcement", body="Meet at six.", users=None, **extra):
        notify(users or [self.participant], event, title="Trip news", body=body, url="/trek/x", **extra)

    def test_only_verified_addresses(self):
        self.send()
        self.assertEqual(self.outbox, [])
        self.verify(self.participant)
        self.send(users=[self.participant, self.other], trek_title="Ridge")
        self.assertEqual([m.to for m in self.outbox], [["participant@example.com"]])
        self.assertIn("Meet at six.", self.outbox[0].body)
        self.assertIn("/trek/x", self.outbox[0].body)
        self.assertIn("tab=notifications", self.outbox[0].alternatives[0][0])

    def test_preferences_are_enforced(self):
        self.verify(self.participant)
        self.send("chat_message")  # off by default
        NotificationPreference.objects.create(user=self.participant, event="announcement", email_enabled=False)
        self.send()
        self.assertEqual(self.outbox, [])
        NotificationPreference.objects.all().delete()
        NotificationPreference.objects.create(user=self.participant, event=MASTER, email_enabled=False)
        self.send()
        self.assertEqual(self.outbox, [])

    def test_push_off_does_not_stop_email(self):
        self.verify(self.participant)
        NotificationPreference.objects.create(user=self.participant, event=MASTER, enabled=False)
        self.send()
        self.assertEqual(len(self.outbox), 1)

    def test_no_private_text_in_any_email(self):
        self.verify(self.participant)
        private = ("chat_message", "connection_message", "connection_request", "join_request", "host_question",
                   "reply_on_my_question", "request_approved", "member_left", "new_poll", "new_expense")
        for event in private:
            self.assertIn(event, EVENTS)
            NotificationPreference.objects.create(user=self.participant, event=event, email_enabled=True)
            self.send(event, body=f"SECRETTEXT-{event}")
        self.assertEqual(len(self.outbox), len(private))
        for message in self.outbox:
            self.assertNotIn("SECRETTEXT", message.subject + message.body + message.alternatives[0][0])

    def test_private_text_never_reaches_the_queue(self):
        self.verify(self.participant)
        NotificationPreference.objects.create(user=self.participant, event="chat_message", email_enabled=True)
        with mock.patch("tasks.email_tasks.send_alert_email") as task:
            self.send("chat_message", body="SECRETTEXT")
        self.assertNotIn("SECRETTEXT", str(task.call_args))

    def test_chat_emails_are_quiet_for_a_while(self):
        self.verify(self.participant)
        NotificationPreference.objects.create(user=self.participant, event="chat_message", email_enabled=True)
        for _ in range(3):
            self.send("chat_message")
        self.assertEqual(len(self.outbox), 1)

    def test_preference_is_checked_again_when_the_task_runs(self):
        from tasks.email_tasks import send_alert_email

        self.verify(self.participant)
        NotificationPreference.objects.create(user=self.participant, event="announcement", email_enabled=False)
        send_alert_email(self.participant.pk, "announcement", "t", "d", "/", "")
        self.assertEqual(self.outbox, [])

    def test_subject_survives_newlines_and_html_is_escaped(self):
        self.verify(self.participant)
        notify([self.participant], "announcement", title="a\nBcc: x@y.z <b>", body="<script>x</script>", url="/")
        self.assertNotIn("\n", self.outbox[0].subject)
        self.assertNotIn("<script>", self.outbox[0].alternatives[0][0])

    def test_nothing_without_mail_settings(self):
        self.verify(self.participant)
        with override_settings(EMAIL_ENABLED=False):
            self.send()
        self.assertEqual(self.outbox, [])

    def test_a_dead_queue_does_not_break_the_caller(self):
        self.verify(self.participant)
        with mock.patch("tasks.email_tasks.send_alert_email", side_effect=ConnectionError):
            self.send()

    def test_recipients_helper_needs_an_active_account(self):
        self.verify(self.participant)
        self.assertEqual(email_recipients([self.participant.pk], "announcement"), [self.participant.pk])
        type(self.participant).objects.filter(pk=self.participant.pk).update(is_active=False)
        self.assertEqual(email_recipients([self.participant.pk], "announcement"), [])


class TripReminderTests(MailTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.start(2)
        self.add_member(self.participant)
        self.verify(self.participant)
        self.verify(self.host)
        self.boots = PersonalItem.objects.create(trek=self.trek, name="Boots", created_by=self.host)

    def start(self, days, status=Trek.Status.PLANNING):
        date = None if days is None else self.today + timedelta(days=days)
        Trek.objects.filter(pk=self.trek.pk).update(start_date=date, status=status)
        self.trek.refresh_from_db()

    def pack(self, user):
        ItemCompletion.objects.create(item=self.boots, user=user, checked=True)

    def test_reminds_once_per_person_and_trip(self):
        self.assertEqual(send_trip_reminders(), 2)
        self.assertEqual(send_trip_reminders(), 0)
        self.assertEqual(TripReminder.objects.count(), 2)
        self.assertEqual(len(self.outbox), 2)
        self.assertIn("1 item still to pack", self.outbox[0].body)
        self.assertIn("in 2 days", self.outbox[0].subject)
        self.start(1)  # moved: still no second reminder
        self.assertEqual(send_trip_reminders(), 0)

    def test_only_inside_the_window_and_only_for_live_trips(self):
        for days, status in (
            (None, Trek.Status.PLANNING),
            (0, Trek.Status.PLANNING),
            (-1, Trek.Status.PLANNING),
            (4, Trek.Status.PLANNING),
            (2, Trek.Status.DRAFT),
            (2, Trek.Status.CANCELLED),
            (2, Trek.Status.COMPLETED),
        ):
            self.start(days, status)
            self.assertEqual(send_trip_reminders(), 0, (days, status))
        self.start(3, Trek.Status.CONFIRMED)
        self.assertEqual(send_trip_reminders(), 2)

    def test_nothing_outstanding_means_nothing_sent(self):
        self.pack(self.host)
        self.pack(self.participant)
        self.assertEqual(send_trip_reminders(), 0)

    def test_unpaid_and_carried_items_count(self):
        self.pack(self.host)
        self.pack(self.participant)
        create_expense(self.trek, self.host, {"amount": Decimal("100.00"), "split_type": "EQUAL"})
        self.assertEqual(send_trip_reminders(), 1)  # only the one who owes
        self.assertIn("INR 50.00 still to settle", self.outbox[0].body)
        self.assertIn("/expenses", self.outbox[0].body)
        TripReminder.objects.all().delete()
        member = TrekMember.objects.get(trek=self.trek, user=self.participant)
        GeneralItem.objects.create(trek=self.trek, name="Stove", assigned_to=member, created_by=self.host)
        self.assertEqual(send_trip_reminders(), 1)
        self.assertIn("1 item still to pack and INR 50.00", self.outbox[-1].body)

    def test_others_private_items_do_not_count(self):
        self.pack(self.host)
        self.pack(self.participant)
        PersonalItem.objects.create(
            trek=self.trek, name="Pills", applies_to_all=False, is_private=True, member=self.participant,
            created_by=self.participant,
        )
        self.assertEqual(send_trip_reminders(), 1)
        self.assertEqual(TripReminder.objects.get().user, self.participant)

    def test_held_and_left_are_skipped(self):
        TrekMember.objects.filter(trek=self.trek, user=self.participant).update(role=TrekMember.Role.HELD)
        TrekMember.objects.create(trek=self.trek, user=self.other, role=TrekMember.Role.LEFT)
        self.assertEqual(send_trip_reminders(), 1)

    def test_each_channel_can_be_switched_off(self):
        NotificationPreference.objects.create(user=self.host, event="trip_reminder", email_enabled=False)
        NotificationPreference.objects.create(user=self.participant, event="trip_reminder", enabled=False)
        with override_settings(WEBPUSH_DISABLE=False):
            send_trip_reminders()
        self.assertEqual([m.to for m in self.outbox], [["participant@example.com"]])
        from notifications.services import deliver_notification

        row = Notification.objects.get(user=self.participant, event="trip_reminder")
        self.assertEqual(deliver_notification(row)[1], "disabled by preference")

    def test_a_failed_send_is_retried_next_run(self):
        with mock.patch("notifications.reminders.notify", side_effect=RuntimeError):
            self.assertEqual(send_trip_reminders(), 0)
        self.assertEqual(TripReminder.objects.count(), 0)


@override_settings(ADMIN_ALERT_EMAIL=["a@example.com", "b@example.com"])
class ErrorAlertTests(MailTestCase):
    def setUp(self):
        super().setUp()
        alerts._local_seen.clear()

    def boom(self, message="SECRET-MESSAGE for user@example.com"):
        secret_local = "SECRET-LOCAL"  # noqa: F841
        try:
            raise KeyError(message)
        except KeyError as exc:
            return exc

    def test_report_names_the_code_and_nothing_else(self):
        self.assertTrue(alerts.report(self.boom(), where="task demo"))
        message = self.outbox[0]
        self.assertEqual(message.to, ["a@example.com", "b@example.com"])
        self.assertIn("KeyError", message.subject)
        self.assertIn("task demo", message.body)
        self.assertIn("test_email_features.py", message.body)
        for leaked in ("SECRET-MESSAGE", "user@example.com", "SECRET-LOCAL ="):
            self.assertNotIn(leaked, message.body.replace('secret_local = "SECRET-LOCAL"', ""))

    def test_same_error_is_mailed_once_an_hour(self):
        for _ in range(3):
            alerts.report(self.boom(), where="task demo")
        self.assertEqual(len(self.outbox), 1)
        self.store.now += alerts.REPEAT_SECONDS + 1
        alerts.report(self.boom(), where="task demo")
        self.assertEqual(len(self.outbox), 2)

    def test_total_is_capped(self):
        with mock.patch("core.alerts.MAX_PER_HOUR", 2):
            for error in (KeyError(), ValueError(), TypeError(), OSError()):
                alerts.report(error, where="x")
        self.assertEqual(len(self.outbox), 2)

    def test_still_limited_when_the_store_is_down(self):
        with mock.patch("core.alerts.get_redis", side_effect=ConnectionError):
            for _ in range(3):
                alerts.report(self.boom(), where="x")
        self.assertEqual(len(self.outbox), 1)

    def test_off_without_recipients_or_mail(self):
        with override_settings(ADMIN_ALERT_EMAIL=[]):
            self.assertFalse(alerts.report(self.boom(), where="x"))
        with override_settings(EMAIL_ENABLED=False):
            self.assertFalse(alerts.report(self.boom(), where="x"))
        self.assertEqual(self.outbox, [])

    def test_unhandled_request_error_is_reported_without_the_path(self):
        self.client.raise_request_exception = False
        self.authenticate(self.participant)
        with mock.patch("treks.views.join_via_code", side_effect=RuntimeError("SECRET-MESSAGE")):
            response = self.client.post("/api/v1/join/SECRETCODE12/?q=SECRETQUERY", {"note": "SECRETBODY"})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(len(self.outbox), 1)
        text = self.outbox[0].subject + self.outbox[0].body
        self.assertIn("POST api/v1/", text)
        self.assertNotIn("SECRET", text)

    def test_failing_task_is_reported_but_the_alert_task_is_not(self):
        from tasks.alert_hooks import alert_on_task_error
        from tasks.email_tasks import send_error_alert, send_welcome

        alert_on_task_error("error", send_welcome.s(1), self.boom())
        self.assertIn("task send_welcome", self.outbox[0].body)
        alert_on_task_error("error", send_error_alert.s({}), ValueError())
        self.assertEqual(len(self.outbox), 1)

    def test_periodic_and_mail_tasks_are_registered_in_the_consumer(self):
        import tasks.tasks  # noqa: F401

        names = " ".join(huey._registry._registry)
        for name in ("trip_reminder_task", "send_code", "send_alert_email", "send_error_alert"):
            self.assertIn(name, names)

    def test_queue_down_sends_from_a_thread(self):
        class Now:
            def __init__(self, target, args, daemon):
                self.run = lambda: target(*args)

            def start(self):
                self.run()

        from tasks.email_tasks import send_error_alert

        with mock.patch("core.alerts.threading.Thread", Now), mock.patch.object(
            type(send_error_alert), "__call__", side_effect=ConnectionError
        ):
            self.assertTrue(alerts.report(self.boom(), where="x"))
        self.assertEqual(len(self.outbox), 1)


class SettingsTests(APITestBase):
    def test_suite_never_uses_real_mail(self):
        self.assertIn("locmem", settings.EMAIL_BACKEND)
        self.assertFalse(settings.EMAIL_ENABLED)
        self.assertEqual(settings.ADMIN_ALERT_EMAIL, [])

    def test_no_addresses_needed_to_make_a_user(self):
        self.assertFalse(make_user("plain@example.com").email_verified)
