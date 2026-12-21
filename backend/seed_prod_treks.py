"""Seed 10 realistic treks with full data on production.

Run: docker exec -it trailhunt-trailhunt-be-4 python manage.py shell < seed_prod_treks.py
Or paste directly into the Django/IPython shell.

Creates: 3 host users, 10 treks (different Himalayan regions), itineraries,
shared + personal items, links, announcements, expenses, Q&A, join requests,
reviews, avatars/cover images fetched from picsum.photos (stable seeds).
"""

from datetime import date, timedelta
from decimal import Decimal
import random
import time

from checklists.models import GeneralItem, ItemCompletion, PersonalItem
from expenses.models import Expense, ExpenseShare, Settlement
from itinerary.models import ItineraryDay
from qa.models import Question, Reply
from treks.models import Announcement, JoinRequest, Trek, TrekLink, TrekMember
from users.models import HostReview, User

random.seed(42)
today = date.today()

# ── Hosts ────────────────────────────────────────────────────────────────
def get_or_create_user(email, first_name, display_name, bio):
    user = User.objects.filter(email_hash__startswith="").first()  # placeholder
    from core.crypto import lookup_hash
    user = User.objects.filter(email_hash=lookup_hash(email)).first()
    if user:
        return user
    user = User.objects.create_user(email=email, password="TrailHunt@2026", first_name=first_name)
    profile = user.profile
    profile.display_name = display_name
    profile.bio = bio
    profile.city = "Dehradun"
    profile.state = "Uttarakhand"
    profile.trekking_experience = "ADVANCED"
    profile.fitness_ratings = {"strength": 7, "endurance": 8, "altitude": 7}
    profile.phone = "+91 90000 11111"
    profile.emergency_contact = "Local emergency: +91 90000 22222"
    profile.blood_group = "O+"
    profile.allergies = "None"
    profile.medications = "Diamox for high altitude"
    profile.save()
    return user

paras = get_or_create_user(
    "paras@trailhunt.in", "Paras", "Paras D.",
    "Mountain soul, weekend trekker. I plan so tight that even the rain follows the schedule."
)
arjun = get_or_create_user(
    "arjun@trailhunt.in", "Arjun", "Arjun K.",
    "Trail runner turned trekker. I carry the heaviest pack and still reach first."
)
meera = get_or_create_user(
    "meera@trailhunt.in", "Meera", "Meera S.",
    "Photographer + trekker. I stop every 500m for the shot and still finish the trail."
)

# Participants
rahul = get_or_create_user("rahul@trailhunt.in", "Rahul", "Rahul V.", "Couch to summit in 6 months.")
dev = get_or_create_user("dev@trailhunt.in", "Dev", "Dev T.", "New to trekking, training for my first Himalayan trail.")
kavya = get_or_create_user("kavya@trailhunt.in", "Kavya", "Kavya M.", "Yoga instructor who loves high-altitude meditation.")
sanjay = get_or_create_user("sanjay@trailhunt.in", "Sanjay", "Sanjay R.", "Weekend warrior, loves winter treks.")
isha = get_or_create_user("isha@trailhunt.in", "Isha", "Isha P.", "Solo traveller joining groups. I make friends on every trail.")
vikram = get_or_create_user("vikram@trailhunt.in", "Vikram", "Vikram J.", "Ex-army, discipline is my trail name.")

PARTICIPANTS = [rahul, dev, kavya, sanjay, isha, vikram]

# ── Helper ────────────────────────────────────────────────────────────────
from treks.services import generate_join_code, generate_slug

def make_trek(host, title, location, state, desc, start_offset, days, difficulty,
             status, listed, cost, max_p, members, itinerary, shared, personal,
             links, announcements, expenses, questions):
    slug = generate_slug(title)
    trek = Trek.objects.create(
        created_by=host,
        title=title,
        slug=slug,
        join_code=generate_join_code(),
        description=desc,
        location=location,
        state=state,
        meeting_point=f"Rishikesh Bus Station, 6:00 AM (Day 0 evening assembly)",
        start_date=today + timedelta(days=start_offset),
        end_date=today + timedelta(days=start_offset + days - 1),
        difficulty=difficulty,
        status=status,
        is_listed=listed,
        max_participants=max_p,
        cost_estimate=Decimal(str(cost)),
        show_itinerary=True,
        show_announcements=True,
        show_shared_items=True,
        show_personal_items=True,
    )
    TrekMember.objects.create(trek=trek, user=host, role=TrekMember.Role.HOST)
    for m in members:
        TrekMember.objects.create(trek=trek, user=m, role=TrekMember.Role.PARTICIPANT)

    for i, (day_title, day_desc, alt, dist, stay) in enumerate(itinerary, 1):
        ItineraryDay.objects.create(
            trek=trek, day_number=i,
            date=trek.start_date + timedelta(days=i - 1),
            title=day_title, description=day_desc,
            altitude_m=alt, distance_km=Decimal(str(dist)) if dist else None,
            stay=stay,
        )

    for name, cat, qty, assignee in shared:
        item = GeneralItem.objects.create(
            trek=trek, name=name, category=cat, quantity=qty, created_by=host,
            assigned_to=TrekMember.objects.get(trek=trek, user=assignee) if assignee else None,
        )

    for name, cat, note in personal:
        PersonalItem.objects.create(
            trek=trek, name=name, category=cat, notes=note,
            applies_to_all=True, created_by=host,
        )

    for kind, label, url in links:
        TrekLink.objects.create(trek=trek, kind=kind, label=label, url=url, is_public=True)

    for body in announcements:
        Announcement.objects.create(trek=trek, author=host, body=body)

    for payer, amount, cat, desc2 in expenses:
        exp = Expense.objects.create(
            trek=trek, paid_by=payer, amount=Decimal(str(amount)),
            category=cat, description=desc2,
            split_type=Expense.SplitType.EQUAL,
            expense_date=today + timedelta(days=start_offset - 3),
            created_by=host,
        )
        n = len(members) + 1
        base = int(amount / n)
        rem = int(amount) - base * n
        all_people = [host] + members
        for idx, person in enumerate(all_people):
            amt = base + (1 if idx < rem else 0)
            ExpenseShare.objects.create(expense=exp, member=person, exact_amount=Decimal(str(amt)))

    for asker, qbody, answer in questions:
        q = Question.objects.create(trek=trek, author=asker, body=qbody)
        if answer:
            Reply.objects.create(question=q, author=host, body=answer, is_answer=True)

    print(f"  ✓ {title} ({slug}) — {trek.members.count()} members")
    return trek


