"""Plain HTML copies of the public trip pages, for visitors that do not run the
React app: chat-app link previews, Bing and AI assistants. nginx sends them here
for /treks and /treks/<slug> (see frontend/Dockerfile). Only show what the app
shows a signed-out visitor on the same page."""

import json

from django.conf import settings
from django.http import Http404, HttpResponse
from django.utils import timezone
from django.utils.html import escape, linebreaks
from django.utils.text import Truncator
from django.views.decorators.http import require_safe

from treks.models import Trek, ended_before

LIST_SIZE = 100


def public_treks():
    return Trek.objects.filter(is_listed=True).exclude(status__in=[Trek.Status.DRAFT, Trek.Status.CANCELLED])


def _dates(trek) -> str:
    if not trek.start_date:
        return "Dates to be decided"
    if not trek.end_date or trek.end_date == trek.start_date:
        return f"{trek.start_date:%d %b %Y}"
    return f"{trek.start_date:%d %b %Y} to {trek.end_date:%d %b %Y}"


def _cost(trek) -> str:
    return f"₹{trek.cost_estimate:,.0f} per person" if trek.cost_estimate else ""


def _summary(trek) -> str:
    facts = " · ".join(part for part in (trek.location, _dates(trek), _cost(trek)) if part)
    return Truncator(f"{facts}. {trek.description}".strip()).chars(200)


def _json_ld(data) -> str:
    # "<" escaped, so text a host typed cannot close the script tag.
    return f'<script type="application/ld+json">{json.dumps(data, default=str).replace("<", chr(92) + "u003c")}</script>'


def _breadcrumbs(*steps) -> dict:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": place, "name": name, "item": f"{settings.FRONTEND_URL}{path}"}
            for place, (name, path) in enumerate(steps, start=1)
        ],
    }


def _page(*, title, heading, description, path, body, graph, image=None) -> HttpResponse:
    url = f"{settings.FRONTEND_URL}{path}"
    tags = {
        "og:type": "website",
        "og:site_name": "TrailHunt",
        "og:title": heading,
        "og:description": description,
        "og:url": url,
        "og:image": image or f"{settings.FRONTEND_URL}/og-image.png",
        "twitter:card": "summary_large_image",
    }
    meta = "".join(f'<meta property="{name}" content="{escape(value)}">' for name, value in tags.items())
    home = escape(settings.FRONTEND_URL)
    return HttpResponse(
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(title)} · TrailHunt</title>'
        f'<meta name="description" content="{escape(description)}">'
        f'<meta name="robots" content="index, follow, max-image-preview:large">'
        f'<link rel="canonical" href="{escape(url)}">{meta}'
        f"{_json_ld({'@context': 'https://schema.org', '@graph': graph})}</head>"
        f'<body><nav><a href="{home}/">TrailHunt</a> <a href="{home}/treks">All trips</a></nav>'
        f"<main><h1>{escape(heading)}</h1>{body}</main></body></html>"
    )


@require_safe
def share_preview(request, slug: str):
    trek = public_treks().filter(slug=slug).first()
    if trek is None:
        raise Http404
    path = f"/treks/{trek.slug}"
    kind = "trek" if trek.kind == Trek.Kind.TREK else "trip"
    place = trek.location or trek.state or "India"
    image = trek.cover_thumbnail_url
    if image and image.startswith("/"):
        image = request.build_absolute_uri(image)

    facts = [("Where", ", ".join(dict.fromkeys(part for part in (trek.location, trek.state) if part))), ("Dates", _dates(trek))]
    if trek.kind == Trek.Kind.TREK:
        facts.append(("Difficulty", trek.get_difficulty_display()))
    facts += [
        ("Type", trek.trip_type if trek.kind == Trek.Kind.TRIP else ""),
        ("Status", trek.get_status_display()),
        ("Estimated cost", _cost(trek)),
        ("Cost includes", ", ".join(str(item) for item in trek.cost_includes or [])),
        ("Open to", trek.get_gender_policy_display()),
    ]
    body = "<ul>" + "".join(f"<li>{name}: {escape(value)}</li>" for name, value in facts if value) + "</ul>"
    if trek.description:
        body += linebreaks(trek.description, autoescape=True)
    days = list(trek.days.all()) if trek.show_itinerary else []
    if days:
        body += "<h2>Day by day</h2>" + "".join(
            f"<h3>Day {day.day_number}: {escape(day.title)}</h3>{linebreaks(day.description, autoescape=True)}" for day in days
        )
    body += f'<p><a href="{escape(settings.FRONTEND_URL + path)}">See this {kind} and ask to join</a></p>'

    trip = {
        "@type": "TouristTrip",
        "name": trek.title,
        "description": _summary(trek),
        "url": f"{settings.FRONTEND_URL}{path}",
    }
    if image:
        trip["image"] = image
    if days:
        trip["itinerary"] = {
            "@type": "ItemList",
            "itemListElement": [
                {"@type": "ListItem", "position": place_no, "name": day.title or f"Day {day.day_number}"}
                for place_no, day in enumerate(days, start=1)
            ],
        }
    return _page(
        title=f"{trek.title}: {kind} in {place}",
        heading=trek.title,
        description=_summary(trek),
        path=path,
        body=body,
        graph=[trip, _breadcrumbs(("Home", "/"), ("Trips", "/treks"), (trek.title, path))],
        image=image,
    )


@require_safe
def share_list(request):
    """/treks: the trips still ahead, as the page shows them by default."""
    treks = public_treks().exclude(status=Trek.Status.COMPLETED).exclude(ended_before(timezone.localdate()))
    treks = list(treks.order_by("start_date", "id")[:LIST_SIZE])
    rows = "".join(
        f'<li><a href="{escape(f"{settings.FRONTEND_URL}/treks/{trek.slug}")}">{escape(trek.title)}</a>: {escape(_summary(trek))}</li>'
        for trek in treks
    )
    return _page(
        title="Browse treks & trips across India",
        heading="Treks and trips across India",
        description="Publicly listed treks and trips: filter by kind (trek or trip), difficulty, state and budget, then request to join.",
        path="/treks",
        body=f"<ul>{rows}</ul>" if rows else "<p>No listed trips right now.</p>",
        graph=[_breadcrumbs(("Home", "/"), ("Trips", "/treks"))],
    )
