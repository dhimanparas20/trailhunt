"""Housekeeping for uploaded plan files."""

import logging

from django.core.files import File

from core.files import delete_unused

from .models import RANDOM_NAME, ItineraryFile, random_path

logger = logging.getLogger(__name__)


def _move(row: ItineraryFile) -> bool:
    """Copy to a random name, point the row at it, then drop the old file.

    In that order a crash can leave a spare copy but never a row without its file.
    """
    old, storage = row.file.name, row.file.storage
    with storage.open(old, "rb") as source:
        size = source.size
        new = storage.save(random_path(row, old), File(source))
    # Only while the row still points at the old file: a host may have replaced it meanwhile.
    moved = ItineraryFile.objects.filter(pk=row.pk, file=old).update(
        file=new, original_name=row.filename, size=size
    )
    delete_unused({old if moved else new})
    return bool(moved)


def randomise_old_file_names(limit: int = 50) -> int:
    """Give up to ``limit`` plan files stored under their own (guessable) name a
    random one. Safe to run again: finished files no longer match.

    Day photos are left to ``core.images.clean_old_images``: a random name there
    means "metadata removed", so only that job may hand one out.
    """
    moved = 0
    for row in ItineraryFile.objects.exclude(file__regex=RANDOM_NAME).order_by("pk").iterator():
        if moved >= limit:
            break
        try:
            moved += _move(row)
        except Exception:  # one missing file must not hold up the others
            logger.warning("Could not rename the file of plan id=%s", row.pk, exc_info=True)
    return moved
