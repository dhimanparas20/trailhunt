"""Lock the seeded demo accounts, whose password is public.

Seeding a server created them. Their password was in the repo, so anyone could
sign in. They keep their trips but can only be used again through a password
reset or /admin. Admin accounts are only reported, or their owner might be
locked out of /admin; an account whose address was verified has a real owner.
Fresh databases have no such rows; seeds run after migrations.
"""

import logging

from django.contrib.auth.hashers import make_password
from django.db import migrations

from core.crypto import lookup_hash

logger = logging.getLogger("users.migrations")

NAMES = ("paras", "arjun", "meera", "rahul", "dev", "kavya", "sanjay", "isha")


def lock(apps, schema_editor):
    User = apps.get_model("users", "User")
    OutstandingToken = apps.get_model("token_blacklist", "OutstandingToken")
    BlacklistedToken = apps.get_model("token_blacklist", "BlacklistedToken")
    hashes = [lookup_hash(f"{name}@trailhunt.in") for name in NAMES]
    locked = 0
    for user in User.objects.filter(email_hash__in=hashes):
        if user.is_staff or user.is_superuser:
            logger.warning("Demo account user_id=%s is an admin and was not locked. Change its password.", user.pk)
            continue
        if user.verified_email_hash and user.verified_email_hash == user.email_hash:
            continue
        User.objects.filter(pk=user.pk).update(password=make_password(None))
        for token in OutstandingToken.objects.filter(user_id=user.pk, blacklistedtoken=None):
            BlacklistedToken.objects.get_or_create(token=token)
        locked += 1
    if locked:
        logger.warning("Locked %s demo accounts", locked)


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0009_user_verified_email_hash"),
        ("token_blacklist", "0013_alter_blacklistedtoken_options_and_more"),
    ]

    operations = [migrations.RunPython(lock, migrations.RunPython.noop)]
