"""Local and CI seed: 5 treks + 5 general trips with full realistic data.

Wipes ALL trip content and the 8 demo users, then rebuilds everything:
members (incl. a co-host + a held member to demo those), itineraries,
shared + personal items, links, announcements, expenses (incl. subset
splits), Q&A, join requests, reviews, settlements, cover images (picsum)
and avatars.

Run inside the Django shell:  exec(open("seed_prod_treks.py").read())
The demo users get the password in SEED_PASSWORD, or a random one that is printed.
Refuses to run in production.
"""

import os
import random
import secrets
import urllib.request
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.files.base import ContentFile

from checklists.models import GeneralItem, ItemCompletion, PersonalItem
from core.crypto import lookup_hash
from expenses.models import Expense, ExpenseShare, Settlement
from interactions.models import DirectMessage, Poll, PollOption, PollVote, Reaction
from itinerary.models import ItineraryDay
from qa.models import Question, Reply
from treks.models import Announcement, JoinRequest, Trek, TrekLink, TrekMember, TripHighlight
from treks.services import generate_join_code, generate_slug
from users.models import HostReview, User

if settings.PROD_ENV:
    raise SystemExit("This wipes every trip and adds demo users: it never runs in production.")
PASSWORD = os.getenv("SEED_PASSWORD") or secrets.token_urlsafe(12)

random.seed(42)
today = date.today()

# ── WIPE ───────────────────────────────────────────────────────────────────
print("Wiping…")
for model in [
    ItemCompletion, PersonalItem, GeneralItem,
    ExpenseShare, Expense, Settlement,
    ItineraryDay, Reply, Question,
    JoinRequest, Announcement, HostReview,
    TrekLink, TripHighlight, TrekMember, Trek,
    Reaction, PollVote, PollOption, DirectMessage, Poll,
]:
    model.objects.all().delete()
for email in [
    "paras@trailhunt.in", "arjun@trailhunt.in", "meera@trailhunt.in",
    "rahul@trailhunt.in", "dev@trailhunt.in", "kavya@trailhunt.in",
    "sanjay@trailhunt.in", "isha@trailhunt.in",
]:
    User.objects.filter(email_hash=lookup_hash(email)).delete()
print("  wiped.")


# ── helpers ────────────────────────────────────────────────────────────────
def fetch_image(url, name):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        return ContentFile(urllib.request.urlopen(req, timeout=15).read(), name=name)
    except Exception as exc:  # noqa: BLE001
        print(f"  WARN image: {exc}")
        return None


def set_cover(trip, word):
    img = fetch_image(f"https://picsum.photos/seed/{word}/800/400", f"{trip.slug}.jpg")
    if img:
        trip.cover_image.save(f"{trip.slug}.jpg", img, save=True)


def set_avatar(user, word):
    img = fetch_image(f"https://picsum.photos/seed/{word}/200/200", f"{user.pk}.jpg")
    if img:
        user.profile.avatar.save(f"{user.pk}.jpg", img, save=True)


def create_user(email, first_name, display_name, bio, city, state, exp, ratings, seed):
    user = User.objects.create_user(email=email, password=PASSWORD, first_name=first_name)
    profile = user.profile
    profile.display_name = display_name
    profile.bio = bio
    profile.city = city
    profile.state = state
    profile.trekking_experience = exp
    profile.fitness_ratings = ratings
    profile.phone = "+91 90000 11111"
    profile.emergency_contact = "Emergency: +91 98765 43210"
    profile.blood_group = random.choice(["A+", "B+", "O+"])
    profile.allergies = "None"
    profile.medications = "None"
    profile.save()
    set_avatar(user, seed)
    return user


print("Users…")
paras = create_user("paras@trailhunt.in", "Paras", "Paras D.",
                    "Mountain soul. I plan tight and summit early.",
                    "Dehradun", "Uttarakhand", "ADVANCED",
                    {"strength": 8, "endurance": 8, "altitude": 7}, "p1")
arjun = create_user("arjun@trailhunt.in", "Arjun", "Arjun K.",
                    "Trail runner. Heaviest pack, first to camp.",
                    "Mumbai", "Maharashtra", "ADVANCED",
                    {"strength": 9, "endurance": 7, "altitude": 6}, "a2")
meera = create_user("meera@trailhunt.in", "Meera", "Meera S.",
                    "Photographer. Stop every 500m for the shot.",
                    "Bangalore", "Karnataka", "INTERMEDIATE",
                    {"strength": 6, "endurance": 8, "altitude": 7}, "m3")
rahul = create_user("rahul@trailhunt.in", "Rahul", "Rahul V.",
                    "Couch to summit in 6 months.",
                    "Delhi", "Delhi", "BEGINNER",
                    {"strength": 5, "endurance": 5, "altitude": 4}, "r4")
dev = create_user("dev@trailhunt.in", "Dev", "Dev T.",
                  "New to trekking, eager to start.",
                  "Gurgaon", "Haryana", "FIRST_TIMER",
                  {"strength": 4, "endurance": 4, "altitude": 3}, "d5")
