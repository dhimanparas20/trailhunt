"""Warn when a secret that was once committed to this public repo is in use.

Only digests are kept here, and only setting names are printed. ``migrate`` runs
the checks on every boot, so the warning shows up in the server logs.
"""

import hashlib

from django.conf import settings
from django.core.checks import Warning, register

_LEAKED = {
    "DJANGO_SECRET_KEY": "66a738b82db864f57598",
    "POSTGRES_PASSWORD": "e42371d4a19a203ae532",
    "DATA_ENCRYPTION_KEY": "d8ac9dd1d35db8f349bd",
}


def _in_use() -> dict[str, str]:
    return {
        "DJANGO_SECRET_KEY": settings.SECRET_KEY,
        "POSTGRES_PASSWORD": settings.DATABASES["default"].get("PASSWORD") or "",
        "DATA_ENCRYPTION_KEY": settings.DATA_ENCRYPTION_KEY,
    }


@register
def leaked_secrets(app_configs=None, **kwargs):
    return [
        Warning(f"{name} was published in the git history. Replace it.", id="core.W001")
        for name, value in _in_use().items()
        if hashlib.sha256(value.encode()).hexdigest()[:20] == _LEAKED[name]
    ]