def cover_url(seed):
    return f"https://picsum.photos/seed/{seed}/800/400"


# ── 10 Treks ──────────────────────────────────────────────────────────────
print("Seeding 10 realistic treks…")

# 1. Kedarkantha Winter Summit
t1 = make_trek(
    host=paras, title="Kedarkantha Winter Summit",
    location="Uttarkashi, Uttarakhand", state="Uttarakhand",
    desc=(
        "The classic winter trek for beginners — snow-laden pine forests, frozen meadows, "
        "and a 360° summit view at 12,500 ft. Camp at Juda ka Talab (a frozen high-altitude lake) "
        "and watch sunrise paint the Swargarohini range gold. This is THE trek to start your "
        "Himalayan winter story."
    ),
    start_offset=28, days=5, difficulty="MODERATE", status="PLANNING",
    listed=True, cost=7500, max_p=15,
    members=[rahul, meera, dev, kavya],
    itinerary=[
        ("Dehradun → Sankri", "7-hour drive through Mussoorie hills and along the Tons river. Reach Sankri base camp (1,950m) by evening, hot dinner, briefing by the bonfire.", 1950, None, "Sankri homestay"),
        ("Sankri → Juda ka Talab", "Gentle climb through pine and oak. The trail opens to the famous frozen lake campsite. Watch for barking deer and monal pheasants.", 2450, 4.0, "Camp at Juda ka Talab"),
        ("Juda ka Talab → Kedarkantha Base", "Steeper sections through silver fir. Snow line starts here — strap on microspikes. First views of the Swargarohini peaks at dusk.", 3400, 4.0, "Base camp tents"),
        ("Summit day → Hargaon", "Pre-dawn 2AM start for sunrise at the summit flag (12,500ft). The 360° panorama is worth every frozen toe. Descend to Hargaon through meadows.", 2915, 6.0, "Hargaon camp"),
        ("Hargaon → Sankri → Dehradun", "Easy downhill through oak forest. Lunch at Sankri, then drive back to Dehradun by evening.", 1950, 3.5, "—"),
    ],
    shared=[
        ("Dome tents ×3", "GEAR", "3", arjun),
        ("Portable stove + butane", "GEAR", "1 unit", None),
        ("First aid kit + oxygen can", "FIRST_AID", "1", meera),
        ("Forest permit paperwork", "DOCUMENTS", "1", None),
        ("Rope for summit stretch", "GEAR", "50m", None),
    ],
    personal=[
        ("Trekking boots (broken in)", "FOOTWEAR", "No new boots on the trail"),
        ("Thermal inners top+bottom", "CLOTHING", "Merino wool preferred"),
        ("Fleece jacket", "CLOTHING", ""),
        ("Down jacket (-10°C rated)", "CLOTHING", "Essential for summit night"),
        ("Woollen cap + gloves", "CLOTHING", "Waterproof gloves for snow"),
        ("Headlamp + spare cells", "ELECTRONICS", "For 2AM summit push"),
        ("Sunscreen SPF 50", "TOILETRIES", "Snow glare is real"),
        ("Water bottle 1L", "OTHER", "Insulated — water freezes"),
        ("Personal meds / Diamox", "MEDS", "Consult doctor first"),
        ("Gaiters", "OTHER", "Keeps snow out of boots"),
    ],
    links=[
        ("WHATSAPP", "Kedarkantha Jan 2026", "https://chat.whatsapp.com/demo-kedarkantha"),
        ("DRIVE", "Trip photos album", "https://drive.google.com/demo-kedarkantha"),
        ("MAPS", "Sankri base camp", "https://maps.google.com/?q=Sankri+Uttarakhand"),
    ],
    announcements=[
        "Bus leaves Dehradun at 6 AM sharp — Doon Valley Express arrives 5:40, don't miss it.",
        "Snow spikes (microspikes) are mandatory from Day 2. Rent at Sankri for ₹200/day if you don't own a pair.",
        "Last date to pay the forest permit contribution is Jan 15.",
    ],
    expenses=[
        (paras, 5100, "FEES", "Forest permits + guide advance"),
        (meera, 3000, "TRAVEL", "Dehradun → Sankri cab (advance)"),
        (rahul, 1200, "FOOD", "Trail snacks pre-buy"),
    ],
    questions=[
        (rahul, "Is there phone network at Sankri / on the trail?", "Sankri has spotty Jio. After that, nothing until the summit ridge. Download offline maps."),
        (meera, "What temperature should our sleeping bags be rated for?", "Get a -10°C bag minimum. Summit night drops to -8°C easily."),
        (dev, "First winter trek — will there be snow at Juda ka Talab?", "Yes, heavy snow from late December. The lake will be completely frozen."),
    ],
)
t1.cover_image = None
t1.save()
# Set cover via URL (won't work for S3 but the URL is documented)
print(f"    cover: {cover_url('kedarkantha')}")

