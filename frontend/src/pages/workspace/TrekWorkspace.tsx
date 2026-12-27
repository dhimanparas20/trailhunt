/**
 * Trip workspace: layout with trip header + tab nav (bottom nav on phones)
 * and the Overview page. Sub-pages read {trek} from the outlet context.
 *
 * The header shows live badges (new requests / unread chat) and a manual
 * refresh action so members never need a full page reload.
 */

import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink, Outlet, useLocation, useOutletContext, useParams } from "react-router-dom";
import {
  CalendarDots,
  ChatCircleDots,
  Chats,
  ChartPie,
  CheckSquare,
  Compass,
  CurrencyInr,
  DownloadSimple,
  FlagBanner,
  HardDrive,
  House,
  Images,
  MapPin,
  MapTrifold,
  Megaphone,
  Users,
  WhatsappLogo,
  X,
} from "@phosphor-icons/react";
import { Link as LinkIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";

import * as api from "../../api/auth";
import { ApiError } from "../../api/client";
import { tripQueries, useSaveTripForOffline } from "../../lib/tripQueries";
import { useOnline } from "../../lib/network";
import { PageBoundary } from "../../components/PageBoundary";
import { DatePoll } from "../../components/DatePoll";
import { formatDateRange, formatDateTime, formatMoney, KIND_LABELS, LINK_LABELS } from "../../lib/format";
import { DownloadDialog } from "../../components/DownloadDialog";
import { Shell } from "../../components/layout";
import { Avatar, Badge, Dialog, GlassCard, LoadError, Pagination, SectionTitle, Skeleton, STATUS_TONES } from "../../components/ui";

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
    <span className="tabular absolute top-0.5 right-1 flex min-w-4.5 items-center justify-center rounded-full bg-danger px-1.5 py-0.5 text-[11px] leading-none font-bold text-bg">
      +{count > 99 ? "99" : count}
    </span>
  );
}

