# AGENTS.md — trailhunt

> **Audience:** any LLM / coding agent working in this repo.
> **Rulebook sources:** the house docs `BACKEND.md` / `THEME.md` (automation folder) and the
> in60z repo conventions — follow them for anything new.
> **Standing order:** after meaningful work, ask *"would a future agent be wrong without
> knowing what I just changed?"* — if yes, update this file in the same session.

## What this is

A general trekking portal. Three terms, used everywhere (UI copy, models, API values):

| Term | Meaning |
|---|---|
| **super admin** | platform owner (Django superuser; admin panel at `/admin` on the site) |
| **host** | the user who created/hosts a trek (`TrekMember.Role.HOST`, `"HOST"`) |
| **participant** | joined user (`TrekMember.Role.PARTICIPANT`, `"PARTICIPANT"`) |

Stack: Django 6 + DRF + SimpleJWT (BE), React 19 + Vite + Tailwind v4 (FE), Postgres,
Valkey (Redis-compatible) for the Huey job queue + rate limiting, Docker Compose.
**No response caching by design**; the queue/throttle store is Valkey
(`REDIS_URL`) — gunicorn, the huey worker and the admin dashboards share it.

## Repo map

```
trailhunt/
├── compose.yml          # services: be, fe, postgres, valkey, huey (names matter — BE/FE lingo)
├── backend/              # Django; uv-managed; .env + .env.sample + Dockerfile
│   ├── core/             # settings, throttling (Valkey), crypto, s3_urls, analytics, jobs, permissions
│   ├── tasks/            # Huey background jobs (huey_app, notifications_tasks, controls, executing, tasks)
│   ├── users/            # custom email User (encrypted PII), profiles, links, host reviews
│   ├── treks/            # treks, members, join requests (waitlist), links, announcements
│   ├── itinerary/        # day-by-day plan + .md/.pdf files
│   ├── checklists/       # shared items (carry assignment) + personal items + ticks
│   ├── qa/               # questions + threaded replies
│   ├── expenses/         # Splitwise-lite: equal/weights/exact, balances, simplify, CSV
│   ├── panel/            # admin panel API, visit and search counts, trace of people and trips
│   ├── connections/      # people profiles, connection requests, blocks, private chat between connections
│   └── notifications/    # push subs + preferences + durable Notification ledger (Huey delivers)
└── frontend/             # React SPA; .env + .env.sample
    └── src/{api,auth,components,pages/{workspace,organize},lib}
```

## Conventions

- **API envelope** (every list): `{items, page, page_size, total, pages, next, previous}`.
  Query language: `?q=` search, `?sort=-created_at,title`, django-filter fields,
  `?page=&page_size=` (max 100). Custom: `?group_by=category` on the checklist endpoint.
- **Errors**: `{message, errors}` (core.exceptions.api_exception_handler).
- **Encryption at rest**: `core.fields.EncryptedTextField` (Fernet) for emails, phone,
  emergency contact, birth date, medical fields, blood group, public link values,
  private messages (both chats, join requests, connection notes, inquiries),
  leave reasons, notification bodies and push keys. To encrypt an existing column
  add `encrypt_existing(...)` (`core.encrypt_columns`) to the migration after the
  `AlterField`. Trip content, Q&A, polls, expenses and names stay plain (searched). Lookups/uniqueness use `email_hash`
  (keyed HMAC-SHA256, `core.crypto.lookup_hash`, purpose-bound). Never filter on
  encrypted columns.
- **Join flow**: join code = auto-join (capacity and requirements checked); public listed treks →
  `JoinRequest` PENDING, or **WAITLISTED when full**; hosts approve/reject with an
  optional `note` (decide endpoint).
- **Join requirements**: `Trek.require_health_info` and `require_personal_info`
  bind join requests **and** join codes. The field lists live only in
  `treks/requirements.py`. What someone agreed to share sits on their approved
  `JoinRequest` (code joins write one too) and ends when they leave.
- **Gender policy**: `Trek.gender_policy` (`ANY`/`FEMALE`/`MALE`) is checked on
  requests, codes and host approval; hosts and existing members are exempt.
  An unset gender counts as missing and is asked for.