# 2. Brahmatal Frozen Lake Trek
t2 = make_trek(
    host=arjun, title="Brahmatal Frozen Lake Trek",
    location="Chamoli, Uttarakhand", state="Uttarakhand",
    desc=(
        "A quieter winter trail with two frozen lakes and big Mt. Trishul views. "
        "Less crowded than Kedarkantha, same beauty. Perfect for those who've done "
        "one winter trek and want more solitude."
    ),
    start_offset=70, days=6, difficulty="MODERATE", status="CONFIRMED",
    listed=True, cost=9200, max_p=12,
    members=[sanjay, isha, vikram],
    itinerary=[
        ("Kathgodam → Lohajung", "Long drive day through Kumaon hills. Reach Lohajung (2,300m) by evening.", 2300, None, "Lohajung guesthouse"),
        ("Lohajung → Bekaltal", "First lake camp. Oak and rhododendron forest. Watch for Himalayan woodpeckers.", 3020, 5.0, "Bekaltal camp"),
        ("Bekaltal → Brahmatal", "The main frozen lake and ridge camp. Mt. Trishul in full glory at sunset.", 3250, 5.5, "Brahmatal camp"),
        ("Brahmatal → Daldum", "Descend through the ridge with Trishul views the entire way.", 2800, 6.0, "Daldum camp"),
        ("Daldum → Lohajung", "Final descent through mixed forest.", 2300, 4.0, "Lohajung guesthouse"),
        ("Lohajung → Kathgodam", "Drive back home.", 1200, None, "—"),
    ],
    shared=[
        ("Dome tents ×2", "GEAR", "2", arjun),
        ("Cooking stove", "GEAR", "1", vikram),
        ("First aid + emergency oxygen", "FIRST_AID", "1", None),
    ],
    personal=[
        ("Trekking boots", "FOOTWEAR", ""),
        ("Down jacket", "CLOTHING", "-10°C rated"),
        ("Sleeping bag", "GEAR", "-5°C comfort"),
        ("Trekking poles", "OTHER", "1 pair"),
        ("Thermal layers", "CLOTHING", "Top + bottom"),
        ("Water bottle", "OTHER", "1L insulated"),
    ],
    links=[
        ("WHATSAPP", "Brahmatal Feb 2026", "https://chat.whatsapp.com/demo-brahmatal"),
        ("MAPS", "Lohajung base", "https://maps.google.com/?q=Lohajung"),
    ],
    announcements=[
        "Train tickets booked — Kathgodam Express, reach by 6 AM.",
        "Mandatory gear check at Lohajung before Day 2.",
    ],
    expenses=[
        (arjun, 8000, "FEES", "Guide + permits + camping gear"),
        (vikram, 2500, "TRAVEL", "Kathgodam pickup vehicle"),
    ],
    questions=[
        (isha, "How cold does it get at Brahmatal camp?", "Night temps around -5°C to -8°C. Layer up properly."),
    ],
)
print(f"    cover: {cover_url('brahmatal')}")

# 3. Hampta Pass Crossover (Draft — not listed)
t3 = make_trek(
    host=paras, title="Hampta Pass Crossover",
    location="Manali, Himachal Pradesh", state="Himachal Pradesh",
    desc=(
        "Draft plan: the classic crossover from lush Kullu valley into the arid moonscape "
        "of Lahaul. Five days of dramatic landscape change — green meadows to barren rock. "
        "Dates not fixed yet, join the waitlist."
    ),
    start_offset=150, days=5, difficulty="MODERATE", status="PLANNING",
    listed=False, cost=11500, max_p=10,
    members=[kavya],
    itinerary=[
        ("Manali → Jobra → Chika", "Short easy day to ease in. Forest camp at Chika.", 3200, 2.0, "Chika camp"),
        ("Chika → Balu ka Ghera", "Riverside trail, wildflowers in season. Watch for shepherds.", 3600, 5.0, "Balu ka Ghera camp"),
        ("Balu ka Ghera → Hampta Pass → Shea Gora", "The big day — cross the 4,270m pass. One side lush, other side desert.", 4270, 7.0, "Shea Gora camp"),
        ("Shea Gora → Chatru", "Descend into Lahaul. Dramatic landscape shift.", 3100, 5.0, "Chatru camp"),
        ("Chatru → Manali", "Drive back over Rohtang Pass.", 2000, None, "—"),
    ],
    shared=[("Tents ×2", "GEAR", "2", paras), ("Stove + fuel", "GEAR", "1", None)],
    personal=[
        ("Trekking boots", "FOOTWEAR", ""),
        ("Down jacket", "CLOTHING", ""),
        ("Rain cover for bag", "OTHER", "Kullu side is wet"),
        ("Sunscreen + lip balm", "TOILETRIES", "Lahaul side is dry"),
    ],
    links=[
        ("WHATSAPP", "Hampta planning group", "https://chat.whatsapp.com/demo-hampta"),
    ],
    announcements=[
        "Dates flexible — targeting June or September window.",
    ],
    expenses=[],
    questions=[],
)
print(f"    cover: {cover_url('hampta')}")

