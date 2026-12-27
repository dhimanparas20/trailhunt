"""Catch up on images stored before thumbnails or metadata removal existed."""

import logging

from django.db.models import Q
from huey import crontab

from core.images import make_thumbnail
from tasks.huey_app import huey

logger = logging.getLogger("core.images")


@huey.periodic_task(crontab(minute="17"))
def backfill_thumbnails_task(limit: int = 20) -> int:
    from treks.models import Trek

    pending = (
        Trek.objects.exclude(Q(cover_image="") | Q(cover_image=None))
        .filter(Q(cover_thumbnail="") | Q(cover_thumbnail=None))
        .order_by("-pk")[:limit]
    )
    done = 0
    for trek in pending:
        try:
            with trek.cover_image.open("rb") as source:
                if make_thumbnail(trek, source):
                    Trek.objects.filter(pk=trek.pk).update(cover_thumbnail=trek.cover_thumbnail.name)
                    done += 1
        except Exception:
            logger.warning("Could not make a thumbnail for trek %s", trek.pk, exc_info=True)
    return done


@huey.periodic_task(crontab(minute="47"))
def clean_old_images_task(limit: int = 20) -> int:
    from core.images import clean_old_images

    return clean_old_images(limit)
