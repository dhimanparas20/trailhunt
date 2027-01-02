# AGENTS.md — frontend (React SPA)

> Full-depth guide for any LLM/agent working in `frontend/`. House rulebook:
> the automation-folder `THEME.md` (tokens, glass UI, URL-addressable screens,
> responsive checklist) — its *language* applies, translated to React/Tailwind.
> Repo-wide terms + pitfalls: `../AGENTS.md`. **Standing order:** update this file
> in the same session when a pattern changes.

## The one rule about the backend

The FE is a dumb client to the Django API (`../backend`, see its AGENTS.md
endpoint table). Types in `src/api/*.ts` mirror the BE serializers exactly —
when the BE changes a response shape, update the type in the same change.
List endpoints always return the envelope `{items, page, page_size, total,
pages, next, previous}`; read `data.items`, never `data` directly.
A list is either paged on screen (`Pagination`) or fetched whole with
`allPages()` (pickers, packing lists, settlements). Never show page 1 as if it
were everything, and take counts from `total` or the summary, not `items.length`.
Errors are `{message, errors}` — surface `message` in a toast, bind `errors`
to forms when relevant.

## Flow map (how the app actually works)

```
AuthContext (bootstrap): tokens in localStorage (trailhunt_access/trailhunt_refresh)
  → GET /users/me/ on load → {user, ready}
  → client.ts: Authorization header on every call; on 401 one refresh attempt,
    held under a browser lock because tabs share the tokens and a refresh token
    works once. Tokens another tab replaced are used, never wiped. A 200 that is
    not JSON (Wi-Fi login page) counts as no connection
  → logout() calls POST /auth/logout/ (best effort, keepalive; also drops this
    browser's push subscription) and wipes the offline copy. A session that ends
    by itself uses expireOffline() instead: unsent ticks wait for the same person
  → a `storage` listener follows sign-outs and account switches in other tabs
  → RequireAuth route gate (redirects to /login with `next`)

Browse (public): listPublicTreks({q, difficulty, status, states[], kind, trip_type,
  min/max_cost, sort, page}) — states is a multi-select (checkbox panel),
  sent as repeated ?state=… params; "Other" trip type is host-form only.
  → URL is the state (useSearchParams) — refresh/back/bookmarks restore the view
  → search input debounced 300ms before touching the URL

Account email: /forgot-password (email, then code + new password) and
/verify-email; `VerifyEmailBanner` in the Shell nudges when `email_available`
and not `email_verified`. Profile → Notifications has a push and an email
toggle on every row.

Join paths: /join/:code → POST /join/{code}/ → redirect to /trek/:slug
            request-to-join (listed treks) → POST /join-requests/ → host decides
            everyone but the creator leaves via POST /treks/{slug}/members/leave/ (reason is
            host-only; UI: Leave button in the preview "You're in" card and
            MembersPage → ConfirmDialog)

Dashboard: /dashboard?view=trips (default) | ?view=requests (the old
  MyRequests page, now embedded; /requests 301s client-side to the tab).
  Navbar links: Browse trips · My trips · Hosting.

Workspace: TrekWorkspace fetches GET /treks/{slug} (member-only, 404 otherwise)
  → Outlet context {trek, slug} feeds itinerary/checklist/members/qa/chat/polls/expenses
  → tab badges poll GET /treks/{slug}/summary/ every 30s (unread_messages,
    open_polls; polls badge clears via localStorage "seen" marker on the tab)
  → checklist PATCH /treks/{slug}/checklist/{pk}/ {checked} (optimistic via
    invalidate); expenses POST/PATCH + balances/stats refetch
  → chat: host↔member threads only; Enter inserts a newline, the Send button
    or Ctrl/Cmd+Enter sends; reply_to quotes the parent; reactions via POST /react/

Hosting: /organize?tab=trips (default) | requests | questions. The last two come
  from GET /me/host-inbox/ (every active trip, answered in place; HostInbox.tsx).
  The count on "Hosting" in both menus is `hosting` of `useConnectionSummary`.
  Anything that answers one calls `useRefreshHosting()`. Trip join requests live
  here; Connections → "Friend requests" is only for people. Both lists show three
  cards, then "Show all". The API sends the oldest 50 and the real totals.

Host console: /organize/:slug?tab=… — join requests (WAITLISTED shows "full —
  free a seat" hint; request cards show the fitness/medical sharing consent
  flag), decision notes, links, announcements, highlights editor (≤7 images,
  50MB each, public toggle), itinerary days editor, checklist editors (inline
  edit), Danger tab (confirmed treks refuse deletion until unconfirmed).

Personalization: lib/theme.ts — theme (system/light/dark) + hue picks
  (trailhunt-accent, trailhunt-bg in localStorage) applied as inline CSS custom
  properties; ColorRing (components/ColorRing.tsx) is the ring picker used
  twice in Profile → Appearance. applyTheme() re-paints hue picks.

SEO/AEO/GEO: robots.txt / llms.txt in public/; sitemap.xml is rendered by the
  API (nginx in the Dockerfile proxies it through the public `VITE_API_BASE_URL`,
  never a container name: those differ per server, so it is absent on the vite dev server).
  Every public page calls `setDocumentMeta()` (lib/seo.ts): title, description,
  canonical, robots and JSON-LD (`jsonLd`); pages with nothing to find pass `noindex`.
  index.html answers every address, so it must never hold a canonical or og:url.
  Its JSON-LD names the organization, the site and the app (`WebApplication`); add a
  feature to `featureList`, lib/faq.ts and public/llms.txt when people would search for it.
  Signed-in pages such as Hosting stay blocked in robots.txt and out of the sitemap.
  The home page description is in index.html and Landing.tsx: keep them the same.
  Common questions live only in lib/faq.ts (home page, its FAQ data, and the
  `<noscript>` copy that vite.config.ts writes).
  Bing, AI assistants and link previews do not run the app: nginx sends them to
  backend/treks/share.py for /treks and /treks/<slug>. A public fact added to
  those pages belongs there too, and only what a signed-out visitor sees.
  og-image.png is generated deterministically: node scripts/make-og.mjs.

People: every name in a crew, chat or join request opens /people/:userId
(PersonProfile). /connections?tab=friends|requests|activity (default: chats;
`requests` is labelled "Friend requests") is
the hub behind the one icon in the top bar; its badge is `useConnectionSummary`
in layout.tsx. /connections/chat/:userId uses `<Shell focus>`: full height, no
footer, dock or feedback button. "Friends" is the tab, "connect" the verb.

Reviews: host reviews on /host/:userId (participants of that host only — the BE
  returns can_review), trek reviews on /treks/:slug (my_role === "PARTICIPANT"
  from the member detail query). Same reply endpoint for both.
```

