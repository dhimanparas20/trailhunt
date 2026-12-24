"""Link previews for chat apps: their crawlers do not run the React app, so
nginx sends them here for /treks/<slug> (see frontend/Dockerfile)."""

from django.conf import settings
from django.http import Http404, HttpResponse
from django.utils.html import escape
from django.utils.text import Truncator
from django.views.decorators.http import require_GET

from treks.models import Trek


@require_GET
def share_preview(request, slug: str):
    trek = Trek.objects.filter(slug=slug, is_listed=True).exclude(status__in=["DRAFT", "CANCELLED"]).first()
    if trek is None:
        raise Http404
    url = f"{settings.FRONTEND_URL}/treks/{trek.slug}"
    if trek.start_date:
        when = f"{trek.start_date:%d %b %Y}"
    else:
        when = "Dates to be decided"
    facts = " · ".join(part for part in (trek.location, when) if part)
    if trek.cost_estimate:
        facts += f" · ₹{trek.cost_estimate:,.0f} per person"
    description = Truncator(f"{facts}. {trek.description}".strip()).chars(200)
    image = trek.cover_thumbnail_url or f"{settings.FRONTEND_URL}/og-image.png"
    if image.startswith("/"):
        image = request.build_absolute_uri(image)
    tags = {
        "og:type": "website",
        "og:site_name": "TrailHunt",
        "og:title": trek.title,
        "og:description": description,
        "og:url": url,
        "og:image": image,
        "twitter:card": "summary_large_image",
    }
    meta = "".join(f'<meta property="{name}" content="{escape(value)}">' for name, value in tags.items())
    html = (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{escape(trek.title)} | TrailHunt</title>'
        f'<link rel="canonical" href="{escape(url)}">{meta}</head>'
        f'<body><a href="{escape(url)}">{escape(trek.title)}</a></body></html>'
    )
    return HttpResponse(html)