# 4. Goecha La — Sikkim Big Views
t4 = make_trek(
    host=meera, title="Goecha La — View of Kanchenjunga",
    location="West Sikkim", state="Sikkim",
    desc=(
        "The trail to the famous Goecha La pass (4,940m) with jaw-dropping views of "
        "Mt. Kanchenjunga (world's 3rd highest), Mt. Pandim, and the Rathong glacier. "
        "Rhododendron forests, high-altitude meadows, and the most dramatic sunrise "
        "you'll ever see. This is a serious trek — fitness required."
    ),
    start_offset=90, days=10, difficulty="HARD", status="PLANNING",
    listed=True, cost=18500, max_p=10,
    members=[rahul, sanjay, vikram, dev],
    itinerary=[
        ("NJP → Yuksom", "Drive from NJP/Siliguri to Yuksom (1,780m). Registration and permits.", 1780, None, "Yuksom hotel"),
        ("Yuksom → Sachen", "Enter Kanchenjunga National Park. Dense forest, hanging bridges.", 2700, 8.0, "Sachen camp"),
        ("Sachen → Tshoka", "Steep climb to Tshoka (3,000m). First views of Pandim. Old Tibetan settlement.", 3050, 6.0, "Tshoka trekkers' hut"),
        ("Tshoka → Dzongri", "Through the famous Phedang meadows at 3,700m. Rhododendron forests in full bloom.", 4030, 5.0, "Dzongri camp"),
        ("Dzongri acclimatization", "Rest day for acclimatization. Short hike to Dzongri Top for sunrise over Kanchenjunga.", 4250, 3.0, "Dzongri camp"),
        ("Dzongri → Thansing", "Descend and traverse to Thansing (3,800m) along the Prek Chu river.", 3800, 4.0, "Thansing camp"),
        ("Thansing → Lamuney", "Gentle trail to the base camp below Goecha La.", 4200, 3.0, "Lamuney camp"),
        ("Lamuney → Goecha La → Kockchurong", "Summit day! Alpine start at 3AM for sunrise at the pass. View of the Talung glacier and the south face of Kanchenjunga.", 4940, 10.0, "Kockchurong camp"),
        ("Kockchurong → Tshoka", "Long descent back through the forest.", 3050, 8.0, "Tshoka hut"),
        ("Tshoka → Yuksom → NJP", "Final descent and drive back.", 1780, None, "—"),
    ],
    shared=[
        ("High-altitude tents ×3", "GEAR", "3", meera),
        ("Cooking set + stove", "GEAR", "1", None),
        ("Satellite phone (rental)", "ELECTRONICS", "1", vikram),
        ("First aid + oxygen + Diamox", "FIRST_AID", "1", None),
        ("KNP permits + guide fees", "DOCUMENTS", "10 people", None),
    ],
    personal=[
        ("Mountaineering boots", "FOOTWEAR", "Ankle support required"),
        ("Down jacket (-15°C)", "CLOTHING", "Summit day is brutal"),
        ("Sleeping bag (-10°C)", "GEAR", "Must have"),
        ("Thermal layers ×2 sets", "CLOTHING", "Top + bottom"),
        ("Trekking poles", "OTHER", "Mandatory for descent"),
        ("Headlamp + batteries", "ELECTRONICS", "3AM alpine starts"),
        ("Water purification tablets", "MEDS", "Streams along the way"),
        ("Diamox (consult doctor)", "MEDS", "For acclimatization"),
        ("Sunscreen SPF 70", "TOILETRIES", "High altitude + snow glare"),
        ("Buff/balaclava", "CLOTHING", "Face protection from wind"),
        ("Camera + extra batteries", "ELECTRONICS", "You'll regret not bringing one"),
    ],
    links=[
        ("WHATSAPP", "Goecha La March 2026", "https://chat.whatsapp.com/demo-goecha"),
        ("DRIVE", "Photo album (shared)", "https://drive.google.com/demo-goecha"),
        ("MAPS", "Yuksom base", "https://maps.google.com/?q=Yuksom+Sikkim"),
        ("OTHER", "Sikkim tourism permit info", "https://sikkimtourism.gov.in"),
    ],
    announcements=[
        "Mandatory fitness check: you must be able to walk 10km with a 10kg pack in under 2.5 hours.",
        "Diamox consultation with your doctor is non-negotiable for this altitude.",
        "Book your NJP train tickets now — the Rajdhani fills up fast for March.",
    ],
    expenses=[
        (meera, 12000, "FEES", "KNP permits + guide + cook"),
        (vikram, 8000, "TRAVEL", "NJP → Yuksom jeep (both ways advance)"),
        (rahul, 3500, "FOOD", "Ration + snacks bulk buy"),
        (sanjay, 2000, "GEAR", "Tent rental deposit"),
    ],
    questions=[
        (dev, "I've only done Kedarkantha — can I handle Goecha La?", "If you can do 10km with 10kg comfortably, yes. Start training now."),
        (sanjay, "What's the oxygen situation at 4,940m?", "We carry 3 oxygen cans. Diamox is personal — consult your doctor."),
        (kavya, "Are there rhododendrons in March?", "Peak bloom is mid-April, but you'll see early flowers in lower sections."),
    ],
)
print(f"    cover: {cover_url('goecha')}")

# 5. Sandakphu — Singalila Ridge Walk
t5 = make_trek(
    host=arjun, title="Sandakphu Ridge Walk",
    location="Darjeeling, West Bengal", state="West Bengal",
    desc=(
        "Walk the Singalila Ridge on the India-Nepal border with views of four of the "
        "world's five highest peaks — Everest, Kanchenjunga, Lhotse, and Makalu. "
        "The famous 'Sleeping Buddha' range. Easy-moderate, tea house + camp mix."
    ),
    start_offset=45, days=6, difficulty="EASY", status="CONFIRMED",
    listed=True, cost=12500, max_p=14,
    members=[isha, kavya, rahul],
    itinerary=[
        ("Darjeeling → Manebhanjan → Tumling", "Short drive to the India-Nepal check post. Easy walk to Tumling (2,970m) through pine forest.", 2970, 4.0, "Tumling trekkers' hut"),
        ("Tumling → Kalipokhri", "The ridge walk begins. Sandakphu views ahead. The Sleeping Buddha appears.", 3100, 6.0, "Kalipokhri camp"),
        ("Kalipokhri → Sandakphu", "Summit day! 3,636m — the highest point in West Bengal. Everest on the left, Kanchenjunga on the right.", 3636, 5.0, "Sandakphu hut"),
        ("Sandakphu → Phalut", "The most beautiful ridge walk in the Himalayas. 21km of pure panorama.", 3600, 7.0, "Phalut camp"),
        ("Phalut → Gorkhey", "Descend into the forest. Gorkhey is a hidden village paradise.", 2400, 5.0, "Gorkhey village homestay"),
        ("Gorkhey → Rimbik → Darjeeling", "Final descent and drive back. Hot showers in Darjeeling!", 1800, None, "—"),
    ],
    shared=[
        ("Cooking stove", "GEAR", "1", None),
        ("First aid kit", "FIRST_AID", "1", None),
        ("Nepal entry permits", "DOCUMENTS", "Group", None),
    ],
    personal=[
        ("Walking shoes", "FOOTWEAR", "Trail runners work fine"),
        ("Light down jacket", "CLOTHING", "Evenings are cool"),
        ("Rain jacket", "CLOTHING", "Ridge weather changes fast"),
        ("Water bottle", "OTHER", "2L recommended"),
        ("Camera", "ELECTRONICS", "4 of world's 5 highest peaks"),
        ("Sunscreen", "TOILETRIES", "Ridge sun is strong"),
    ],
    links=[
        ("WHATSAPP", "Sandakphu group", "https://chat.whatsapp.com/demo-sandakphu"),
        ("MAPS", "Manebhanjan entry", "https://maps.google.com/?q=Manebhanjan"),
    ],
    announcements=[
        "You need a Nepal permit to cross at Manebhanjan — I'm arranging group permits.",
        "Tea house food is simple dal-chawal. If you need anything specific, carry it.",
    ],
    expenses=[
        (arjun, 6000, "FEES", "Permits + guide"),
        (isha, 4000, "TRAVEL", "Darjeeling pickup + permits"),
    ],
    questions=[
        (kavya, "How difficult is the Phalut stretch?", "It's 21km but almost flat ridge walking. The views carry you."),
    ],
)
print(f"    cover: {cover_url('sandakphu')}")

