/** Dashboard: my trips (hosted + joined) with a Requests tab for join requests. */

import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Cake, Clock, Compass, Plus, Users } from "@phosphor-icons/react";
import { Link } from "react-router-dom";

import * as api from "../api/auth";
import { useAuth } from "../auth/AuthContext";
import { formatDateRange } from "../lib/format";
import { MyRequests } from "./MyRequests";
import { GenderCounts } from "../components/people";
import { Badge, Button, EmptyState, GlassCard, LoadError, SectionTitle, Skeleton } from "../components/ui";

function MembershipCard({ row }: { row: api.MyTrek }) {
  const { trek, role } = row;
  return (
    <Link to={role === "HOST" ? `/organize/${trek.slug}` : `/trek/${trek.slug}`} className="group block">
      <GlassCard className="press hover-lift h-full">
        <div className="flex items-start justify-between gap-3">
          <h3 className="line-clamp-2 text-lg font-bold tracking-tight text-ink">{trek.title}</h3>
          <div className="flex shrink-0 items-center gap-1.5">
            {role === "HOST" && row.open_requests > 0 ? (
              <Badge tone="warn">{row.open_requests} waiting</Badge>
            ) : null}
            <Badge tone={role === "HOST" ? "accent" : "muted"}>{role === "HOST" ? "Host" : "Participant"}</Badge>
          </div>
        </div>
        <p className="mt-1 text-sm text-ink-2">{trek.location || "Location TBD"}</p>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line/60 pt-3 text-xs text-muted">
          <span>{formatDateRange(trek.start_date, trek.end_date)}</span>
          <span className="flex items-center gap-2">
            {trek.member_count} {trek.member_count === 1 ? "participant" : "participants"}
            <GenderCounts counts={trek.gender_counts} />
          </span>
        </div>
      </GlassCard>
    </Link>
  );
}

function TripGrid({ rows }: { rows: api.MyTrek[] }) {
  return (
    <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      {rows.map((row) => (
        <MembershipCard key={`${row.trek.slug}-${row.role}`} row={row} />
      ))}
    </div>
  );
}

/** Google sign-ups never saw the register form: ask for what it asks. */
function ProfileNudge() {
  const { user } = useAuth();
  if (!user || user.profile.age != null) return null;
  return (
    <Link to="/profile" className="press surface flex min-h-11 items-center gap-3 rounded-2xl px-4 py-3.5">
      <Cake size={22} className="shrink-0 text-accent" />
      <span className="min-w-0 flex-1 text-sm text-ink-2">
        <span className="font-semibold text-ink">Add your date of birth</span> to connect and chat with people from
        your trips.
      </span>
      <span className="shrink-0 text-sm font-semibold text-accent">Add</span>
    </Link>
  );
}

export function Dashboard() {
  const [params] = useSearchParams();
  // Two views: my trips (default) + the join-requests panel (/dashboard?view=requests).
  const view = params.get("view") === "requests" ? "requests" : "trips";
  const state = params.get("state") ?? "upcoming";

  const upcoming = useQuery({
    queryKey: ["my-treks", "upcoming"],
    queryFn: () => api.listMyTrekMemberships({ state: "upcoming" }),
    enabled: view === "trips",
  });
  const past = useQuery({
    queryKey: ["my-treks", "past"],
    queryFn: () => api.listMyTrekMemberships({ state: "past" }),
    enabled: view === "trips" && state === "past",
  });

  const active = state === "past" ? past : upcoming;
  const rows = active.data?.items ?? [];
  const hosted = rows.filter((row) => row.role === "HOST");
  const joined = rows.filter((row) => row.role !== "HOST");

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.025em] sm:text-4xl text-ink">
            {view === "requests" ? "My requests" : "My trips"}
          </h1>
          <p className="mt-1 text-sm text-ink-2">
            {view === "requests"
              ? "Every trip you asked to join. Withdraw while you wait."
              : "Trips you're hosting and trips you've joined, clearly separated."}
          </p>
        </div>
        {view === "trips" ? (
          <Link to="/organize/new">
            <Button variant="primary">
              <Plus size={16} /> Start a trip
            </Button>
          </Link>
        ) : null}
      </header>

      <ProfileNudge />

      {/* View tabs: trips | requests */}
      <div className="tab-rail">
        {[
          { key: "trips", label: "My trips", icon: <Compass size={15} />, href: "/dashboard" },
          { key: "requests", label: "Requests", icon: <Clock size={15} />, href: "/dashboard?view=requests" },
        ].map((tab) => (
          <Link
            key={tab.key}
            to={tab.href}
            aria-current={view === tab.key ? "page" : undefined}
            className="tab-key"
          >
            {tab.icon} {tab.label}
          </Link>
        ))}
      </div>

      {view === "requests" ? (
        <MyRequests embedded />
      ) : (
        <>
      <div className="flex gap-2">
        {[
          { key: "upcoming", label: "Upcoming" },
          { key: "past", label: "Past" },
        ].map((tab) => (
          <Link
            key={tab.key}
            to={`/dashboard${tab.key === "past" ? "?state=past" : ""}`}
            className={`press rounded-full border px-4 py-2 text-[13px] font-semibold ${
              state === tab.key
                ? "border-transparent neu-inset text-accent"
                : "border-line bg-glass-2 text-ink-2 hover:text-ink"
            }`}
          >
            {tab.label}
          </Link>
        ))}
      </div>

      {active.isLoading ? (
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((key) => (
            <Skeleton key={key} className="h-40" />
          ))}
        </div>
      ) : !active.data ? (
        <LoadError title="Couldn't load your trips" busy={active.isFetching} onRetry={() => void active.refetch()} />
      ) : rows.length === 0 ? (
        <EmptyState
          icon={<Compass size={28} />}
          title={state === "past" ? "No past trips yet" : "No upcoming trips"}
          note={
            state === "past"
              ? "Completed and cancelled trips will show up here."
              : "Join one from the browse page, use a join link, or host your own."
          }
        />
      ) : (
        <>
          {hosted.length > 0 ? (
            <section>
              <SectionTitle icon={<Plus size={20} />}>
                <span className="text-lg">Hosting ({hosted.length})</span>
              </SectionTitle>
              <p className="-mt-2 mb-3 text-sm text-muted">You host these: manage plans, requests and expenses.</p>
              <TripGrid rows={hosted} />
            </section>
          ) : null}

          {joined.length > 0 ? (
            <section>
              <SectionTitle icon={<Users size={20} />}>
                <span className="text-lg">Joined ({joined.length})</span>
              </SectionTitle>
              <p className="-mt-2 mb-3 text-sm text-muted">Trips where you're a participant.</p>
              <TripGrid rows={joined} />
            </section>
          ) : null}
        </>
      )}
        </>
      )}
    </div>
  );
}