## Coding conventions

1. **Server state = TanStack Query only.** Query keys are arrays with the slug:
   `["trek", slug]`, `["trek-reviews", slug]`. Mutations invalidate every key they
   touch — copy the pattern from ExpensesPage (expenses + balances together).
2. **No `alert()`/`confirm()` ever.** Toasts (`useToast`) + `ConfirmDialog`.
   Every modal is the shared `Dialog` (ui.tsx): it owns the portal, focus trap,
   Escape (top one only), scroll lock and `.scrim`. Never hand-build another.
   A failed query renders `LoadError` with a retry, never `null` or an empty
   state; say "not found" only for a 403/404.
3. **Buttons/inputs come from `components/ui.tsx`** (Button with `busy`, Input
   with label/hint/error, GlassCard, Badge, StarRow, Skeleton, EmptyState,
   Pagination). Extend the kit instead of restyling singles.
4. **Two materials, tokens only, no raw hex.** Neumorphic (`surface`, `well`,
   `neu-xs`, `neu-raised`, `neu-inset`) for anything that sits IN the page:
   cards, inputs, buttons. Glass (`glass`, and `glass-photo` over images) only
   for things that FLOAT: nav, dock, chips on photos. Never put backdrop blur
   on repeated cards (slow on phones). Tokens live in `index.css` `@theme`
   (accent = blaze orange, on/emerald = success ONLY, danger, warn, info).
5. **URL-addressable screens** (THEME.md §3): filters/sort/page/tab in the query
   string via `useSearchParams` + `replace: true`.
6. **Terms**: host / participant / super admin — in labels, badges, empty-state
   copy. Never "organizer"/"member"/"trekker".
7. **Accessibility**: aria-label on icon-only buttons, `role="radio"` star
   pickers, visible focus rings, ≥44px touch targets, reduced-motion respected
   (handled globally in index.css).