- **Removed members**: kicking someone writes a `TrekRemoval`; their join code
  and auto-accept stop working until a host approves a request (approval
  deletes the row). Leaving on your own does not. Always kick through
  `treks.services.remove_member`.
- **Host inbox** (`treks/host_inbox.py`, `GET /me/host-inbox/`): open join requests, trip
  Q&A questions without a host answer, and unanswered inquiries, over every **active**
  trip the caller hosts. Finished and cancelled trips stay out on purpose. The same
  `_waiting()` feeds the list and the menu count, so a new kind of "waiting for the host"
  goes there, never into a second counter. Two things are called "request": people who
  want to **join a trip** (Hosting) and people who want to **connect** (Connections →
  "Friend requests"). Keep them apart in the UI.
- **Inquiries** (questions before joining) can be answered on the Hosting page, but no
  page lets anyone ask one yet: only `POST /treks/{slug}/inquiries/` does.
- **Reviews**: only participants of a host's treks; one per author/host; host replies
  once; images via media storage → served through read-time **presigned URLs** when
  `DJANGO_USE_S3=true` (`core.s3_urls` — in60z §3.0.1 pattern).
- **Connections**: `connections/services.py` owns every rule. A profile
  (`/people/<id>/`) opens only with a reason (`can_view`: shared trip, any
  connection row, they host, or they asked to join your trip), else 404.
  Connecting and private chat need a birth date of 18+ on both sides; the date
  itself is encrypted and only its owner ever gets it, others get `age`.
- **Rate limiting**: `core.throttling.RedisThrottle` classes — Valkey
  fixed-window counters (`REDIS_URL`), identifiers hashed into keys (no
  PII), fail open on store errors. Scoped via `throttle_scope` (register
  10/h, auth 30/min, join 10/h, connect 30/h, chat 60/min, write 30/min).
- **Background jobs**: Huey on Valkey (compose `huey` service, entrypoint
  arg `worker`). Notifications are durable DB rows first; the consumer
  delivers with retries and a 5-min sweep re-enqueues stuck/failed rows.
  Never spawn delivery threads from views — enqueue (`tasks.notifications_tasks`).
- **PROD_ENV=true** — production mode: required secrets, secure cookies/HSTS, manifest
  statics, JSON logs. Entrypoint always runs `migrate --noinput` on boot.
- **S3/CloudFront**: `DJANGO_USE_S3=true` flips static+media storages; set
  `AWS_S3_CUSTOM_DOMAIN` (no scheme) once CloudFront is live (querystring auth auto-off).
- **IPython shell**: `.ipython/profile_default` (persistent history + ghost suggestions),
  startup loads rich + autoreload, helpers `cls()`, `drop_treks(yes=True)`,
  `wipe_trek(slug, yes=True)`, `drop_users(yes=True)`.
- **Status page**: `/uptime` (FE) reads `GET /api/v1/uptime/` (`core/uptime.py`):
  checks at most every 9 min, results in Valkey, never returns errors, hosts or
  commit data. The version lives in `core/version.py`: bump it per release.
  `.github/workflows/uptime.yml` checks from outside every hour and `ci.yml` runs
  the tests; the page shows both when `GITHUB_TOKEN` is set.
- **/ping/ access-log noise**: successful pings are filtered out
  (`core.logging_filters.SkipPingAccessFilter` wired in `core/gunicorn.conf.py`).

## Commands (always WSL)

```bash
cd /mnt/d/0Coding/trailhunt
docker compose up -d --build            # or: up -d be fe postgres valkey huey
docker compose exec be python manage.py shell          # IPython
docker compose exec be python manage.py seed_treks --clear
docker compose exec fe npm run build
docker compose logs -f be               # API
docker compose logs -f huey            # background worker (push delivery, sweeps)

# Host-side tests (env var, NOT --settings; Django test forces DEBUG anyway and
# settings_test needs DJANGO_SETTINGS_MODULE to apply consistently):
cd backend && DJANGO_SETTINGS_MODULE=core.settings_test uv run python manage.py test
uv run ruff check .
```

## Env files

`backend/.env`, `frontend/.env` (gitignored; `.env.sample` documents every variable).
Dev fallbacks: empty `DATA_ENCRYPTION_KEY`/`EMAIL_HASH_KEY` derive deterministic dev keys
in DEBUG (loud warning); production refuses to start without them.

