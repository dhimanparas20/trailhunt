# AGENTS.md — backend (Django API)

> Full-depth guide for any LLM/agent working in `backend/`. House rulebooks:
> `../AGENTS.md` (repo-wide), plus the automation-folder `BACKEND.md` conventions
> (env discipline, validation-before-write, whitelists, rate limits, docs updates).
> **Standing order:** after meaningful changes ask — *would a future agent be wrong
> without knowing this?* — and update this file in the same session.

## Terms (never mix)

super admin = platform owner (Django superuser). **host** = trek creator
(`TrekMember.Role.HOST` = `"HOST"`). **participant** = joined user
(`"PARTICIPANT"`). UI copy, API values, docs — all three names.

## Architecture map

```
core/                # NOT a plain settings folder — it is an installed app
├── settings.py      # env-driven; PROD_ENV + DJANGO_USE_S3 + STORAGES switches
├── settings_test.py # SQLite :memory:, explicit test keys, throttles off
├── crypto.py        # Fernet encrypt/decrypt + lookup_hash (HMAC, purpose-bound)
├── fields.py        # EncryptedTextField (plaintext in Python, ciphertext in DB)
├── throttling.py    # DbThrottle: Postgres fixed-window counters, hashed keys
├── exceptions.py    # {message, errors} envelope for every DRF error
├── pagination.py   # {items, page, page_size, total, pages, next, previous}
├── filters.py      # SafeOrderingFilter (sort=) + SafeSearchFilter (q=)
├── permissions.py   # IsTrekMember / IsTrekOrganizer→IsTrekHost (slug from URL)
├── s3_urls.py      # sign_media_url: read-time presigned URLs (in60z §3.0.1)
├── analytics.py    # /admin/analytics/ dashboard (stats + signup chart)
├── logging_filters.py  # drops successful /ping/ access lines
└── gunicorn.conf.py    # prod config (also wires the ping filter)

users/  # User(email, encrypted) + UserProfile + ProfileLink + HostReview(+images)
treks/  # Trek(kind: TREK|TRIP, trip_type, cost_includes) + TrekMember(HOST/PARTICIPANT/HELD)
         # + JoinRequest(waitlist!, share_health_info) + TrekLink + Announcement + TripHighlight
itinerary/  # ItineraryDay + ItineraryFile (md/pdf, authenticated download)
checklists/ # GeneralItem(assigned) + PersonalItem(for-all/member/private) + ItemCompletion
qa/     # Question(reply_policy: MEMBERS|HOSTS_ONLY) + Reply (host answers auto-flagged)
expenses/ # Expense(notes) + ExpenseShare + Settlement + services.py (balances, simplify, update)
interactions/ # Poll(anonymous, closes_at) + PollOption/PollVote + DirectMessage(reply_to) + Reaction(6 emojis)
```

## Endpoint map (all under `/api/v1/`)

