# TrailHunt — Backend (BE)

Django 6 + DRF API for the trek portal. Hosts create treks, participants join,
everyone's data stays encrypted where it matters. Postgres via compose, **Valkey
(Redis-compatible) for the Huey job queue + rate limiting** (still no response
caching by design), optional S3/CloudFront media.

**Admin (super admin):** `http://localhost:8001/admin/` — the platform analytics
dashboard at `/admin/analytics/` (range-filtered stats, charts, delivery
health), the **background jobs dashboard at `/admin/tasks/`** (live queue,
executing threads, notification ledger, pause/resume/inspect/cancel controls),
plus per-trek QR join codes.

## Apps

| App | What lives there |
|---|---|
| `core` | settings (`settings.py`, prod mode via `PROD_ENV`), **Valkey throttles + shared Redis client (`redis_util`)**, Fernet crypto + keyed lookup hashes, presigned media URLs, permissions, analytics + jobs admin dashboards |
| `tasks` | Huey background jobs on Valkey: web-push delivery with retries, notification sweep, pause gate, job status helpers (`get_task_status`, `stop_task`, `list_active_jobs`) |
| `users` | custom email-login `User` (encrypted email + `email_hash` lookups), `UserProfile` (bio, avatar, encrypted phone/emergency), public `ProfileLink`, `HostReview` (host + trek reviews, images, replies) |
| `treks` | `Trek` (state/dates/seats/cost/status/listed), `TrekMember` (HOST/PARTICIPANT), `JoinRequest` (pending/waitlisted/approved/rejected + notes), `TrekLink`, `Announcement`, `TrekInquiry`, and the host inbox (requests and questions waiting across all hosted trips) |
| `itinerary` | day-by-day plan + uploaded `.md`/`.pdf` files (authenticated download) |
| `checklists` | shared items with carry assignments, per-person packing items, tick completions |
| `qa` | questions + threaded replies (host answers highlighted) |
| `expenses` | equal/weights/exact splits, balances, fewest-transfer settlement, CSV export |
| `connections` | people profiles, connection requests, blocks, private chat between connections |
| `interactions` | polls (anonymous, auto-close), host↔member direct chat, emoji reactions |
| `notifications` | web-push subscriptions + preferences + **durable `Notification` ledger** (PENDING/SENT/FAILED/SKIPPED); Huey delivers with retries and a sweep recovers stuck rows |

## Everyday commands (WSL)

```bash
cd /mnt/d/0Coding/trailhunt

# Live stack
docker compose up -d --build          # be + fe + postgres
docker compose logs -f be             # /ping/ spam is filtered; failures still show

# Django (inside the BE container — entry point always runs migrate on boot)
docker compose exec be python manage.py shell          # IPython: rich, autoreload,
                                                       # persistent history, cls(),
                                                       # drop_treks(yes=True), wipe_trek(...)
docker compose exec be python manage.py seed_treks --clear
docker compose exec be python manage.py createsuperuser

# Host-side (uv)
cd backend && uv sync
DJANGO_SETTINGS_MODULE=core.settings_test uv run python manage.py test   # 610+ tests
uv run ruff check .
```

## Demo logins (after `seed_treks`)

Password: `SEED_PASSWORD` if set, otherwise the random one the command prints. Super admin `admin@trailhunt.local`, host
`paras@example.com`, participants `rahul@` / `meera@` / `arjun@example.com`.

## API in one page

- Swagger: `http://localhost:8001/api/docs/` · ReDoc: `/api/redoc/` · health: `/ping/`
- Auth: `POST /api/v1/auth/register/`, `POST /api/v1/auth/google/` (ID token),
  `POST /api/token/` + `refresh/` (JWT 15 min access, 7 day refresh, rotation + blacklist)
- Every list returns `{items, page, page_size, total, pages, next, previous}`;
  `?q=` search, `?sort=-created_at,title`, django-filter fields, `page_size` max 100.
- Errors are `{message, errors}`.
- Full endpoint table: `AGENTS.md` § Endpoints.

## Environment

Copy `.env.sample` → `.env` (gitignored). Highlights:

| Var | Meaning |
|---|---|
| `PROD_ENV` | `true` → secure cookies/HSTS, manifest statics, JSON logs, required secrets |
| `DJANGO_USE_S3` + `AWS_*` | serve static+media from S3/CloudFront; presigned URLs until the CloudFront domain is live |
| `GITHUB_TOKEN` | optional: shows test runs and outside checks on `/uptime` (fine-grained token, this repository, Actions: read-only) |
| `DATA_ENCRYPTION_KEY` / `EMAIL_HASH_KEY` | Fernet key + HMAC secret (empty in dev = derived fallback; prod refuses to start) |
| `GOOGLE_CLIENT_ID` | enables Google sign-in (same value in `frontend/.env`) |
| `POSTGRES_*` | shared with the compose postgres service |

## Security model (short version)

Emails, phones, birth dates, medical details, private messages, push keys and public link values are **encrypted at rest**
(Fernet); uniqueness/lookups go through keyed SHA-256 hashes. Passwords use Django's
salted PBKDF2. Member-facing serializers never expose other users' private data.
Review images (and any our-bucket media) are served through short-lived **signed
URLs** when S3 is on. Rate limits are counted in Valkey with
hashed identifiers. See `AGENTS.md` for the full rules.
