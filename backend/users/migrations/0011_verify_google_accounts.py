"""Google accounts from before verification existed count as verified.

Google had checked their address. They are the accounts without a password:
only Google sign-up makes those. The exceptions are left alone: the locked demo
accounts (0010), emptied accounts (inactive) and admins (made by hand).
"""

from importlib import import_module

from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.db import migrations
from django.db.models import F

from core.crypto import lookup_hash

DEMO_NAMES = import_module("users.migrations.0010_lock_demo_accounts").NAMES


def verify(apps, schema_editor):
    User = apps.get_model("users", "User")
    User.objects.filter(
        password__startswith=UNUSABLE_PASSWORD_PREFIX, is_active=True, is_staff=False, is_superuser=False
    ).exclude(email_hash__in=[lookup_hash(f"{name}@trailhunt.in") for name in DEMO_NAMES]).update(
        verified_email_hash=F("email_hash")
    )


class Migration(migrations.Migration):
    dependencies = [("users", "0010_lock_demo_accounts")]

    operations = [migrations.RunPython(verify, migrations.RunPython.noop)]
