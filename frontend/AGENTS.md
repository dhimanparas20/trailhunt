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
Errors are `{message, errors}` — surface `message` in a toast, bind `errors`
to forms when relevant.

## Flow map (how the app actually works)

```
AuthContext (bootstrap): tokens in localStorage (trailhunt_access/trailhunt_refresh)
  → GET /users/me/ on load → {user, ready}
  → client.ts: Authorization header on every call; on 401 one refresh attempt,
    then clear tokens + setAuthFailureHandler(null) logs out
  → RequireAuth route gate (redirects to /login with `next`)

Browse (public): listPublicTreks({q, difficulty, status, state, min/max_cost, sort, page})
  → URL is the state (useSearchParams) — refresh/back/bookmarks restore the view
  → search input debounced 300ms before touching the URL

Join paths: /join/:code → POST /join/{code}/ → redirect to /trek/:slug
            request-to-join (listed treks) → POST /join-requests/ → host decides

Workspace: TrekWorkspace fetches GET /treks/{slug} (member-only, 404 otherwise)
  → Outlet context {trek, slug} feeds itinerary/checklist/members/qa/expenses
  → checklist PATCH /treks/{slug}/checklist/{pk}/ {checked} (optimistic via
    invalidate); expenses POST + balances refetch

Host console: /organize/:slug — join requests (WAITLISTED shows "full — free a
  seat" hint; Approve disabled while trek.is_full), decision notes, links,
  announcements, itinerary days editor, checklist editors.

Reviews: host reviews on /host/:userId (participants of that host only — the BE
  returns can_review), trek reviews on /treks/:slug (my_role === "PARTICIPANT"
  from the member detail query). Same reply endpoint for both.
```

## Coding conventions

1. **Server state = TanStack Query only.** Query keys are arrays with the slug:
   `["trek", slug]`, `["trek-reviews", slug]`. Mutations invalidate every key they
   touch — copy the pattern from ExpensesPage (expenses + balances together).
2. **No `alert()`/`confirm()` ever.** Toasts (`useToast`) + `ConfirmDialog`.
3. **Buttons/inputs come from `components/ui.tsx`** (Button with `busy`, Input
   with label/hint/error, GlassCard, Badge, StarRow, Skeleton, EmptyState,
   Pagination). Extend the kit instead of restyling singles.
4. **Glass + tokens, no raw hex.** Theme tokens live in `index.css` `@theme`
   (accent/teal, on/emerald = success ONLY, danger, warn, info, muted). Use
   classes like `bg-glass-2`, `text-ink-2`, `border-line` — never `bg-[#123456]`.
5. **URL-addressable screens** (THEME.md §3): filters/sort/page/tab in the query
   string via `useSearchParams` + `replace: true`.
6. **Terms**: host / participant / super admin — in labels, badges, empty-state
   copy. Never "organizer"/"member"/"trekker".
7. **Accessibility**: aria-label on icon-only buttons, `role="radio"` star
   pickers, visible focus rings, ≥44px touch targets, reduced-motion respected
   (handled globally in index.css).
8. **Responsive**: mobile-first classes; the trek workspace uses a fixed bottom
   nav under `md`; browse filters collapse to a 2-col grid on phones. Test at
   320px — no horizontal scroll.

## Build & dev loop

- `docker compose exec fe npm run build` — `tsc -b && vite build` must pass with
  zero errors before committing.
- **inotify does not cross the /mnt/d bind mount**: vite will not see edits made
  from Windows. `docker compose restart fe` after a batch of edits, or run vite
  directly on the WSL host (`npm run dev`) when iterating on one file.
- Bundle is ~760 KB — when it hurts, code-split the workspace route
  (`React.lazy` for `workspace/*` pages is the natural cut).

## Env

`.env` (gitignored; `.env.sample` documents): `VITE_API_BASE_URL` (default
`http://localhost:8001`), `VITE_GOOGLE_CLIENT_ID` (GIS Web client; hides the
Google button when empty), `VITE_PUBLIC_BASE_URL` (vite `base` for CDN-hosted
builds). `import.meta.env` only — never `process.env` in FE code.

## Component cheatsheet

- `Landing.tsx` exports `TrekCard` (reused by browse + host profile) and
  `CoverArt` (cover image or deterministic gradient placeholder).
- `HostProfile.tsx` owns the review-form pattern (star picker + comment + photo
  upload ≤3, anonymous toggle). Trek reviews reuse `StarRow` + a slimmer form.
- `ExpensesPage` is the reference for multi-mutation flows with dialogs
  (settle-up modal, delete confirm) and clipboard export.
- `ManageTrek.tsx` is the reference for host-only editor screens.

## Roadmap (not built yet)

Code-splitting, PWA offline checklist (service worker + cached ticks),
notifications, map view for trek locations, host follow buttons.