kavya = create_user("kavya@trailhunt.in", "Kavya", "Kavya M.",
                    "Yoga instructor, loves altitude meditation.",
                    "Rishikesh", "Uttarakhand", "INTERMEDIATE",
                    {"strength": 6, "endurance": 8, "altitude": 6}, "k6")
sanjay = create_user("sanjay@trailhunt.in", "Sanjay", "Sanjay R.",
                     "Weekend warrior, winter treks.",
                     "Pune", "Maharashtra", "INTERMEDIATE",
                     {"strength": 7, "endurance": 6, "altitude": 6}, "s7")
isha = create_user("isha@trailhunt.in", "Isha", "Isha P.",
                   "Solo traveller, makes friends on every trail.",
                   "Jaipur", "Rajasthan", "BEGINNER",
                   {"strength": 5, "endurance": 6, "altitude": 5}, "i8")
print("  8 users created.")


def make_trip(host, title, location, state, description, meeting_point,
              offset_days, days, difficulty, status, listed, cost, max_people,
              members, itinerary, shared, personal, links, announcements,
              expenses, questions, cover_seed, past=False, kind="TREK", trip_type="",
              cost_includes=None):
    """Create one trek-or-trip with everything.

    expenses: list of
      (payer, amount, category, description)                    → equal split, everyone
      (payer, amount, category, description, [subset_members])  → exact split, subset only
      (payer, amount, category, description, "ALL")            → equal split, everyone
    """
    start = (today - timedelta(days=-offset_days)) if past else today + timedelta(days=offset_days)
    trip = Trek.objects.create(
        created_by=host,
        title=title,
        slug=generate_slug(title),
        join_code=generate_join_code(),
        description=description,
        location=location,
        state=state,
        meeting_point=meeting_point,
        start_date=start,
        end_date=start + timedelta(days=days - 1),
        difficulty=difficulty,
        kind=kind,
        trip_type=trip_type,
        cost_includes=cost_includes or [],
        status=status,
        is_listed=listed,
        max_participants=max_people,
        cost_estimate=Decimal(str(cost)),
        show_itinerary=True,
        show_announcements=True,
        show_shared_items=True,
        show_personal_items=True,
        view_count=random.randint(45, 320),
        share_count=random.randint(3, 28),
    )
    TrekMember.objects.create(trek=trip, user=host, role=TrekMember.Role.HOST)
    for member in members:
        TrekMember.objects.create(trek=trip, user=member, role=TrekMember.Role.PARTICIPANT)

    for index, (day_title, day_desc, altitude, distance, stay) in enumerate(itinerary, 1):
        ItineraryDay.objects.create(
            trek=trip,
            day_number=index,
            date=start + timedelta(days=index - 1),
            title=day_title,
            description=day_desc,
            altitude_m=altitude,
            distance_km=Decimal(str(distance)) if distance else None,
            stay=stay,
        )

    for name, category, quantity, assignee in shared:
        member_row = TrekMember.objects.filter(trek=trip, user=assignee).first() if assignee else None
        GeneralItem.objects.create(
            trek=trip, name=name, category=category, quantity=quantity,
            created_by=host, assigned_to=member_row,
        )

    for name, category, note in personal:
        PersonalItem.objects.create(
            trek=trip, name=name, category=category, notes=note,
            applies_to_all=True, created_by=host,
        )

    for kind, label, url in links:
        TrekLink.objects.create(trek=trip, kind=kind, label=label, url=url, is_public=True)

    for body in announcements:
        Announcement.objects.create(trek=trip, author=host, body=body)

    for expense in expenses:
        payer, amount, category, description = expense[0], expense[1], expense[2], expense[3]
        subset = expense[4] if len(expense) > 4 else None
        if subset and subset != "ALL":
            # Exact split across a subset of members (Splitwise-style skip).
            people = [host] + [m for m in members if m in subset]
            cents = int(Decimal(str(amount)) * 100)
            base = cents // len(people)
            remainder = cents - base * len(people)
            exp = Expense.objects.create(
                trek=trip, paid_by=payer, amount=Decimal(str(amount)),
                category=category, description=description,
                split_type=Expense.SplitType.EXACT,
                expense_date=start - timedelta(days=3), created_by=host,
            )
            for idx, person in enumerate(people):
                ExpenseShare.objects.create(
                    expense=exp, member=person,
                    exact_amount=Decimal(base + (1 if idx < remainder else 0)) / 100,
                )
        else:
            exp = Expense.objects.create(
                trek=trip, paid_by=payer, amount=Decimal(str(amount)),
                category=category, description=description,
                split_type=Expense.SplitType.EQUAL,
                expense_date=start - timedelta(days=3), created_by=host,
            )
            people = [host] + list(members)
            total_cents = int(Decimal(str(amount)) * 100)
            base_cents = total_cents // len(people)
            remainder = total_cents - base_cents * len(people)
            for idx, person in enumerate(people):
                cents = base_cents + (1 if idx < remainder else 0)
                ExpenseShare.objects.create(
                    expense=exp, member=person,
                    exact_amount=Decimal(cents).scaleb(-2),
                )

    for asker, question_body, answer in questions:
        question = Question.objects.create(trek=trip, author=asker, body=question_body)
        if answer:
            Reply.objects.create(question=question, author=host, body=answer, is_answer=True)

    for member in members:
        for item in list(PersonalItem.objects.filter(trek=trip, applies_to_all=True)[: random.randint(2, 5)]):
            ItemCompletion.objects.get_or_create(item=item, user=member, defaults={"checked": True})

    set_cover(trip, cover_seed)
    print(f"  {title} — {trip.members.count()} members [{status}]")
    return trip


