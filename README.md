# TrailHunt

> **Live home:** [trailhunt.in](https://trailhunt.in) · repo: [github.com/dhimanparas20/trailhunt](https://github.com/dhimanparas20/trailhunt) *(private)*

General trekking portal — any host can post a trek, participants join via links or public
requests, pack from smart checklists, ask questions, and split expenses fairly.

**Terms (whole codebase):** the platform owner is the **super admin**, the one hosting a trek
is its **host**, and joined users are **participants**.

| Piece | Stack |
|---|---|
| BE | Django 6 + DRF + SimpleJWT (email login), Postgres, WhiteNoise / optional S3+CloudFront, no caching, DB-backed rate limiting |
| FE | React 19 + Vite + TypeScript, Tailwind v4 (dark glass, teal accent), TanStack Query, react-hook-form, react-markdown, Phosphor icons |
| Infra | Docker Compose (`be`, `fe`, `postgres`) — always via WSL docker, never Docker Desktop |

```
trailhunt/
├── backend/        # Django API + admin (uv, own Dockerfile, .env)
├── frontend/        # React SPA (own .env)
└── compose.yml      # be + fe + postgres
```

## Quickstart (WSL)

```bash
cd /mnt/d/0Coding/trailhunt
docker compose up -d --build
docker compose exec be python manage.py seed_treks --clear   # demo data
```

- FE: http://localhost:3000
- BE API: http://localhost:8001 (`/ping/`, Swagger at `/api/docs/`)
- Django admin (super admin): http://localhost:8001/admin/ — includes the platform
  analytics dashboard at **/admin/analytics/** (users, treks by status, signups chart,
  pending join requests) and per-trek QR join codes.

Demo logins (password `trailhunt123`): `admin@trailhunt.local` (super admin),
`paras@example.com` (host), `rahul@example.com` / `meera@example.com` (participants),
`dev@example.com` (pending join request).

## What's inside

**Public / before login:** landing with live trek cards (cover image or generated
mountain placeholder), browse with search + filters + sort in the URL, trek preview,
host profile pages (bio, public links — insta/YouTube/website/phone/WhatsApp, past
treks, participant reviews with stars + photos).

**Joining:** share a join code/QR (auto-join, capacity capped) or request publicly —
hosts approve/reject **with a note**; full treks auto-waitlist and hosts approve when a
seat frees.

**Hosts:** create/edit treks (dates, difficulty, seats, cost, cover, listed toggle),
itinerary builder (markdown days + .md/.pdf plan files), shared items with carry
assignments, personal packing lists (default-for-all or per participant), links hub
(WhatsApp/Drive/maps), announcements, join-request management, expenses moderation,
CSV export, host profile links + review replies.

**Participants:** trek workspace (overview, itinerary, my checklist with progress ring,
members, Q&A, expenses), tick personal items, log expenses (equal/weights/exact splits),
settle up with fewest-transfer suggestions, WhatsApp-ready summary copy, review hosts.

**Super admin:** Django admin for everything, analytics dashboard, QR join codes,
drf-api-logger with masked bodies, import/export (CSV/XLSX) on users/treks/expenses.

**Security:** emails/phones/emergency contacts **encrypted at rest** (Fernet) with keyed
HMAC lookup columns; passwords hashed (Django PBKDF2); JWT 15 min access + 7 day refresh
with rotation + DB blacklist; review photos on S3 served via **short-lived signed URLs**
(when S3 enabled); rate limiting stored in Postgres; security headers; secrets never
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
- BE prod env: `FRONTEND_URL=https://trailhunt.in`,
  `CORS_ALLOWED_ORIGINS=https://trailhunt.in`,
  `DJANGO_CSRF_TRUSTED_ORIGINS=https://api.trailhunt.in` (admin logins),
  `DJANGO_ALLOWED_HOSTS=api.trailhunt.in`, `PROD_ENV=true`, strong secrets,
  `DJANGO_USE_S3=true` (optional — local media works without it).
- Today CORS is locked to the FE origin; the admin + API are exposed via the BE host.
- Later (not yet): restrict the API network so only the FE can call non-admin endpoints.

See `AGENTS.md` for architecture, conventions and learned pitfalls.
