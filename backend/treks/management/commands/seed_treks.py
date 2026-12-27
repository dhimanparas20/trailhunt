"""Seed demo data for local development.

Creates a superuser, an organizer, a few participants and three treks with
itinerary, checklists, links, Q&A and expenses so the UI has something to
show immediately. Dev only — do not run in production.

Usage: uv run python manage.py seed_treks [--clear]
"""

import os
import secrets
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from checklists.models import GeneralItem, ItemCompletion, PersonalItem
from expenses.models import Expense, ExpenseShare, Settlement
from itinerary.models import ItineraryDay
from qa.models import Question, Reply
from treks.models import Announcement, JoinRequest, Trek, TrekLink, TrekMember
from users.models import User

# Set SEED_PASSWORD to choose it; otherwise a random one is printed.
DEMO_PASSWORD = os.getenv("SEED_PASSWORD") or secrets.token_urlsafe(12)


class Command(BaseCommand):
    help = "Seed demo users, treks and content (development only)."

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true", help="Delete all existing data first.")

    def handle(self, *args, **options):
        if settings.PROD_ENV:
            raise CommandError("Demo data never goes into production.")
        with transaction.atomic():
            if options["clear"]:
                self._wipe()

            superuser = self._ensure_superuser()
            paras, rahul, meera, arjun, dev = self._ensure_users()

            kedarkantha = self._seed_kedarkantha(paras, rahul, meera)
            self._seed_brahmatal(paras, arjun)
            self._seed_hampta(paras)
            JoinRequest.objects.get_or_create(
                trek=kedarkantha,
                user=dev,
                defaults={
                    "message": "Heard about this from Rahul — can I join?",
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded demo data. Logins (password {DEMO_PASSWORD}):\n"
                "  superuser : admin@trailhunt.local\n"
                "  host      : paras@example.com\n"
                "  participants: rahul@example.com, meera@example.com, arjun@example.com\n"
                "  requester : dev@example.com"
            )
        )
        if superuser:
            self.stdout.write("Superuser was missing and has been created.")

    # -- data builders --------------------------------------------------

    def _wipe(self):
        ItemCompletion.objects.all().delete()
        PersonalItem.objects.all().delete()
        GeneralItem.objects.all().delete()
        Reply.objects.all().delete()
        Question.objects.all().delete()
        ExpenseShare.objects.all().delete()
        Expense.objects.all().delete()
        Settlement.objects.all().delete()
        ItineraryDay.objects.all().delete()
        JoinRequest.objects.all().delete()
        Announcement.objects.all().delete()
        TrekLink.objects.all().delete()
        TrekMember.objects.all().delete()
        Trek.objects.all().delete()
        from users.models import UserProfile

        UserProfile.objects.all().delete()
        User.objects.all().delete()
        self.stdout.write("Cleared all existing data.")

    def _ensure_superuser(self):
        if User.objects.filter(is_superuser=True).exists():
            return None
        return User.objects.create_superuser(email="admin@trailhunt.local", password=DEMO_PASSWORD)

    def _ensure_users(self):
        from core.crypto import lookup_hash

        def upsert(email, first_name, display_name, bio=""):
            user = User.objects.filter(email_hash=lookup_hash(email)).first()
            if user:
                return user
            user = User.objects.create_user(email=email, password=DEMO_PASSWORD, first_name=first_name)
            profile = user.profile
            profile.display_name = display_name
            profile.bio = bio
            profile.phone = "+91 90000 00000"
            profile.save(update_fields=["display_name", "bio", "phone", "updated_at"])
            return user

        paras = upsert("paras@example.com", "Paras", "Paras D.", "Mountain soul. I organize most of these treks.")
        rahul = upsert("rahul@example.com", "Rahul", "Rahul V.", "Second trek of the year, excited!")
        meera = upsert("meera@example.com", "Meera", "Meera S.", "Photographer. Will document everything.")
        arjun = upsert("arjun@example.com", "Arjun", "Arjun K.", "Chasing summits one weekend at a time.")
        dev = upsert("dev@example.com", "Dev", "Dev T.", "New to trekking, eager to start.")
        return paras, rahul, meera, arjun, dev

    def _make_trek(self, *, created_by, title, **kwargs) -> Trek:
        from treks.services import generate_join_code, generate_slug

        trek = Trek.objects.create(
            created_by=created_by,
            title=title,
            join_code=generate_join_code(),
            slug=generate_slug(title),
            **kwargs,
        )
        TrekMember.objects.create(trek=trek, user=created_by, role=TrekMember.Role.HOST)
        return trek

    def _seed_kedarkantha(self, paras, rahul, meera) -> Trek:
        trek = self._make_trek(
            created_by=paras,
            title="Kedarkantha Winter Summit",
            description=(
                "Classic winter summit in Uttarakhand — snow clearings, oak forests and a "
                "sunrise from 12,500 ft. Beginner-friendly but cold; pack warm layers."
            ),
            location="Uttarkashi, Uttarakhand",
            state="Uttarakhand",
            meeting_point="Dehradun Railway Station, 6:00 AM",
            start_date=date.today() + timedelta(days=42),
            end_date=date.today() + timedelta(days=46),
            difficulty=Trek.Difficulty.MODERATE,
            status=Trek.Status.PLANNING,
            is_listed=True,
            max_participants=12,
            cost_estimate=Decimal("7500.00"),
        )
        TrekMember.objects.create(trek=trek, user=rahul)
        TrekMember.objects.create(trek=trek, user=meera)

        TrekLink.objects.create(
            trek=trek,
            kind=TrekLink.Kind.WHATSAPP,
            label="Kedarkantha group",
            url="https://chat.whatsapp.com/demo-group",
        )
        TrekLink.objects.create(
            trek=trek,
            kind=TrekLink.Kind.DRIVE,
            label="Trip photos album",
            url="https://drive.google.com/demo-album",
        )
        Announcement.objects.create(
            trek=trek,
            author=paras,
            body="Book your Dehradun arrival by Friday — we leave at 6 AM sharp. Doon Valley express reaches at 5:40.",
        )

        days = [
            (1, "Dehradun → Sankri", "Drive day (~7 h). Road winds along the Tons river; lunch stop at Mussoorie bend.", "Sankri homestay", 1950, None),
            (2, "Sankri → Juda ka Talab", "Gentle climb through pine and oak. Frozen lake campsite.", "Camp", 2450, "4 km"),
            (3, "Juda ka Talab → Kedarkantha base", "Snow line starts here. Peaks open up at dusk.", "Camp", 3400, "4 km"),
            (4, "Summit day → Hargaon", "Pre-dawn start for sunrise at the summit flag, then descend to Hargaon.", "Camp", 2915, "6 km"),
            (5, "Hargaon → Sankri → Dehradun", "Downhill through meadows, drive back home.", "—", 1950, "28 km"),
        ]
        for number, title, description, stay, altitude, distance in days:
            ItineraryDay.objects.create(
                trek=trek,
                day_number=number,
                date=trek.start_date + timedelta(days=number - 1),
                title=title,
                description=description,
                stay=stay,
                altitude_m=altitude,
                distance_km=Decimal(distance.replace("km", "").strip()) if distance else None,
            )

        rahul_membership = TrekMember.objects.get(trek=trek, user=rahul)
        meera_membership = TrekMember.objects.get(trek=trek, user=meera)
        GeneralItem.objects.create(
            trek=trek, name="Dome tent x2", category=GeneralItem.Category.GEAR,
            quantity="2 tents", assigned_to=rahul_membership, created_by=paras,
        )
        GeneralItem.objects.create(
            trek=trek, name="First-aid kit", category=GeneralItem.Category.FIRST_AID,
            assigned_to=meera_membership, created_by=paras,
        )
        GeneralItem.objects.create(
            trek=trek, name="Portable stove + gas", category=GeneralItem.Category.GEAR,
            quantity="1 unit", created_by=paras,
        )
        GeneralItem.objects.create(
            trek=trek, name="Forest permit paperwork", category=GeneralItem.Category.DOCUMENTS,
            done=True, done_by=paras, created_by=paras,
        )

        for name, category in [
            ("Trekking boots (broken in)", PersonalItem.Category.FOOTWEAR),
            ("Thermal inners (top + bottom)", PersonalItem.Category.CLOTHING),
            ("Fleece jacket", PersonalItem.Category.CLOTHING),
            ("Down jacket", PersonalItem.Category.CLOTHING),
            ("Woollen cap + gloves", PersonalItem.Category.CLOTHING),
            ("Headlamp with spare cells", PersonalItem.Category.ELECTRONICS),
            ("Sunscreen (SPF 50)", PersonalItem.Category.TOILETRIES),
            ("Personal meds / Diamox consult", PersonalItem.Category.MEDS),
            ("Water bottle (1 L)", PersonalItem.Category.OTHER),
        ]:
            PersonalItem.objects.create(trek=trek, name=name, category=category, created_by=paras)
        PersonalItem.objects.create(
            trek=trek, name="Camera + extra battery", category=PersonalItem.Category.ELECTRONICS,
            applies_to_all=False, member=meera, created_by=paras,
        )
        PersonalItem.objects.create(
            trek=trek, name="Carrom board for camp", category=PersonalItem.Category.OTHER,
            applies_to_all=False, member=rahul, created_by=paras,
        )
        # Rahul has packed a few things already.
        boots = PersonalItem.objects.get(trek=trek, name="Trekking boots (broken in)")
        ItemCompletion.objects.create(item=boots, user=rahul, checked=True)

        question = Question.objects.create(
            trek=trek, author=rahul,
            body="Is there phone network at Sankri / on the trail?",
        )
        Reply.objects.create(question=question, author=paras, body="Sankri has spotty Jio. After that, nothing until the summit ridge. Download offline maps.")
        Question.objects.create(
            trek=trek, author=meera,
            body="What temperature should our sleeping bags be rated for?",
        )

        travel = Expense.objects.create(
            trek=trek, paid_by=meera, amount=Decimal("3000.00"),
            category=Expense.Category.TRAVEL, description="Dehradun → Sankri cab advance",
            split_type=Expense.SplitType.EQUAL, expense_date=date.today() + timedelta(days=41),
            created_by=paras,
        )
        for user in (paras, rahul, meera):
            ExpenseShare.objects.create(
                expense=travel, member=user,
                exact_amount=Decimal("1000.00"),
            )
        food = Expense.objects.create(
            trek=trek, paid_by=rahul, amount=Decimal("1200.00"),
            category=Expense.Category.FOOD, description="Trail snacks pre-buy",
            split_type=Expense.SplitType.EQUAL, expense_date=date.today() + timedelta(days=40),
            created_by=rahul,
        )
        for user in (paras, rahul, meera):
            ExpenseShare.objects.create(
                expense=food, member=user,
                exact_amount=Decimal("400.00"),
            )
        fees = Expense.objects.create(
            trek=trek, paid_by=paras, amount=Decimal("5100.00"),
            category=Expense.Category.FEES, description="Forest permits + guide advance",
            split_type=Expense.SplitType.EQUAL, expense_date=date.today() + timedelta(days=39),
            created_by=paras,
        )
        for user, amount in ((paras, Decimal("1700.00")), (rahul, Decimal("1700.00")), (meera, Decimal("1700.00"))):
            ExpenseShare.objects.create(expense=fees, member=user, exact_amount=amount)
        Settlement.objects.create(
            trek=trek, from_user=rahul, to_user=paras,
            amount=Decimal("500.00"), note="Partial payback for the cab",
            created_by=rahul,
        )
        # Demo reviews: one for the trek, one for the host.
        from users.models import HostReview

        HostReview.objects.get_or_create(
            trek=trek,
            author=rahul,
            defaults={
                "rating": 5,
                "comment": "Sunrise from the summit flag was worth every frozen toe. Book it.",
            },
        )
        HostReview.objects.get_or_create(
            host=paras,
            author=meera,
            defaults={
                "rating": 5,
                "comment": "Paras keeps the group tight and the plans honest. Best-organized treks I've joined.",
            },
        )
        return trek

    def _seed_brahmatal(self, paras, arjun) -> None:
        trek = self._make_trek(
            created_by=paras,
            title="Brahmatal Frozen Lake Trek",
            description="A quieter winter trail with two frozen lakes and big Mt. Trishul views.",
            location="Chamoli, Uttarakhand",
            state="Uttarakhand",
            meeting_point="Kathgodam Railway Station, 7:00 AM",
            start_date=date.today() + timedelta(days=84),
            end_date=date.today() + timedelta(days=88),
            difficulty=Trek.Difficulty.HARD,
            status=Trek.Status.CONFIRMED,
            is_listed=True,
            cost_estimate=Decimal("9200.00"),
        )
        TrekMember.objects.create(trek=trek, user=arjun)
        for number, (title, description) in enumerate(
            [
                ("Kathgodam → Lohajung", "Long drive day into the base village."),
                ("Lohajung → Bekaltal", "First lake camp; oak and rhododendron forests."),
                ("Bekaltal → Brahmatal", "The main frozen lake and the ridge camp."),
                ("Brahmatal → Lohajung", "Descend with Trishul views the whole way."),
            ],
            start=1,
        ):
            ItineraryDay.objects.create(
                trek=trek,
                day_number=number,
                date=trek.start_date + timedelta(days=number - 1),
                title=title,
                description=description,
            )
        for name, category in [
            ("Microspikes", PersonalItem.Category.FOOTWEAR),
            ("Rain cover for bag", PersonalItem.Category.OTHER),
        ]:
            PersonalItem.objects.create(trek=trek, name=name, category=category, created_by=paras)

    def _seed_hampta(self, paras) -> None:
        trek = self._make_trek(
            created_by=paras,
            title="Hampta Pass Crossing",
            description="Draft plan: classic crossover from Kullu valley into Lahaul. Dates not fixed yet.",
            location="Manali, Himachal Pradesh",
            state="Himachal Pradesh",
            start_date=date.today() + timedelta(days=150),
            end_date=date.today() + timedelta(days=155),
            difficulty=Trek.Difficulty.MODERATE,
            status=Trek.Status.DRAFT,
            is_listed=False,
        )
        ItineraryDay.objects.create(
            trek=trek, day_number=1, date=trek.start_date,
            title="Manali → Jobra → Chika", description="Short day to ease in.",
        )