print("\nTreks…")

t1 = make_trip(
    paras, "Kedarkantha Winter Summit", "Uttarkashi, Uttarakhand", "Uttarakhand",
    "Classic winter summit — snow-laden pine forests, frozen meadows, 360° view at 12,500 ft. "
    "Camp at the famous Juda ka Talab frozen lake.",
    "Dehradun Railway Station, 6:00 AM",
    28, 5, "MODERATE", "PLANNING", True, 7500, 15,
    [rahul, meera, dev, kavya],
    [("Dehradun → Sankri", "7-hour drive through Mussoorie hills. Reach Sankri (1,950m).", 1950, None, "Sankri homestay"),
     ("Sankri → Juda ka Talab", "Gentle climb through pine and oak.", 2450, 4.0, "Frozen lake camp"),
     ("Juda → Base Camp", "Steeper through silver fir. Snow line starts.", 3400, 4.0, "Base camp"),
     ("Summit → Hargaon", "Pre-dawn 2AM start. 360° sunrise panorama.", 2915, 6.0, "Hargaon camp"),
     ("Hargaon → Dehradun", "Easy descent, drive home.", 1950, 3.5, "—")],
    [("Dome tents ×3", "GEAR", "3", meera), ("Portable stove", "GEAR", "1", None),
     ("First aid + oxygen", "FIRST_AID", "1", meera), ("Forest permits", "DOCUMENTS", "Group", None)],
    [("Trekking boots", "FOOTWEAR", "No new boots"), ("Thermal inners", "CLOTHING", "Merino"),
     ("Down jacket -10°C", "CLOTHING", "Essential"), ("Woolen cap + gloves", "CLOTHING", "Waterproof"),
     ("Headlamp + cells", "ELECTRONICS", "2AM push"), ("Sunscreen SPF50", "TOILETRIES", "Snow glare"),
     ("Water bottle 1L", "OTHER", "Insulated"), ("Diamox", "MEDS", "Doctor first"),
     ("Gaiters", "OTHER", "Snow protection")],
    [("WHATSAPP", "Kedarkantha Jan group", "https://chat.whatsapp.com/demo-kd"),
     ("DRIVE", "Trip photos", "https://drive.google.com/demo-kd"),
     ("MAPS", "Sankri", "https://maps.google.com/?q=Sankri")],
    ["Bus leaves Dehradun 6 AM sharp.", "Microspikes mandatory from Day 2. Rent at Sankri ₹200/day.",
     "Forest permit due Jan 15."],
    [(paras, 5100, "FEES", "Permits + guide"), (meera, 3000, "TRAVEL", "Cab"),
     (rahul, 1200, "FOOD", "Snacks for the crew")],
    [(rahul, "Network at Sankri?", "Spotty Jio. Nothing after that. Offline maps."),
     (meera, "Sleeping bag rating?", "-10°C minimum."),
     (dev, "First winter trek — snow guaranteed?", "Yes, heavy snow from late December.")],
    "snowy-mountain-pine",
)

t2 = make_trip(
    arjun, "Brahmatal Frozen Lake", "Chamoli, Uttarakhand", "Uttarakhand",
    "Quieter winter trail with two frozen lakes and big Mt. Trishul views.",
    "Kathgodam Railway Station, 6:30 AM",
    70, 6, "MODERATE", "CONFIRMED", True, 9200, 12,
    [sanjay, isha, dev],
    [("Kathgodam → Lohajung", "Long drive through Kumaon.", 2300, None, "Lohajung"),
     ("Lohajung → Bekaltal", "First lake camp. Oak forest.", 3020, 5.0, "Bekaltal"),
     ("Bekaltal → Brahmatal", "Main frozen lake. Trishul at sunset.", 3250, 5.5, "Brahmatal"),
     ("Brahmatal → Daldum", "Descend with Trishul views.", 2800, 6.0, "Daldum"),
     ("Daldum → Lohajung", "Final descent.", 2300, 4.0, "Lohajung"),
     ("Lohajung → Home", "Drive back.", 1200, None, "—")],
    [("Dome tents ×2", "GEAR", "2", arjun), ("Cooking stove", "GEAR", "1", sanjay),
     ("First aid", "FIRST_AID", "1", None)],
    [("Trekking boots", "FOOTWEAR", ""), ("Down jacket", "CLOTHING", "-10C"),
     ("Sleeping bag", "GEAR", "-5C"), ("Trekking poles", "OTHER", "1 pair"),
     ("Thermals", "CLOTHING", ""), ("Water bottle", "OTHER", "1L")],
    [("WHATSAPP", "Brahmatal Feb", "https://chat.whatsapp.com/demo-bt"),
     ("MAPS", "Lohajung", "https://maps.google.com/?q=Lohajung")],
    ["Kathgodam Express 6 AM.", "Gear check before Day 2."],
    [(arjun, 8000, "FEES", "Guide + camping"), (sanjay, 2500, "TRAVEL", "Pickup"),
     (arjun, 900, "FOOD", "Dinner at Lohajung — only the summit crew joined", [sanjay, dev])],
    [(isha, "How cold at Brahmatal?", "Night -5 to -8°C.")],
    "frozen-lake-mountains",
)