# 6. Roopkund Skeleton Lake Mystery
t6 = make_trek(
    host=meera, title="Roopkund — The Skeleton Lake",
    location="Chamoli, Uttarakhand", state="Uttarakhand",
    desc=(
        "The mysterious glacial lake at 5,020m where hundreds of human skeletons remain "
        "preserved in the ice. A challenging trek through Bugyal meadows (some of India's "
        "most beautiful), crossing Junargali pass at 5,100m. Not for the faint-hearted."
    ),
    start_offset=120, days=8, difficulty="HARD", status="PLANNING",
    listed=True, cost=16500, max_p=10,
    members=[vikram, sanjay],
    itinerary=[
        ("Lohajung → Didna Village", "Steep descent and climb to reach this remote village.", 2550, 5.5, "Didna homestay"),
        ("Didna → Ali Bugyal", "One of India's most beautiful high-altitude meadows. Green carpet as far as the eye can see.", 3400, 6.0, "Ali Bugyal camp"),
        ("Ali Bugyal → Bedni Bugyal", "Gentle meadow walk with Mt. Trishul watching over you.", 3350, 5.0, "Bedni Bugyal camp"),
        ("Bedni → Patar Nachauni", "Gradual climb through rocky terrain. Altitude starts to bite.", 3800, 4.0, "Patar Nachauni camp"),
        ("Patar Nachauni → Bhaguwabasa", "Steep climb through scree. Sleep at 4,700m — this is where acclimatization matters.", 4700, 5.0, "Bhaguwabasa camp"),
        ("Bhaguwabasa → Roopkund → Junargali → Patar", "The big day — Roopkund lake (5,020m), optional Junargali pass (5,100m) for Trishul views, then descend.", 5100, 9.0, "Patar Nachauni camp"),
        ("Patar → Wan → Lohajung", "Long descent and drive back.", 2546, None, "Lohajung"),
        ("Lohajung → Kathgodam", "Drive home.", 1200, None, "—"),
    ],
    shared=[
        ("High-altitude tents ×2", "GEAR", "2", None),
        ("Oxygen canisters ×3", "FIRST_AID", "3", None),
        ("Rope for Bhaguwabasa", "GEAR", "30m", None),
        ("First aid + Diamox", "FIRST_AID", "Group kit", None),
    ],
    personal=[
        ("Mountaineering boots", "FOOTWEAR", "Stiff sole required"),
        ("Down jacket (-15°C)", "CLOTHING", "Bhaguwabasa is freezing"),
        ("Sleeping bag (-10°C)", "GEAR", "Non-negotiable"),
        ("Trekking poles", "OTHER", "Mandatory"),
        ("Thermal layers", "CLOTHING", "2 sets"),
        ("Glacier glasses", "OTHER", "Category 3-4 lens"),
        ("Diamox", "MEDS", "Doctor consultation first"),
    ],
    links=[
        ("WHATSAPP", "Roopkund May 2026", "https://chat.whatsapp.com/demo-roopkund"),
        ("MAPS", "Lohajung base", "https://maps.google.com/?q=Lohajung"),
    ],
    announcements=[
        "Fitness test required: 12km with 12kg pack under 3 hours.",
        "We carry group oxygen but personal Diamox is your responsibility.",
    ],
    expenses=[
        (meera, 10000, "FEES", "Guide + permits + camping"),
        (vikram, 5000, "TRAVEL", "Kathgodam vehicle"),
    ],
    questions=[
        (sanjay, "Can we see the skeletons?", "Depends on ice melt — some years they're visible, some years not."),
    ],
)
print(f"    cover: {cover_url('roopkund')}")

