"""Trek models: the core domain object plus membership, links and announcements.

Any authenticated user can create a trek (becomes its ORGANIZER); other users
join via a shared join code (auto-join, respects capacity) or, for publicly
listed treks, by a request the hosts approve.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Coalesce
from django.utils import timezone

from core.fields import EncryptedTextField


class Trek(models.Model):
    """A single trek: one host team, many participants."""

    class IndianState(models.TextChoices):
        """States + union territories (browse filter)."""

        ANDHRA_PRADESH = "Andhra Pradesh", "Andhra Pradesh"
        ARUNACHAL_PRADESH = "Arunachal Pradesh", "Arunachal Pradesh"
        ASSAM = "Assam", "Assam"
        BIHAR = "Bihar", "Bihar"
        CHHATTISGARH = "Chhattisgarh", "Chhattisgarh"
        GOA = "Goa", "Goa"
        GUJARAT = "Gujarat", "Gujarat"
        HARYANA = "Haryana", "Haryana"
        HIMACHAL_PRADESH = "Himachal Pradesh", "Himachal Pradesh"
        JHARKHAND = "Jharkhand", "Jharkhand"
        KARNATAKA = "Karnataka", "Karnataka"
        KERALA = "Kerala", "Kerala"
        MADHYA_PRADESH = "Madhya Pradesh", "Madhya Pradesh"
        MAHARASHTRA = "Maharashtra", "Maharashtra"
        MANIPUR = "Manipur", "Manipur"
        MEGHALAYA = "Meghalaya", "Meghalaya"
        MIZORAM = "Mizoram", "Mizoram"
        NAGALAND = "Nagaland", "Nagaland"
        ODISHA = "Odisha", "Odisha"
        PUNJAB = "Punjab", "Punjab"
        RAJASTHAN = "Rajasthan", "Rajasthan"
        SIKKIM = "Sikkim", "Sikkim"
        TAMIL_NADU = "Tamil Nadu", "Tamil Nadu"
        TELANGANA = "Telangana", "Telangana"
        TRIPURA = "Tripura", "Tripura"
        UTTAR_PRADESH = "Uttar Pradesh", "Uttar Pradesh"
        UTTARAKHAND = "Uttarakhand", "Uttarakhand"
        WEST_BENGAL = "West Bengal", "West Bengal"
        ANDAMAN_NICOBAR = "Andaman and Nicobar Islands", "Andaman and Nicobar Islands"
        CHANDIGARH = "Chandigarh", "Chandigarh"
        DNH_DD = "Dadra and Nagar Haveli and Daman and Diu", "Dadra and Nagar Haveli and Daman and Diu"
        DELHI = "Delhi", "Delhi"
        JAMMU_KASHMIR = "Jammu and Kashmir", "Jammu and Kashmir"
        LADAKH = "Ladakh", "Ladakh"
        LAKSHADWEEP = "Lakshadweep", "Lakshadweep"
        PUDUCHERRY = "Puducherry", "Puducherry"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PLANNING = "PLANNING", "Planning"
        CONFIRMED = "CONFIRMED", "Confirmed"
        ONGOING = "ONGOING", "Ongoing"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    class Difficulty(models.TextChoices):
        EASY = "EASY", "Easy"
        MODERATE = "MODERATE", "Moderate"
        HARD = "HARD", "Hard"
        EXTREME = "EXTREME", "Extreme"

    class Kind(models.TextChoices):
        """Trips are the general case; treks additionally carry difficulty,
        altitude and distance data."""

        TREK = "TREK", "Trek"
        TRIP = "TRIP", "Trip"

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="treks_created"
    )
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True, editable=False)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=160, blank=True)
    state = models.CharField(max_length=60, blank=True, choices=IndianState.choices)
    meeting_point = models.CharField(max_length=240, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    difficulty = models.CharField(max_length=12, choices=Difficulty.choices, default=Difficulty.EASY)
    # Trek vs general trip; trips carry a free-form type (cycling, road, family…).
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.TRIP)
    trip_type = models.CharField(max_length=60, blank=True, default="")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLANNING)
    # Publicly listed treks appear in the browse section and accept join
    # requests from anyone; unlisted treks are join-link only.
    is_listed = models.BooleanField(default=False)
    # Auto-accept: public requests are approved instantly (no host review).
    # Invite links (join codes) always work regardless of this setting.
    auto_accept = models.BooleanField(default=False)
    # Require fitness/medical sharing: guests must opt in to share their
    # safety profile with the host before their join request is accepted.
    require_health_info = models.BooleanField(default=False)
    # Require name, gender, birth date, city and state before joining.
    # Both switches bind requests and join codes; see treks/requirements.py.
    require_personal_info = models.BooleanField(default=False)

    # Values match UserProfile.Gender, so the join check compares them directly.
    class GenderPolicy(models.TextChoices):
        ANY = "ANY", "Everyone"
        FEMALE = "FEMALE", "Women only"
        MALE = "MALE", "Men only"

    # Binds new joiners on every path (request, code, host approval), never the
    # host or people already on the trip.
    gender_policy = models.CharField(max_length=8, choices=GenderPolicy.choices, default=GenderPolicy.ANY)
    # What the host chooses to show on the PUBLIC trek preview page.
    show_itinerary = models.BooleanField(default=True)
    show_announcements = models.BooleanField(default=True)
    show_shared_items = models.BooleanField(default=True)
    show_personal_items = models.BooleanField(default=True)
    show_highlights = models.BooleanField(default=True)
    # Off by default: these show people (names, photos) and group decisions.
    show_polls = models.BooleanField(default=False)
    show_members = models.BooleanField(default=False)
    # Off: only hosts start polls. Polls participants already made stay theirs.
    allow_member_polls = models.BooleanField(default=True)
    max_participants = models.PositiveIntegerField(null=True, blank=True)
    join_code = models.CharField(max_length=12, unique=True, db_index=True, editable=False)
    cost_estimate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, default="INR")
    # Optional human-readable breakdown of what cost_estimate covers
    # (["travel", "stay", "food"]…), edited from the trip form.
    cost_includes = models.JSONField(default=list, blank=True)
    cover_image = models.ImageField(upload_to="treks/covers/", blank=True, null=True)
    # Made from the cover on upload (core.images); cards use it.
    cover_thumbnail = models.ImageField(upload_to="treks/thumbs/", blank=True, null=True, editable=False)
    # Map pin for the destination (host picks it on the trip form's map).
    # Stored as a text "lat,lng" string: precise enough for pin drops and
    # cheap to render (no geospatial queries on this pair).
    map_location = models.CharField(max_length=40, blank=True, default="")
    # Host analytics (fire-and-forget counters).
    view_count = models.PositiveIntegerField(default=0, db_index=True)
    share_count = models.PositiveIntegerField(default=0)
    # Set when the creator's connections heard about it (once per trip).
    announced_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "trek"
        verbose_name_plural = "treks"

    def __str__(self) -> str:
        return f"{self.title} ({self.status})"

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError("End date cannot be before the start date.")
        if self.max_participants is not None and self.max_participants < 1:
            raise ValidationError("Max participants must be at least 1.")

    @property
    def is_public(self) -> bool:
        """Anyone can find it on the browse page."""
        return self.is_listed and self.status not in (self.Status.DRAFT, self.Status.CANCELLED)

    @property
    def is_open_for_joining(self) -> bool:
        """Join links work until the last day; trips without dates stay open."""
        return self.status in (self.Status.PLANNING, self.Status.CONFIRMED) and not self.has_ended

    @property
    def has_ended(self) -> bool:
        last_day = self.end_date or self.start_date
        return bool(last_day and last_day < timezone.localdate())

    @property
    def member_count(self) -> int:
        """Occupied seats: LEFT members keep their row but free the seat."""
        # Prefer the annotated value when the queryset provides it.
        return getattr(self, "member_count_ann", None) or self.members.exclude(
            role=TrekMember.Role.LEFT
        ).count()

    @property
    def gender_counts(self) -> dict[str, int]:
        """The crew by gender; ``unset`` is everyone who prefers not to say."""
        if hasattr(self, "male_count_ann"):
            counts = {key: getattr(self, f"{key}_count_ann") for key in GENDER_KEYS}
        else:
            counts = self.members.aggregate(**_gender_counts(""))
            counts = {key: counts[f"{key}_count_ann"] for key in GENDER_KEYS}
        return {**counts, "unset": max(self.member_count - sum(counts.values()), 0)}

    @property
    def spots_left(self) -> int | None:
        if self.max_participants is None:
            return None
        return max(self.max_participants - self.member_count, 0)

    @property
    def is_full(self) -> bool:
        return self.spots_left == 0

    @property
    def join_url(self) -> str:
        base = settings.FRONTEND_URL.rstrip("/")
        return f"{base}/join/{self.join_code}"

    @property
    def cover_thumbnail_url(self) -> str | None:
        if self.cover_image and self.cover_thumbnail:
            return self.cover_thumbnail.url
        return self.cover_image_url

    @property
    def cover_image_url(self) -> str | None:
        if self.cover_image and self.cover_image.name:
            return self.cover_image.url
        return None

    @property
    def host_names(self) -> str:
        hosts = [
            membership.user.display_name
            for membership in self.members.select_related("user").filter(role=TrekMember.Role.HOST)
        ]
        return ", ".join(hosts)

    @property
    def is_past(self) -> bool:
        if self.status == self.Status.COMPLETED:
            return True
        return bool(self.start_date and self.start_date < timezone.localdate())


class TrekMember(models.Model):
    """A user on a trek; hosts create, participants join."""

    class Role(models.TextChoices):
        HOST = "HOST", "Host"
        PARTICIPANT = "PARTICIPANT", "Participant"
        HELD = "HELD", "On hold"
        LEFT = "LEFT", "Left the trip"

    trek = models.ForeignKey(Trek, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trek_memberships")
    role = models.CharField(max_length=12, choices=Role.choices, default=Role.PARTICIPANT)
    joined_at = models.DateTimeField(auto_now_add=True)
    # Set when a participant voluntarily leaves; the reason stays host-only.
    left_at = models.DateTimeField(null=True, blank=True)
    leave_reason = EncryptedTextField(max_length=400, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("trek", "user"), name="unique_trek_member"),
        ]
        ordering = ("joined_at",)
        verbose_name = "trek member"
        verbose_name_plural = "trek members"

    def __str__(self) -> str:
        return f"{self.user.display_name} @ {self.trek.title} ({self.role})"


def ended_before(day, prefix: str = "") -> models.Q:
    """Trips whose last day was before ``day``; trips without dates never match."""
    return models.Q(**{f"{prefix}end_date__lt": day}) | models.Q(
        **{f"{prefix}end_date__isnull": True, f"{prefix}start_date__lt": day}
    )


GENDER_KEYS = ("male", "female", "other")


def _gender_counts(prefix: str) -> dict:
    """Count aggregates per gender over seated members, for a trek queryset
    (``prefix="members__"``) or straight over its members (``""``)."""
    return {
        f"{key}_count_ann": models.Count(
            f"{prefix}pk",
            filter=~models.Q(**{f"{prefix}role": TrekMember.Role.LEFT})
            & models.Q(**{f"{prefix}user__profile__gender": key.upper()}),
            distinct=True,
        )
        for key in GENDER_KEYS
    }


def with_card_stats(queryset):
    """Annotate what ``TrekPublicSerializer`` shows on a card.

    ``distinct=True``: several reverse joins would inflate a plain Count.
    Never call this on a queryset filtered through ``members__…`` — the
    filter's join is reused and the count shrinks to the matched rows.
    """
    return queryset.annotate(
        member_count_ann=models.Count(
            "members",
            filter=models.Q(
                members__role__in=[TrekMember.Role.HOST, TrekMember.Role.PARTICIPANT, TrekMember.Role.HELD]
            ),
            distinct=True,
        ),
        **_gender_counts("members__"),
        avg_rating_ann=models.Avg("reviews__rating"),
        review_count_ann=models.Count("reviews", distinct=True),
    )


WORKSPACE_COUNTS = {"days": {}, "general_items": {}, "questions": {"is_hidden": False}, "expenses": {}}


def with_workspace_stats(queryset, user):
    """Annotate what ``TrekDetailSerializer`` otherwise asks per trek: the
    viewer's role and the section counts. Subqueries, so ``with_card_stats``
    joins are not multiplied."""

    def count(relation: str, filters: dict):
        rows = Trek._meta.get_field(relation).related_model.objects.filter(trek=models.OuterRef("pk"), **filters)
        grouped = rows.order_by().values("trek").annotate(total=models.Count("pk")).values("total")
        return Coalesce(models.Subquery(grouped), 0)

    return queryset.annotate(
        my_role_ann=models.Subquery(
            TrekMember.objects.filter(trek=models.OuterRef("pk"), user=user).values("role")[:1]
        ),
        **{f"{name}_total_ann": count(name, filters) for name, filters in WORKSPACE_COUNTS.items()},
    )


class TrekDailyInterest(models.Model):
    """How many people looked at a listed trek on one day.

    ``Trek.view_count`` is a lifetime total, so it can only say what was ever
    popular. These rows let the landing page rank what is popular now.
    """

    trek = models.ForeignKey(Trek, on_delete=models.CASCADE, related_name="daily_interest")
    day = models.DateField(db_index=True)
    # Unique visitors that day; ``search_visits`` is the subset who opened the
    # trek from search results.
    visits = models.PositiveIntegerField(default=0)
    search_visits = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("trek", "day"), name="unique_interest_per_trek_day")]
        verbose_name = "daily interest"
        verbose_name_plural = "daily interest"

    def __str__(self):
        return f"{self.trek.title} on {self.day}: {self.visits} visits"


def active_users(trek, *, exclude=None) -> list:
    """Users with workspace access (hosts + participants): the audience for
    crew notifications. HELD and LEFT members must not receive trip content."""
    members = trek.members.select_related("user").filter(
        role__in=[TrekMember.Role.HOST, TrekMember.Role.PARTICIPANT]
    )
    if exclude is not None:
        members = members.exclude(user=exclude)
    return [membership.user for membership in members]


class JoinRequest(models.Model):
    """Ask to join a listed trek; the host approves, waitlists or rejects."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        WAITLISTED = "WAITLISTED", "Waitlisted"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    trek = models.ForeignKey(Trek, on_delete=models.CASCADE, related_name="join_requests")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="join_requests")
    message = EncryptedTextField(blank=True, help_text="Note from the participant to the host")
    # Optional participant consent: share profile fitness/medical details with hosts.
    share_health_info = models.BooleanField(default=False)
    # Consent to show hosts full name, age, gender and home town.
    share_personal_info = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    decided_note = models.CharField(
        max_length=240, blank=True, help_text="Optional note from the host when deciding"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("trek", "user"),
                condition=models.Q(status__in=["PENDING", "WAITLISTED"]),
                name="unique_open_join_request_per_trek_user",
            ),
        ]
        verbose_name = "join request"
        verbose_name_plural = "join requests"

    def __str__(self) -> str:
        return f"{self.user.display_name} → {self.trek.title} ({self.status})"


