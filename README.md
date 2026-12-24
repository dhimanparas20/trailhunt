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

Rich-demo logins (password `TrailHunt@2026`): `paras@trailhunt.in` (hosts 3 trips),
`meera@trailhunt.in` (host + poll/DM demos), `rahul@trailhunt.in` (co-host on Spiti),
`dev@trailhunt.in` (on hold on Goa), plus kavya / sanjay / isha / arjun.

## What's inside

**Public / before login:** 3D parallax landing (night-mountain scene), browse with
search + type filter (trek → difficulty, trip → trip type) + state/budget/sort in the
URL, trip preview with Highlights / Itinerary / Packing / Reviews tabs, host profile
pages (bio, public links, past trips, participant reviews with stars + photos). SEO/AEO/
GEO baked in: JSON-LD (WebSite, Organization, FAQ), OG/Twitter cards, per-route titles,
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

**Participants:** trip workspace with live badges — overview (highlights carousel +
gallery with select-many download, announcements), itinerary, checklist (private packing
list with full CRUD — never visible to hosts; shared items with done state visible to
the crew), members, Q&A (host-only or open replies, emoji reactions), **private 1:1
chat with hosts** (reply-with-quote, Enter = newline), **polls** (anonymous, auto-close,
any member creates), expenses (log/edit/detail dialog, subset splits, settle-up with
fewest-transfer suggestions, WhatsApp-ready summary copy), review hosts. Personal
theme: light/dark + accent and background hue rings (browser-local).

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

**Production architecture (canonical): one AWS Ubuntu server hosts everything.**

| Service | URL | Runs on |
|---|---|---|
| FE (React app) | `https://trailhunt.in` | `frontend/Dockerfile` — vite build → nginx static (SPA fallback, hashed-asset caching) |
| BE (Django API + admin) | `https://api.trailhunt.in` | `backend/Dockerfile` — gunicorn, TLS-terminated, `PROD_ENV=true` |
| Worker (Huey) | internal only | same image, entrypoint arg `worker` — web-push delivery + sweeps, `REDIS_URL` → the box's valkey |
| Postgres | internal only | compose network, never exposed |

Deploy the whole stack in one command on the server:

```bash
docker compose -f compose.prod.yml up -d --build
```

`compose.prod.yml` builds both production Dockerfiles, wires postgres + media
volumes, and publishes the FE (nginx :8080) and BE (:8001) for your host-level
nginx/Caddy to proxy with TLS. `VITE_*` values are **build args** (baked into
the bundle), so pass them via env or edit the compose file per deploy.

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
