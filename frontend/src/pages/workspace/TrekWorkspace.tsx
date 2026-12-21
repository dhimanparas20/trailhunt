/**
 * Trip workspace: layout with trip header + tab nav (bottom nav on phones)
 * and the Overview page. Sub-pages read {trek} from the outlet context.
 *
 * The header shows live badges (new requests / unread chat) and a manual
 * refresh action so members never need a full page reload.
 */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink, Outlet, useOutletContext, useParams } from "react-router-dom";
import {
  CalendarDots,
  ChatCircleDots,
  Chats,
  ChartPie,
  Compass,
  CurrencyInr,
  FlagBanner,
  HardDrive,
  House,
  Images,
  MapPin,
  MapTrifold,
  Users,
  WhatsappLogo,
} from "@phosphor-icons/react";
import { Link as LinkIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import * as api from "../../api/auth";
import { formatDateRange, formatMoney, KIND_LABELS, LINK_LABELS } from "../../lib/format";
import { Shell } from "../../components/layout";
import { Badge, GlassCard, SectionTitle, Skeleton, STATUS_TONES } from "../../components/ui";

export interface WorkspaceContext {
  trek: api.TrekDetail;
  slug: string;
}

const TABS = [
  { to: "", label: "Overview", icon: <House size={20} /> },
  { to: "itinerary", label: "Itinerary", icon: <CalendarDots size={20} /> },
  { to: "checklist", label: "Checklist", icon: <FlagBanner size={20} /> },
  { to: "members", label: "Members", icon: <Users size={20} /> },
  { to: "qa", label: "Q&A", icon: <ChatCircleDots size={20} /> },
  { to: "chat", label: "Chat", icon: <Chats size={20} />, badge: "unread_messages" as const },
  { to: "polls", label: "Polls", icon: <ChartPie size={20} />, badge: "open_polls" as const },
  { to: "expenses", label: "Expenses", icon: <CurrencyInr size={20} /> },
];

/** Small pill for tab counters (+1, +3…). */
export function TabBadge({ count }: { count: number }) {
  if (!count) return null;
  return (
    <span className="tabular absolute -top-1.5 -right-1.5 flex min-w-4.5 items-center justify-center rounded-full bg-danger px-1 py-0.5 text-[9.5px] font-bold text-white">
      +{count > 99 ? "99" : count}
    </span>
  );
}

export function TrekWorkspace() {
  const { slug = "" } = useParams();
  const queryClient = useQueryClient();

  const { data: trek, isLoading, isError } = useQuery({
    queryKey: ["trek", slug],
    queryFn: () => api.getTrek(slug),
    retry: false,
  });

  // Lightweight counters for the tab badges; polled every 30s.
  const summary = useQuery({
    queryKey: ["trek-summary", slug],
    queryFn: () => api.getTrekSummary(slug),
    refetchInterval: 30000,
    retry: false,
  });

  // Keep badges honest after tab switches (Q&A/chat activity).
  useEffect(() => {
    void summary.refetch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.pathname]);

  const refreshAll = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["trek", slug] }),
      queryClient.invalidateQueries({ queryKey: ["trek-summary", slug] }),
      queryClient.invalidateQueries({ queryKey: ["expenses", slug] }),
      queryClient.invalidateQueries({ queryKey: ["balances", slug] }),
      queryClient.invalidateQueries({ queryKey: ["settlements", slug] }),
      queryClient.invalidateQueries({ queryKey: ["members", slug] }),
      queryClient.invalidateQueries({ queryKey: ["my-checklist", slug] }),
      queryClient.invalidateQueries({ queryKey: ["questions", slug] }),
    ]);
  };

  if (isLoading) {
    return (
      <div className="mx-auto max-w-6xl space-y-4 px-4 pt-6">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-24" />
        <Skeleton className="h-96" />
      </div>
    );
  }

  if (isError || !trek) {
    return (
      <div className="mx-auto max-w-6xl px-4 pt-10 text-center">
        <p className="text-lg font-semibold text-ink-2">You're not a member of this trip (or it doesn't exist).</p>
        <p className="mt-2 text-sm text-muted">If you have a join link, open it to get in.</p>
      </div>
    );
  }

  const hostBadges = summary.data?.pending_requests ?? 0;
  const unreadMessages = summary.data?.unread_messages ?? 0;
  const openPolls = summary.data?.open_polls ?? 0;

  return (
    <Shell className="flex flex-col gap-6">
      <header className="rise flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="muted">{KIND_LABELS[trek.kind] ?? trek.kind}</Badge>
            {trek.kind === "TRIP" && trek.trip_type ? <Badge tone="info">{trek.trip_type}</Badge> : null}
            <Badge tone={STATUS_TONES[trek.status] ?? "muted"}>{trek.status}</Badge>
            {trek.kind === "TREK" ? <Badge tone="muted">{trek.difficulty}</Badge> : null}
            {trek.my_role ? <Badge tone={trek.my_role === "HOST" ? "accent" : "muted"}>{trek.my_role === "HOST" ? "You host" : "Member"}</Badge> : null}
          </div>
          <h1 className="mt-2 truncate text-2xl font-bold tracking-tight text-ink">{trek.title}</h1>
          <p className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-2">
            <span className="flex items-center gap-1.5">
              <MapPin size={14} className="text-muted" /> {trek.location || "Location TBD"}
            </span>
            <span className="flex items-center gap-1.5">
              <CalendarDots size={14} className="text-muted" /> {formatDateRange(trek.start_date, trek.end_date)}
            </span>
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            aria-label="Refresh trip data"
            title="Refresh everything without reloading the page"
            onClick={() => void refreshAll()}
            className="press flex size-10 items-center justify-center rounded-xl border border-line bg-glass-2 text-ink-2 hover:text-ink"
          >
            <svg viewBox="0 0 24 24" className="size-4.5" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M21 12a9 9 0 1 1-2.64-6.36" strokeLinecap="round" />
              <path d="M21 3v6h-6" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
          {trek.is_host || trek.is_platform_admin ? (
            <NavLink
              to={`/organize/${trek.slug}`}
              className="press rounded-xl border border-line bg-glass-2 px-4 py-2.5 text-[13px] font-semibold text-ink-2 hover:text-ink"
            >
              {hostBadges > 0 ? `${hostBadges} to review · ` : ""}Manage trip
            </NavLink>
          ) : null}
        </div>
      </header>

      {/* Desktop tabs */}
      <nav aria-label="Trip sections" className="no-scrollbar hidden gap-1 md:flex">
        {TABS.map((tab) => (
          <NavLink
            key={tab.label}
            to={`/trek/${slug}${tab.to ? `/${tab.to}` : ""}`}
            end={tab.to === ""}
            className={({ isActive }) =>
              `press relative flex items-center gap-2 rounded-xl px-4 py-2.5 text-[13px] font-semibold ${
                isActive ? "bg-accent/15 text-accent ring-1 ring-accent/30 ring-inset" : "text-ink-2 hover:bg-glass-2 hover:text-ink"
              }`
            }
          >
            {tab.icon} {tab.label}
            {tab.badge === "unread_messages" ? <TabBadge count={unreadMessages} /> : null}
            {tab.badge === "open_polls" ? <TabBadge count={openPolls} /> : null}
          </NavLink>
        ))}
      </nav>

      <Outlet context={{ trek, slug } satisfies WorkspaceContext} />

      {/* Phone bottom nav (scrollable — 8 sections) */}
      <nav
        aria-label="Trip sections"
        className="glass fixed inset-x-0 bottom-0 z-30 flex border-t border-line pb-[env(safe-area-inset-bottom)] md:hidden"
      >
        {TABS.map((tab) => (
          <NavLink
            key={tab.label}
            to={`/trek/${slug}${tab.to ? `/${tab.to}` : ""}`}
            end={tab.to === ""}
            className={({ isActive }) =>
              `relative flex flex-1 flex-col items-center gap-0.5 py-2.5 text-[9.5px] font-semibold ${
                isActive ? "text-accent" : "text-muted"
              }`
            }
          >
            {tab.icon}
            {tab.label}
            {tab.badge === "unread_messages" ? <TabBadge count={unreadMessages} /> : null}
            {tab.badge === "open_polls" ? <TabBadge count={openPolls} /> : null}
          </NavLink>
        ))}
      </nav>
    </Shell>
  );
}