8. **Responsive**: mobile-first classes; under `md` the Shell shows a
   floating dock; the workspace passes `dock={false}` and renders its own
   scrollable 8-section dock. On phones browse filters fold behind a Filters button.
   Tabs use `.tab-rail` + `.tab-key` (active via `aria-current="page"` or
   `aria-pressed`) and scroll instead of hiding labels. To hide a `Button`, use `max-sm:hidden`: plain `hidden` loses to
   its own `inline-flex`. Test at 320px — no horizontal scroll.

## Build & dev loop

- `docker compose exec fe npm run build` — `tsc -b && vite build` must pass with
  zero errors before committing.
- **inotify does not cross the /mnt/d bind mount**: vite will not see edits made
  from Windows. `docker compose restart fe` after a batch of edits, or run vite
  directly on the WSL host (`npm run dev`) when iterating on one file.
- E2E (Playwright, in-container): `docker compose exec fe sh -c "apk add socat
  chromium && (socat TCP-LISTEN:8001,fork,bind=127.0.0.1 TCP:be:8000 &) &&
  npx playwright test"` — specs resolve slugs at runtime (seed runs regenerate
  them). Alpine needs the apk chromium + the socat bridge for 127.0.0.1:8001.
- Unit tests: `docker compose exec fe npm test` (Vitest + Testing Library,
  `src/**/*.test.ts(x)`, shared fakes in `src/test/`). CI runs them.

## Code splitting

Every page is its own chunk: add routes with `lazyNamed` (lib/lazy.ts), never a
static page import in `App.tsx`. It reloads once when a chunk is gone after a
deploy. Loading and failure states come from `PageBoundary` (inside `Shell` and
around the workspace outlet). Leaflet and react-markdown load only where used.

## Offline and installed app

- `public/sw.js` caches only our own files and fonts, never API responses. The
  build writes the file list into its `BUILD` line (`precacheList` in
  vite.config.ts); on the dev server it caches nothing, so test offline against
  the production image. It registers in production builds only.
- Trip data for offline use lives in `lib/offline.ts` (localStorage), owned by
  one user id and wiped on logout, sign-in and session end. A query that must
  work offline goes in `lib/tripQueries.ts`; anything new saved there must be
  trip content, never auth, chat or health data.
- Files under `/assets/` are hashed: a new version copies unchanged ones from the
  old cache. Chunks matching `ON_DEMAND` (map, QR code) are cached on first use, not
  at install. The itinerary needs Markdown offline, so keep that one precached.
- Offline ticks queue in the same store and sync from `components/Offline.tsx`.
- An offline start sets `offlineSession`: only the trip overview, checklist and
  itinerary render; other signed-in pages say they need a connection.

## Install popup

`components/InstallPrompt.tsx` + `lib/install.ts`, mounted once in `App.tsx`. Phones and
tablets only; never in the installed app or on `/admin`.

| Where | What shows | When closed |
|---|---|---|
| Android | Install button, opens the browser's own box | back on the next visit (`sessionStorage`) |
| iPhone, iPad | Share → Add to Home Screen steps | back after a week (`localStorage`) |
| Inside Instagram, Facebook… | Android: "Open in Chrome" link; iOS: how to open the browser | same as above |

- **Android waits for `beforeinstallprompt`.** Chrome sends it over https (or localhost),
  after one tap and 30 s on the site, and not once the app is installed. Never show the
  popup earlier: its button would have nothing to open. Browsers without the event
  (Firefox) get no popup.
- `listenForInstall()` runs in `main.tsx` before the first render so the event is not
  missed. An offer works once, and `prompt()` must be called from a tap.
- iOS has no install API and never tells that the app is installed, hence the week.
- The popup waits while somebody is typing or another dialog is open.

To test: `npm run build && npx vite preview --port 4173`, open `http://localhost:4173` in a
normal window (not Incognito), pick a phone in the device toolbar (F12, Ctrl+Shift+M),
reload, tap once and wait up to 30 s. Use a new tab to see it again. For a real Android
phone use USB port forwarding (`chrome://inspect/#devices`), so it is `localhost` there too.

## Env

`.env` (gitignored; `.env.sample` documents): `VITE_API_BASE_URL` (default
`http://localhost:8001`), `VITE_GOOGLE_CLIENT_ID` (GIS Web client; hides the
Google button when empty), `VITE_PUBLIC_BASE_URL` (vite `base` for CDN-hosted
builds). `import.meta.env` only — never `process.env` in FE code.