| Route | Auth | Notes |
|---|---|---|
| `POST /auth/register/` | anon | user + JWT pair; email uniqueness via hash column |
| `POST /auth/google/` | anon | verifies Google ID token (fail-closed, email_verified required) |
| `POST /api/token/`, `/refresh/`, `/verify/` | anon | SimpleJWT, rotation + blacklist |
| `GET/PATCH /users/me/`, `POST /users/me/password/` | JWT | own profile (avatar multipart) |
| `GET/POST/DELETE /users/me/links/` | JWT | public host links (values encrypted at rest) |
| `GET /hosts/<id>/` | anon | host profile: bio, links, stats, hosted treks, reviews, can_review |
| `POST /hosts/<id>/reviews/` | JWT | participants only, stars + comment + ≤3 images |
| `GET/POST /treks/<slug>/reviews/` | anon/JWT | trek reviews (POST = participants only) |
| `POST /reviews/<id>/reply/` | JWT | reviewed host (or trek's host) replies once |
| `GET /treks/public/` + `/<slug>/` | anon | listed non-draft; filters: difficulty, status, state, min_cost, max_cost; `q` also matches host display_name |
| `POST /treks/` | JWT | creator becomes HOST (response = detail serializer) |
| `GET /treks/`, `GET/PATCH/DELETE /treks/{slug}/` | JWT | host list; retrieve = members only; edit = host; delete = creator |
| `POST /join/<code>/` | JWT | auto-join, capacity-checked, idempotent |
| `POST /join-requests/` | JWT | listed treks; WAITLISTED automatically when full |
| `GET /treks/{slug}/join-requests/` + `POST .../{pk}/decide/` | host | approve/reject + optional note |
| `GET /treks/{slug}/members/` + `DELETE /{user_id}/` | member/host | display identity only |
| `POST /treks/{slug}/members/{user_pk}/promote\|demote\|hold\|activate/` | host (demote = creator) | HELD members lose workspace access until reactivated |
| `GET /treks/{slug}/summary/` | member | badge counters: unread_messages, open_polls, newest_poll_at, (hosts) pending_requests |
| CRUD `/treks/{slug}/highlights/` (≤7, 50MB each) | member read / host write | public display follows trek `show_highlights` |
| CRUD `/treks/{slug}/polls/` + `POST .../{pk}/vote\|close\|reopen/` | member | anonymous polls hide voters; `closes_at` auto-closes; close/reopen/delete = creator or hosts |
| GET/POST `/treks/{slug}/chat/` + `/chat/{user_pk}/` | member | host↔member threads only; GET marks read; POST accepts `reply_to` |
| POST `/treks/{slug}/react/` | member | toggles emoji on `reply` or `message` targets |
| CRUD `/treks/{slug}/links/` `/announcements/` | member read / host write | |
| CRUD `/treks/{slug}/itinerary/days|files/` + `/files/{pk}/content|download/` | member read / host write | md content as JSON; files stream with auth |
| GET `/treks/{slug}/checklist/` (+`?group_by=category`) + `PATCH /{item_pk}/` | member | my ticks + assigned shared items |
| GET `/treks/{slug}/checklist/progress/` | host | per-member packed/total on applies-to-all templates |
| CRUD `/treks/{slug}/general-items/` (assignee may toggle `done`) | read member / write host | |
| CRUD `/treks/{slug}/personal-items/` | member read/create own **private** items; hosts manage templates | private items are invisible to hosts (queryset excludes them) |
| GET/POST `/treks/{slug}/questions/` + `/questions/{pk}/replies/` | member | host replies auto `is_answer`; `reply_policy=HOSTS_ONLY` blocks member replies |
| GET/POST `/treks/{slug}/expenses/` + `PATCH /{pk}/` (payer or host) + DELETE (host) · `/settlements/` (delete = creator or host) | member | equal/weights/exact; PATCH rebuilds shares |
| GET `/treks/{slug}/expenses/balances/` · `/stats/` · `/export/` (host) | member/host | balances + fewest-transfers; by member/category/date; CSV |

## Rules you must keep

1. **Never filter/order/unique on `EncryptedTextField` columns.** Lookups go through
   `email_hash` (users) or full scans via Python (rare, small sets). Encryption keys:
   empty in DEBUG → deterministic dev fallback; `PROD_ENV`/DEBUG=false → refuse to start.
2. **Pagination is mandatory on every list** (envelope from `core.pagination`).
   The two hand-rolled exceptions (host profile reviews, trek reviews) cap at 20
   and hand-build the envelope — keep them capped.
3. **Filter/sort/search = whitelists only** (`filters.py`, `filterset_class`,
   `search_fields`, `ordering_fields`). Never pass user strings into querysets.
4. **Throttles**: default anon/user classes from settings; scoped via
   `throttle_scope` (register 10/h, auth 30/min, join 10/h, write 30/min).
   The store is Postgres `RateLimitCounter`; keys hash the identifier (no PII).
5. **Capacity flows** live in `treks/services.py` — join code (idempotent,
   capacity-checked), request (auto-WAITLIST when full, optional
   `share_health_info` consent), decide (host note, seats enforced). Views
   never inline this logic.
5b. **Member lifecycle**: hosts manage participants via promote/demote/hold/
   activate; `IsTrekMember` excludes HELD rows so held members lose access.
   CONFIRMED treks refuse deletion (serializer-level error) until unconfirmed.
6. **Money**: Decimal everywhere; equal splits floor the per-head share and hand
   remainder cents to the first members; the computed share is stored in
   `exact_amount` so `share_amount()` is authoritative.
7. **Annotations with multiple reverse joins need `distinct=True`** on every
   `Count(...)` — otherwise counts multiply across the joined rows.
8. **Migrations**: run `makemigrations` on the host after model edits; the BE
   container entry point applies them on every boot (idempotent).
9. **Read-time presign**: review images etc. store plain file names; serve URLs
   only via `core.s3_urls.sign_media_url` (django-storages does the presigning
   when `DJANGO_USE_S3=true`; local dev falls back to plain media URLs).
10. **Docs**: endpoint table, env vars, pitfalls — update this file + `.env.sample`
    in the same change that introduces them.

## Env contract

`backend/.env` only (gitignored); `.env.sample` documents every key. Compose
injects `env_file` + container overrides (`POSTGRES_HOST=postgres`,
`DJANGO_STATIC_ROOT=/tmp/staticfiles` because drvfs rejects chmod,
`IPYTHONDIR=/workspace/.ipython`). `PROD_ENV=true` hardens: required secrets,
secure cookies/HSTS, manifest statics, JSON logs. `DJANGO_USE_S3=true` switches
static+media to S3 (`AWS_S3_CUSTOM_DOMAIN` without scheme once CloudFront is live).

## Testing

`DJANGO_SETTINGS_MODULE=core.settings_test uv run python manage.py test`
(73 tests). `settings_test` sets explicit Fernet/HMAC keys (Django's runner forces
DEBUG=false), SQLite `:memory:`, throttles off. Test factories live in
`core/test_helpers.py` (`make_user`, `APITestBase.add_member`).
When you add behavior, extend the app's `tests.py` in the same change — mirror
the existing style (force_authenticate, not raw JWT).

## Pitfalls (learned, verified)

See `../AGENTS.md` § Learned pitfalls — Fernet wants the *encoded* key, Django 6.1
`CheckConstraint(condition=)`, import-export MRO, DRF filter backend import path,
drvfs chmod, ports 5433/8001, LazyDocker shell, inotify across the bind mount,
`--settings` vs `DJANGO_SETTINGS_MODULE`, nested router path shadowing.

## Roadmap (not built yet)

Network-restricted API (only the FE calls non-admin endpoints), email verification
+ password reset, notifications (announcements → email), PWA offline checklist data,
map-based search, follow hosts.