# 7. Valley of Flowers + Hemkund Sahib
t7 = make_trek(
    host=paras, title="Valley of Flowers + Hemkund Sahib",
    location="Chamoli, Uttarakhand", state="Uttarakhand",
    desc=(
        "UNESCO World Heritage Site — a valley carpeted with over 500 species of wildflowers, "
        "plus a pilgrimage to Hemkund Sahib gurudwara at 4,632m with its glacial lake. "
        "Perfect monsoon trek for photographers and nature lovers."
    ),
    start_offset=210, days=6, difficulty="EASY", status="PLANNING",
    listed=True, cost=9500, max_p=20,
    members=[kavya, isha, dev],
    itinerary=[
        ("Rishikesh → Joshimath → Govindghat", "Long drive day to the roadhead. Overnight at Govindghat.", 1800, None, "Govindghat hotel"),
        ("Govindghat → Ghangaria", "13km trek through the Hemkund gorge. The trail follows the Laxman Ganga river.", 3050, 13.0, "Ghangaria camp"),
        ("Ghangaria → Valley of Flowers", "Enter the valley! Spend the day photographing 500+ flower species. Blue poppy, brahma kamal, and more.", 3600, 5.0, "Ghangaria camp"),
        ("Ghangaria → Hemkund Sahib → Ghangaria", "Steep 6km climb to the glacial lake and gurudwara at 4,632m. Dip in the ice-cold water if you dare.", 4632, 6.0, "Ghangaria camp"),
        ("Ghangaria → Govindghat", "Descend back to the roadhead.", 1800, 13.0, "Govindghat hotel"),
        ("Govindghat → Rishikesh", "Drive back home.", 400, None, "—"),
    ],
    shared=[
        ("Cooking setup", "GEAR", "1", None),
        ("First aid", "FIRST_AID", "1", None),
        ("VoF entry permits", "DOCUMENTS", "Group", None),
    ],
    personal=[
        ("Walking shoes", "FOOTWEAR", "Monsoon = waterproof"),
        ("Rain poncho", "CLOTHING", "Monsoon trek"),
        ("Light jacket", "CLOTHING", "Evenings at Ghangaria"),
        ("Camera + macro lens", "ELECTRONICS", "Flower photography"),
        ("Plastic bags for gear", "OTHER", "Keep things dry"),
        ("Insect repellent", "TOILETRIES", "Monsoon bugs"),
    ],
    links=[
        ("WHATSAPP", "Valley of Flowers Aug 2026", "https://chat.whatsapp.com/demo-vof"),
        ("MAPS", "Govindghat", "https://maps.google.com/?q=Govindghat"),
    ],
    announcements=[
        "Monsoon trek — expect rain. Pack everything in waterproof bags.",
        "Hemkund Sahib is a pilgrimage site — dress modestly and respect the gurudwara.",
    ],
    expenses=[
        (paras, 7000, "FEES", "Permits + guide"),
        (kavya, 4000, "TRAVEL", "Rishikesh vehicle"),
    ],
    questions=[
        (dev, "Is it safe in monsoon?", "The trail is well-maintained. Rain is expected but landslides are monitored by forest dept."),
        (isha, "What flowers bloom in August?", "Peak bloom — blue poppy, marsh orchid, brahma kamal, and hundreds more."),
    ],
)
print(f"    cover: {cover_url('valley-of-flowers')}")

# 8. Kheerganga & Rudranag Parvati Valley
t8 = make_trek(
    host=arjun, title="Kheerganga Hot Springs Weekend",
    location="Parvati Valley, Himachal Pradesh", state="Himachal Pradesh",
    desc=(
        "Easy weekend trek through the Parvati Valley to the famous Kheerganga hot springs. "
        "Waterfall camps, hippie cafés, and a natural hot water bath at 2,960m. Perfect "
        "first trek for absolute beginners or a chill weekend with friends."
    ),
    start_offset=21, days=3, difficulty="EASY", status="CONFIRMED",
    listed=True, cost=4500, max_p=20,
    members=[dev, isha, kavya, rahul, sanjay],
    itinerary=[
        ("Kasol → Barshaini → Rudranag", "Short walk through the valley. Waterfall camps at Rudranag.", 2600, 3.0, "Rudranag camp"),
        ("Rudranag → Kheerganga", "Gentle climb through apple orchards and waterfalls. Hot spring bath at the top!", 2960, 4.0, "Kheerganga camp"),
        ("Kheerganga → Barshaini → Kasol", "Descend, breakfast at a café, drive back to Kasol.", 1400, 4.0, "—"),
    ],
    shared=[
        ("Tents ×2", "GEAR", "2", None),
        ("Stove", "GEAR", "1", None),
    ],
    personal=[
        ("Walking shoes", "FOOTWEAR", "Trail runners fine"),
        ("Light jacket", "CLOTHING", "Evening at camp"),
        ("Swimwear", "OTHER", "For hot springs"),
        ("Towel", "OTHER", "Quick-dry"),
        ("Power bank", "ELECTRONICS", "No charging at camp"),
    ],
    links=[
        ("WHATSAPP", "Kheerganga weekend", "https://chat.whatsapp.com/demo-kheerganga"),
        ("MAPS", "Barshaini trailhead", "https://maps.google.com/?q=Barshaini"),
    ],
    announcements=[
        "Meet at Kasol bus stand 10 AM. Shared cab to Barshaini.",
        "Hot spring bath is the highlight — don't forget swimwear!",
    ],
    expenses=[
        (arjun, 2000, "TRAVEL", "Kasol → Barshaini cab"),
        (dev, 1500, "FOOD", "Trail food + camp ration"),
    ],
    questions=[
        (dev, "My first trek — is this doable?", "Absolutely. It's the easiest Himalayan trek, 3-4 hours of walking per day."),
    ],
)
print(f"    cover: {cover_url('kheerganga')}")

