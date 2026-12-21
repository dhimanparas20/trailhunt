/** Landing: a mountain-themed hero + live upcoming trips + how it works. */

import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Backpack,
  CalendarDots,
  Chats,
  Compass,
  CurrencyInr,
  FlagBanner,
  MapPin,
  Mountains,
  Users,
} from "@phosphor-icons/react";

import * as api from "../api/auth";
import { formatDateRange, formatMoney } from "../lib/format";
import {
  Badge,
  Button,
  EmptyState,
  GlassCard,
  SectionTitle,
  Skeleton,
  STATUS_TONES,
  Avatar,
} from "../components/ui";
import { AnonymousHint } from "../components/layout";

/* ------------------------------- Trek card -------------------------------- */

/** Deterministic gradient pair per trek (placeholder covers). */
const PLACEHOLDER_GRADIENTS = [
  ["rgb(13 148 136 / 0.35)", "rgb(7 9 14 / 0.9)"],
  ["rgb(56 189 248 / 0.25)", "rgb(7 9 14 / 0.9)"],
  ["rgb(52 211 153 / 0.28)", "rgb(7 9 14 / 0.92)"],
  ["rgb(45 212 191 / 0.30)", "rgb(10 20 26 / 0.92)"],
  ["rgb(129 140 248 / 0.22)", "rgb(7 9 14 / 0.9)"],
  ["rgb(251 191 36 / 0.18)", "rgb(7 9 14 / 0.92)"],
];

function CoverArt({ trek, height = "h-40" }: { trek: api.TrekPublic; height?: string }) {
  const gradient = PLACEHOLDER_GRADIENTS[trek.slug.length % PLACEHOLDER_GRADIENTS.length];
  if (trek.cover_image_url) {
    return (
      <div className={`relative ${height} w-full overflow-hidden`}>
        <img
          src={trek.cover_image_url}
          alt=""
          loading="lazy"
          className="size-full object-cover"
        />
        <div className="absolute inset-0 bg-linear-to-t from-[rgb(7_9_14/0.75)] via-transparent to-transparent" />
      </div>
    );
  }
  return (
    <div
      aria-hidden="true"
      className={`relative ${height} w-full overflow-hidden`}
      style={{ background: `linear-gradient(160deg, ${gradient[0]}, ${gradient[1]})` }}
    >
      <svg viewBox="0 0 200 80" preserveAspectRatio="none" className="absolute inset-0 size-full opacity-60">
        <path d="M0 80 L28 44 L46 58 L72 20 L96 54 L122 30 L146 60 L170 38 L200 80 Z" fill="rgb(7 9 14 / 0.55)" />
        <path d="M0 80 L40 60 L78 72 L112 48 L150 70 L200 55 L200 80 Z" fill="rgb(7 9 14 / 0.9)" />
      </svg>
      {trek.kind === "TREK" ? (
        <span className="absolute bottom-3 left-3 flex items-center gap-1.5 rounded-full border border-line bg-[rgb(7_9_14/0.5)] px-2.5 py-1 text-[10px] font-semibold tracking-wide text-ink-2 uppercase">
          <Mountains size={12} /> {trek.difficulty}
        </span>
      ) : trek.trip_type ? (
        <span className="absolute bottom-3 left-3 rounded-full border border-line bg-[rgb(7_9_14/0.5)] px-2.5 py-1 text-[10px] font-semibold tracking-wide text-ink-2 uppercase">
          {trek.trip_type}
        </span>
      ) : null}
    </div>
  );
}

export function TrekCard({ trek }: { trek: api.TrekPublic }) {
  return (
    <Link to={`/treks/${trek.slug}`} className="group block">
      <GlassCard padded={false} className="press h-full overflow-hidden group-hover:border-line-strong">
        <CoverArt trek={trek} />
        <div className="flex flex-col gap-3 p-5">
          <div>
            <h3 className="truncate text-lg font-bold tracking-tight text-ink">{trek.title}</h3>
            <p className="mt-1 flex items-center gap-1.5 text-sm text-ink-2">
              <MapPin size={14} className="text-muted" />
              <span className="truncate">{trek.location || "Location TBD"}</span>
            </p>
          </div>
          <p className="line-clamp-2 text-sm text-ink-2">{trek.description || "No description yet."}</p>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={trek.kind === "TREK" ? "muted" : "info"}>{trek.kind === "TREK" ? "Trek" : "Trip"}</Badge>
            <Badge tone={STATUS_TONES[trek.status] ?? "muted"}>{trek.status}</Badge>
            {trek.cost_estimate ? <Badge tone="accent">{formatMoney(trek.cost_estimate, trek.currency)} / person</Badge> : null}
            {trek.avg_rating ? (
              <Badge tone="warn">
                ★ {trek.avg_rating} ({trek.review_count})
              </Badge>
            ) : null}
            {trek.spots_left !== null && trek.spots_left > 0 ? (
              <Badge tone="info">{trek.spots_left} spots</Badge>
            ) : null}
          </div>
          <div className="flex items-center justify-between border-t border-line/60 pt-3 text-xs text-muted">
            <span className="flex items-center gap-1.5">
              <CalendarDots size={14} /> {formatDateRange(trek.start_date, trek.end_date)}
            </span>
            <Link
              to={`/host/${trek.host_id}`}
              onClick={(event) => event.stopPropagation()}
              className="flex items-center gap-1.5 hover:text-ink"
            >
              <Avatar name={trek.host_name} url={trek.host_avatar} size={20} />
              <span className="max-w-24 truncate">{trek.host_name}</span>
            </Link>
          </div>
        </div>
      </GlassCard>
    </Link>
  );
}

