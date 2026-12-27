"""Public status behind /uptime: what works, recent problems and releases.

- ``check_if_due`` runs at most once every nine minutes, however many people
  ask. The worker calls it from its five-minute sweep, page visits do too, so
  a dead worker is still noticed.
- Results live in Valkey: the latest checks, daily totals and a problem log.
- The app cannot record its own downtime: ``.github/workflows/uptime.yml``
  asks from outside.
- The page is public: never return error texts, hosts, commit titles or links.
"""

import json
import logging
import threading
import time
from concurrent.futures import Future
from concurrent.futures import TimeoutError as TookTooLong
from datetime import timedelta

import requests
from django.conf import settings
from django.core.files.storage import default_storage
from django.db import connection
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from core.redis_util import get_redis
from core.version import __version__, built_at

logger = logging.getLogger(__name__)

PARTS = {
    "api": "Accounts, trips and chat",
    "queue": "Limits and job queue",
    "worker": "Notifications",
    "media": "Photos and files",
}
CHECK_EVERY_S = 9 * 60
DAYS = 30
KEEP_S = 190 * 86400
MAX_CHECKS = 200
MAX_LOG = 100
# The worker beats every five minutes; two missed beats mean it is down.
WORKER_LATE_S = 12 * 60
MEDIA_LIMIT_S = 5
MEDIA_TRIES = 3
MEDIA_PAUSE_S = 1
GITHUB_FRESH_S = 60

_CHECKS, _LOG, _RELEASES = "uptime:checks", "uptime:log", "uptime:releases"
_LOCK, _BEAT, _GITHUB = "uptime:lock", "uptime:worker-beat", "uptime:github"


def _day_key(day) -> str:
    return f"uptime:day:{day.isoformat()}"


def beat() -> None:
    """The worker is alive. No expiry: a stale value is what shows it died."""
    try:
        get_redis().set(_BEAT, int(time.time()))
    except Exception:  # noqa: BLE001 — status tracking must never break a job
        logger.warning("Could not store the worker heartbeat")


def _api_state() -> str:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return "up"
    except Exception:  # noqa: BLE001
        return "down"


def _worker_state(redis) -> str:
    seen = redis.get(_BEAT)
    if not seen:
        return "skipped"  # never ran yet, e.g. minutes after the first deploy
    return "up" if time.time() - int(seen) < WORKER_LATE_S else "down"


def _media_state() -> str:
    """Ask the storage about one real file; the answer, not the file, matters."""
    from treks.models import Trek

    try:
        name = Trek.objects.exclude(cover_image="").order_by("-pk").values_list("cover_image", flat=True).first()
    except Exception:  # noqa: BLE001
        return "skipped"
    if not name:
        return "skipped"
    reasons = []
    for attempt in range(MEDIA_TRIES):  # one slow or lost answer is not an outage
        if attempt:
            time.sleep(MEDIA_PAUSE_S)
        try:
            _in_own_thread(_ask_media, name).result(timeout=MEDIA_LIMIT_S)
            return "up"
        except TookTooLong:
            reasons.append("too slow")
        except Exception as error:  # noqa: BLE001 — refused or unreachable
            status = getattr(getattr(error, "response", None), "status_code", None)
            reasons.append(f"{type(error).__name__} {status}" if status else type(error).__name__)
    logger.warning("Uptime: media storage did not answer (%s)", ", ".join(reasons))
    return "down"


def _in_own_thread(call, *args) -> Future:
    """Every try gets its own thread: a request can hang longer than its timeout
    (name lookup, several addresses) and must not hold up the next try."""
    future: Future = Future()

    def run() -> None:
        try:
            future.set_result(call(*args))
        except Exception as error:  # noqa: BLE001 — handed to the caller
            future.set_exception(error)

    threading.Thread(target=run, daemon=True).start()
    return future


def _ask_media(name: str) -> None:
    """Fetch a file the way a visitor does; on local disk just look for it."""
    url = default_storage.url(name)
    if not url.startswith("http"):
        default_storage.exists(name)
        return
    with requests.get(url, timeout=MEDIA_LIMIT_S - 1, stream=True) as response:
        if response.status_code != 404:  # a missing file is still an answer
            response.raise_for_status()


def _changes(before: dict | None, now: dict) -> list[dict]:
    changes = []
    for part in PARTS:
        old, new = (before or {}).get(part), now[part]
        # A skipped check says nothing about the part.
        if "skipped" in (old, new) or old == new or (old is None and new == "up"):
            continue
        changes.append({"t": now["t"], "part": part, "to": new})
    return changes


def _note_release(redis) -> None:
    current = {"version": __version__, "t": built_at()}
    last = redis.lrange(_RELEASES, 0, 0)
    if current["t"] and (not last or json.loads(last[0]) != current):
        redis.lpush(_RELEASES, json.dumps(current))
        redis.ltrim(_RELEASES, 0, 9)