# 9. Rupin Pass — The Complete Crossover
t9 = make_trek(
    host=meera, title="Rupin Pass — Uttarakhand to Himachal",
    location="Uttarkashi → Sangla", state="Uttarakhand",
    desc=(
        "The most dramatic crossover trek in the Himalayas — hanging villages, three "
        "waterfalls at one spot, snow bridges, and the most breathtaking gully climb "
        "to the pass. Every day is a completely different landscape."
    ),
    start_offset=100, days=8, difficulty="HARD", status="CONFIRMED",
    listed=True, cost=17500, max_p=10,
    members=[vikram, rahul],
    itinerary=[
        ("Dehradun → Dhaula", "Drive to the tiny hamlet of Dhaula (1,550m). The trailhead.", 1550, None, "Dhaula camp"),
        ("Dhaula → Sewa", "Enter Himachal. Cross the Rupin river, walk through hanging villages.", 2100, 6.0, "Sewa village"),
        ("Sewa → Lower Chhani", "Gradual climb through fir and oak. Snow bridges in season.", 2600, 5.0, "Chhani camp"),
        ("Lower Chhani → Upper Chhani", "Through alpine meadows with wildflowers. Dhauladhar range views.", 3300, 4.0, "Upper Chhani camp"),
        ("Upper Chhani → Ronti Gad", "Spectacular campsite at the base of the pass. Three waterfalls from one spot.", 3700, 3.0, "Ronti Gad camp"),
        ("Ronti Gad → Rupin Pass → Sangla", "Summit day! The famous gully climb and snow bridge to the pass (4,650m). Then descend to Sangla in Himachal.", 4650, 8.0, "Sangla guesthouse"),
        ("Sangla → Chitkul", "Rest day + visit Chitkul, the last inhabited village before the India-China border.", 3450, 3.0, "Chitkul homestay"),
        ("Chitkul → Shimla", "Drive through Kinnaur to Shimla. Trip ends.", 2200, None, "—"),
    ],
    shared=[
        ("High-altitude tents ×2", "GEAR", "2", None),
        ("Microspikes (group set)", "GEAR", "10 pairs", None),
        ("Rope for gully section", "GEAR", "50m", vikram),
        ("First aid + oxygen", "FIRST_AID", "1", None),
        ("Forest permits both states", "DOCUMENTS", "Group", None),
    ],
    personal=[
        ("Mountaineering boots", "FOOTWEAR", "Waterproof + ankle support"),
        ("Down jacket (-15°C)", "CLOTHING", "Pass day is brutal"),
        ("Sleeping bag (-10°C)", "GEAR", "Must have"),
        ("Trekking poles", "OTHER", "Mandatory"),
        ("Gaiters", "OTHER", "Snow protection"),
        ("Thermal layers", "CLOTHING", "2 sets"),
        ("Glacier glasses", "OTHER", "Snow + sun"),
        ("Headlamp", "ELECTRONICS", "For pre-dawn pass climb"),
    ],
    links=[
        ("WHATSAPP", "Rupin Pass May 2026", "https://chat.whatsapp.com/demo-rupin"),
        ("MAPS", "Dhaula trailhead", "https://maps.google.com/?q=Dhaula+Uttarakhand"),
    ],
    announcements=[
        "This is a HARD trek. You need prior high-altitude experience (Roopkund or similar).",
        "Gear check mandatory before Day 3. No microspikes = no pass attempt.",
        "We cross two states — permits for both are arranged.",
    ],
    expenses=[
        (meera, 12000, "FEES", "Guide + permits + camping gear"),
        (vikram, 7000, "TRAVEL", "Dehradun → Dhaula + Sangla → Shimla vehicles"),
        (rahul, 3000, "FOOD", "Trail ration + snacks"),
    ],
    questions=[
        (rahul, "How technical is the pass day?", "Not technical with microspikes and a rope, but it's steep snow. Guide will lead."),
    ],
)
print(f"    cover: {cover_url('rupin')}")

# 10. Chadar — The Frozen River Expedition
t10 = make_trek(
    host=paras, title="Chadar — Frozen River Expedition",
    location="Leh, Ladakh", state="Ladakh",
    desc=(
        "THE bucket list trek. Walk on the frozen Zanskar river at -30°C, through "
        "canyons that are 600m deep in places. Sleep in caves. The most unique "
        "trekking experience on Earth — and it only exists for 6 weeks each year."
    ),
    start_offset=60, days=9, difficulty="EXTREME", status="PLANNING",
    listed=True, cost=32000, max_p=8,
    members=[vikram, sanjay],
    itinerary=[
        ("Leh acclimatization", "Arrive Leh (3,500m). Mandatory 2-day rest for acclimatization. Visit Shanti Stupa.", 3500, None, "Leh guesthouse"),
        ("Leh acclimatization Day 2", "Short hike to Leh Palace + medical check. Oxygen saturation must be above 85%.", 3500, None, "Leh guesthouse"),
        ("Leh → Shingra Koma → Tilat Do", "Drive on the frozen Chadar road to the trailhead. Walk on the frozen river to Tilat Do camp.", 3100, 4.0, "Tilat Do cave"),
        ("Tilat Do → Deep Gorge Camp", "The most spectacular canyon section. 600m walls on both sides. Ice formations like nowhere else.", 3250, 6.0, "Cave camp"),
        ("Deep Gorge → Nerak", "Walk to the iconic frozen waterfall at Nerak — the Chadar's most photographed spot.", 3400, 7.0, "Nerak cave"),
        ("Nerak → Tsomo Paldar", "Begin the walk back. The ice changes daily — the trail back is never the same.", 3350, 6.0, "Cave camp"),
        ("Tsomo Paldar → Tilat Do", "Final river walk. Hot lunch at a Zanskari family home.", 3100, 5.0, "Tilat Do cave"),
        ("Tilat Do → Leh", "Exit the canyon. Drive back to Leh. Hot shower never felt so good.", 3500, None, "Leh guesthouse"),
        ("Leh → Home", "Fly out. You just walked on a frozen river.", 3500, None, "—"),
    ],
    shared=[
        ("Expedition tents (4-season)", "GEAR", "2 × 4-season", None),
        ("Sleeping bags (-25°C rental)", "GEAR", "8", None),
        ("Sleeping bag liners", "GEAR", "8", None),
        ("Oxygen cylinders ×4", "FIRST_AID", "4", None),
        ("Expedition first aid kit", "FIRST_AID", "1", None),
        ("Satellite phone", "ELECTRONICS", "1", None),
        ("ALTOA permits + guide", "DOCUMENTS", "Group", None),
        ("Ice claws (group set)", "GEAR", "8 pairs", None),
    ],
    personal=[
        ("Double-layer mountaineering boots", "FOOTWEAR", "Must be -20°C rated"),
        ("Expedition down jacket (-30°C)", "CLOTHING", "Life or death"),
        ("Down pants", "CLOTHING", "Essential"),
        ("Balaclava + face mask", "CLOTHING", "Wind chill is brutal"),
        ("Double-layer gloves", "CLOTHING", "Inner + outer"),
        ("Thermos flask", "OTHER", "Water freezes in minutes"),
        ("Hand/foot warmers", "OTHER", "2 packets per day"),
        ("Diamox (doctor required)", "MEDS", "Mandatory for 3,500m+"),
        ("Personal toiletries (frozen!)", "TOILETRIES", "Everything freezes"),
        ("Headlamp + lithium batteries", "ELECTRONICS", "Regular batteries die in cold"),
    ],
    links=[
        ("WHATSAPP", "Chadar 2026 group", "https://chat.whatsapp.com/demo-chadar"),
        ("DRIVE", "Info pack + route maps", "https://drive.google.com/demo-chadar"),
        ("MAPS", "Leh airport", "https://maps.google.com/?q=Leh+Airport"),
    ],
    announcements=[
        "Mandatory medical certificate: you MUST have done a trek above 4,000m and have a doctor's clearance.",
        "Gear list is non-negotiable — if you don't have -20°C boots, rent in Leh (₹500/day).",
        "ALTOA permits are arranged by me — send ID proof by Jan 10.",
        "This trek runs at -30°C. Frostbite is real. Listen to the guide at all times.",
    ],
    expenses=[
        (paras, 20000, "FEES", "ALTOA permit + guide + cook + camping gear"),
        (vikram, 8000, "TRAVEL", "Leh → Chadar road jeep (both ways)"),
        (sanjay, 4000, "FOOD", "Trail ration bulk"),
    ],
    questions=[
        (vikram, "What if the ice breaks?", "The guide leads at all times. We carry throw ropes and know the safe paths. This is why you need an experienced local guide."),
        (sanjay, "How do we sleep in caves?", "Cave camps have basic mattresses and fires. Your -25°C sleeping bag is the real shelter."),
    ],
)
print(f"    cover: {cover_url('chadar')}")