/* --------------------------------- Hero ----------------------------------- */

function Hero({ trekCount }: { trekCount: number }) {
  return (
    <section className="rise relative overflow-hidden rounded-3xl border border-line">
      {/* Night sky gradient */}
      <div
        aria-hidden="true"
        className="absolute inset-0"
        style={{
          background:
            "linear-gradient(180deg, rgb(7 9 14) 0%, rgb(10 20 26) 38%, rgb(13 42 46) 68%, rgb(7 9 14) 100%)",
        }}
      />

      {/* Stars */}
      <div aria-hidden="true" className="absolute inset-0">
        {[
          [8, 18], [16, 9], [24, 22], [31, 6], [41, 15], [52, 10], [63, 19], [71, 7],
          [78, 16], [86, 11], [93, 21], [12, 30], [48, 27], [68, 29], [88, 31], [27, 13],
          [58, 18], [35, 28], [75, 24], [96, 8],
        ].map(([left, top], index) => (
          <span
            key={index}
            className="absolute rounded-full bg-white/70"
            style={{
              left: `${left}%`,
              top: `${top}%`,
              width: index % 4 === 0 ? 2.5 : 1.5,
              height: index % 4 === 0 ? 2.5 : 1.5,
              opacity: 0.25 + (index % 5) * 0.13,
            }}
          />
        ))}
      </div>

      {/* Moon */}
      <div
        aria-hidden="true"
        className="absolute right-[12%] top-[12%] size-16 rounded-full sm:size-20"
        style={{
          background: "radial-gradient(circle at 35% 35%, #eef7f5, #b9e6df 55%, #7fc9c0)",
          boxShadow: "0 0 60px 20px rgb(45 212 191 / 0.25)",
        }}
      />

      {/* Far ridge */}
      <svg
        aria-hidden="true"
        viewBox="0 0 800 260"
        preserveAspectRatio="none"
        className="pointer-events-none absolute inset-x-0 bottom-0 h-[46%] w-full"
      >
        <path
          d="M0 260 L70 180 L130 210 L210 120 L280 200 L350 90 L420 190 L500 130 L560 200 L650 100 L720 190 L800 150 L800 260 Z"
          fill="rgb(13 148 136 / 0.22)"
        />
        {/* Snow caps on the far ridge */}
        <path d="M210 120 L224 138 L218 142 L196 134 Z" fill="rgb(238 241 247 / 0.28)" />
        <path d="M350 90 L366 112 L357 117 L330 108 Z" fill="rgb(238 241 247 / 0.32)" />
        <path d="M650 100 L664 120 L655 124 L634 116 Z" fill="rgb(238 241 247 / 0.25)" />
      </svg>

      {/* Near ridge (dark, solid) */}
      <svg
        aria-hidden="true"
        viewBox="0 0 800 200"
        preserveAspectRatio="none"
        className="pointer-events-none absolute inset-x-0 bottom-0 h-[30%] w-full"
      >
        <path
          d="M0 200 L90 140 L170 170 L250 110 L330 180 L420 130 L500 185 L580 145 L660 180 L740 150 L800 200 L800 200 Z"
          fill="rgb(7 9 14 / 0.92)"
        />
      </svg>

      <div className="relative px-6 pt-16 pb-32 text-center sm:px-12 sm:pt-24 sm:pb-40">
        <p className="text-xs font-semibold tracking-[0.22em] text-accent uppercase">
          <span className="inline-flex items-center gap-2">
            <Mountains size={14} weight="fill" /> TrailHunt
          </span>
        </p>
        <h1 className="mx-auto mt-4 max-w-2xl text-[clamp(2.2rem,6.5vw,3.9rem)] leading-[1.06] font-bold tracking-tight text-ink">
          The hunt starts
          <br />
          <span className="bg-linear-to-r from-accent via-info to-accent bg-clip-text text-transparent">
            long before the trail.
          </span>
        </h1>
        <p className="mx-auto mt-5 max-w-xl text-[15px] leading-relaxed text-ink-2">
          Hosts drop the plan, the packing list, the crew links — participants catch it, pack
          from it, and come back with expenses already split. Hunt your next trail, or leave
          one for the next crew.
        </p>
        <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
          <Link to="/treks">
            <Button variant="primary">
              Hunt a trip <ArrowRight size={16} />
            </Button>
          </Link>
          <AnonymousHint />
        </div>

        <p className="mt-10 text-xs tracking-wide text-muted">
          {trekCount > 0
            ? `${trekCount} ${trekCount === 1 ? "trip" : "trips"} listed right now — public ones here, more behind join links.`
            : "No trips listed yet — be the first to organize one."}
        </p>
      </div>
    </section>
  );
}