t3 = make_trip(
    meera, "Sandakphu Ridge Walk", "Darjeeling, West Bengal", "West Bengal",
    "Singalila Ridge on India-Nepal border. Views of four of the world's five highest peaks. "
    "The Sleeping Buddha range.",
    "Darjeeling Chowk Bazaar, 7:00 AM",
    45, 6, "EASY", "CONFIRMED", True, 12500, 14,
    [isha, kavya, rahul],
    [("Darjeeling → Tumling", "Easy walk to Tumling (2,970m).", 2970, 4.0, "Tumling hut"),
     ("Tumling → Kalipokhri", "Ridge walk. Sleeping Buddha appears.", 3100, 6.0, "Kalipokhri"),
     ("Kalipokhri → Sandakphu", "Summit! 3,636m. Everest + Kanchenjunga.", 3636, 5.0, "Sandakphu"),
     ("Sandakphu → Phalut", "21km pure panorama.", 3600, 7.0, "Phalut"),
     ("Phalut → Gorkhey", "Hidden village paradise.", 2400, 5.0, "Gorkhey"),
     ("Gorkhey → Home", "Hot momos in Darjeeling!", 1800, None, "—")],
    [("Cooking stove", "GEAR", "1", None), ("First aid", "FIRST_AID", "1", None),
     ("Nepal permits", "DOCUMENTS", "Group", None)],
    [("Walking shoes", "FOOTWEAR", "Trail runners"), ("Light down jacket", "CLOTHING", ""),
     ("Rain jacket", "CLOTHING", ""), ("Water bottle", "OTHER", "2L"),
     ("Camera", "ELECTRONICS", ""), ("Sunscreen", "TOILETRIES", "")],
    [("WHATSAPP", "Sandakphu group", "https://chat.whatsapp.com/demo-sd"),
     ("MAPS", "Manebhanjan", "https://maps.google.com/?q=Manebhanjan")],
    ["Nepal permit arranged.", "Tea house food is simple."],
    [(arjun, 6000, "FEES", "Permits + guide"), (isha, 4000, "TRAVEL", "Darjeeling pickup"),
     (kavya, 800, "FOOD", "Momos feast at Gorkhey — foodies only", [isha, rahul])],
    [(kavya, "Phalut hard?", "21km but flat ridge. Views carry you.")],
    "mountain-ridge-sunrise",
)

print("\nPast treks…")

t4 = make_trip(
    paras, "Kedarkantha Oct 2025", "Uttarkashi, Uttarakhand", "Uttarakhand",
    "Completed autumn trek — golden meadows, clear skies, perfect weather.",
    "Dehradun Railway Station, 6:00 AM",
    -45, 5, "MODERATE", "COMPLETED", True, 7500, 12,
    [rahul, meera, sanjay, kavya],
    [("Dehradun → Sankri", "7-hour drive. Autumn colours.", 1950, None, "Sankri"),
     ("Sankri → Juda ka Talab", "Clear skies, golden oak.", 2450, 4.0, "Camp"),
     ("Juda → Base", "Snow patches.", 3400, 4.0, "Base camp"),
     ("Summit → Hargaon", "Perfect sunrise, zero clouds.", 2915, 6.0, "Hargaon"),
     ("Hargaon → Home", "Easy descent.", 1950, 3.5, "—")],
    [("Dome tents ×3", "GEAR", "3", None), ("Stove", "GEAR", "1", None),
     ("Permits", "DOCUMENTS", "1", None)],
    [("Trekking boots", "FOOTWEAR", ""), ("Down jacket", "CLOTHING", ""),
     ("Headlamp", "ELECTRONICS", ""), ("Thermals", "CLOTHING", "")],
    [("DRIVE", "Album — 234 photos", "https://drive.google.com/demo-kd-oct"),
     ("WHATSAPP", "Old group", "https://chat.whatsapp.com/demo-kd-old")],
    [],
    [(paras, 5000, "FEES", "Permits + guide"), (meera, 2800, "TRAVEL", "Cab"),
     (rahul, 1000, "FOOD", "Snacks")],
    [(rahul, "Network?", "Spotty Jio. Nothing after.")],
    "autumn-mountains-golden", past=True,
)

