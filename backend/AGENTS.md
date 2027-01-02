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
├── throttling.py    # RedisThrottle: fixed-window counters in Valkey, hashed keys
├── redis_util.py    # Shared Redis client (validated URL, lazy, decode_responses)
├── exceptions.py    # {message, errors} envelope for every DRF error
├── pagination.py   # {items, page, page_size, total, pages, next, previous}
├── filters.py      # SafeOrderingFilter (sort=) + SafeSearchFilter (q=)
├── permissions.py   # IsTrekMember / IsTrekOrganizer→IsTrekHost (slug from URL)
├── params.py        # parse_bool/int/text: strict reads of request.data (400, not 500)
├── parsers.py       # JSONObjectParser: JSON bodies must be objects
├── s3_urls.py       # sign_media_url: read-time presigned URLs (in60z §3.0.1)
├── analytics.py    # /admin/analytics/ dashboard (stat groups, charts, ?days=)
├── jobs.py          # /admin/tasks/ Huey dashboard (queue, controls, ledger)
├── uptime.py        # GET /uptime/: status checks, history, GitHub results
├── version.py       # the app version + image build time
├── images.py        # re-encodes every uploaded image (no metadata, random name)
├── files.py         # deletes a stored file when its row goes or gets another file
├── storage.py       # S3 media storage: content type from the extension only
├── login_guard.py   # failed-login limits per account and address (API + /admin/)
├── maintenance.py   # nightly pruning: API log, tokens, sessions, old rows
├── checks.py        # boot warning when a once-published secret is in use
├── encrypt_columns.py  # migration helper: encrypt existing rows
├── logging_filters.py  # drops successful /ping/ access lines
└── gunicorn.conf.py    # prod config (also wires the ping filter)

tasks/               # Huey background jobs (in60z tasks/ pattern, plain package)
├── huey_app.py      # shared RedisExpireHuey instance (results expire after a day) (REDIS_URL; django.setup() safe)
├── notifications_tasks.py # send_notification (retries) + 5-min sweep (requeue/prune)
├── controls.py      # admin pause gate (Redis flag; stops NEW jobs, drains rest)
├── executing.py     # in-flight job tracker (Redis hash + pre/post hooks)
└── tasks.py         # consumer entry + get_task_status / stop_task / list_active_jobs

users/  # User(email, encrypted) + UserProfile + ProfileLink + HostReview(+images)
treks/  # Trek(kind: TREK|TRIP, trip_type, cost_includes) + TrekMember(HOST/PARTICIPANT/HELD)
         # + JoinRequest(waitlist!, share_health_info) + TrekLink + Announcement + TripHighlight
         # + TrekInquiry (question before joining); host_inbox.py = what waits for a host, all trips
itinerary/  # ItineraryDay + ItineraryFile (md/pdf, authenticated download)
checklists/ # GeneralItem(assigned) + PersonalItem(for-all/member/private) + ItemCompletion
qa/     # Question(reply_policy: MEMBERS|HOSTS_ONLY) + Reply (host answers auto-flagged)
expenses/ # Expense(notes) + ExpenseShare + Settlement + services.py (balances, simplify, update)
interactions/ # Poll(anonymous, closes_at) + PollOption/PollVote + DirectMessage(reply_to) + Reaction(6 emojis)
connections/   # Connection(one row per pair, PENDING/ACCEPTED/REJECTED) + Block + ChatMessage; services.py = rules
notifications/ # PushSubscription + Notification(durable PENDING/SENT/FAILED/SKIPPED ledger)
                # + NotificationPreference + VapidKey; services: notify() persists rows → Huey