/* ------------------------------ How it works ------------------------------- */

const STEPS = [
  {
    icon: <Mountains size={22} />,
    title: "Create the trip",
    note: "Title, dates, meeting point, cost estimate. You become the organizer instantly.",
  },
  {
    icon: <Users size={22} />,
    title: "Share one link",
    note: "Drop it in WhatsApp — friends join with one tap (spots capped), others can request.",
  },
  {
    icon: <FlagBanner size={22} />,
    title: "Pack smart",
    note: "Shared gear with carry assignments, personal lists per participant, progress you can watch.",
  },
  {
    icon: <CurrencyInr size={22} />,
    title: "Split fairly",
    note: "Log spends on the trail; balances, fewest-transfers settlement and CSV exports included.",
  },
];

/* -------------------------------- Landing ---------------------------------- */

export function Landing() {
  const { data, isLoading } = useQuery({
    queryKey: ["public-treks", "featured"],
    queryFn: () => api.listPublicTreks({ sort: "start_date", page: 1 }),
  });

  const featured = data?.items.slice(0, 6) ?? [];

  return (
    <div className="flex flex-col gap-14">
      <Hero trekCount={data?.total ?? 0} />

      <section>
        <SectionTitle icon={<Compass size={22} />}>
          <span className="flex w-full items-center justify-between gap-3">
            Upcoming trips
            <Link to="/treks" className="text-sm font-semibold text-accent hover:underline">
              View all
            </Link>
          </span>
        </SectionTitle>

        {isLoading ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[0, 1, 2].map((key) => (
              <Skeleton key={key} className="h-56" />
            ))}
          </div>
        ) : featured.length === 0 ? (
          <EmptyState
            icon={<Compass size={28} />}
            title="No listed trips yet"
            note="Organizers are still drafting their plans. Check back soon — or start your own trip."
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {featured.map((trek) => (
              <TrekCard key={trek.slug} trek={trek} />
            ))}
          </div>
        )}
      </section>

      <section>
        <SectionTitle>
          <span className="text-xl">How a trip runs here</span>
        </SectionTitle>
        <div className="grid gap-4 sm:grid-cols-2">
          {STEPS.map((step, index) => (
            <GlassCard key={step.title} className="flex items-start gap-4">
              <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-accent/15 text-accent">
                {step.icon}
              </span>
              <div className="min-w-0">
                <p className="flex items-center gap-2.5 font-bold text-ink">
                  <span className="tabular text-xs text-muted">0{index + 1}</span>
                  {step.title}
                </p>
                <p className="mt-1 text-sm leading-relaxed text-ink-2">{step.note}</p>
              </div>
            </GlassCard>
          ))}
        </div>
      </section>

      <section>
        <div className="grid gap-4 sm:grid-cols-3">
          {[
            {
              icon: <Backpack size={22} />,
              title: "Packing made obvious",
              note: "Personal lists per participant, shared gear with carry assignments, and live progress everyone can see.",
            },
            {
              icon: <Chats size={22} />,
              title: "Questions, answered",
              note: "Ask anything on the trip page; organizer answers get highlighted so the whole crew sees them.",
            },
            {
              icon: <CalendarDots size={22} />,
              title: "A plan that reads well",
              note: "Day-by-day itineraries with altitude, distance and stays — plus markdown or PDF plans rendered inline.",
            },
          ].map((card) => (
            <GlassCard key={card.title}>
              <span className="text-accent">{card.icon}</span>
              <h3 className="mt-3 font-bold text-ink">{card.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-ink-2">{card.note}</p>
            </GlassCard>
          ))}
        </div>
      </section>

      <section className="relative overflow-hidden rounded-3xl border border-line px-6 py-12 text-center sm:px-12">
        <div
          aria-hidden="true"
          className="absolute inset-0"
          style={{
            background:
              "radial-gradient(700px 300px at 20% 0%, rgb(13 148 136 / 0.18), transparent 65%), radial-gradient(600px 260px at 85% 100%, rgb(56 189 248 / 0.10), transparent 60%)",
          }}
        />
        <div className="relative">
          <h2 className="text-2xl font-bold tracking-tight text-ink sm:text-3xl">
            Got a route in mind?
          </h2>
          <p className="mx-auto mt-2 max-w-md text-[15px] text-ink-2">
            Spin up the page, share the link in the group, and let the trip assemble itself.
          </p>
          <Link to="/register" className="mt-6 inline-block">
            <Button variant="primary">
              Start organizing <ArrowRight size={16} />
            </Button>
          </Link>
        </div>
      </section>
    </div>
  );
}