t5 = make_trip(
    arjun, "Hampta Pass & Chandratal", "Manali, Himachal", "Himachal Pradesh",
    "Completed crossover trek — green Kullu valley to desert Lahaul, ending at the moon lake.",
    "Manali Mall Road, 8:00 AM",
    -120, 6, "MODERATE", "COMPLETED", True, 11000, 14,
    [dev, isha, rahul],
    [("Manali → Chika", "Easy start along Jobra trail.", 3020, 3.5, "Chika camp"),
     ("Chika → Balu ka Gera", "Rocky bed of Pir Panjal.", 3600, 6.0, "Balu ka Gera"),
     ("Balu → Hampta Pass", "The crossover — 4,270m.", 4270, 5.5, "Shea Goru"),
     ("Shea Goru → Chatru", "Desert landscape begins.", 3100, 5.0, "Chatru"),
     ("Chatru → Chandratal", "The moon lake.", 4300, None, "Chandratal camp"),
     ("Chandratal → Manali", "Bumpy ride home.", 2000, None, "—")],
    [("Dome tents ×2", "GEAR", "2", None), ("First aid", "FIRST_AID", "1", None)],
    [("Trekking boots", "FOOTWEAR", ""), ("Woolen socks ×3", "CLOTHING", ""),
     ("Rain poncho", "CLOTHING", "Valley weather flips"), ("Power bank", "ELECTRONICS", "")],
    [("DRIVE", "Album — Chandratal sunrise", "https://drive.google.com/demo-hampta")],
    [],
    [(arjun, 7200, "FEES", "Guide + camping"), (dev, 1500, "FOOD", "Manali café day — dev + isha only", [isha])],
    [],
    "alpine-lake-desert", past=True,
)

print("\nGeneral trips…")

t6 = make_trip(
    meera, "Rishikesh Rafting & Camping Weekend", "Rishikesh, Uttarakhand", "Uttarakhand",
    "Two days of Grade III rapids, cliff jumping, riverside camping and bonfire nights. "
    "Zero experience needed — guides handle everything.",
    "Rishikesh Bus Station, 9:00 AM",
    21, 3, "EASY", "CONFIRMED", True, 4500, 20,
    [rahul, dev, sanjay],
    [("Arrive + Marine Drive rafting", "16km stretch, Body Surfing + Cliff Jump at the end.", 380, None, "Riverside camp"),
     ("Full-day raft + kayaking", "The famous 26km run — Three Blind Mice, Roller Coaster, Golf Course.", 370, None, "Riverside camp"),
     ("Bungee + checkout", "83m bungee at Mohan Chatti for the brave, café crawl, leave by 6 PM.", 400, None, "—")],
    [("Tents ×4", "GEAR", "4", None), ("Bonfire kit", "OTHER", "1", sanjay),
     ("First aid", "FIRST_AID", "1", None), ("Bluetooth speaker", "ELECTRONICS", "1", dev)],
    [("Quick-dry clothes ×2", "CLOTHING", "No denim"), ("Slippers/floaters", "FOOTWEAR", ""),
     ("Sunscreen SPF50", "TOILETRIES", ""), ("Swimwear", "OTHER", ""),
     ("Sunglasses strap", "OTHER", "Rafting flips"), ("Dry bag", "GEAR", "Phone protection")],
    [("WHATSAPP", "Rafting crew", "https://chat.whatsapp.com/demo-rishikesh"),
     ("MAPS", "Shivpuri camp", "https://maps.google.com/?q=Shivpuri+Rishikesh")],
    ["Camp check-in 9 AM sharp — rafts leave on schedule.",
     "Bungee slot booked for Day 3 morning. ₹3,500 on site, pay directly."],
    [(meera, 9000, "STAY", "Camp package 2N/3D"), (rahul, 2400, "FOOD", "Dinner + bonfire snacks"),
     (meera, 1500, "FEES", "Cliff jumping session — only the jumpers", [rahul, dev])],
    [(dev, "I can't swim — is that okay?", "Totally. Life jackets + guide per raft."),
     (sanjay, "Bungee optional right?", "100%. Café crawl is the backup plan.")],
    "river-rafting-camp",
    kind="TRIP", trip_type="Adventure",
    cost_includes=["Rafting package", "Riverside camping", "Meals", "Bungee (optional)"],
)

