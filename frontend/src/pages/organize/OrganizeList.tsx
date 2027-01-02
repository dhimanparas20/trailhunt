/** Hosting: your trips, and what waits for your answer on any of them (?tab=). */

import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { Plus } from "@phosphor-icons/react";

import * as api from "../../api/auth";
import { formatDateRange } from "../../lib/format";
import { HostQuestions, HostRequests, useHostInbox } from "../../components/HostInbox";
import { CountBubble } from "../../components/layout";
import { GenderCounts } from "../../components/people";
import { Badge, Button, EmptyState, GlassCard, LoadError, Skeleton, STATUS_TONES } from "../../components/ui";

export function OrganizeList() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "trips";
  const inbox = useHostInbox().data;
  const tabs = [
    { key: "trips", label: "Your trips", short: "Your trips", tiny: "Trips", count: 0 },
    { key: "requests", label: "Join requests", short: "Join requests", tiny: "Requests", count: inbox?.requests_total ?? 0 },
    { key: "questions", label: "Unanswered questions", short: "Questions", tiny: "Questions", count: inbox?.questions_total ?? 0 },
  ];

  const upcoming = useQuery({
    queryKey: ["organized-treks"],
    queryFn: () => api.listMyTrekMemberships({ role: "HOST", state: "upcoming" }),
  });

  const past = useQuery({
    queryKey: ["organized-treks-past"],
    queryFn: () => api.listMyTrekMemberships({ role: "HOST", state: "past" }),
  });

  const rows = [...(upcoming.data?.items ?? []), ...(past.data?.items ?? [])];

  const failed = [upcoming, past].filter((list) => list.isError && !list.data);
  const retry = failed.length ? (
    <LoadError
      title={rows.length ? "Couldn't load all your trips" : "Couldn't load your trips"}
      busy={failed.some((list) => list.isFetching)}
      onRetry={() => failed.forEach((list) => void list.refetch())}
    />
  ) : null;

  const trips = (
    <div className="flex flex-col gap-6">
      {rows.length ? retry : null}
      {upcoming.isLoading || past.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2">
          {[0, 1, 2, 3].map((key) => (
            <Skeleton key={key} className="h-36" />
          ))}
        </div>
      ) : rows.length === 0 && retry ? (
        retry
      ) : rows.length === 0 ? (
        <EmptyState
          title="You haven't hosted a trip yet"
          note="Create your first trip — itinerary, packing lists, join links and expenses all come with it."
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {rows.map(({ trek, open_requests }) => (
            <Link key={trek.slug} to={`/organize/${trek.slug}`}>
              <GlassCard className="press hover-lift h-full">
                <div className="flex items-start justify-between gap-3">
                  <h3 className="line-clamp-2 text-lg font-bold text-ink">{trek.title}</h3>
                  <span className="flex shrink-0 flex-col items-end gap-1.5">
                    <Badge tone={STATUS_TONES[trek.status] ?? "muted"}>{trek.status}</Badge>
                    {open_requests ? (
                      <Badge tone="warn">
                        {open_requests} {open_requests === 1 ? "request" : "requests"}
                      </Badge>
                    ) : null}
                  </span>
                </div>
                <p className="mt-1 text-sm text-ink-2">{trek.location || "Location TBD"}</p>
                <div className="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line/60 pt-3 text-xs text-muted">
                  <span>{formatDateRange(trek.start_date, trek.end_date)}</span>
                  <span className="flex flex-wrap items-center gap-x-2">
                    <span>
                      {trek.member_count} {trek.member_count === 1 ? "participant" : "participants"}
                      {trek.spots_left !== null ? ` · ${trek.spots_left} ${trek.spots_left === 1 ? "spot" : "spots"} left` : ""}
                    </span>
                    <GenderCounts counts={trek.gender_counts} />
                  </span>
                </div>
              </GlassCard>
            </Link>
          ))}
        </div>
      )}
    </div>
  );

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.025em] sm:text-4xl text-ink">Hosting</h1>
          <p className="mt-1 text-sm text-ink-2">Trips you're running as the host.</p>
        </div>
        <Link to="/organize/new">
          <Button variant="primary">
            <Plus size={16} /> New trip
          </Button>
        </Link>
      </header>

      <nav aria-label="Hosting sections">
        <div className="tab-rail max-sm:w-full">
          {tabs.map((item) => (
            <button
              key={item.key}
              type="button"
              aria-label={item.count ? `${item.label}, ${item.count}` : item.label}
              aria-current={tab === item.key ? "page" : undefined}
              onClick={() => setParams(item.key === "trips" ? {} : { tab: item.key }, { replace: true })}
              className="tab-key max-sm:flex-auto max-sm:gap-1 max-sm:px-1.5 max-sm:text-[13px]"
            >
              <span className="min-[360px]:hidden">{item.tiny}</span>
              <span className="max-[359px]:hidden sm:hidden">{item.short}</span>
              <span className="max-sm:hidden">{item.label}</span>
              <CountBubble count={item.count} />
            </button>
          ))}
        </div>
      </nav>

      <div key={tab} className="rise">
        {tab === "requests" ? <HostRequests /> : tab === "questions" ? <HostQuestions /> : trips}
      </div>
    </div>
  );
}
