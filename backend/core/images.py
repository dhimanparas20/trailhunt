"""Shrink and clean uploaded images before they are stored.

Phones send 4000px+ files carrying GPS data. Every upload is turned upright,
capped to a size the app actually shows and re-encoded without metadata. The
uploaded bytes themselves are never stored: a file that cannot be re-encoded is
refused.

Stored names are random. That keeps the uploader's file name out of public URLs
and also marks a file as cleaned (``clean_old_images`` looks for the others).
"""

import io
import logging
import secrets
from pathlib import PurePosixPath

from django.apps import apps
from django.core.files.base import ContentFile
from django.db.models import ImageField
from django.db.models.signals import pre_save
from PIL import Image, ImageOps
from rest_framework.exceptions import ValidationError

logger = logging.getLogger("core.images")

# Pillow refuses twice this (50 MP), and the upload form answers 400.
Image.MAX_IMAGE_PIXELS = 25_000_000

# Longest side per "app_label.model.field"; highlights stay large because
# people download them.
LIMITS = {
    "users.userprofile.avatar": 512,
    "treks.trek.cover_image": 1600,
    "treks.triphighlight.image": 2560,
}
DEFAULT_LIMIT = 1600
THUMBNAIL = 640

COVER = "treks.trek.cover_image"
EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
CLEAN_NAME = r"(^|/)[0-9a-f]{32}\.(jpg|png|webp)$"
_UNREADABLE = "images:unreadable"


def _target_format(image) -> str:
    # MPO is what many phones write for a JPEG with a second frame.
    if image.format in ("JPEG", "MPO"):
        return "JPEG"
    if image.format in EXTENSIONS:
        return image.format
    return "PNG" if image.has_transparency_data else "JPEG"


def shrink(source, max_side: int) -> ContentFile | None:
    """A smaller, metadata-free copy named after its new format, or None when
    the file cannot be read. Animations keep their first frame."""
    try:
        source.seek(0)
        with Image.open(source) as image:
            kind = _target_format(image)
            # Only a JPEG can be decoded at a reduced size; others load in full.
            if kind != "JPEG" and image.width * image.height > Image.MAX_IMAGE_PIXELS:
                return None
            # Before turning it upright: a JPEG is then decoded at a reduced
            # size, so a 50 MP photo never fills the memory.
            image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            picture = ImageOps.exif_transpose(image)
            if kind == "JPEG" and picture.mode not in ("RGB", "L"):
                picture = picture.convert("RGB")
            # Everything else in ``info`` (EXIF, XMP, comments) could be written back.
            picture.info = {k: v for k, v in picture.info.items() if k in ("icc_profile", "transparency")}
            options = {"optimize": True} if kind == "PNG" else {"quality": 85, "optimize": True}
            out = io.BytesIO()
            picture.save(out, kind, **options)
            return ContentFile(out.getvalue(), name=secrets.token_hex(16) + EXTENSIONS[kind])
    except Exception:
        logger.warning("Could not read an image", exc_info=True)
        return None
    finally:
        source.seek(0)


def _shrink_new_uploads(sender, instance, **kwargs):
    for field in sender._meta.concrete_fields:
        if not isinstance(field, ImageField):
            continue
        file = getattr(instance, field.attname)
        if not file or file._committed:
            continue
        key = f"{sender._meta.label_lower}.{field.name}"
        small = shrink(file.file, LIMITS.get(key, DEFAULT_LIMIT))
        if small is None:
            raise ValidationError({field.name: ["This image could not be read. Try a JPG or PNG."]})
        setattr(instance, field.attname, small)
        if key == COVER:
            make_thumbnail(instance, small)


def make_thumbnail(trek, source) -> bool:
    small = shrink(source, THUMBNAIL)
    if small is None:
        return False
    trek.cover_thumbnail.save(small.name, small, save=False)
    return True


def _image_fields():
    for model in apps.get_models():
        for field in model._meta.concrete_fields:
            if isinstance(field, ImageField):
                yield model, field


def _unreadable() -> set[str]:
    from core.redis_util import get_redis

    try:
        return set(get_redis().smembers(_UNREADABLE))
    except Exception:  # noqa: BLE001
        return set()


def _skip_from_now_on(name: str) -> None:
    from core.redis_util import get_redis

    try:
        get_redis().sadd(_UNREADABLE, name)
    except Exception:  # noqa: BLE001
        logger.warning("Could not remember an unreadable image")


def clean_old_images(limit: int = 20) -> int:
    """Re-encode images stored before uploads were cleaned, a few per run.

    Each gets a new random name; the old file goes once no row uses it.
    """
    from core.files import delete_unused

    skip, tried, done = _unreadable(), 0, 0
    for model, field in _image_fields():
        rows = (
            model._base_manager.exclude(**{field.name: ""})
            .exclude(**{field.name: None})
            .exclude(**{f"{field.name}__regex": CLEAN_NAME})
            .exclude(**{f"{field.name}__in": skip})
            .order_by("-pk")
        )
        limit_px = LIMITS.get(f"{model._meta.label_lower}.{field.name}", DEFAULT_LIMIT)
        for row in rows[: limit - tried]:
            tried += 1
            file = getattr(row, field.attname)
            old = file.name
            try:
                with file.open("rb") as source:
                    small = shrink(source, limit_px)
            except Exception:  # missing from the storage, or it did not answer
                logger.warning("Could not open an old image of %s", model._meta.label, exc_info=True)
                small = None
            if small is None:
                _skip_from_now_on(old)
                continue
            folder = PurePosixPath(old).parent
            new = field.storage.save(str(folder / small.name), small)
            # Only while the row still holds the file we read.
            if model._base_manager.filter(pk=row.pk, **{field.name: old}).update(**{field.name: new}):
                delete_unused({old})
                done += 1
            else:
                delete_unused({new})
        if tried >= limit:
            break
    if done:
        logger.info("Cleaned %s old images", done)
    return done


def connect() -> None:
    pre_save.connect(_shrink_new_uploads, dispatch_uid="core.images.shrink")