t7 = make_trip(
    kavya, "Goa Beaches & Sunburn Prep", "North Goa", "Goa",
    "4 days of beaches, shacks, scooter rides and the Sunburn main night. "
    "We have a villa in Assagao for the whole crew.",
    "Goa Airport (GOA) arrivals hall, 1:00 PM",
    35, 4, "EASY", "PLANNING", True, 9800, 10,
    [isha, sanjay, dev],
    [("Arrive + Ashwem sunset", "Villa check-in, scooter pickup, sunset shack crawl.", 10, None, "Assagao villa"),
     ("Sunburn main night", "Entry included in the package. Party till 3 AM.", 10, None, "Villa"),
     ("South Goa day", "Palolem + Cola beach. Quiet recovery day.", 15, None, "Palolem hut"),
     ("Breakfast + fly out", "Breakfast at Gunpowder, drop at the airport.", 10, None, "—")],
    [("Scooters ×5", "GEAR", "5", None), ("Villa booking printout", "DOCUMENTS", "1", kavya),
     ("Bluetooth speaker", "ELECTRONICS", "1", isha)],
    [("Swimwear ×2", "OTHER", ""), ("Flip flops", "FOOTWEAR", ""),
     ("Light shirts", "CLOTHING", "Beach shacks have dress codes at night"),
     ("Power bank", "ELECTRONICS", "Festival day"), ("Sunscreen", "TOILETRIES", "")],
    [("WHATSAPP", "Goa crew", "https://chat.whatsapp.com/demo-goa"),
     ("MAPS", "Assagao villa", "https://maps.google.com/?q=Assagao")],
    ["Villa is booked — full payment split coming after the headcount is final.",
     "Sunburn entry via group package, don't buy solo tickets."],
    [(kavya, 28000, "STAY", "Villa 4N — everyone"), (isha, 4200, "TRAVEL", "Airport cabs"),
     (kavya, 3600, "FEES", "Sunburn group entry — party crew only", [sanjay])],
    [(sanjay, "Can non-partiers skip the Sunburn night?", "Yes — beach night at Curlies instead, but entry is still in your cost estimate."),
     (isha, "Scooter license needed?", "Carry any license. Cops are lenient but fine without one.")],
    "beach-sunset-palm",
    kind="TRIP", trip_type="Recreational",
    cost_includes=["Villa stay", "Scooters", "Sunburn entry"],
)

t8 = make_trip(
    sanjay, "Jaipur Heritage & Food Walk", "Jaipur, Rajasthan", "Rajasthan",
    "A long weekend through the Pink City — forts, stepwells, block printing, "
    "and the famous food street of Masala Chowk. Family-friendly pace.",
    "Jaipur Junction, 10:00 AM",
    49, 3, "EASY", "CONFIRMED", True, 5500, 16,
    [meera, rahul, dev, isha],
    [("Amber + Panna Meena", "Amber Fort morning, Panna Meena stepwell, Jal Mahal sunset, Masala Chowk dinner.", 430, None, "Airbnb Bani Park"),
     ("City day", "Hawa Mahal, City Palace, Jantar Mantar, block printing workshop in Sanganer.", 430, None, "Airbnb Bani Park"),
     ("Nahargarh + chill", "Sunrise at Nahargarh, café hopping, evening train home.", 430, None, "—")],
    [("Airbnb booking", "DOCUMENTS", "1", sanjay), ("Camera tripod", "ELECTRONICS", "1", meera)],
    [("Cotton kurtas", "CLOTHING", "December mornings are chilly"), ("Comfortable walking shoes", "FOOTWEAR", "6+ km/day"),
     ("Sunglasses + cap", "OTHER", ""), ("Water bottle", "OTHER", "")],
    [("WHATSAPP", "Jaipur crew", "https://chat.whatsapp.com/demo-jaipur"),
     ("MAPS", "Bani Park Airbnb", "https://maps.google.com/?q=Bani+Park+Jaipur")],
    ["Airbnb is booked for 2 nights — breakfast included.",
     "Block printing workshop: ₹800, pay at the studio."],
    [(sanjay, 9000, "STAY", "Airbnb 2N — everyone"), (sanjay, 1800, "FEES", "Amber + City Palace tickets"),
     (meera, 1200, "FOOD", "Masala Chowk food walk — foodies squad", [rahul, dev, isha])],
    [(dev, "Is 3 days enough for Jaipur?", "Perfect for the classics. Come back for Abhaneri another time.")],
    "palace-fort-heritage",
    kind="TRIP", trip_type="Recreational",
    cost_includes=["Airbnb stay", "Fort tickets", "Food walk"],
)

t9 = make_trip(
    isha, "Kerala Backwaters Houseboat", "Alleppey, Kerala", "Kerala",
    "Slow travel at its best — a private houseboat through the Alleppey backwaters, "
    "Kumarakom bird sanctuary, and a day on Marari beach.",
    "Alleppey Boat Jetty, 11:00 AM",
    60, 4, "EASY", "PLANNING", True, 13500, 8,
    [kavya, meera],
    [("Board the houseboat", "Cruise Punnamada lake, village canals, sunset on the deck.", 1, None, "Houseboat"),
     ("Kumarakom + Marari", "Bird sanctuary morning, beach day, seafood shacks.", 3, None, "Marari resort"),
     ("Ayurveda + Alleppey town", "Couples massage (optional), lighthouse, toddy shop tasting.", 1, None, "Alleppey hotel"),
     ("Checkout + fly out", "Morning train to Kochi, flights after 2 PM.", 1, None, "—")],
    [("Houseboat booking", "DOCUMENTS", "1", isha), ("Board games", "OTHER", "2", kavya)],
    [("Light cottons", "CLOTHING", "Humid even in January"), ("Mosquito repellent", "TOILETRIES", "Backwaters at dusk"),
     ("Flip flops", "FOOTWEAR", ""), ("Paperback", "OTHER", "Deck reading")],
    [("WHATSAPP", "Backwaters group", "https://chat.whatsapp.com/demo-kerala"),
     ("MAPS", "Alleppey jetty", "https://maps.google.com/?q=Alleppey+Boat+Jetty")],
    ["Houseboat menu is fixed — veg + Kerala fish curry, tell me allergies by Jan 10.",
     "Ayurveda massage is extra, book on the spot."],
    [(isha, 32000, "STAY", "Houseboat + resort — everyone"), (kavya, 2200, "FOOD", "Tody shop + seafood run"),
     (isha, 3000, "FEES", "Kumarakom sanctuary + boat — birders only", [meera])],
    [(meera, "Houseboat AC at night?", "Yes, 9 PM to 6 AM, included.")],
    "houseboat-backwaters-palm",
    kind="TRIP", trip_type="Recreational",
    cost_includes=["Houseboat 1N", "Resort 2N", "Kerala meals"],
)