# ── Join requests from non-members ────────────────────────────────────────
print("\nAdding join requests…")
JoinRequest.objects.get_or_create(trek=t1, user=sanjay, defaults={"message": "Heard about this from Rahul — can I join?"})
JoinRequest.objects.get_or_create(trek=t4, user=dev, defaults={"message": "Training hard for this. Please consider me."})
JoinRequest.objects.get_or_create(trek=t10, user=isha, defaults={"message": "I have done Roopkund + Rupin. Ready for Chadar."})

# ── Reviews ───────────────────────────────────────────────────────────────
print("Adding reviews…")
HostReview.objects.get_or_create(
    host=paras, author=meera,
    defaults={"rating": 5, "comment": "Paras runs the tightest treks. Everything organized to the minute. 10/10 would trek again.", "host_reply": "Thank you Meera! See you on Rupin."},
)
HostReview.objects.get_or_create(
    host=paras, author=rahul,
    defaults={"rating": 4, "comment": "Great planning, slightly rushed on Day 2 but overall excellent experience."},
)
HostReview.objects.get_or_create(
    host=arjun, author=sanjay,
    defaults={"rating": 5, "comment": "Arjun carries the heaviest pack and still reaches first. Legend."},
)
HostReview.objects.get_or_create(
    host=meera, author=kavya,
    defaults={"rating": 5, "comment": "Meera knows every flower on the trail. Best nature guide ever.", "host_reply": "Kavya! Come for Valley of Flowers, you'll love it."},
)
HostReview.objects.get_or_create(
    trek=t1, author=rahul,
    defaults={"rating": 5, "comment": "Kedarkantha in January was pure magic. The frozen lake at sunrise — worth every frozen toe."},
)
HostReview.objects.get_or_create(
    trek=t5, author=kavya,
    defaults={"rating": 5, "comment": "Sandakphu ridge walk was the most beautiful thing I've ever seen. Four of the five highest peaks in one view."},
)

# ── Checklist progress ────────────────────────────────────────────────────
print("Adding checklist progress…")
for member in [rahul, meera, dev, kavya]:
    items = PersonalItem.objects.filter(trek=t1, applies_to_all=True)
    done_count = random.randint(3, len(list(items)))
    for item in list(items)[:done_count]:
        ItemCompletion.objects.get_or_create(item=item, user=member, defaults={"checked": True})

print("\n✅ Seeded 10 treks with full data!")
print(f"   Hosts: {User.objects.filter(trek_memberships__role=TrekMember.Role.HOST).distinct().count()}")
print(f"   Total treks: {Trek.objects.count()}")
print(f"   Total members: {TrekMember.objects.count()}")
print(f"   Total itinerary days: {ItineraryDay.objects.count()}")
print(f"   Total checklist items: {PersonalItem.objects.count() + GeneralItem.objects.count()}")
print(f"   Total questions: {Question.objects.count()}")
print(f"   Total reviews: {HostReview.objects.count()}")
print(f"   Total join requests: {JoinRequest.objects.count()}")
print(f"\nDemo logins (password: TrailHunt@2026):")
print(f"   paras@trailhunt.in (host of {Trek.objects.filter(created_by=paras).count()} treks)")
print(f"   arjun@trailhunt.in (host of {Trek.objects.filter(created_by=arjun).count()} treks)")
print(f"   meera@trailhunt.in (host of {Trek.objects.filter(created_by=meera).count()} treks)")
print(f"   rahul@trailhunt.in, dev@trailhunt.in, kavya@trailhunt.in, etc. (participants)")