```

## Endpoint map (all under `/api/v1/`)

| Route | Auth | Notes |
|---|---|---|
| `POST /auth/register/` | anon | user + JWT pair; email uniqueness via hash column |
| `POST /auth/password/reset/`, `…/reset/confirm/` | anon | `{email}` mails a code; `{email, code, new_password, new_password_confirm}` sets it and signs out every session; 503 without mail |
| `POST /users/me/email/verify/send/`, `…/verify/` | JWT | mail myself a code / `{code}`; `users/me` carries `email_verified`, `email_available` |
| `POST /auth/google/` | anon | verifies Google ID token (fail-closed, email_verified required) |
| `POST /api/token/`, `/refresh/`, `/verify/` | anon | SimpleJWT, rotation + blacklist |
| `POST /auth/logout/` | anon | `{refresh, push_endpoint?}` → 204; blacklists that refresh token and stops alerts to that browser |
| `GET /me/host-inbox/` | JWT | `{requests, requests_total, questions, questions_total}`, oldest first (waitlisted last), at most 50 each: open join requests and unanswered questions of every active trip the caller hosts (`treks/host_inbox.py`, also counted as `hosting` in `/connections/summary/`) |
| `GET/PATCH /users/me/`, `POST /users/me/password/` | JWT | own profile (avatar multipart); a password change signs out other sessions |
| `GET/POST/DELETE /users/me/links/` | JWT | public host links (values encrypted at rest) |
| `PUT /users/me/socials/` | JWT | `{INSTAGRAM: "handle or link", …}`: one link per site, blank removes, omitted kinds untouched; links must be on the site's own domain (`clean_social`) |
| `GET /hosts/<id>/` | anon | host profile: bio, links, stats, hosted treks, reviews, can_review |
| `POST /hosts/<id>/reviews/` | JWT | participants only, stars + comment + ≤3 images |
| `GET/POST /treks/<slug>/reviews/` | anon/JWT | trek reviews (POST = participants only) |
| `POST /reviews/<id>/reply/` | JWT | reviewed host (or trek's host) replies once |
| `GET /sitemap.xml` (site root, not `/api/v1`) | anon | static pages, listed trips and their hosts on `FRONTEND_URL` (`treks/sitemap.py`); prod FE nginx proxies it |
| `GET /treks/public/popular/` | anon | open upcoming treks ranked by unique visits + 3x search opens over 7 days (`treks/popularity.py`; detail takes `?via=search`) |
| `GET /treks/public/` + `/<slug>/` | anon | listed non-draft; filters: difficulty, status, state, min_cost, max_cost; `q` also matches host display_name |
| `POST /treks/` | JWT | creator becomes HOST (response = detail serializer) |
| `GET /treks/`, `GET/PATCH/DELETE /treks/{slug}/` | JWT | host list; retrieve = members only; edit = host (saves only the sent fields); delete = creator, 400 while CONFIRMED or while any balance is open |
| `POST /join/<code>/` `{share_health_info?, share_personal_info?}` | JWT | auto-join, capacity- and requirement-checked, idempotent |
| `GET /join-requirements/?code=` or `?trek=` | JWT | what the host requires + my `missing` profile fields (`treks/requirements.py`) |
| `POST /join-requests/` | JWT | listed treks by `trek`; WAITLISTED automatically when full. `code` instead of `trek` lets a removed member ask on a private trek |
| `GET /treks/{slug}/join-requests/` + `POST .../{pk}/decide/` | host | approve/reject + optional note; open requests listed first; `personal` only while open or approved |
| `GET /treks/{slug}/members/` + `DELETE /{user_id}/` | member/host | display identity only; LEFT rows only for hosts with `?include_left=true`; `POST /leave/` works for everyone but the creator and frees the gear they carried |
| `POST /treks/{slug}/members/{user_pk}/promote\|demote\|hold\|activate/` | host (demote = creator) | HELD members lose workspace access until reactivated |
| `GET /treks/{slug}/summary/` | member | badge counters: unread_messages, open_polls, newest_poll_at, (hosts) pending_requests |
| `GET /treks/{slug}/highlights/{id}/download/`, `GET /treks/public/{slug}/highlights/{id}/download/` | member / anon while `show_highlights` | attachment stream; the CDN has no CORS, so the SPA cannot save from `image_url` |
| CRUD `/treks/{slug}/highlights/` (≤7, 50MB each) | member read / host write | public display follows trek `show_highlights` |
| CRUD `/treks/{slug}/polls/` + `POST .../{pk}/vote\|close\|reopen/` | member (create: hosts only when `allow_member_polls` is off) | anonymous polls hide voters; public page shows totals only, while `show_polls`; `closes_at` auto-closes; close/reopen/delete = creator or hosts |
| GET/POST `/treks/{slug}/chat/` + `/chat/{user_pk}/` | member | host↔member threads only; GET marks read; POST accepts `reply_to` |
| POST `/treks/{slug}/react/` | member | toggles emoji on `reply` or `message` targets |
| CRUD `/treks/{slug}/links/` `/announcements/` | member read / host write | |
| CRUD `/treks/{slug}/itinerary/days|files/` + `/files/{pk}/content|download/` | member read / host write | md content as JSON; files stream with auth |
| GET `/treks/{slug}/checklist/` (+`?group_by=category`) + `PATCH /{item_pk}/` | member | my ticks + assigned shared items |
| GET `/treks/{slug}/checklist/progress/` | host | per-member packed/total on applies-to-all templates |
| CRUD `/treks/{slug}/general-items/` (assignee may toggle `done`) | read member / write host | |
| CRUD `/treks/{slug}/personal-items/` | member read/create own **private** items; hosts manage templates | members' private items are invisible to hosts (a host sees only their own) |
| GET/POST `/treks/{slug}/questions/` + `/questions/{pk}/replies/` | member | host replies auto `is_answer`; `reply_policy=HOSTS_ONLY` blocks member replies; hosts toggle `is_hidden`/`is_answer` but cannot edit others' text |
| GET/POST `/treks/{slug}/expenses/` + `PATCH /{pk}/` (payer or host) + DELETE (host) · `/settlements/` (`from_user` optional: a host or the person paid may record it, also for people who left; delete = creator or host) | member | equal/weights/exact; PATCH only (no PUT), re-splits when the split changes |
| GET `/treks/{slug}/expenses/balances/` · `/stats/` · `/export/` (host) | member/host | balances + fewest-transfers; by member/category/date; CSV |
| `GET /people/<id>/` | JWT | profile + my connection state; 404 unless `connections.services.can_view`; phone/WhatsApp/email links only for connections or hosts |
| `POST/DELETE /people/<id>/connect/` | JWT | ask (accepts if they already asked) / withdraw or disconnect; 30-day wait after a decline |
| `POST /people/<id>/respond/` `{accept}`, `POST/DELETE /people/<id>/block/` | JWT | receiver answers; a block hides both people from each other |
| `GET /connections/` (`?q=`), `/requests/?box=received\|sent\|declined`, `/suggestions/`, `/blocked/`, `/summary/` | JWT | the hub; summary = badge counts, plus `hosting` (what waits on the trips I host) |
| `GET /connections/chats/`, `GET/POST /connections/chats/<id>/`, `DELETE …/<id>/<msg>/` | JWT | private chat; reading marks as read; history stays readable after a disconnect, not after a block |
| GET/POST `/notifications/` | JWT | in-app Activity (no chats, no muted events) / mark all read |
| GET `/notifications/public-key/` | anon | VAPID key for `pushManager.subscribe` (generated on first ask) |
| GET/PATCH `/notifications/settings/` | JWT | push (`master`, `events`) and email (`email_master`, `email_events`) maps; PATCH: top-level keys are push, `email: {…}` is email |
| POST/DELETE `/notifications/subscriptions/` | JWT | register/unregister a browser push subscription; endpoint must be a browser push service (`PUSH_SERVICE_HOSTS`); newest 10 per person |

**Background jobs (Huey + Valkey, compose `huey` service):** every
`notify()` call persists one `Notification` row (PENDING) per recipient,
then enqueues `tasks.notifications_tasks.send_notification` by row id.
Delivery is best-effort with capped in-task retries (3 attempts, 60/120s
delays → FAILED); a 5-minute periodic sweep re-enqueues stale PENDING and
FAILED rows (up to 5 attempts total) and prunes delivered rows after 90
days. The super admin dashboard at **/admin/tasks/** shows the queue
(executing/pending/scheduled), the durable ledger, store health, and has
pause/resume/flush/sweep/inspect/cancel controls (pause = a Redis gate that
stops new jobs; running work drains). Throttles now live in Valkey too
(`core.throttling` RedisThrottle classes, fail-open).

## Rules you must keep

1. **Never filter/order/unique on `EncryptedTextField` columns.** Lookups go through
   `email_hash` (users) or full scans via Python (rare, small sets). Encryption keys:
   empty in DEBUG → deterministic dev fallback; `PROD_ENV`/DEBUG=false → refuse to start.
2. **Pagination is mandatory on every list** (envelope from `core.pagination`).
   The two hand-rolled exceptions (host profile reviews, trek reviews) cap at 20
   and hand-build the envelope — keep them capped. The host inbox is a third: two
   lists in one answer, capped at 50 with their real totals.
3. **Filter/sort/search = whitelists only** (`filters.py`, `filterset_class`,
   `search_fields`, `ordering_fields`). Never pass user strings into querysets.
4. **Throttles**: default anon/user classes from settings; scoped via
   `throttle_scope` (register 10/h, auth 30/min, join 10/h, join_check 60/h,
   connect 30/h, chat 60/min, write 30/min, code_send 10/h, code_check 30/h).
   A scope budgets **writes only**; use `core.throttling.SCOPED_THROTTLES` so
   reads keep the default limits. On `@api_view` functions set the scope on
   the class (`my_view.cls.throttle_scope = "write"`) — setting it on the
   request does nothing. `TRUSTED_PROXY_COUNT` must match the real proxy
   count in production, or all anonymous users share one IP's budget.
   The store is Valkey (`REDIS_URL`, keys hash the identifier — no PII) and
   **fails open** on store errors; tests use `core.test_helpers.FakeRedis`.
5. **Capacity flows** live in `treks/services.py` — join code (idempotent,
   capacity-checked), request (auto-WAITLIST when full, optional
   `share_health_info` consent), decide (host note, seats enforced). Views
   never inline this logic. Seat changes run under a row lock on the trek
   (`_lock_trek`); call `notify()` after the atomic block, not inside it.
   Rejoining revives a LEFT row; HELD members cannot rejoin by code.
5b. **Member lifecycle**: hosts manage participants via promote/demote/hold/
   activate; `IsTrekMember` excludes HELD rows so held members lose access.
   CONFIRMED treks refuse deletion (serializer-level error) until unconfirmed.
   **Hand-rolled membership gates must match**: any view that checks
   membership by hand (checklists `_require_member`, expenses balances/stats,
   interactions `_member`) reuses `core.permissions._is_member` or excludes
   `HELD`+`LEFT` — a plain `.filter(user=…).exists()` lets departed/held
   members back into the workspace (regression-tested per app).
   HELD keeps the seat, LEFT frees it. Crew notifications go to
   `treks.models.active_users()`. The trek detail endpoint still answers
   HELD/LEFT members, with workspace data blanked (the FE needs `my_role`).
   Leaving or removal withdraws health-info consent.
   Every new way out of a trip (leave, reject, withdraw) must end consent.
   Trips stop accepting people after their last day (`Trek.has_ended`);
   `services.complete_ended_trips()` sets COMPLETED two days later.
5c. **Never public**: private packing items and items addressed to one member.
   DMs are visible to their two parties only — that covers quotes
   (`reply_to`), reactions and previews (use `DirectMessage.visible_body`).
6. **Money**: Decimal everywhere; equal and weighted splits allot leftover cents
   by largest remainder (`_allocate`) and store the result in `exact_amount`,
   so `share_amount()` is authoritative and nets sum to zero. Equal splits
   skip LEFT members. PATCH re-splits only when amount, type or shares
   change, and a corrected equal split stays with its original people. Balances include removed members who are still in the ledger.
7. **Annotations with multiple reverse joins need `distinct=True`** on every
   `Count(...)` — otherwise counts multiply across the joined rows. For trek
   cards use `treks.models.with_card_stats()`, and never on a queryset
   filtered through `members__…` (the count shrinks to the matched rows).
   Host lists add `with_workspace_stats()` (role and section counts as
   subqueries). Reactions come from the `reactions` GenericRelation: prefetch
   it in every list. `interactions/test_batching.py` and
   `treks/test_lifecycle.py` pin the query counts.
7b. **Uploads** (`treks/uploads.py`): the first bytes of videos and plan files
   are checked, not only the extension. Views that take files use
   `UploadThrottleMixin` (multipart = `upload` scope). Plan files get random
   stored names (`itinerary.models.random_path`) with the real name in
   `original_name`; never put a plan file URL in a response.
7c. **Sessions** (`users/tokens.py`): end them with `revoke_sessions(user)`. It
   blacklists refresh tokens and also refuses older access tokens.
7d. **Files**: `core/files.py` deletes files through model signals. After a
   queryset `update()` of a file column call `delete_unused({old_name})`.
7e. **Logs** hold ids, never names, trip titles, addresses or file keys. New
   request fields with private text go into `DRF_API_LOGGER_EXCLUDE_KEYS`.
8. **Migrations**: run `makemigrations` on the host after model edits; the BE
   container entry point applies them on every boot (idempotent). Old containers keep
   writing during a release, so a new required column needs a `db_default`.
9. **Read-time presign**: review images etc. store plain file names; serve URLs
   only via `core.s3_urls.sign_media_url` (django-storages does the presigning
   when `DJANGO_USE_S3=true`; local dev falls back to plain media URLs).
10. **Docs**: endpoint table, env vars, pitfalls — update this file + `.env.sample`
    in the same change that introduces them.

## Env contract

`backend/.env` only (gitignored); `.env.sample` documents every key. Compose
injects `env_file` + container overrides (`POSTGRES_HOST=postgres`,
`DJANGO_STATIC_ROOT=/tmp/staticfiles` because drvfs rejects chmod,
`IPYTHONDIR=/workspace/.ipython`, `REDIS_URL=redis://valkey:6379/0`).
Production points `REDIS_URL` at the box's existing valkey. `PROD_ENV=true`
hardens: required secrets, secure cookies/HSTS, manifest statics, JSON logs.
`DJANGO_USE_S3=true` switches static+media to S3 (`AWS_S3_CUSTOM_DOMAIN`
without scheme once CloudFront is live).

