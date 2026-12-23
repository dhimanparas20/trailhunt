"""GET /sitemap.xml: the site's public pages, listed trips and their hosts.

Production nginx serves it on the frontend domain by proxying here, so every
URL is built on FRONTEND_URL, never on the request host.
"""

from xml.sax.saxutils import escape

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.http import require_GET

from .models import Trek

STATIC_PAGES = ("/", "/treks", "/login", "/register")
# The protocol allows 50,000 URLs per file; trips and hosts share that budget.
MAX_TREKS = 20_000


def _url(path, lastmod=None):
    tag = f"<lastmod>{lastmod:%Y-%m-%d}</lastmod>" if lastmod else ""
    return f"<url><loc>{escape(settings.FRONTEND_URL + path)}</loc>{tag}</url>"


@require_GET
def sitemap(request):
    treks = list(
        Trek.objects.filter(is_listed=True)
        .exclude(status__in=[Trek.Status.DRAFT, Trek.Status.CANCELLED])
        .order_by("-updated_at")
        .values_list("slug", "updated_at", "created_by_id")[:MAX_TREKS]
    )
    urls = [_url(path) for path in STATIC_PAGES]
    urls += [_url(f"/treks/{slug}", updated) for slug, updated, _ in treks]
    urls += [_url(f"/host/{host_id}") for host_id in sorted({host for _, _, host in treks if host})]
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>\n"
    )
    return HttpResponse(body, content_type="application/xml; charset=utf-8")
