# TrailHunt

> **Live home:** [trailhunt.in](https://trailhunt.in) · repo: [github.com/dhimanparas20/trailhunt](https://github.com/dhimanparas20/trailhunt) *(private)*

Trip & trek planning platform — any host can post a **trek or a general trip**, participants
join via links or public requests, pack from smart checklists, vote in polls, chat with hosts,
and split expenses fairly.

**Terms (whole codebase):** the platform owner is the **super admin**, the one hosting a trip
is its **host**, and joined users are **participants**.

| Piece | Stack |
|---|---|
| BE | Django 6 + DRF + SimpleJWT (email login), Postgres, WhiteNoise / optional S3+CloudFront, no response caching, **Valkey-backed rate limiting + Huey job queue** |
| FE | React 19 + Vite + TypeScript, Tailwind v4 (neumorphic + glass, light and dark, hue-pickable accent), TanStack Query, react-hook-form, react-markdown, Phosphor icons |
| Infra | Docker Compose (`be`, `fe`, `postgres`, `valkey`, `huey`) — always via WSL docker, never Docker Desktop |

```
trailhunt/
├── backend/        # Django API + admin (uv, own Dockerfile, .env) + tasks/ (Huey jobs)
├── frontend/        # React SPA (own .env)
└── compose.yml      # be + fe + postgres + valkey + huey
```

## Quickstart (WSL)

```bash
cd /mnt/d/0Coding/trailhunt
docker compose up -d --build
docker compose exec be python manage.py seed_treks --clear   # minimal local demo data
# richer demo data (8 users + 10 trips + polls/chat/highlights — same as prod):
docker compose exec be python manage.py shell -c 'exec(open("/workspace/seed_prod_treks.py").read())'
```

- FE: http://localhost:3000
- BE API: http://localhost:8001 (`/ping/`, Swagger at `/api/docs/`)
- E2E (Playwright, in-container): `docker compose exec fe sh -c "apk add socat chromium && (socat TCP-LISTEN:8001,fork,bind=127.0.0.1 TCP:be:8000 &) && npx playwright test"`
- Django admin (super admin): http://localhost:8001/admin/ — includes the platform
  analytics dashboard at **/admin/analytics/** (users, trips by status, signups chart,
  pending join requests) and per-trip QR join codes.

Rich-demo logins (password: your `SEED_PASSWORD`, or the random one the seed prints): `paras@trailhunt.in` (hosts 3 trips),
`meera@trailhunt.in` (host + poll/DM demos), `rahul@trailhunt.in` (co-host on Spiti),
`dev@trailhunt.in` (on hold on Goa), plus kavya / sanjay / isha / arjun.

## What's inside

**Public / before login:** 3D parallax landing (night-mountain scene), browse with
search + type filter (trek → difficulty, trip → trip type) + state/budget/sort in the
URL, trip preview with Highlights / Itinerary / Packing / Reviews tabs, host profile
pages (bio, public links, past trips, participant reviews with stars + photos). SEO/AEO/
GEO baked in: JSON-LD (organization, app, FAQ, trips, breadcrumbs), plain HTML trip pages for
crawlers that do not run JavaScript, OG/Twitter cards, per-route titles,
`robots.txt`, `llms.txt`, and a `sitemap.xml` built from listed trips.

**Joining:** share a join code/QR (auto-join, capacity capped) or request publicly —
hosts approve/reject **with a note**; full trips auto-waitlist. A safety modal warns
about advance payments before any join request, with an optional (off by default)
consent to share fitness/medical profile details with the host.

**Hosts:** create/edit trips (kind: trek or trip + trip type, dates, difficulty for
treks, seats, cost per person with an editable "what's included" list, cover with live
preview, listed toggle), itinerary builder (markdown days + .md/.pdf plan files;
altitude/distance only on treks), shared items with carry assignments, personal packing
templates, private highlights (≤7 images, 50MB, public toggle), links hub, announcements,
join-request management, member management (promote co-hosts, hold, remove), expenses
moderation with by-member/category/date charts, CSV export, host profile links + review
replies, Danger tab (confirmed trips can't be deleted until unconfirmed).
The **Hosting page** has three tabs: your trips, join requests and unanswered questions.
The last two collect what waits on every active trip, to approve, reject or answer on the
spot, and the menu shows how many are waiting.

**Participants:** trip workspace with live badges — overview (highlights carousel +
gallery with select-many download, announcements), itinerary, checklist (private packing
list with full CRUD — never visible to hosts; shared items with done state visible to
the crew), members, Q&A (host-only or open replies, emoji reactions), **private 1:1
chat with hosts** (reply-with-quote, Enter = newline), **polls** (anonymous, auto-close,
members create them unless the host turns that off), expenses (log/edit/detail dialog, subset splits, settle-up with
fewest-transfer suggestions, WhatsApp-ready summary copy), review hosts. Personal
theme: light/dark + accent and background hue rings (browser-local).

**People:** profiles with optional social links, friend requests, private chat with
emojis, block, and an in-app activity list. Connecting and chatting need age 18+.

**On phones:** TrailHunt installs as an app (PWA). Android gets a popup whose Install button
opens the browser's own install box, iPhone gets the Share → Add to Home Screen steps, and
people inside Instagram's or Facebook's browser are asked to open the real one first.
Computers see no popup. Checklists and itineraries opened once stay available without signal.

**Trip rules:** hosts can require safety details or gender and personal details, make a
trip men-only or women-only, and choose whether polls and members are public. A removed
participant needs a host's approval to return. Participant counts show a gender split.

**Status:** `/uptime` shows each part, 30-day history, the version and CI results.

**Admin panel at `/admin` on the site** (same Django superuser account): growth per day, week and
month, a trace of who joined, left or was deleted, visitors, searches, users, trips, reviews,
feedback, notices, storage, answer times, jobs and an admin log. "Add and edit" creates, changes and
deletes records, and "Clean-up" frees space in files, the database and Valkey.

**Super admin:** Django admin for everything, analytics dashboard,
**background-jobs dashboard at `/admin/tasks/`** (live queue, in-flight jobs,
notification ledger, pause/resume/cancel controls), QR join codes,
drf-api-logger with masked bodies, import/export (CSV/XLSX) on users/treks/expenses.
`is_host` is strictly the HOST role; superusers get a separate `is_platform_admin` flag
in the API.

**Security:** emails, phones, medical details and private messages **encrypted at rest** (Fernet) with keyed
HMAC lookup columns; passwords hashed (Django PBKDF2); JWT 15 min access + 7 day refresh
with rotation + DB blacklist; review photos on S3 served via **short-lived signed URLs**
(when S3 enabled); rate limiting + the job queue stored in Valkey; security headers; secrets never
committed (`.env` files are gitignored, `.env.sample` documents every variable).

## Env files

`backend/.env` and `frontend/.env` are gitignored; copy from the `.env.sample` files and
fill. Key toggles:

- `PROD_ENV=true` (BE) — adapt-to-production: secure cookies/HSTS, manifest statics,
  JSON logs, required secrets (entry point always runs migrate on boot).
- `DJANGO_USE_S3=true` (BE) — serve static + media from S3/CloudFront; presigned URLs
  until the CloudFront domain is live.
- `VITE_GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_ID` — enables Google sign-in.

## Development

```bash
# Backend (host, WSL)
cd backend && uv sync
uv run python manage.py test                      # NOT this — see below
DJANGO_SETTINGS_MODULE=core.settings_test uv run python manage.py test
uv run python manage.py seed_treks --clear

# IPython shell (rich, autoreload, persistent history, drop_treks(yes=True))
docker compose exec be python manage.py shell

# Lint
uv run ruff check .

# Frontend (in the fe container)
docker compose exec fe npm run build
```

Note: the FE dev container cannot see file changes on /mnt/d (inotify doesn't cross the
WSL mount) — `docker compose restart fe` after backend/frontend edits, or run vite on
the WSL host directly.

## Deployment notes

**Production runs on the shared "titan" VPS**, deployed from the private deploy repo
`dhimanparas20/CI-CD-template` (branch `titan`). Pushing here does **not** deploy.

| Service | URL | Container |
|---|---|---|
| FE (React app) | `https://trailhunt.in` | `trailhunt-fe` (nginx static) |
| BE (Django API + admin) | `https://api.trailhunt.in` | `trailhunt-be` (gunicorn, `PROD_ENV=true`) |
| Worker (Huey) | internal only | `trailhunt-huey` (backend image, arg `worker`) |

Postgres and Valkey are shared core services on that server. A release:

1. Bump `backend/core/version.py`, push `main`, and wait until every CI job is green.
2. Deploy with **Actions → Deploy TrailHunt → Run workflow** in this repo (a fixed-config
   caller that dispatches `3_rolling-release.yml` in the private CI/CD repo — git pull,
   build, then rolling rollout; old containers serve until the new ones are healthy). Tick
   **Only update env** to roll out env-file changes with no git pull and no build. From
   the CLI, the same thing:

```bash
gh workflow run deploy-trailhunt.yml -R dhimanparas20/trailhunt --ref main
```

3. Watch the new containers' logs for 2 minutes, then check `/uptime`, `/sitemap.xml`
   and `/ping/`.

- The **Deploy TrailHunt** caller needs `MAIN_REPO_ACTIONS_TOKEN` (repo secret: fine-grained
  PAT with Actions read/write on `dhimanparas20/CI-CD-template`) and the repo variables
  `TARGET_OWNER=dhimanparas20`, `TARGET_REPO=CI-CD-template`,
  `TARGET_WORKFLOW=3_rolling-release.yml` (ref `titan`, environment `hostinger-titan`,
  deployer `dhimanparas20` are pinned in the workflow). It only dispatches — the real
  deploy logs live in the private CI/CD repo's Actions run.

- Server env files live in the deploy folder, `envs/env_trailhunt/.env.BE` and `.env.FE`
  (not `backend/.env`). Apply changes with the deploy repo's "Update Env" workflow.
- Migrations run when the backend boots and are **not** undone by a rollback. The
  `*_encrypt_private_text` ones rewrite existing rows, so back up the database first
  when a release adds more.

### Email

Set these in `backend/.env` (Gmail needs an App Password) and restart `be` and
`huey`. Without them password reset, verification, email alerts, reminders by
email and error alerts are off; everything else works.

```bash
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
ADMIN_ALERT_EMAIL=   # comma separated, gets unhandled errors
```

### Database backups

The worker dumps Postgres every night at 02:30 IST to `backups/trailhunt/` in the media
bucket (or `BACKUP_S3_BUCKET`) and keeps the newest 5. If a CDN serves that bucket, limit
its bucket-policy `Resource` to `arn:aws:s3:::<bucket>/trailhunt/*` so dumps cannot be
fetched through it. Run one now, or restore:

```bash
docker exec <trailhunt-be container> python manage.py backup_db
pg_restore --no-owner --clean --if-exists -d <database> trailhunt-<time>-<random>.dump
```

A dump holds encrypted columns as they are: keep `DATA_ENCRYPTION_KEY` and
`EMAIL_HASH_KEY` somewhere safe outside the server, or the data cannot be read.

`compose.prod.yml` remains for running the whole stack on a single server of its own:

```bash
docker compose -f compose.prod.yml up -d --build
```

It builds both production Dockerfiles and publishes the FE (:8080) and BE (:8001) for a
host-level nginx/Caddy to proxy with TLS. `VITE_*` values are **build args**.

DNS: `trailhunt.in` A → server IP · `api.trailhunt.in` A → same server IP.

- FE prod env: `VITE_API_BASE_URL=https://api.trailhunt.in`
- BE prod env: `TRUSTED_PROXY_COUNT=1` (one Caddy/nginx in front). Left at 0, all
  visitors share one signup and login rate limit.
- BE prod env: `FRONTEND_URL=https://trailhunt.in`,
  `CORS_ALLOWED_ORIGINS=https://trailhunt.in`,
  `DJANGO_CSRF_TRUSTED_ORIGINS=https://api.trailhunt.in` (admin logins),
  `DJANGO_ALLOWED_HOSTS=api.trailhunt.in`, `PROD_ENV=true`, strong secrets,
  `REDIS_URL=redis://<box valkey>:6379/0` (queue + throttles),
  `DJANGO_USE_S3=true` (optional — local media works without it).
- Today CORS is locked to the FE origin; the admin + API are exposed via the BE host.
- Later (not yet): restrict the API network so only the FE can call non-admin endpoints.

See `AGENTS.md` for architecture, conventions and learned pitfalls.
