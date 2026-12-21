"""Light security-headers middleware for API and admin responses.

Django settings already cover CSRF/HSTS/cookies; this adds the per-response
headers every page should carry (BACKEND.md 8 / THEME.md 13):
nosniff, Referrer-Policy, a minimal Permissions-Policy and ``no-store`` on
personal (API/admin) responses.
"""

_KEEP_OUT_CACHE_PREFIXES = ("/api/", "/admin/", "/ping/")


class SecurityHeadersMiddleware:
    """Adds hardening headers to every response from this app."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.path.startswith(_KEEP_OUT_CACHE_PREFIXES):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