## Learned pitfalls (numbered — read before debugging)

1. **Fernet wants the encoded key**: pass the base64 string bytes to `Fernet()`, not the
   decoded 32 bytes. `crypto._fernet_key` pads and validates.
2. **Django 6.1**: `CheckConstraint` uses `condition=`, not `check=`.
3. **django-import-export**: `class X(ModelAdmin, ExportActionModelAdmin)` breaks MRO —
   either use `ExportActionModelAdmin` alone, or `ExportActionMixin` with a custom admin.
4. **DRF 3.16**: `DjangoFilterBackend` imports from `django_filters.rest_framework`, not
   `rest_framework.filters`.
5. **`blank=""` is not `blank=True`** — a falsy blank makes CharFields required.
6. **drvfs (bind mount) rejects chmod**: collectstatic into a container-local dir in dev
   (`DJANGO_STATIC_ROOT=/tmp/staticfiles` in compose). Keep `sed -i` off /mnt/d too —
   its atomic rename fails ("Permission denied") — use small python rewrites.
7. **Ports**: host 5432 and 8000 are taken by other stacks — compose maps postgres →
   **5433** and be → **8001** (`VITE_API_BASE_URL=http://localhost:8001`).
8. **`app` user needs `--shell /bin/sh`** in the Dockerfile or LazyDocker/exec says
   "This account is currently not available"; also set `HOME=/tmp` (system users have no
   home → gunicorn reloader errors on /nonexistent).
9. **inotify doesn't cross the /mnt/d bind mount**: the fe dev server won't hot-reload
   file edits from Windows — `docker compose restart fe` after edits, or run vite on the
   WSL host.
10. **Django's test runner forces `DEBUG=False`** and `--settings` can land mid-parse:
    tests need explicit keys (settings_test sets them) and the
    `DJANGO_SETTINGS_MODULE` env-var form.
11. **Nested routers**: register custom paths (balances/export) BEFORE `router.urls` —
    the router's `{pk}` route swallows "balances"/"export" as an id.
12. **Equal-split remainders**: floor the per-head share (`ROUND_DOWN`) and hand
    remainder cents to the first members; store the computed share in `exact_amount` so
    `share_amount` is authoritative.
13. **`GET /api/v1/me/treks/`** is paginated like every list — consume `.items`.
14. **in60z-style healthcheck spam**: filter successful `/ping/` from gunicorn access
    logs (see conventions) — failures still surface.
15. **Admin dashboard URLs live inside the admin namespace**: reverse them as
    `{% url 'admin:admin-tasks' %}` / `{% url 'admin:admin-analytics' %}`, never the
    bare name — `reverse("admin-tasks")` raises NoReverseMatch (the routes are
    patched into `admin.site.get_urls`). Also: template edits on the bind mount may
    not refresh a running gunicorn worker — `docker compose restart be` after
    dashboard template changes.
16. **WSL clock drift**: `SIMPLE_JWT["LEEWAY"]` (60 s) absorbs the usual ~20 s jumps.
    If fresh logins still bounce straight back to 401 or e2e runs
    flake, compare `date` on Windows with `wsl -e date`. When the WSL clock jumps,
    new JWTs look issued in the future and are rejected. `dmesg` shows
    "Time jumped backwards". It is the machine, not the code.
17. **Admin dashboards have a fixed query budget** (`core/tests.py`
    `AdminDashboardTests`): add a tile to the existing per-table aggregate in
    `core/analytics.py`, not as its own `.count()`.

18. **Never put a compose service name in `frontend/Dockerfile`'s nginx**: on the
    production server the backend is `trailhunt-be`, not `be`, and `/sitemap.xml`
    returned 502. nginx proxies through the public `VITE_API_BASE_URL`. Test such
    changes by building the image and running it on its own, then check the live URL.
19. **Data migrations vs rolling releases**: the old containers keep serving after the
    new one has migrated. A column switched to `EncryptedTextField` can get plain rows
    in that window, which the new code shows as blank; rerun `encrypt_rows`
    (`core/encrypt_columns.py`) on that column.