export function useWorkspace(): WorkspaceContext {
  return useOutletContext<WorkspaceContext>();
}

const LINK_ICONS = {
  WHATSAPP: <WhatsappLogo size={18} />,
  DRIVE: <HardDrive size={18} />,
  MAPS: <MapTrifold size={18} />,
  OTHER: <LinkIcon size={18} />,
};

/** Auto-rotating carousel of the host's highlight images. */
function HighlightsCarousel({ highlights }: { highlights: api.TripHighlight[] }) {
  const [slide, setSlide] = useState(0);

  useEffect(() => {
    if (highlights.length < 2) return;
    const timer = window.setInterval(
      () => setSlide((current) => (current + 1) % highlights.length),
      5000,
    );
    return () => window.clearInterval(timer);
  }, [highlights.length]);

  if (highlights.length === 0) return null;
  const current = highlights[slide % highlights.length];

  return (
    <GlassCard className="overflow-hidden p-0!">
      <div key={current.id} className="rise relative">
        <img
          src={current.image_url}
          alt={current.caption || "Trip highlight"}
          className="h-56 w-full object-cover sm:h-72"
        />
        {highlights.length > 1 ? (
          <div className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-3 bg-gradient-to-t from-black/70 to-transparent p-3">
            {current.caption ? <p className="line-clamp-1 text-sm font-semibold text-white">{current.caption}</p> : <span />}
            <div className="flex shrink-0 gap-1.5">
              {highlights.map((highlight, index) => (
                <button
                  key={highlight.id}
                  type="button"
                  aria-label={`Show highlight ${index + 1}`}
                  onClick={() => setSlide(index)}
                  className={`size-2 rounded-full ${index === slide % highlights.length ? "bg-white" : "bg-white/40"}`}
                />
              ))}
            </div>
          </div>
        ) : current.caption ? (
          <p className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/70 to-transparent p-3 text-sm font-semibold text-white">
            {current.caption}
          </p>
        ) : null}
      </div>
    </GlassCard>
  );
}

