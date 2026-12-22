"""IPython startup for the TrailHunt BE shell (in60z pattern).

Runs inside ``docker compose exec be python manage.py shell``:
- %load_ext rich — pretty tracebacks/objects
- %autoreload 2 — code edits apply without restarting the shell
- cls() — ANSI screen clear (no subprocess)
- ``r`` — live Redis/Valkey client (REDIS_URL; queue + throttle store)
- destructive helpers (all require an explicit yes=True / --yes):
    drop_treks(), drop_users(), wipe_trek(slug)
"""

import os

import redis
from IPython.core.getipython import get_ipython


def _redis_client():
    """Live Valkey client for the queue/throttle store (never blocks shell boot)."""
    url = os.environ.get("REDIS_URL")
    if not url:
        try:
            from django.conf import settings

            url = settings.REDIS_URL
        except Exception:
            url = "redis://localhost:6379/0"
    try:
        return redis.from_url(url, decode_responses=True)
    except Exception:
        return None


r = _redis_client()


def _load_extensions():
    ipython = get_ipython()
    if ipython is None:
        return
    try:
        ipython.run_line_magic("alias", "cls clear")
    except Exception:
        pass
    for extension in ("rich", "autoreload"):
        try:
            ipython.run_line_magic("load_ext", extension)
        except Exception:
            pass
    try:
        ipython.run_line_magic("autoreload", "2")
    except Exception:
        pass


_load_extensions()


def cls():
    """Clear the terminal (ANSI, no subprocess)."""
    print("\033[2J\033[H", end="")


def _django_ready() -> bool:
    """True when this startup ran inside a Django shell (apps importable)."""
    try:
        import django

        return django.apps.apps.ready
    except Exception:
        return False


def drop_treks(yes: bool = False) -> None:
    """Delete ALL treks and their related content (irreversible).

    Use: drop_treks(yes=True)
    """
    if not _django_ready():
        print("Run inside: docker compose exec be python manage.py shell")
        return
    if not yes:
        print("Refusing: call drop_treks(yes=True) to really wipe all treks.")
        return
    from checklists.models import GeneralItem, ItemCompletion, PersonalItem
    from expenses.models import Expense, ExpenseShare, Settlement
    from itinerary.models import ItineraryDay, ItineraryFile
    from qa.models import Question, Reply
    from treks.models import Announcement, JoinRequest, Trek, TrekLink, TrekMember

    ItemCompletion.objects.all().delete()
    PersonalItem.objects.all().delete()
    GeneralItem.objects.all().delete()
    ExpenseShare.objects.all().delete()
    Expense.objects.all().delete()
    Settlement.objects.all().delete()
    ItineraryDay.objects.all().delete()
    ItineraryFile.objects.all().delete()
    Reply.objects.all().delete()
    Question.objects.all().delete()
    JoinRequest.objects.all().delete()
    Announcement.objects.all().delete()
    TrekLink.objects.all().delete()
    TrekMember.objects.all().delete()
    count = Trek.objects.count()
    Trek.objects.all().delete()
    print(f"Dropped {count} trek(s) and all related content.")


def drop_users(yes: bool = False) -> None:
    """Delete all non-superuser accounts (irreversible). Use drop_users(yes=True)."""
    if not _django_ready():
        print("Run inside: docker compose exec be python manage.py shell")
        return
    if not yes:
        print("Refusing: call drop_users(yes=True).")
        return
    from users.models import User

    staff = User.objects.filter(is_superuser=False)
    count = staff.count()
    staff.delete()
    print(f"Dropped {count} user(s). Superusers kept.")


def wipe_trek(slug: str, yes: bool = False) -> None:
    """Delete one trek with all its content. Use wipe_trek('slug', yes=True)."""
    if not _django_ready():
        print("Run inside: docker compose exec be python manage.py shell")
        return
    from treks.models import Trek

    trek = Trek.objects.filter(slug=slug).first()
    if not trek:
        print(f"No trek with slug {slug!r}.")
        return
    if not yes:
        print(f"Refusing: call wipe_trek({slug!r}, yes=True).")
        return
    title = trek.title
    trek.delete()
    print(f"Deleted {title!r} ({slug!r}) and all its content.")


print(
    f"[trailhunt] shell ready ({os.environ.get('DJANGO_SETTINGS_MODULE', 'core.settings')}) — "
    "try cls(), r (redis client), drop_treks(yes=True)"
)