class TrekRemoval(models.Model):
    """A host removed this person: the join code stops working for them until
    a host approves their request to come back (which deletes this row)."""

    trek = models.ForeignKey(Trek, on_delete=models.CASCADE, related_name="removals")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="trek_removals")
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("trek", "user"), name="unique_trek_removal")]
        verbose_name = "removed member"
        verbose_name_plural = "removed members"

    def __str__(self) -> str:
        return f"{self.user.display_name} removed from {self.trek.title}"


class TrekLink(models.Model):
    """Shared links for a trek (WhatsApp group, Drive album, map pin, …)."""

    class Kind(models.TextChoices):
        WHATSAPP = "WHATSAPP", "WhatsApp"
        DRIVE = "DRIVE", "Drive album"
        MAPS = "MAPS", "Map"
        OTHER = "OTHER", "Other"

    trek = models.ForeignKey(Trek, on_delete=models.CASCADE, related_name="links")
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.OTHER)
    label = models.CharField(max_length=80)
    url = models.URLField(max_length=500)
    # Host opt-in: links default to members-only (WhatsApp groups stay private).
    is_public = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("kind", "created_at")
        verbose_name = "trek link"
        verbose_name_plural = "trek links"

    def __str__(self) -> str:
        return f"{self.kind}: {self.label} @ {self.trek.title}"