def check_if_due() -> bool:
    """Run and store one check unless a recent one exists. True when it ran."""
    try:
        redis = get_redis()
        if not redis.set(_LOCK, 1, nx=True, ex=CHECK_EVERY_S):
            return False
        started = time.monotonic()
        check = {
            "t": timezone.now().isoformat(),
            "api": _api_state(),
            "queue": "up",  # it just answered; when it can't, nothing is stored
            "worker": _worker_state(redis),
            "media": _media_state(),
        }
        check["ms"] = round((time.monotonic() - started) * 1000)
        last = redis.lrange(_CHECKS, 0, 0)
        day = _day_key(timezone.localdate())
        pipe = redis.pipeline(transaction=False)
        pipe.lpush(_CHECKS, json.dumps(check))
        pipe.ltrim(_CHECKS, 0, MAX_CHECKS - 1)
        for part in PARTS:
            pipe.hincrby(day, f"{part}:{check[part]}", 1)
        pipe.expire(day, KEEP_S)
        for change in _changes(json.loads(last[0]) if last else None, check):
            pipe.lpush(_LOG, json.dumps(change))
        pipe.ltrim(_LOG, 0, MAX_LOG - 1)
        pipe.execute()
        _note_release(redis)
        return True
    except Exception:  # noqa: BLE001 — a status page must not add failures
        logger.warning("Uptime check could not be stored", exc_info=True)
        return False


def _history() -> dict | None:
    """Stored results, or None while Valkey does not answer."""
    today = timezone.localdate()
    dates = [today - timedelta(days=back) for back in range(DAYS - 1, -1, -1)]
    try:
        pipe = get_redis().pipeline(transaction=False)
        pipe.lrange(_CHECKS, 0, 19)
        pipe.lrange(_LOG, 0, 29)
        pipe.lrange(_RELEASES, 0, 4)
        for date in dates:
            pipe.hgetall(_day_key(date))
        checks, log, releases, *rows = pipe.execute()
    except Exception:  # noqa: BLE001
        return None
    days = {
        part: [
            {
                "date": date.isoformat(),
                "up": int(row.get(f"{part}:up", 0)),
                "bad": int(row.get(f"{part}:down", 0)),
            }
            for date, row in zip(dates, rows, strict=True)
        ]
        for part in PARTS
    }
    return {
        "checks": [json.loads(row) for row in checks],
        "log": [json.loads(row) for row in log],
        "releases": [json.loads(row) for row in releases],
        "days": days,
    }


def _outcome(run: dict) -> str:
    if run.get("status") != "completed":
        return "running"
    return {"success": "ok", "failure": "failed", "timed_out": "failed"}.get(run.get("conclusion"), "other")


def _github_runs(workflow: str, limit: int, **filters) -> list[dict]:
    response = requests.get(
        f"https://api.github.com/repos/{settings.GITHUB_REPO}/actions/workflows/{workflow}/runs",
        params={"per_page": limit, **filters},
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "trailhunt",
            "Authorization": f"Bearer {settings.GITHUB_TOKEN}",
        },
        timeout=4,
    )
    if response.status_code == 404:  # the workflow does not exist
        return []
    response.raise_for_status()
    return [{"t": run["created_at"], "outcome": _outcome(run)} for run in response.json()["workflow_runs"]]


def _delivery() -> dict | None:
    """Test runs and outside checks from GitHub; None without a token."""
    if not settings.GITHUB_TOKEN:
        return None
    try:
        redis = get_redis()
        stored = redis.get(_GITHUB)
        if stored:
            return json.loads(stored)
        try:
            outside = [run["outcome"] for run in _github_runs("uptime.yml", 100)]
            result = {
                "tests": _github_runs("ci.yml", 5, branch="main"),
                "outside": {"ok": outside.count("ok"), "failed": outside.count("failed")},
            }
        except (requests.RequestException, KeyError, ValueError):
            logger.warning("Uptime: GitHub results unavailable")
            result = None
        # Failures are kept too, so a GitHub outage can't slow every visit.
        redis.set(_GITHUB, json.dumps(result), ex=GITHUB_FRESH_S)
        return result
    except Exception:  # noqa: BLE001
        return None


@extend_schema(operation_id="uptime", responses={200: dict})
@api_view(["GET"])
@authentication_classes([])
@permission_classes([])
def uptime_view(request):
    """GET /api/v1/uptime/ — public status; runs a check when one is due."""
    check_if_due()
    history = _history()
    latest = history["checks"][0] if history and history["checks"] else {}
    # What can be asked cheaply is asked now; the rest is the latest check.
    states = {
        "api": _api_state(),
        "queue": "up" if history else "down",
        "worker": latest.get("worker", "skipped"),
        "media": latest.get("media", "skipped"),
    }
    return Response(
        {
            "ok": "down" not in states.values(),
            "checked_at": latest.get("t"),
            "parts": [
                {"key": key, "name": name, "state": states[key], "days": history["days"][key] if history else []}
                for key, name in PARTS.items()
            ],
            "checks": history["checks"] if history else [],
            "problems": history["log"] if history else [],
            "version": __version__,
            "built_at": built_at(),
            "releases": history["releases"] if history else [],
            "delivery": _delivery(),
        },
        headers={"Cache-Control": "no-store"},
    )
