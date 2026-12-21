/**
 * Trip workspace: layout with trip header + tab nav (bottom nav on phones)
 * and the Overview page. Sub-pages read {trek} from the outlet context.
 */

import { useQuery } from "@tanstack/react-query";
import { NavLink, Outlet, useOutletContext, useParams } from "react-router-dom";
import {
  CalendarDots,
  ChatCircleDots,
  Chats,
  Compass,
  CurrencyInr,
  FlagBanner,
  HardDrive,
  House,
  MapPin,
  MapTrifold,
  Users,
  WhatsappLogo,
} from "@phosphor-icons/react";
import { Link as LinkIcon } from "@phosphor-icons/react";

import * as api from "../../api/auth";
import { formatDateRange, formatMoney, LINK_LABELS } from "../../lib/format";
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
  { to: "expenses", label: "Expenses", icon: <CurrencyInr size={20} /> },
];

export function TrekWorkspace() {
  const { slug = "" } = useParams();

  const { data: trek, isLoading, isError } = useQuery({
    queryKey: ["trek", slug],
    queryFn: () => api.getTrek(slug),
    retry: false,
  });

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

  return (
    <Shell className="flex flex-col gap-6">
      <header className="rise flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={STATUS_TONES[trek.status] ?? "muted"}>{trek.status}</Badge>
            <Badge tone="muted">{trek.difficulty}</Badge>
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
        {trek.is_host || trek.is_platform_admin ? (
          <NavLink
            to={`/organize/${trek.slug}`}
            className="press shrink-0 rounded-xl border border-line bg-glass-2 px-4 py-2.5 text-[13px] font-semibold text-ink-2 hover:text-ink"
          >
            Manage trip
          </NavLink>
        ) : null}
      </header>

      {/* Desktop tabs */}
      <nav aria-label="Trip sections" className="hidden gap-1 md:flex">
        {TABS.map((tab) => (
          <NavLink
            key={tab.label}
            to={`/trek/${slug}${tab.to ? `/${tab.to}` : ""}`}
            end={tab.to === ""}
            className={({ isActive }) =>
              `press flex items-center gap-2 rounded-xl px-4 py-2.5 text-[13px] font-semibold ${
                isActive ? "bg-accent/15 text-accent ring-1 ring-accent/30 ring-inset" : "text-ink-2 hover:bg-glass-2 hover:text-ink"
              }`
            }
          >
            {tab.icon} {tab.label}
          </NavLink>
        ))}
      </nav>

      <Outlet context={{ trek, slug } satisfies WorkspaceContext} />

      {/* Phone bottom nav */}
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
              `flex flex-1 flex-col items-center gap-0.5 py-2.5 text-[10.5px] font-semibold ${
                isActive ? "text-accent" : "text-muted"
              }`
            }
          >
            {tab.icon}
            {tab.label}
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

export function TrekOverview() {
  const { trek } = useWorkspace();

  return (
    <div className="flex flex-col gap-6">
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
            <p className="mt-3 text-sm text-muted">
              Estimated cost: <span className="font-semibold text-ink">{formatMoney(trek.cost_estimate, trek.currency)}</span> per head (approx)
            </p>
          ) : null}
        </GlassCard>

        <GlassCard>
          <SectionTitle icon={<LinkIcon size={20} />}>Group links</SectionTitle>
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
        <SectionTitle icon={<Chats size={20} />}>Say hi</SectionTitle>
        <p className="text-sm text-ink-2">
          You're travelling with <span className="font-semibold text-ink">{trek.member_count}</span>{" "}
          {trek.member_count === 1 ? "participant" : "participants"}. Check the Members tab to see the crew.
        </p>
      </GlassCard>
    </div>
  );
}