20. **Dev gunicorn needs 16 threads** (`backend/docker-entrypoint.sh`): Chrome's idle
    keep-alive connections held all 4 and froze local requests and e2e runs for ~4 s.
21. **CI checks missing migrations for our apps only**: test settings disable
    `drf_api_logger`, so a bare `makemigrations --check` fails there.
22. **The site sends a strict Content-Security-Policy** (built in `frontend/Dockerfile`,
    production image only, so `npm run dev` never shows a problem). A new outside host
    for scripts, API calls, frames or media must be added there. `MEDIA_ORIGIN` is where
    uploads are served from. Security headers are included in every nginx `location`.
23. **Worker healthcheck** (`backend/docker-worker-health.py`): unhealthy when the
    five-minute job has not run for 15 min, not only when Valkey is gone.
24. **A job needs its own database connection**: `tasks/executing.py` drops stale ones
    before and after each job. Tests that run real jobs patch `close_old_connections`.

25. **WSL stops when no command is attached to it**, and the local site with it (connection refused,
    `uptime` near 0). Keep `wsl -e sleep 600` running during browser or e2e runs.
26. **The Android install popup needs a secure address**: `https` or `localhost`. Over
    `http://192.168.x.x` Chrome never offers an install, so no popup is correct there, and
    the same goes for Incognito and for a browser that already has the app. Steps to test
    it: `frontend/AGENTS.md` § Install popup.
27. **Measuring sideways overflow with phone emulation**: content that is too wide also
    widens `window.innerWidth`, so comparing with it always says "fits". Compare
    `document.documentElement.scrollWidth` with `visualViewport.width`. One long word is
    the usual cause: names need `min-w-0 break-words`.

## Email, codes, alerts, reminders

- Email is optional: without `EMAIL_HOST_USER`/`EMAIL_HOST_PASSWORD` (Gmail SMTP
  by default) `core.mail.available()` is False, the code endpoints answer 503 and
  nothing is queued. All mail goes through Huey tasks (`tasks/email_tasks.py`);
  task arguments never hold an address, a code or private text.
- One-time codes (`core/otp.py`): hashed in Valkey, 10 min, 5 guesses, 60 s
  cooldown, 5 sends an hour, fail closed. Reset answers the same for unknown
  addresses and blacklists all refresh tokens.
- Verified = `User.verified_email_hash == email_hash` (a changed address is
  unverified again). Google sign-ins count, and migration `users.0011` did the older ones. Nothing is blocked for unverified
  accounts, but email alerts only go to verified ones. The welcome mail waits
  for verification, because it carries a user-chosen name.
- Notification preferences: `enabled` is push, `email_enabled` is email (empty =
  `EventSpec.email` default; chats and busy events default off).
- An email includes the notification body only for events listed in
  `_EMAIL_DETAIL_EVENTS` (notifications/services.py). Never add an event whose
  body can quote a private message or note.
- Error alerts (`core/alerts.py`, `ADMIN_ALERT_EMAIL`): class, route or task name
  and stack frames only, never messages, paths or values; one per signature per
  hour, 20 an hour in all.
- Trip reminders (`notifications/reminders.py`, 09:00): PLANNING/CONFIRMED trips
  starting within `TRIP_REMINDER_DAYS`; `TripReminder` makes it once per person
  and trip.
- Tests: `settings_test` has `EMAIL_ENABLED=False`; mail tests turn it on with
  the locmem backend and `huey.immediate` (`core/test_email_features.py`).

## Admin panel (`backend/panel/`, `frontend/src/admin/`)

- `trailhunt.in/admin`, for superusers only, with their Django email and password. Its session
  (`Authorization: Panel <token>`, `AdminSession`) is separate from the site's JWT. Django's own
  `/admin/` on the API host still exists.
- Trace (`panel/trace.py`): `TraceEvent` keeps kind, account number, trip number and trip title of
  sign-ups, sign-ins, trips, joins, leaves, removals and deletions. It outlives a deleted account,
  so it must never hold a name or an email. Signals write most of it; a delete or removal done for
  someone else runs inside `trace.acting(...)`.
- Visits (`panel/events.py`): signed-out visitors get a hash that changes daily; signed-in visits
  belong to the account and are deleted with it. The browser sends them from `lib/visits.ts`.