t10 = make_trip(
    paras, "Spiti Valley Road Trip", "Spiti Valley, Himachal", "Himachal Pradesh",
    "Completed 8-day circuit — Manali to Chandratal, Kaza, Key monastery, and the "
    "world's highest post office at Hikkim. A photographer's dream run.",
    "Manali Mall Road, 6:00 AM",
    -90, 8, "MODERATE", "COMPLETED", True, 16500, 10,
    [rahul, sanjay, isha],
    [("Manali → Kalpa", "Sutlej valley, first big views of Kinner Kailash.", 2900, None, "Kalpa"),
     ("Kalpa → Nako", "Nako lake + monastery, Gue mummy on the way.", 3660, None, "Nako"),
     ("Nako → Kaza", "Enter Spiti proper. Dhankar lake detour.", 3650, None, "Kaza"),
     ("Kaza + Key + Kibber", "Key monastery, world's highest post office at Hikkim, Kibber village.", 4270, None, "Kaza"),
     ("Kaza → Chandratal", "Kunzum pass crossing, moon lake camp.", 4300, None, "Chandratal camp"),
     ("Chandratal → Manali", "Batal, Gramphu, Atal tunnel, home.", 2000, None, "—")][:6],
    [("Self-drive SUVs ×2", "GEAR", "2", paras), ("Car docs + permits", "DOCUMENTS", "1", None),
     ("Oxygen canister", "FIRST_AID", "2", None)],
    [("Woollen layers", "CLOTHING", "Nights hit -15°C"), ("Thermos flask", "OTHER", ""),
     ("Sunglasses", "OTHER", "High-altitude glare"), ("Car sick meds", "MEDS", "Winding roads"),
     ("Power bank ×2", "ELECTRONICS", "Long power cuts"), ("Cash", "DOCUMENTS", "No ATMs after Reckong Peo")],
    [("DRIVE", "Album — Spiti 2025", "https://drive.google.com/demo-spiti"),
     ("MAPS", "Kaza", "https://maps.google.com/?q=Kaza")],
    [],
    [(paras, 28000, "TRAVEL", "SUVs + fuel — everyone"), (rahul, 6500, "STAY", "Homestays en route"),
     (paras, 2200, "FOOD", "Kaza café day — only the early risers", [sanjay, isha])],
    [(sanjay, "AMS risk at Chandratal?", "Real. We dosed diamox from day 1 and slept low at Kaza first.")],
    "high-desert-mountains-road", past=True,
    kind="TRIP", trip_type="Road trip",
    cost_includes=["SUVs + fuel", "Homestays", "Permits"],
)

# Co-host demo: Rahul co-hosted the Spiti road trip (promoted by Paras).
spiti_rahul = TrekMember.objects.filter(trek=t10, user=rahul).first()
if spiti_rahul:
    spiti_rahul.role = TrekMember.Role.HOST
    spiti_rahul.save(update_fields=["role"])

# Held-member demo: Dev is on hold for the Goa villa headcount.
goa_dev = TrekMember.objects.filter(trek=t7, user=dev).first()
if goa_dev:
    goa_dev.role = TrekMember.Role.HELD
    goa_dev.save(update_fields=["role"])

print("\nJoin requests…")
JoinRequest.objects.get_or_create(trek=t1, user=sanjay, defaults={"message": "Heard from Rahul — can I join?"})
JoinRequest.objects.get_or_create(trek=t1, user=isha, defaults={"message": "Would love to join this!"})
JoinRequest.objects.get_or_create(trek=t6, user=kavya, defaults={"message": "Is the bungee included? Either way, count me in!"})
print("  3 pending requests created.")

print("Polls, DMs, reply policy…")
from interactions.models import DirectMessage, Poll, PollOption, PollVote  # noqa: E402

poll = Poll.objects.create(trek=t6, created_by=meera, question="Bungee jump on Day 3 — who's in?", allow_multiple=False)
for order, text in enumerate(["Jumping!", "Watching, thanks", "Beach day instead"]):
    PollOption.objects.create(poll=poll, text=text, sort_order=order)
for option_text, voters in [("Jumping!", [rahul, dev]), ("Watching, thanks", [sanjay])]:
    option = poll.options.get(text=option_text)
    for voter in voters:
        PollVote.objects.create(poll=poll, option=option, user=voter)
