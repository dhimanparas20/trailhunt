"""Everything waiting for a host's answer, across all the trips they run.

Counted for the menu (``connections/summary/``) and listed on the Hosting page.
Only active trips: what is still open on a finished or cancelled one stays on
that trip's own page.
"""

from django.db.models import Case, Exists, OuterRef, Prefetch, Q, Value, When
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from qa.models import Question, Reply

from .models import JoinRequest, Trek, TrekInquiry, TrekMember, TrekRemoval, ended_before, with_card_stats
from .serializers import JoinRequestSerializer

# The page shows the oldest ones first and fills up again as they are answered.
MAX_ITEMS = 50


def _waiting(user) -> tuple:
    """(join requests, questions in the trip's Q&A, questions asked before joining)."""
    hosted = TrekMember.objects.filter(user=user, role=TrekMember.Role.HOST).values("trek")
    treks = (
        Trek.objects.filter(pk__in=hosted)
        .filter(status__in=[Trek.Status.PLANNING, Trek.Status.CONFIRMED, Trek.Status.ONGOING])
        .exclude(ended_before(timezone.localdate()))
        .values("pk")
    )
    hosts = TrekMember.objects.filter(
        trek=OuterRef("trek"), user=OuterRef("author"), role=TrekMember.Role.HOST
    )
    return (
        JoinRequest.objects.filter(
            trek__in=treks, status__in=[JoinRequest.Status.PENDING, JoinRequest.Status.WAITLISTED]
        ),
        Question.objects.filter(trek__in=treks, is_hidden=False).filter(
            ~Q(Exists(Reply.objects.filter(question=OuterRef("pk"), is_answer=True))), ~Q(Exists(hosts))
        ),
        TrekInquiry.objects.filter(trek__in=treks, host_reply=""),
    )


def waiting_count(user) -> int:
    return sum(rows.count() for rows in _waiting(user))


def _question(row, person, kind: str) -> dict:
    return {
        "kind": kind,
        "id": row.pk,
        "trek_slug": row.trek.slug,
        "trek_title": row.trek.title,
        "user_id": person.pk,
        "display_name": person.display_name,
        "avatar_url": getattr(person.profile, "avatar_url", None),
        "body": row.body,
        "created_at": row.created_at,
    }


@api_view(["GET"])
def host_inbox(request):
    """GET /api/v1/me/host-inbox/ → what the caller, as a host, still has to answer."""
    requests, questions, inquiries = _waiting(request.user)
    rows = list(
        requests.select_related("user__profile")
        # Seats taken come with the trip, so "is it full" costs no query per row.
        .prefetch_related(Prefetch("trek", queryset=with_card_stats(Trek.objects.all())))
        .annotate(was_removed=Exists(TrekRemoval.objects.filter(trek=OuterRef("trek"), user=OuterRef("user"))))
        # The waitlist only moves when a seat frees up.
        .order_by(Case(When(status=JoinRequest.Status.PENDING, then=Value(0)), default=Value(1)), "created_at", "pk")[
            :MAX_ITEMS
        ]
    )
    cards = JoinRequestSerializer(rows, many=True, context={"request": request}).data
    asked = [
        _question(row, row.author, "TRIP")
        for row in questions.select_related("trek", "author__profile").order_by("created_at", "pk")[:MAX_ITEMS]
    ] + [
        _question(row, row.sender, "JOINING")
        for row in inquiries.select_related("trek", "sender__profile").order_by("created_at", "pk")[:MAX_ITEMS]
    ]
    asked.sort(key=lambda item: item["created_at"])
    return Response(
        {
            "requests": [{**card, "trek_is_full": row.trek.is_full} for card, row in zip(cards, rows, strict=True)],
            "requests_total": requests.count(),
            "questions": asked[:MAX_ITEMS],
            "questions_total": questions.count() + inquiries.count(),
        }
    )
