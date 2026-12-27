"""Delete stored files when their row goes or gets another file.

Django leaves both behind. Covers every FileField of every model, so a new one
needs nothing extra. Files go after the commit, and only when no row uses them.
Queryset ``update()`` sends no signals: call ``delete_unused`` there.
"""

import logging

from django.apps import apps
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import FileField
from django.db.models.signals import post_delete, pre_save

logger = logging.getLogger("core.files")


def _file_fields(model) -> list[str]:
    return [field.name for field in model._meta.concrete_fields if isinstance(field, FileField)]


def delete_unused(names: set[str]) -> None:
    for name in names:
        if any(
            model._base_manager.filter(**{field: name}).exists()
            for model in apps.get_models()
            for field in _file_fields(model)
        ):
            continue
        try:
            default_storage.delete(name)
        except Exception:  # noqa: BLE001 — the row is gone already; a stray file is only logged
            logger.warning("Could not delete a stored file", exc_info=True)


def _after_commit(names: set[str]) -> None:
    if names:
        transaction.on_commit(lambda: delete_unused(names))


def _on_delete(sender, instance, **kwargs):
    _after_commit({file.name for name in _file_fields(sender) if (file := getattr(instance, name))})


def _on_replace(sender, instance, raw=False, update_fields=None, **kwargs):
    fields = [name for name in _file_fields(sender) if update_fields is None or name in update_fields]
    if raw or not fields or instance._state.adding:
        return
    before = sender._base_manager.filter(pk=instance.pk).values(*fields).first() or {}
    gone = set()
    for name, old in before.items():
        file = getattr(instance, name)
        if old and (not file or not file._committed or file.name != old):
            gone.add(old)
    _after_commit(gone)


def connect() -> None:
    for model in apps.get_models():
        if _file_fields(model):
            uid = f"core.files.{model._meta.label_lower}"
            post_delete.connect(_on_delete, sender=model, dispatch_uid=f"{uid}.delete")
            pre_save.connect(_on_replace, sender=model, dispatch_uid=f"{uid}.replace")