## Component cheatsheet

- `components/people.tsx`: `GenderTag`, `PersonAvatar` (gender ring, crown for
  hosts), `ConnectButton` (the only connect control: Connect, Requested,
  Accept/Decline, Message; it asks for a missing birth date itself).
  After any connection change call `useRefreshConnections()`.
- `components/JoinDetails.tsx`: what a host requires before joining (agreement
  boxes + only the empty profile fields). Shared by the request dialog and
  /join/:code; the API's `missing` list decides what is asked. /join/:code also has the
  "you were removed, ask to rejoin" and "women/men only" screens.
- `components/HostInbox.tsx`: `HostRequests`, `HostQuestions`, `useHostInbox()` (one shared
  query) and `useRefreshHosting()`. `components/JoinRequestCard.tsx` is the only card for an
  open join request, used there and in a trip's Requests tab; `showTrip` names the trip.
- `CountBubble` (layout.tsx): the round count on menu items and tabs; draws nothing for 0.
- `GenderPolicyBadge` (people.tsx) marks women-only and men-only trips.
- `GenderCounts` (in people.tsx) goes next to every participant total and on
  trip cards; `gender_counts` comes with every trek payload.
- `components/EmojiPicker.tsx`: the chat emoji panel, a curated list with no dependency.
- `glass` (dock, top bar, banner, toasts) is ~98% solid via `--glass-float`: some
  phones skip `backdrop-filter`, so never rely on blur alone to hide text behind.
- `components/SocialLinks.tsx`: `LINK_META` + `SocialLinks`, the one place that
  turns a stored handle or link into an href.

- `TrekCard.tsx` holds `TrekCard` (landing, browse, host profile) and
  `TrekCover` (photo or drawn ridgeline placeholder). `HeroScene.tsx` is the
  layered landing scene (paths in `lib/ridges.ts`); `LandingDemos.tsx` holds
  the interactive samples (local state, example data only). The host
  name inside TrekCard is a **span[role=link]**, not a `<Link>` — an `<a>`
  nested inside the card's outer `<a>` is invalid HTML (React DOM error);
  keep it that way for any future card content.
- The landing hero is **theme-adaptive** via the `--hero-*` CSS variables in
  `index.css` (`:root` = night scene, `[data-theme=light]` = soft day scene).
  Hero elements read the vars inline — never hardcode scene colors again.
- `PopularTrips.tsx` is the landing "Hot this week" podium (hidden while nothing
  ranks). Search results must pass `fromSearch` to `TrekCard`: it sends
  `?via=search`, which the ranking weighs 3x.
- Plan files and the expenses CSV need a signed-in request: use `downloadFile(path, name)`
  (lib/download.ts), never a plain link to the API.
- `TrekForm` loads its own fresh copy and PATCHes only changed fields (`lib/tripForm.ts`),
  so two hosts editing at once do not undo each other.
- `formatMoney` hides paise only when they are zero; never round a balance for display.
- Chips on repeated cards use `photo-chip`; `glass-photo` blurs, so only on single photos.
- Save trip media with `DownloadDialog.tsx`, never `<a download href={image_url}>`:
  the CDN has no CORS, so that opens a tab. Phones save through the share sheet.
- `TrekMapCard.tsx` renders a read-only Leaflet mini-map from
  `Trek.map_location` ("lat,lng"); shown in the trek preview sidebar when a
  pin exists. `MapLocationPicker.tsx` is the host-side editor.
- `HostProfile.tsx` owns the review-form pattern (star picker + comment + photo
  upload ≤3, anonymous toggle). Trek reviews reuse `StarRow` + a slimmer form.
- `ExpensesPage` is the reference for multi-mutation flows with dialogs
  (settle-up modal, delete confirm) and clipboard export.
- `ManageTrek.tsx` is the reference for host-only editor screens.
- The trek preview sidebar (Links / Where / Hosted by / join-or-You're-in)
  renders **only on the Overview tab** — other tabs take the full width.
  Existing members see a "You're in" card (never a join box); the logout
  confirm in TopNav is portaled to `document.body` (the header's
  backdrop-filter would otherwise clip fixed dialogs).
- `Uptime.tsx` is the public status page (`/uptime`, noindex, linked from the
  footer). `__BUILT_AT__` comes from `vite.config.ts`.

## Roadmap (not built yet)

Map view for trek locations, host follow buttons.
