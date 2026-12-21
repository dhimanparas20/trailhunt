"""Read-time signed media URLs (in60z §3.0.1 pattern).

Review photos and other our-bucket media are stored as plain files/keys and
signed per request, so no long-lived public object URL can be shared or
spammed. With S3 off (local dev) the plain media URL is returned — local
files are only reachable with membership-authenticated APIs anyway.
"""

import logging

from django.conf import settings

logger = logging.getLogger(__name__)


def sign_media_url(file_field) -> str | None:
    """Best-effort URL for a FileField/ImageField value, presigned when on S3."""
    if not file_field or not file_field.name:
        return None

    using_s3 = getattr(settings, "DJANGO_USE_S3", False)
    if not using_s3:
        try:
            return file_field.url
        except Exception:
            return None

    try:
        storage = file_field.storage
        name = file_field.name
        if hasattr(storage, "url"):
            # django-storages with querystring auth already returns a
            # time-limited signed URL (AWS_QUERYSTRING_EXPIRE).
            return storage.url(name)
    except Exception:
        logger.error("Failed to sign a media URL", exc_info=True)
    return None