class Announcement(models.Model):
    """Host broadcast to the trek's members."""

    trek = models.ForeignKey(Trek, on_delete=models.CASCADE, related_name="announcements")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="announcements")
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "announcement"
        verbose_name_plural = "announcements"

    def __str__(self) -> str:
        return f"Announcement on {self.trek.title} by {self.author.display_name}"


class TrekInquiry(models.Model):
    """A question from a non-member to the host before joining.

    Shows up in the host's chat area with an "inquirer" tag so the host
    knows this person has not joined yet. The host can reply; the inquirer
    sees the answer on the trek page (My requests → inquiries).
    """

    trek = models.ForeignKey(Trek, on_delete=models.CASCADE, related_name="inquiries")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="inquiries_sent")
    body = EncryptedTextField(max_length=600)
    host_reply = EncryptedTextField(max_length=600, blank=True)
    replied_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, related_name="inquiries_replied", null=True, blank=True
    )
    replied_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        verbose_name = "inquiry"
        verbose_name_plural = "inquiries"

    def __str__(self) -> str:
        return f"[{self.trek.title}] inquiry from {self.sender.display_name}: {self.body[:50]}"


class TripHighlight(models.Model):
    """Showcase media per trip, curated by the host: images or videos.

    Members always see them in the workspace (and can download the files);
    the trek-level ``show_highlights`` flag decides whether they also appear
    on the public preview page.
    """

    MAX_COUNT = 7
    MAX_VIDEO_COUNT = 3
    MAX_IMAGE_BYTES = 50 * 1024 * 1024  # 50 MB
    MAX_VIDEO_BYTES = 100 * 1024 * 1024  # 100 MB

    trek = models.ForeignKey(Trek, on_delete=models.CASCADE, related_name="highlights")
    image = models.ImageField(upload_to="treks/highlights/", blank=True)
    video = models.FileField(upload_to="treks/highlights/videos/", blank=True)
    caption = models.CharField(max_length=160, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")
        constraints = [
            models.CheckConstraint(
                # A highlight is exactly one of image / video.
                condition=models.Q(~models.Q(image="") & models.Q(video=""))
                | models.Q(models.Q(image="") & ~models.Q(video="")),
                name="highlight_exactly_one_media",
            )
        ]
        verbose_name = "trip highlight"
        verbose_name_plural = "trip highlights"

    def __str__(self):
        return f"Highlight #{self.pk} @ {self.trek.title}"


class DateOption(models.Model):
    """A date range a host proposes for a trip whose dates are not decided."""

    trek = models.ForeignKey(Trek, on_delete=models.CASCADE, related_name="date_options")
    start_date = models.DateField()
    end_date = models.DateField()
    voters = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_date", "end_date", "id"]
        constraints = [
            models.UniqueConstraint(fields=["trek", "start_date", "end_date"], name="unique_date_option"),
        ]

    def __str__(self) -> str:
        return f"{self.start_date} to {self.end_date}"