- Every change goes through `panel/audit.py`. A new action needs its audit line, and one that
  cannot be undone needs a typed word on the server too.
- The panel never shows private messages, medical data, phone numbers or birth dates.
- Create, edit and delete (`panel/records.py`, "Add and edit" page): one `Kind` per record, and
  the form on screen is built from its serializer. Fields are whitelisted. A new kind must go
  through the site's own service when it touches seats, money or sessions, and must not hold
  private text. The admin log names the changed fields, never their values. Admin access
  needs the typed word ADMIN. Reviews can be deleted, not rewritten.
- Clean-up (`panel/cleanup.py`): never flush the store, because queued jobs live in it and other
  apps may share it; delete only our own key patterns. Unused files are deleted only when older
  than a day, and not at all when half of the known files are missing from the storage.
- `PANEL_COUNTERS` turns the request counters off (tests do). `health.keep_sample` records answer
  times every five minutes, `measure_storage_task` counts the files at 04:10.

## Uploads, previews, backups

- Every uploaded image passes `core/images.py` (upright, size-capped, metadata such as
  GPS removed, random name); a file it cannot re-encode is refused, never stored as sent.
  An hourly job does the same for images from before this rule. Cards use `cover_thumbnail_url`.
- Chat-app crawlers, Bing and AI assistants on `/treks` and `/treks/<slug>` are sent by
  the frontend nginx to `/share/trips/` (`treks/share.py`); the React app never sees them.
- `core/backups.py` uploads the nightly dump. It deletes only files matching its own
  name pattern. It may share the media bucket, but only outside the public folder. A
  second task at 08:00 mails the admins when the newest dump is older than 26 h.
- Nothing derived from an email may be public: no Gravatar, no email-based names.

- Date poll (`treks/date_poll.py`): only for trips without dates. Hosts propose and
  pick, members vote; picking sets the dates and clears the poll. Votes of people who
  left are not counted.

- Account deletion (`users/account.py`): sole-hosted trips are deleted. If the person
  appears in a surviving trip's expenses or settlements, the account is emptied
  ("Deleted traveller") so balances still add up; otherwise the row is removed.

## CI (`.github/workflows/ci.yml`)

Release only a commit whose whole CI run is green; the deploy does not check it.

| Job | What it catches |
|---|---|
| `backend` | tests on SQLite, missing migrations, lint |
| `postgres` | the same tests on Postgres, as in production (`TEST_DB=postgres`) |
| `frontend` | types and production build |
| `images` | both production images, run with `PROD_ENV=true` (`scripts/ci-smoke.sh`): boot, migrations, worker, deep links, `/sitemap.xml` through nginx |
| `e2e` | Playwright against the running app with `seed_prod_treks.py` data (`SEED_PASSWORD` signs in the demo users) |
| `scan` | known holes in Python and npm packages, secrets in the git history |

A new rule that matters (permissions, privacy, money, join rules) gets a test in the
same change. `sh scripts/ci-smoke.sh` runs locally in WSL.

## Deployment (production)

Deploys are manual runs in the private repo `dhimanparas20/CI-CD-template`, branch
`titan` (project `trailhunt`); a push here only runs CI. People who work in this repo
trigger them from **Actions → Deploy TrailHunt** (`.github/workflows/deploy-trailhunt.yml`):
a fixed-config caller (deployer `dhimanparas20`, environment `hostinger-titan`, ref
`titan`, build=true) that dispatches `3_rolling-release.yml` in CI-CD-template through
`MAIN_REPO_ACTIONS_TOKEN`; its `only_update_env` checkbox dispatches `6_update-env.yml`
instead (no git pull, no build). The caller only
dispatches — real deploy logs live in the private CI/CD repo's Actions run. Release
steps, the server env file location and rollback limits are in `README.md` § Deployment
notes. Bump `backend/core/version.py` for every release.

## Roadmap / later

- BE: OpenAPI schema hygiene (`@extend_schema` hints for ~21 `@api_view`
  endpoints + nested viewsets — they log fallback warnings and stay out of
  Swagger today), network-restricted API (only the FE can call non-admin
  endpoints), map-based trek
  search, follow hosts, trek-level reviews (hosts reviewed today).
