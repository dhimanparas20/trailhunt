/** Landing: a 3D parallax hero + live upcoming trips (tilt cards) + how it works. */

import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent, MouseEvent as ReactMouseEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  Backpack,
  BellSimpleRinging,
  CalendarDots,
  Chats,
  ChartBar,
  Compass,
  CurrencyInr,
  FlagBanner,
  MapPin,
  MapTrifold,
  Mountains,
  SealCheck,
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
import { NotificationPrompt } from "../components/NotificationPrompt";

import { setDocumentMeta } from "../lib/seo";

/* ------------------------------- Trek card -------------------------------- */

/** Deterministic gradient pair per trek (placeholder covers). */
const PLACEHOLDER_GRADIENTS = [
  ["rgb(122 162 247 / 0.28)", "rgb(5 6 9 / 0.9)"],
  ["rgb(148 163 184 / 0.22)", "rgb(5 6 9 / 0.9)"],
  ["rgb(226 232 240 / 0.18)", "rgb(5 6 9 / 0.92)"],
  ["rgb(122 162 247 / 0.20)", "rgb(9 10 16 / 0.92)"],
  ["rgb(94 234 212 / 0.14)", "rgb(5 6 9 / 0.9)"],
  ["rgb(244 114 182 / 0.12)", "rgb(5 6 9 / 0.92)"],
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
          className="size-full object-cover transition-transform duration-500 ease-[cubic-bezier(0.2,0.8,0.2,1)] group-hover:scale-[1.04]"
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
  const navigate = useNavigate();
  // The host name is a span[role=link], NOT a <Link>: react-router renders
  // anchors, and an <a> inside the card's outer <a> is invalid HTML (React
  // DOM nesting error). Keyboard support keeps it accessible.
  const goHost = () => navigate(`/host/${trek.host_id}`);
  const hostLinkProps = {
    role: "link" as const,
    tabIndex: 0,
    onClick: (event: ReactMouseEvent) => {
      event.preventDefault();
      event.stopPropagation();
      goHost();
    },
    onKeyDown: (event: ReactKeyboardEvent) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        event.stopPropagation();
        goHost();
      }
    },
    "aria-label": `Host profile: ${trek.host_name}`,
  };
  return (
    <Link to={`/treks/${trek.slug}`} className="group block">
      <GlassCard padded={false} className="press hover-lift h-full overflow-hidden group-hover:border-line-strong">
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
            <span {...hostLinkProps} className="flex cursor-pointer items-center gap-1.5 hover:text-ink">
              <Avatar name={trek.host_name} url={trek.host_avatar} size={20} />
              <span className="max-w-24 truncate">{trek.host_name}</span>
            </span>
          </div>
        </div>
      </GlassCard>
    </Link>
  );
}

/* --------------------------------- Hero ----------------------------------- */

