# TrailHunt — Frontend (FE)

React 19 + Vite + TypeScript SPA — the trekker-facing app: browse, join, pack,
split, review. Neumorphic surfaces, floating glass chrome and one blaze-orange
accent, in light and dark; fully responsive (floating dock on phones).

Runs against the BE at `http://localhost:8001` (`VITE_API_BASE_URL`).

## Pages

| Route | What it is |
|---|---|
| `/` | Landing: dawn/night ridge hero with search, live upcoming trips, how it runs, interactive samples, CTA |
| `/treks` | Browse — search (debounced, also matches host names), difficulty/status/**state (all India)**/**budget** filters, sort; everything lives in the URL |
| `/treks/:slug` | Public trek preview — details, host card, request-to-join, **trek reviews** (stars, host replies) |
| `/host/:userId` | Public host profile — bio, public links (insta/YouTube/website/phone…), hosted treks, host reviews with photos |
| `/login`, `/register` | Email+password (strength meter) and Google sign-in (hidden unless `VITE_GOOGLE_CLIENT_ID` is set) |
| `/join/:code` | One-click join via a shared code |
| `/dashboard` | My treks — host cards show open-request badges; upcoming/past tabs |
| `/trek/:slug/…` | Participant workspace — overview, itinerary (markdown days + plan files), my checklist (progress ring), members, Q&A, expenses (balances, settle-up, CSV) |
| `/organize` | Hosting — tabs for your trips, join requests and unanswered questions across all active trips (`?tab=`) |
| `/organize/new`, `/organize/:slug(/edit)` | Host console — trek form (state select, seats, listed toggle), join requests (approve/reject with notes, waitlist aware), links, announcements, itinerary + checklist editors, delete |
| `/people/:userId`, `/connections` | Profiles, friend requests, friends, private chat, activity |
| `/uptime` | Public status page: parts, history, version, CI results |
| `/profile` | Display identity, safety fields (encrypted at rest), public host links manager |

## Theme

Tailwind v4 CSS-first tokens in `src/index.css` (`@theme`). Neumorphic `surface` /
`well` for things in the page, `glass` for things floating above it, one
blaze-orange accent (emerald stays reserved for success), Bricolage Grotesque
headings, Figtree body and JetBrains Mono codes. `prefers-reduced-motion` is
respected and focus rings are visible everywhere. The only image asset is
`public/contours.svg`, the tiling topographic background; ridgelines are SVG paths.

## Commands (WSL)

```bash
# Dev (compose)
docker compose up -d fe            # vite on :3000 (hot reload does NOT cross the
                                   # /mnt/d bind mount → restart fe after edits)
docker compose exec fe npm run build   # tsc -b && vite build
docker compose restart fe          # picks up file edits from Windows
```

## Env

Copy `.env.sample` → `.env`:

| Var | Meaning |
|---|---|
| `VITE_API_BASE_URL` | BE origin (default `http://localhost:8001`) |
| `VITE_GOOGLE_CLIENT_ID` | Google Identity Services Web client ID (hides the button when empty) |
| `VITE_PUBLIC_BASE_URL` | CDN base when serving the built SPA from S3/CloudFront (vite `base`) |

## Structure

```
src/
├── api/            # client.ts (JWT + single-flight refresh), auth.ts (treks+users),
│                   # content.ts (itinerary/checklists/qa/expenses), host.ts, reviews.ts
├── auth/           # AuthContext (bootstrap from stored tokens)
├── components/     # ui.tsx (Button/Input/GlassCard/Badge/StarRow/Confirm/Pagination),
│                   # Toast, layout (top nav + shell), Markdown renderer,
│                   # HostInbox + JoinRequestCard (Hosting), InstallPrompt (phones)
├── lib/format.ts   # dates, INR money, category labels
├── lib/install.ts  # when a phone can install the app, and how
└── pages/          # one file per route; workspace/ + organize/ subfolders
```

Conventions: TanStack Query for all server state (invalidations after mutations),
`react-hook-form`-style controlled inputs, toasts instead of alerts, skeletons on
load, empty states, every list view state in the query string. Terms everywhere:
**host**, **participant**, **super admin**. Deep dive + rules: `AGENTS.md`.