DirectMessage.objects.create(trek=t6, sender=dev, recipient=meera, body="Hi! Do I need to carry my own life jacket or is it provided?")
DirectMessage.objects.create(trek=t6, sender=meera, recipient=dev, body="Provided at the camp — just carry quick-dry clothes. See you at the jetty!")
DirectMessage.objects.create(trek=t1, sender=dev, recipient=paras, body="First winter trek — any last-minute gear tips?")
question_hosts_only = Question.objects.filter(trek=t1).first()
if question_hosts_only:
    question_hosts_only.reply_policy = "HOSTS_ONLY"
    question_hosts_only.save(update_fields=["reply_policy"])
print("  polls, DMs and reply policies seeded.")

print("Reviews…")
HostReview.objects.get_or_create(host=paras, author=meera, defaults={"rating": 5, "comment": "Paras runs the tightest trips. 10/10.", "host_reply": "Thanks!"})
HostReview.objects.get_or_create(host=paras, author=rahul, defaults={"rating": 4, "comment": "Great planning."})
HostReview.objects.get_or_create(host=paras, author=sanjay, defaults={"rating": 5, "comment": "Seamless. Thinks of everything."})
HostReview.objects.get_or_create(host=arjun, author=sanjay, defaults={"rating": 5, "comment": "Heaviest pack, first to camp."})
HostReview.objects.get_or_create(host=arjun, author=dev, defaults={"rating": 4, "comment": "Learned a lot."})
HostReview.objects.get_or_create(host=meera, author=rahul, defaults={"rating": 5, "comment": "Every sunrise scheduled to the minute — and worth it."})
HostReview.objects.get_or_create(host=isha, author=kavya, defaults={"rating": 5, "comment": "The backwaters trip was pure magic. Isha handles everything."})
HostReview.objects.get_or_create(trek=t4, author=rahul, defaults={"rating": 5, "comment": "Golden meadows, zero clouds."})
HostReview.objects.get_or_create(trek=t4, author=meera, defaults={"rating": 5, "comment": "Best-organized trek.", "host_reply": "Brahmatal next!"})
HostReview.objects.get_or_create(trek=t5, author=dev, defaults={"rating": 4, "comment": "The crossover day is unreal."})
HostReview.objects.get_or_create(trek=t10, author=sanjay, defaults={"rating": 5, "comment": "8 days, 2 SUVs, zero meltdowns. Paras is a machine."})
HostReview.objects.get_or_create(trek=t10, author=isha, defaults={"rating": 5, "comment": "Chandratal under the Milky Way. Still speechless."})
print("  reviews done.")

print("Settlements…")
Settlement.objects.get_or_create(trek=t1, from_user=rahul, to_user=paras, defaults={"amount": Decimal("1000"), "note": "Permit payback", "created_by": rahul})
Settlement.objects.get_or_create(trek=t1, from_user=meera, to_user=paras, defaults={"amount": Decimal("750"), "note": "Cab payback", "created_by": meera})
Settlement.objects.get_or_create(trek=t2, from_user=sanjay, to_user=arjun, defaults={"amount": Decimal("2000"), "note": "Permit contribution", "created_by": sanjay})
Settlement.objects.get_or_create(trek=t4, from_user=rahul, to_user=paras, defaults={"amount": Decimal("1200"), "note": "Full settle", "created_by": rahul})
Settlement.objects.get_or_create(trek=t5, from_user=dev, to_user=arjun, defaults={"amount": Decimal("900"), "note": "Full settle", "created_by": dev})
Settlement.objects.get_or_create(trek=t10, from_user=isha, to_user=paras, defaults={"amount": Decimal("1400"), "note": "Fuel share", "created_by": isha})
Settlement.objects.get_or_create(trek=t6, from_user=dev, to_user=meera, defaults={"amount": Decimal("1500"), "note": "Camp package", "created_by": dev})
print("  settlements done.")

print(f"\n{'=' * 50}")
print("✅ DONE!")
print(f"   Trips total: {Trek.objects.count()} (upcoming: {Trek.objects.exclude(status='COMPLETED').count()}, completed: {Trek.objects.filter(status='COMPLETED').count()})")
print(f"   Members: {TrekMember.objects.count()} | Co-hosts: {TrekMember.objects.filter(role='HOST').count()} | On hold: {TrekMember.objects.filter(role='HELD').count()}")
print(f"   Days: {ItineraryDay.objects.count()} | Expenses: {Expense.objects.count()} (subset splits: {Expense.objects.filter(split_type='EXACT').count()})")
print(f"   Settlements: {Settlement.objects.count()} | Reviews: {HostReview.objects.count()} | Q&A: {Question.objects.count()}")
print(f"   Covers: {Trek.objects.exclude(cover_image='').count()} | Avatars: {sum(1 for u in User.objects.all() if u.profile.avatar)}")
print(f"   Join requests: {JoinRequest.objects.count()}")
print(f"   All passwords: {PASSWORD}")