/** Pointer-parallax state for the 3D scene (disabled on touch). */
function usePointerParallax() {
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  useEffect(() => {
    if (window.matchMedia("(pointer: coarse)").matches) return;
    let frame = 0;
    const handler = (event: PointerEvent) => {
      if (frame) return;
      frame = window.requestAnimationFrame(() => {
        const x = (event.clientX / window.innerWidth - 0.5) * 2;
        const y = (event.clientY / window.innerHeight - 0.5) * 2;
        setOffset({ x, y });
        frame = 0;
      });
    };
    window.addEventListener("pointermove", handler);
    return () => {
      window.removeEventListener("pointermove", handler);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, []);
  return offset;
}

function Hero({ trekCount }: { trekCount: number }) {
  const { x, y } = usePointerParallax();
  const layer = (depth: number) => ({
    transform: `translate3d(${x * depth}px, ${y * depth * 0.6}px, 0)`,
  });

  return (
    <section
      className="rise relative overflow-hidden rounded-3xl border border-line"
      style={{ perspective: "900px" }}
    >
      {/* Sky gradient — night scene in dark theme, soft day scene in light */}
      <div
        aria-hidden="true"
        className="absolute inset-0"
        style={{ background: "var(--hero-sky)" }}
      />

      {/* Faint moonlit glows, drifting slowly */}
      <div aria-hidden="true" className="th-scene-layer absolute inset-0" style={layer(6)}>
        <div
          className="absolute -top-32 left-[8%] h-80 w-[42rem] rounded-full opacity-16 blur-3xl"
          style={{
            background: "radial-gradient(closest-side, rgb(122 162 247 / 0.5), transparent)",
            animation: "th-aurora 16s ease-in-out infinite",
          }}
        />
        <div
          className="absolute -top-20 right-[4%] h-72 w-[36rem] rounded-full opacity-12 blur-3xl"
          style={{
            background: "radial-gradient(closest-side, rgb(148 163 184 / 0.4), transparent)",
            animation: "th-aurora 21s ease-in-out infinite reverse",
          }}
        />
      </div>

      {/* Stars, twinkling (hidden in the light day scene) */}
      <div aria-hidden="true" className="th-scene-layer absolute inset-0" style={{ ...layer(10), opacity: "var(--hero-star-opacity)" }}>
        {[
          [8, 18], [16, 9], [24, 22], [31, 6], [41, 15], [52, 10], [63, 19], [71, 7],
          [78, 16], [86, 11], [93, 21], [12, 30], [48, 27], [68, 29], [88, 31], [27, 13],
          [58, 18], [35, 28], [75, 24], [96, 8],
        ].map(([left, top], index) => (
          <span
            key={index}
            className="absolute rounded-full bg-white/80"
            style={{
              left: `${left}%`,
              top: `${top}%`,
              width: index % 4 === 0 ? 2.5 : 1.5,
              height: index % 4 === 0 ? 2.5 : 1.5,
              animation: `th-twinkle ${2.4 + (index % 5) * 0.8}s ease-in-out ${index * 0.17}s infinite`,
            }}
          />
        ))}
      </div>

      {/* Moon with a soft halo */}
      <div
        aria-hidden="true"
        className="th-scene-layer absolute right-[10%] top-[10%] size-16 sm:size-20"
        style={{ ...layer(18), animation: "th-float 9s ease-in-out infinite" }}
      >
        <div
          className="size-full rounded-full"
          style={{
            background: "var(--hero-moon)",
            boxShadow: "var(--hero-moon-halo)",
          }}
        />
      </div>

      {/* The trail: a glowing route that draws itself to a destination pin */}
      <svg
        aria-hidden="true"
        viewBox="0 0 800 240"
        preserveAspectRatio="none"
        className="pointer-events-none absolute inset-x-0 bottom-[18%] h-[36%] w-full"
      >
        <path
          d="M-20 210 C 140 190, 180 120, 290 140 S 420 200, 520 130 S 650 70, 760 84"
          fill="none"
          stroke="var(--hero-trail)"
          strokeWidth="2.5"
          strokeLinecap="round"
          strokeDasharray="620"
          style={{ animation: "th-draw 3.2s cubic-bezier(0.4, 0, 0.2, 1) 0.4s both" }}
        />
        <path
          d="M-20 210 C 140 190, 180 120, 290 140 S 420 200, 520 130 S 650 70, 760 84"
          fill="none"
          stroke="var(--hero-trail-glow)"
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray="620"
          style={{ animation: "th-draw 3.2s cubic-bezier(0.4, 0, 0.2, 1) 0.4s both" }}
        />
      </svg>
      {/* Destination pin, pulsing at the trail's end */}
      <div
        aria-hidden="true"
        className="absolute bottom-[38%] left-[92%] hidden sm:block"
        style={{ transform: "translate3d(0,0,0)" }}
      >
        <span
          className="block size-3 rounded-full bg-accent"
          style={{ boxShadow: "0 0 22px 8px rgb(122 162 247 / 0.6)", animation: "th-glow 2.2s ease-in-out infinite" }}
        />
      </div>

      {/* Far ridge */}
      <div aria-hidden="true" className="th-scene-layer absolute inset-0" style={layer(14)}>
        <svg
          viewBox="0 0 800 260"
          preserveAspectRatio="none"
          className="pointer-events-none absolute inset-x-0 bottom-0 h-[46%] w-full"
        >
          <path
            d="M0 260 L70 180 L130 210 L210 120 L280 200 L350 90 L420 190 L500 130 L560 200 L650 100 L720 190 L800 150 L800 260 Z"
            fill="var(--hero-ridge-far)"
          />
          <path d="M210 120 L224 138 L218 142 L196 134 Z" fill="var(--hero-ridge-snow)" />
          <path d="M350 90 L366 112 L357 117 L330 108 Z" fill="var(--hero-ridge-snow)" />
          <path d="M650 100 L664 120 L655 124 L634 116 Z" fill="var(--hero-ridge-snow)" />
        </svg>
      </div>

      {/* Near ridge (dark, solid) */}
      <div aria-hidden="true" className="th-scene-layer absolute inset-0" style={layer(26)}>
        <svg
          viewBox="0 0 800 200"
          preserveAspectRatio="none"
          className="pointer-events-none absolute inset-x-0 bottom-0 h-[30%] w-full"
        >
          <path
            d="M0 200 L90 140 L170 170 L250 110 L330 180 L420 130 L500 185 L580 145 L660 180 L740 150 L800 200 L800 200 Z"
            fill="var(--hero-ridge-near)"
          />
        </svg>
      </div>

      <div className="relative px-4 pt-12 pb-20 text-center sm:px-12 sm:pt-24 sm:pb-40">
        <p
          className="inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-[10px] font-semibold tracking-[0.18em] uppercase sm:px-4 sm:text-xs sm:tracking-[0.22em]"
          style={{
            borderColor: "var(--hero-badge-border)",
            background: "var(--hero-badge-bg)",
            color: "var(--hero-badge-color)",
          }}
        >
          <Mountains size={14} weight="fill" /> TrailHunt
        </p>
        {/* Hero copy reads the scene vars: light ink on the night scene,
            dark ink on the day scene. */}
        <h1
          className="mx-auto mt-4 max-w-2xl text-[clamp(1.9rem,8.5vw,3.9rem)] leading-[1.08] font-bold tracking-tight sm:mt-5"
          style={{ color: "var(--hero-h1-color)", textShadow: "var(--hero-h1-shadow)" }}
        >
          The hunt starts
          <br />
          <span
            className="bg-clip-text text-transparent"
            style={{
              backgroundImage: "var(--hero-gradient-text)",
              backgroundSize: "220% 100%",
              animation: "th-aurora 9s ease-in-out infinite",
            }}
          >
            long before the trail.
          </span>
        </h1>
        <p
          className="mx-auto mt-4 max-w-xl text-[13.5px] leading-relaxed sm:mt-5 sm:text-[15px]"
          style={{ color: "var(--hero-sub-color)" }}
        >
          Hosts drop the plan, the packing list, the crew links — participants catch it, pack
          from it, and come back with expenses already split. Hunt your next adventure, or leave
          one for the next crew.
        </p>
        <div className="mt-6 flex flex-col items-center justify-center gap-3 sm:mt-8 sm:flex-row sm:flex-wrap">
          <Link to="/treks">
            <Button variant="primary">
              Hunt a trip <ArrowRight size={16} />
            </Button>
          </Link>
          <AnonymousHint onDark />
        </div>

        {/* Floating glass stat chips — 3D-flavoured depth over the scene */}
        <div className="pointer-events-none absolute inset-0 hidden lg:block" aria-hidden="true">
          <div
            className="th-scene-layer absolute top-[22%] left-[6%] rounded-2xl border px-4 py-3 text-left backdrop-blur-xl"
            style={{
              ...layer(40),
              borderColor: "rgb(122 162 247 / 0.3)",
              background: "var(--hero-chip-bg)",
              animation: "th-float 7s ease-in-out infinite",
            }}
          >
            <p className="tabular text-xl font-bold text-[var(--hero-chip-1)]">{trekCount || "—"}</p>
            <p className="text-[11px] font-semibold tracking-wide text-[var(--hero-chip-text)] uppercase">trips live now</p>
          </div>
          <div
            className="th-scene-layer absolute top-[48%] right-[7%] rounded-2xl border px-4 py-3 text-left backdrop-blur-xl"
            style={{
              ...layer(54),
              borderColor: "rgb(56 189 248 / 0.22)",
              background: "var(--hero-chip-bg)",
              animation: "th-float 8.5s ease-in-out 0.8s infinite",
            }}
          >
            <p className="tabular text-xl font-bold text-[var(--hero-chip-2)]">₹ split</p>
            <p className="text-[11px] font-semibold tracking-wide text-[var(--hero-chip-text)] uppercase">expenses, sorted</p>
          </div>
          <div
            className="th-scene-layer absolute bottom-[30%] left-[12%] rounded-2xl border px-4 py-3 text-left backdrop-blur-xl"
            style={{
              ...layer(32),
              borderColor: "rgb(163 230 99 / 0.18)",
              background: "var(--hero-chip-bg)",
              animation: "th-float 9.5s ease-in-out 1.6s infinite",
            }}
          >
            <p className="text-xl font-bold text-[var(--hero-chip-3)]">⚡ polls · chat</p>
            <p className="text-[11px] font-semibold tracking-wide text-[var(--hero-chip-text)] uppercase">crew decisions</p>
          </div>
        </div>

        <p className="mt-10 text-xs tracking-wide" style={{ color: "var(--hero-foot-color)" }}>
          {trekCount > 0
            ? `${trekCount} ${trekCount === 1 ? "trip" : "trips"} listed right now — public ones here, more behind join links.`
            : "No trips listed yet — be the first to organize one."}
        </p>
      </div>
    </section>
  );
}

/* ------------------------------ How it works ------------------------------- */

/** 3D tilt wrapper: perspective + rotateX/Y following the pointer. */
function TiltCard({ children, delay = 0 }: { children: React.ReactNode; delay?: number }) {
  const ref = useRef<HTMLDivElement>(null);

  const onMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const card = ref.current;
    if (!card || event.pointerType === "touch") return;
    const rect = card.getBoundingClientRect();
    const x = (event.clientX - rect.left) / rect.width - 0.5;
    const y = (event.clientY - rect.top) / rect.height - 0.5;
    card.style.transform = `perspective(800px) rotateX(${(-y * 7).toFixed(2)}deg) rotateY(${(x * 9).toFixed(2)}deg) translateY(-4px)`;
    card.style.setProperty("--shine-x", `${(x + 0.5) * 100}%`);
  };
  const onLeave = () => {
    const card = ref.current;
    if (!card) return;
    card.style.transform = "perspective(800px) rotateX(0deg) rotateY(0deg)";
  };

  return (
    <div className="rise" style={{ animationDelay: `${delay}ms` }}>
      <div
        ref={ref}
        onPointerMove={onMove}
        onPointerLeave={onLeave}
        className="th-tilt relative h-full [&>*]:h-full"
        style={{ ["--shine-x" as string]: "50%" }}
      >
        {children}
      </div>
    </div>
  );
}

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

  setDocumentMeta({
    title: "TrailHunt — plan treks & trips, pack smart, split expenses",
    description: "Hunt your next adventure: hosts publish the plan, packing lists and join links; participants pack together, vote in polls, chat with hosts and split expenses fairly.",
    path: "/",
  });
  const { data, isLoading } = useQuery({
    queryKey: ["public-treks", "featured"],
    queryFn: () => api.listPublicTreks({ sort: "start_date", page: 1, page_size: 6, upcoming: true, hide_completed: true }),
  });

  const featured = data?.items.slice(0, 6) ?? [];

  return (
    <div className="flex flex-col gap-14">
      <Hero trekCount={data?.total ?? 0} />

      {/* Soft "turn on notifications" prompt — browsers need a click
          before the permission prompt, so this banner is that surface. */}
      <NotificationPrompt />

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
            {featured.map((trek, index) => (
              <TiltCard key={trek.slug} delay={index * 90}>
                <TrekCard trek={trek} />
              </TiltCard>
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

      {/* The pitch: what makes TrailHunt different from a WhatsApp group. */}
      <section>
        <SectionTitle>
          <span className="text-xl">Everything a crew needs — in one place</span>
          <p className="mt-1 text-sm font-normal text-muted">
            The group chat chaos, replaced by tools built for trips.
          </p>
        </SectionTitle>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[
            {
              icon: <CurrencyInr size={22} />,
              title: "Expenses, split fairly",
              note: "Equal, weighted or exact splits — who paid, who owes, and the fewest transfers to settle up. Export it, move on.",
            },
            {
              icon: <Backpack size={22} />,
              title: "Packing made obvious",
              note: "Personal lists per participant, shared gear with carry assignments, and live progress everyone can see.",
            },
            {
              icon: <Chats size={22} />,
              title: "Private host chat",
              note: "1:1 threads with the host — ask the awkward questions without the whole group watching.",
            },
            {
              icon: <SealCheck size={22} />,
              title: "Answers you can trust",
              note: "Q&A on the trip page; host replies are highlighted and verified, so the crew sees the real answer.",
            },
            {
              icon: <ChartBar size={22} />,
              title: "Polls, not endless debate",
              note: "Anonymous or open, auto-closing polls for dates, porters, pickup points — decided in one place.",
            },
            {
              icon: <CalendarDots size={22} />,
              title: "A plan that reads well",
              note: "Day-by-day itineraries with altitude, distance and stays — plus markdown or PDF plans rendered inline.",
            },
            {
              icon: <MapTrifold size={22} />,
              title: "Pinned on the map",
              note: "Hosts drop an exact meeting point; the trip page shows it on a live map with a Google Maps link.",
            },
            {
              icon: <BellSimpleRinging size={22} />,
              title: "Pings that matter",
              note: "Approvals, announcements, polls and new expenses reach you as browser push — no refresh needed.",
            },
            {
              icon: <Users size={22} />,
              title: "Join in one tap",
              note: "Join links and codes add you instantly; listed trips go through a host-approved request instead.",
            },
          ].map((card) => (
            <GlassCard key={card.title} className="press hover-lift">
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