export function TrekOverview() {
  const { trek } = useWorkspace();

  return (
    <div className="flex flex-col gap-6">
      {trek.highlights.length > 0 ? <HighlightsCarousel highlights={trek.highlights} /> : null}

      <div className="grid gap-4 sm:grid-cols-4">
        {[
          { label: "Itinerary days", value: trek.counts.days },
          { label: "Shared items", value: trek.counts.general_items },
          { label: "Questions", value: trek.counts.questions },
          { label: "Expenses", value: trek.counts.expenses },
        ].map((stat) => (
          <GlassCard key={stat.label} className="text-center">
            <p className="tabular text-2xl font-bold text-ink">{stat.value}</p>
            <p className="mt-1 text-[11px] font-semibold tracking-wide text-muted uppercase">{stat.label}</p>
          </GlassCard>
        ))}
      </div>

      {trek.description ? (
        <GlassCard>
          <SectionTitle icon={<Compass size={20} />}>About</SectionTitle>
          <p className="whitespace-pre-line text-[15px] leading-relaxed text-ink-2">{trek.description}</p>
        </GlassCard>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <GlassCard>
          <SectionTitle icon={<MapPin size={20} />}>Meeting point</SectionTitle>
          <p className="text-[15px] text-ink-2">{trek.meeting_point || "To be announced."}</p>
          {trek.cost_estimate ? (
            <>
              <p className="mt-3 text-sm text-muted">
                Estimated cost:{" "}
                <span className="font-semibold text-ink">{formatMoney(trek.cost_estimate, trek.currency)}</span> per
                person (approx)
              </p>
              {trek.cost_includes.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {trek.cost_includes.map((entry) => (
                    <span key={entry} className="rounded-full border border-line bg-glass-2 px-3 py-1 text-[12px] text-ink-2">
                      {entry}
                    </span>
                  ))}
                </div>
              ) : null}
            </>
          ) : null}
        </GlassCard>

        <GlassCard>
          <SectionTitle icon={<LinkIcon size={20} />}>Trip links</SectionTitle>
          {trek.links.length === 0 ? (
            <p className="text-sm text-muted">The organizer hasn't added links yet (WhatsApp group, photo album, maps…).</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {trek.links.map((link) => (
                <li key={link.id}>
                  <a
                    href={link.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="press flex items-center gap-3 rounded-xl border border-line bg-glass-2 px-4 py-3 text-sm font-semibold text-ink hover:border-line-strong"
                  >
                    <span className="text-on">{LINK_ICONS[link.kind] ?? LINK_ICONS.OTHER}</span>
                    <span className="flex-1 truncate">{link.label}</span>
                    <span className="text-[11px] text-muted">{LINK_LABELS[link.kind]?.label ?? "Link"}</span>
                  </a>
                </li>
              ))}
            </ul>
          )}
        </GlassCard>
      </div>

      <GlassCard>
        <SectionTitle icon={<Images size={20} />}>Trip highlights</SectionTitle>
        {trek.highlights.length === 0 ? (
          <p className="text-sm text-muted">The host hasn't added highlight photos yet.</p>
        ) : (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            {trek.highlights.map((highlight) => (
              <a
                key={highlight.id}
                href={highlight.image_url}
                download
                className="press group relative overflow-hidden rounded-xl border border-line"
              >
                <img
                  src={highlight.image_url}
                  alt={highlight.caption || "Trip highlight"}
                  className="h-24 w-full object-cover transition-transform group-hover:scale-105"
                />
                {highlight.caption ? (
                  <p className="absolute inset-x-0 bottom-0 truncate bg-gradient-to-t from-black/70 to-transparent px-2 py-1 text-[10.5px] font-semibold text-white">
                    {highlight.caption}
                  </p>
                ) : null}
              </a>
            ))}
          </div>
        )}
        <p className="mt-2 text-xs text-muted">Tap any image to download it.</p>
      </GlassCard>

      <GlassCard>
        <SectionTitle icon={<Chats size={20} />}>Say hi</SectionTitle>
        <p className="text-sm text-ink-2">
          You're travelling with <span className="font-semibold text-ink">{trek.member_count}</span>{" "}
          {trek.member_count === 1 ? "participant" : "participants"}. Check the Members tab to see the crew — and the
          Chat tab to reach the hosts privately.
        </p>
      </GlassCard>
    </div>
  );
}