export function TrekWorkspace() {
  const { slug = "" } = useParams();
  const queryClient = useQueryClient();

  const { data: trek, isLoading, error, isFetching, refetch } = useQuery({
    ...tripQueries.trek(slug),
    retry: false,
  });
  const online = useOnline();
  useSaveTripForOffline(slug, Boolean(trek) && online);

  // Lightweight counters for the tab badges; polled every 30s.
  const summary = useQuery({
    queryKey: ["trek-summary", slug],
    queryFn: () => api.getTrekSummary(slug),
    refetchInterval: 30000,
    retry: false,
  });

  // Keep badges honest after tab switches (Q&A/chat activity).
  // Phones: the dock scrolls, so bring the current section into view.
  const { pathname } = useLocation();
  const dockRef = useRef<HTMLElement>(null);
  useEffect(() => {
    const active = dockRef.current?.querySelector<HTMLElement>('[aria-current="page"]');
    if (active) dockRef.current!.scrollLeft = active.offsetLeft - (dockRef.current!.clientWidth - active.clientWidth) / 2;
  }, [pathname, trek]);

  useEffect(() => {
    void summary.refetch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  const refreshAll = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["trek", slug] }),
      queryClient.invalidateQueries({ queryKey: ["trek-summary", slug] }),
      queryClient.invalidateQueries({ queryKey: ["expenses", slug] }),
      queryClient.invalidateQueries({ queryKey: ["expense-stats", slug] }),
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

  // Being turned away is an answer; a failed request is not.
  if (!trek && online && !(error instanceof ApiError && [401, 403, 404].includes(error.status))) {
    return (
      <div className="mx-auto max-w-6xl px-4 pt-10">
        <LoadError title="Couldn't load this trip" busy={isFetching} onRetry={() => void refetch()} />
      </div>
    );
  }
  if (!trek) {
    return (
      <div className="mx-auto max-w-6xl px-4 pt-10 text-center">
        <p className="text-lg font-semibold text-ink-2">
          {online ? "You're not a member of this trip (or it doesn't exist)." : "This trip isn't saved on this device yet."}
        </p>
        <p className="mt-2 text-sm text-muted">
          {online ? "If you have a join link, open it to get in." : "Open it once with a connection to use it offline."}
        </p>
      </div>
    );
  }

  const hostBadges = summary.data?.pending_requests ?? 0;
  const unreadMessages = summary.data?.unread_messages ?? 0;
  // Poll badge counts only polls created AFTER my last visit to the tab.
  const pollsSeenAt = (() => {
    try {
      return localStorage.getItem(`trailhunt.pollsSeen.${slug}`);
    } catch {
      return null;
    }
  })();
  const newestPollAt = summary.data?.newest_poll_at ?? null;
  const hasNewPolls = Boolean(
    newestPollAt && (!pollsSeenAt || new Date(newestPollAt) > new Date(pollsSeenAt)),
  );
  const openPolls = hasNewPolls ? summary.data?.open_polls ?? 0 : 0;

  return (
    <Shell dock={false} className="flex flex-col gap-6">
      <header className="rise flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="muted">{KIND_LABELS[trek.kind] ?? trek.kind}</Badge>
            {trek.kind === "TRIP" && trek.trip_type ? <Badge tone="info">{trek.trip_type}</Badge> : null}
            <Badge tone={STATUS_TONES[trek.status] ?? "muted"}>{trek.status}</Badge>
            {trek.kind === "TREK" ? <Badge tone="muted">{trek.difficulty}</Badge> : null}
            {trek.my_role ? <Badge tone={trek.my_role === "HOST" ? "accent" : "muted"}>{trek.my_role === "HOST" ? "You host" : "Participant"}</Badge> : null}
          </div>
          <h1 className="mt-3 text-[clamp(1.75rem,6vw,2.75rem)] leading-[1.05] font-extrabold tracking-[-0.025em] text-ink">{trek.title}</h1>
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
            className="press flex size-10 items-center justify-center rounded-2xl border border-line bg-glass-2 text-ink-2 hover:text-ink"
          >
            <svg viewBox="0 0 24 24" className="size-4.5" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M21 12a9 9 0 1 1-2.64-6.36" strokeLinecap="round" />
              <path d="M21 3v6h-6" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
          {trek.is_host || trek.is_platform_admin ? (
            <NavLink
              to={`/organize/${trek.slug}`}
              className="press rounded-2xl border border-line bg-glass-2 px-4 py-2.5 text-[13px] font-semibold text-ink-2 hover:text-ink"
            >
              {hostBadges > 0 ? `${hostBadges} to review · ` : ""}Manage trip
            </NavLink>
          ) : null}
        </div>
      </header>

      {/* Desktop tabs */}
      <nav aria-label="Trip sections" className="tab-rail sticky top-[5.25rem] z-20 max-md:hidden">
        {TABS.map((tab) => (
          <NavLink
            key={tab.label}
            to={`/trek/${slug}${tab.to ? `/${tab.to}` : ""}`}
            end={tab.to === ""}
            className="tab-key"
          >
            {tab.icon} {tab.label}
            {tab.badge === "unread_messages" ? <TabBadge count={unreadMessages} /> : null}
            {tab.badge === "open_polls" ? <TabBadge count={openPolls} /> : null}
          </NavLink>
        ))}
      </nav>

      <PageBoundary resetKey={pathname}>
        <Outlet context={{ trek, slug } satisfies WorkspaceContext} />
      </PageBoundary>

      {/* Phone dock (scrollable, 8 sections) */}
      <nav
        ref={dockRef}
        aria-label="Trip sections"
        className="glass no-scrollbar fixed inset-x-3 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-40 flex gap-0.5 overflow-x-auto rounded-[1.625rem] p-1.5 md:hidden"
      >
        {TABS.map((tab) => (
          <NavLink
            key={tab.label}
            to={`/trek/${slug}${tab.to ? `/${tab.to}` : ""}`}
            end={tab.to === ""}
            className={({ isActive }) =>
              `press relative flex min-w-[4.6rem] flex-1 flex-col items-center gap-1 rounded-2xl px-1 py-2 text-[11px] font-semibold ${
                isActive ? "neu-inset text-accent" : "text-ink-2"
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
  // Never move a slide someone is watching, touching or tabbing through.
  const [auto, setAuto] = useState(() => !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const stop = () => setAuto(false);

  useEffect(() => {
    if (!auto || highlights.length < 2) return;
    const timer = window.setInterval(
      () => setSlide((current) => (current + 1) % highlights.length),
      5000,
    );
    return () => window.clearInterval(timer);
  }, [auto, highlights.length]);

  if (highlights.length === 0) return null;
  const current = highlights[slide % highlights.length];

  return (
    <GlassCard className="overflow-hidden p-0!">
      <div key={current.id} className="rise relative" onPointerDown={stop} onFocus={stop}>
        {current.is_video && current.video_url ? (
          <video
            src={current.video_url}
            controls
            playsInline
            preload="metadata"
            onPlay={stop}
            className="h-56 w-full bg-black object-cover sm:h-72"
          />
        ) : (
          <img
            src={current.image_url ?? ""}
            alt={current.caption || "Trip highlight"}
            className="h-56 w-full object-cover sm:h-72"
          />
        )}
        {highlights.length > 1 ? (
          <div className={`absolute inset-x-0 flex items-center justify-between gap-3 px-3 ${current.is_video ? "top-0 bg-gradient-to-b" : "bottom-0 bg-gradient-to-t"} from-black/70 to-transparent`}>
            {current.caption ? <p className="line-clamp-1 text-sm font-semibold text-white">{current.caption}</p> : <span />}
            <div className="flex min-w-0 flex-wrap justify-end">
              {highlights.map((highlight, index) => (
                <button
                  key={highlight.id}
                  type="button"
                  aria-label={`Show highlight ${index + 1}`}
                  aria-current={index === slide % highlights.length}
                  onClick={() => {
                    stop();
                    setSlide(index);
                  }}
                  className="flex h-11 w-6 items-center justify-center"
                >
                  <span className={`size-2 rounded-full ${index === slide % highlights.length ? "bg-white" : "bg-white/50"}`} />
                </button>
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
  const { trek, slug } = useWorkspace();

  const [page, setPage] = useState(1);
  const announcements = useQuery({
    queryKey: ["announcements", slug, page],
    queryFn: () => api.listAnnouncements(slug, page),
    placeholderData: keepPreviousData,
  });

  return (
    <div className="flex flex-col gap-6">
      {trek.highlights.length > 0 ? <HighlightsCarousel highlights={trek.highlights} /> : null}

      {!trek.start_date && !trek.end_date ? <DatePoll slug={slug} /> : null}

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-4">
        {[
          { label: "Itinerary days", value: trek.counts.days },
          { label: "Shared items", value: trek.counts.general_items },
          { label: "Questions", value: trek.counts.questions },
          { label: "Expenses", value: trek.counts.expenses },
        ].map((stat) => (
          <GlassCard key={stat.label} className="px-2 py-3 text-center sm:px-4 sm:py-4">
            <p className="tabular text-xl font-bold text-ink sm:text-2xl">{stat.value}</p>
            <p className="mt-1 text-[11px] font-semibold tracking-wide text-muted uppercase sm:text-[11px]">{stat.label}</p>
          </GlassCard>
        ))}
      </div>

      {trek.description ? (
        <GlassCard>
          <SectionTitle icon={<Compass size={20} />}>About</SectionTitle>
          <p className="whitespace-pre-line text-[15px] leading-relaxed text-ink-2">{trek.description}</p>
        </GlassCard>
      ) : null}

      {(announcements.data?.items.length ?? 0) > 0 ? (
        <GlassCard>
          <SectionTitle icon={<Megaphone size={20} />}>
            <span className="text-lg">Announcements</span>
          </SectionTitle>
          <ul className="flex flex-col gap-3">
            {announcements.data!.items.map((item) => (
              <li key={item.id} className="flex items-start gap-3">
                <Avatar name={item.author_name} url={item.author_avatar} size={30} />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-ink">{item.author_name}</p>
                  <p className="text-[15px] leading-relaxed text-ink-2">{item.body}</p>
                  <p className="mt-0.5 text-xs text-muted">{formatDateTime(item.created_at)}</p>
                </div>
              </li>
            ))}
          </ul>
          <Pagination page={page} pages={announcements.data!.pages} onPage={setPage} />
        </GlassCard>
      ) : announcements.isError ? (
        <LoadError title="Couldn't load announcements" busy={announcements.isFetching} onRetry={() => void announcements.refetch()} />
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
            <p className="text-sm text-muted">The host hasn't added links yet (WhatsApp group, photo album, maps…).</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {trek.links.map((link) => (
                <li key={link.id}>
                  <a
                    href={link.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="press flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3 text-sm font-semibold text-ink hover:border-line-strong"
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
        <SectionTitle icon={<Images size={20} />}>
          <span className="text-lg">Trip highlights</span>
        </SectionTitle>
        {trek.highlights.length === 0 ? (
          <p className="text-sm text-muted">The host hasn't added highlight photos yet.</p>
        ) : (
          <HighlightsGallery slug={trek.slug} highlights={trek.highlights} />
        )}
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

/** Highlights grid with a full-screen viewer (X to close, single download)
 *  and a select mode for bulk downloads. */
function HighlightsGallery({ slug, highlights }: { slug: string; highlights: api.TripHighlight[] }) {
  const [downloads, setDownloads] = useState<api.TripHighlight[] | null>(null);
  const [viewing, setViewing] = useState<api.TripHighlight | null>(null);
  const [selectMode, setSelectMode] = useState(false);
  const [selected, setSelected] = useState<number[]>([]);

  const toggleSelected = (id: number) => {
    setSelected((current) =>
      current.includes(id) ? current.filter((x) => x !== id) : [...current, id],
    );
  };

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted">
          {selectMode ? `${selected.length} selected — tap images to toggle` : "Tap an image to view it full-size."}
        </p>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => {
              setSelectMode((mode) => !mode);
              setSelected([]);
            }}
            className={`press rounded-full border px-3.5 py-1.5 text-[12.5px] font-semibold ${
              selectMode ? "border-transparent neu-inset text-accent" : "border-line bg-glass-2 text-ink-2 hover:text-ink"
            }`}
          >
            {selectMode ? <X size={13} className="inline" /> : <CheckSquare size={13} className="inline" />}
            {selectMode ? "Cancel selection" : "Select to download"}
          </button>
          {selectMode ? (
            <button
              type="button"
              disabled={selected.length === 0}
              onClick={() => setDownloads(highlights.filter((entry) => selected.includes(entry.id)))}
              className="press rounded-full border border-accent/40 bg-accent/15 px-3.5 py-1.5 text-[12.5px] font-semibold text-accent disabled:opacity-50"
            >
              <DownloadSimple size={13} className="inline" /> Download {selected.length ? `(${selected.length})` : "selected"}
            </button>
          ) : null}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {highlights.map((highlight) => (
          <button
            key={highlight.id}
            type="button"
            onClick={() => (selectMode ? toggleSelected(highlight.id) : setViewing(highlight))}
            className={`press relative overflow-hidden rounded-xl border ${
              selected.includes(highlight.id) ? "border-accent ring-2 ring-accent/40" : "border-line"
            }`}
          >
            {highlight.is_video && highlight.video_url ? (
              <video src={highlight.video_url} muted playsInline preload="metadata" className="h-28 w-full bg-black object-cover sm:h-32" />
            ) : (
              <img
                src={highlight.image_url ?? ""}
                alt={highlight.caption || "Trip highlight"}
                className="h-28 w-full object-cover sm:h-32"
              />
            )}
            {highlight.caption ? (
              <p className="absolute inset-x-0 bottom-0 truncate bg-gradient-to-t from-black/70 to-transparent px-2 py-1 text-left text-[11px] font-semibold text-white">
                {highlight.caption}
              </p>
            ) : null}
            {selectMode && selected.includes(highlight.id) ? (
              <span className="absolute top-2 right-2 flex size-5 items-center justify-center rounded-full bg-accent text-[11px] font-bold text-black">
                ✓
              </span>
            ) : null}
          </button>
        ))}
      </div>

      {downloads ? <DownloadDialog slug={slug} items={downloads} onClose={() => setDownloads(null)} /> : null}

      {/* Full-screen viewer */}
      {viewing ? (
        <Dialog title="Highlight viewer" header={false} bare className="max-w-3xl" onClose={() => setViewing(null)}>
            {viewing.is_video && viewing.video_url ? (
              <video src={viewing.video_url} controls autoPlay className="max-h-[80vh] w-full rounded-2xl bg-black" />
            ) : (
              <img
                src={viewing.image_url ?? ""}
                alt={viewing.caption || "Trip highlight"}
                className="max-h-[80vh] w-full rounded-2xl object-contain"
              />
            )}
            <div className="mt-3 flex items-center justify-between gap-3">
              <p className="min-w-0 flex-1 truncate text-sm font-semibold text-white">
                {viewing.caption || "Trip highlight"}
              </p>
              <div className="flex shrink-0 gap-2">
                <button
                  type="button"
                  onClick={() => setDownloads([viewing])}
                  className="press flex min-h-11 items-center gap-1.5 rounded-full border border-white/30 bg-white/10 px-4 py-2 text-[13px] font-semibold text-white hover:bg-white/20"
                >
                  <DownloadSimple size={15} /> Download
                </button>
                <button
                  type="button"
                  aria-label="Close viewer"
                  onClick={() => setViewing(null)}
                  className="press flex size-11 items-center justify-center rounded-full border border-white/30 bg-white/10 text-white hover:bg-white/20"
                >
                  <X size={16} />
                </button>
              </div>
            </div>
        </Dialog>
      ) : null}
    </>
  );
}
