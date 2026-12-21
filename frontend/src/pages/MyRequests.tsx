/**
 * My requests: every join request the user ever sent, with live status.
 * Reached from the main navbar — the badge shows open (pending/waitlisted).
 */

import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowRight, Clock, Prohibit, SealCheck, XCircle } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { formatDate } from "../lib/format";
import { Button, EmptyState, SectionTitle, Skeleton } from "../components/ui";
import { useAuth } from "../auth/AuthContext";

const STATUS_META: Record<string, { label: string; tone: string; icon: React.ReactNode }> = {
  PENDING: { label: "Pending", tone: "text-accent bg-accent/15", icon: <Clock size={12} /> },
  WAITLISTED: { label: "Waitlisted", tone: "text-warn bg-warn/15", icon: <Clock size={12} /> },
  APPROVED: { label: "Joined", tone: "text-on bg-on/15", icon: <SealCheck size={12} weight="fill" /> },
  REJECTED: { label: "Rejected", tone: "text-danger bg-danger/15", icon: <Prohibit size={12} /> },
  WITHDRAWN: { label: "Withdrawn", tone: "text-muted bg-glass-2", icon: <XCircle size={12} /> },
};

export function MyRequests() {
  const { user } = useAuth();
  const requests = useQuery({
    queryKey: ["my-join-requests", "page"],
    queryFn: () => api.listMyJoinRequests(),
    enabled: Boolean(user),
  });

  if (requests.isLoading) {
    return (
      <div className="flex flex-col gap-4">
        {[0, 1, 2].map((key) => (
          <Skeleton key={key} className="h-20" />
        ))}
      </div>
    );
  }

  const rows = requests.data?.items ?? [];
  const open = rows.filter((row) => row.status === "PENDING" || row.status === "WAITLISTED");
  const history = rows.filter((row) => row.status !== "PENDING" && row.status !== "WAITLISTED");

  const card = (row: api.JoinRequest) => {
    const meta = STATUS_META[row.status] ?? STATUS_META.PENDING;
    return (
      <Link
        key={row.id}
        to={`/treks/${row.trek_slug}`}
        className="press flex flex-wrap items-center gap-3 rounded-xl border border-line bg-glass-2 px-4 py-3 hover:border-line-strong"
      >
        <div className="min-w-0 flex-1">
          <p className="truncate text-[15px] font-semibold text-ink">{row.trek_title}</p>
          <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-muted">
            <span>{formatDate(row.created_at)}</span>
            {row.message ? <span className="max-w-48 truncate">· "{row.message}"</span> : null}
          </div>
        </div>
        <span className={`flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-bold ${meta.tone}`}>
          {meta.icon} {meta.label}
        </span>
      </Link>
    );
  };

  return (
    <div className="flex flex-col gap-6">
      <header>
        <h1 className="text-2xl font-bold tracking-tight text-ink">My requests</h1>
        <p className="mt-1 text-sm text-ink-2">
          Every trip you asked to join — click any card to open the trip page.
        </p>
      </header>

      {open.length > 0 ? (
        <section>
          <SectionTitle icon={<Clock size={20} />}>
            <span className="text-lg">Waiting on hosts ({open.length})</span>
          </SectionTitle>
          <div className="flex flex-col gap-2">
            {open.map(card)}
          </div>
        </section>
      ) : null}

      {history.length > 0 ? (
        <section>
          <SectionTitle icon={<SealCheck size={20} />}>
            <span className="text-lg">History ({history.length})</span>
          </SectionTitle>
          <div className="flex flex-col gap-2">
            {history.map(card)}
          </div>
        </section>
      ) : null}

      {rows.length === 0 ? (
        <EmptyState
          icon={<ArrowRight size={28} />}
          title="No requests yet"
          note="Find a trip on the browse page and ask the host to let you in."
        />
      ) : (
        <Link to="/treks" className="w-fit">
          <Button variant="secondary">
            Find more trips <ArrowRight size={15} />
          </Button>
        </Link>
      )}
    </div>
  );
}