Email, alerts and reminders: see `../AGENTS.md` and `.env.sample`
(`EMAIL_*`, `ADMIN_ALERT_EMAIL`, `TRIP_REMINDER_DAYS`).

## Testing

`DJANGO_SETTINGS_MODULE=core.settings_test uv run python manage.py test`
(610+ tests). `settings_test` sets explicit Fernet/HMAC keys (Django's runner
forces DEBUG=false), SQLite `:memory:`, throttles off, `WEBPUSH_DISABLE=True`
(notify is a no-op; task/delivery paths are unit-tested directly in
`notifications/tests.py` with a mocked `pywebpush`). Test factories live in
`core/test_helpers.py` (`make_user`, `APITestBase.add_member`, `FakeRedis`
for the throttle/queue store). When you add behavior, extend the app's
`tests.py` in the same change — mirror the existing style
(force_authenticate, not raw JWT).

## Pitfalls (learned, verified)

See `../AGENTS.md` § Learned pitfalls — Fernet wants the *encoded* key, Django 6.1
`CheckConstraint(condition=)`, import-export MRO, DRF filter backend import path,
drvfs chmod, ports 5433/8001, LazyDocker shell, inotify across the bind mount,
`--settings` vs `DJANGO_SETTINGS_MODULE`, nested router path shadowing, and the
admin-dashboard URL namespace rule (`{% url 'admin:admin-tasks' %}`, never bare).

## Roadmap (not built yet)

OpenAPI schema hygiene: ~21 `@api_view` endpoints and the nested viewsets
lack `@extend_schema`/`queryset = Model.objects.none()` hints, so each
`/api/schema/` render logs drf-spectacular fallback warnings and those
routes stay out of the Swagger docs. Network-restricted API (only the FE
calls non-admin endpoints), map-based search, follow hosts.
