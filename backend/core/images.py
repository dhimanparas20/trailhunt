"""Shrink uploaded photos before they are stored.

Phones send 4000px+ files carrying GPS data. Each upload is turned upright,
capped to a size the app actually shows and re-encoded without metadata.
"""

import io
import logging
from pathlib import PurePosixPath

from django.core.files.base import ContentFile
from django.db.models import ImageField
from django.db.models.signals import pre_save
from PIL import Image, ImageOps

logger = logging.getLogger("core.images")

# Longest side per "app_label.model.field"; highlights stay large because
# people download them.
LIMITS = {
    "users.userprofile.avatar": 512,
    "treks.trek.cover_image": 1600,
    "treks.triphighlight.image": 2560,
}
DEFAULT_LIMIT = 1600
THUMBNAIL = 640


def shrink(source, max_side: int) -> ContentFile | None:
    """A smaller, metadata-free copy, or None to keep the original (not a
    still image we can re-encode)."""
    try:
        source.seek(0)
        with Image.open(source) as image:
            if getattr(image, "is_animated", False) or image.format not in ("JPEG", "PNG", "WEBP"):
                return None
            kind = image.format
            picture = ImageOps.exif_transpose(image)
            picture.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            if kind == "JPEG" and picture.mode not in ("RGB", "L"):
                picture = picture.convert("RGB")
            out = io.BytesIO()
            options = {"quality": 85, "optimize": True} if kind in ("JPEG", "WEBP") else {"optimize": True}
            picture.info.pop("exif", None)
            picture.save(out, kind, **options)
            return ContentFile(out.getvalue())
    except Exception:  # a broken or odd file is stored as sent; validation already ran
        logger.warning("Could not resize an upload", exc_info=True)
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
            if key == "treks.trek.cover_image":
                instance.cover_thumbnail = None
            continue
        setattr(instance, field.attname, small)
        getattr(instance, field.attname).name = PurePosixPath(file.name).name
        if key == "treks.trek.cover_image":
            make_thumbnail(instance, small, PurePosixPath(file.name).name)


def make_thumbnail(trek, source, name: str) -> bool:
    small = shrink(source, THUMBNAIL)
    if small is None:
        return False
    trek.cover_thumbnail.save(name, small, save=False)
    return True


def connect() -> None:
    pre_save.connect(_shrink_new_uploads, dispatch_uid="core.images.shrink")
