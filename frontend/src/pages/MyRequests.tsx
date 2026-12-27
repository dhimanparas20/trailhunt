/**
 * My requests: every join request the user ever sent, with live status.
 * Lives inside the Dashboard ("Requests" tab); /requests redirects there.
 * Open rows carry a Withdraw action (ConfirmDialog → POST /join-requests/).
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowRight, ArrowUUpLeft, Clock, Prohibit, SealCheck, XCircle } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { ApiError } from "../api/client";
import { formatDate } from "../lib/format";
import { Button, ConfirmDialog, EmptyState, LoadError, SectionTitle, Skeleton } from "../components/ui";
import { useToast } from "../components/Toast";
import { useAuth } from "../auth/AuthContext";

const STATUS_META: Record<string, { label: string; tone: string; icon: React.ReactNode }> = {
  PENDING: { label: "Pending", tone: "text-accent bg-accent/15", icon: <Clock size={12} /> },
  WAITLISTED: { label: "Waitlisted", tone: "text-warn bg-warn/15", icon: <Clock size={12} /> },
  APPROVED: { label: "Joined", tone: "text-on bg-on/15", icon: <SealCheck size={12} weight="fill" /> },
  REJECTED: { label: "Rejected", tone: "text-danger bg-danger/15", icon: <Prohibit size={12} /> },
  WITHDRAWN: { label: "Withdrawn", tone: "text-muted bg-glass-2", icon: <XCircle size={12} /> },
};

export function MyRequests({ embedded = false }: { embedded?: boolean }) {
  const { user } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [withdrawTarget, setWithdrawTarget] = useState<api.JoinRequest | null>(null);

  const requests = useQuery({
    queryKey: ["my-join-requests"],
    queryFn: () => api.listMyJoinRequests(),
    enabled: Boolean(user),
  });

  const withdraw = useMutation({
    mutationFn: (requestId: number) => api.withdrawJoinRequest(requestId),
    onSuccess: () => {
      toast.success("Request withdrawn.");
      setWithdrawTarget(null);
      queryClient.invalidateQueries({ queryKey: ["my-join-requests"] });
    },
    onError: (error) => {
      toast.error(error instanceof ApiError ? error.message : "Could not withdraw.");
      setWithdrawTarget(null);
    },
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

  if (!requests.data) {
    return <LoadError title="Couldn't load your requests" busy={requests.isFetching} onRetry={() => void requests.refetch()} />;
  }

  const rows = requests.data.items;
  const open = rows.filter((row) => row.status === "PENDING" || row.status === "WAITLISTED");
  const history = rows.filter((row) => row.status !== "PENDING" && row.status !== "WAITLISTED");

  const card = (row: api.JoinRequest, actions: boolean) => {
    const meta = STATUS_META[row.status] ?? STATUS_META.PENDING;
    return (
      <div
        key={row.id}
        className="flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3 hover:border-line-strong"
      >
        {/* The info area is the link (a button must never nest inside it). */}
        <Link
          to={row.trek_is_listed ? `/treks/${row.trek_slug}` : row.status === "APPROVED" ? `/trek/${row.trek_slug}` : "/dashboard?view=requests"}
          className="press min-w-0 flex-1"
          aria-label={`Open ${row.trek_title}`}
        >
          <p className="truncate text-[15px] font-semibold text-ink">{row.trek_title}</p>
          <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-muted">
            <span>{formatDate(row.created_at)}</span>
            {row.message ? <span className="max-w-48 truncate">· "{row.message}"</span> : null}
          </div>
        </Link>
        <span className={`flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-bold ${meta.tone}`}>
          {meta.icon} {meta.label}
        </span>
        {actions ? (
          <Button
            variant="secondary"
            className="shrink-0"
            busy={withdraw.isPending && withdrawTarget?.id === row.id}
            onClick={() => setWithdrawTarget(row)}
            aria-label={`Withdraw request to join ${row.trek_title}`}
          >
            <ArrowUUpLeft size={14} /> Withdraw
          </Button>
        ) : null}
      </div>
    );
  };

  return (
    <div className="flex flex-col gap-6">
      {embedded ? null : (
        <header>
          <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.025em] sm:text-4xl text-ink">My requests</h1>
          <p className="mt-1 text-sm text-ink-2">
            Every trip you asked to join — click a card to open the trip page, or withdraw while you wait.
          </p>
        </header>
      )}

      {open.length > 0 ? (
        <section>
          <SectionTitle icon={<Clock size={20} />}>
            <span className="text-lg">Waiting on hosts ({open.length})</span>
          </SectionTitle>
          <div className="flex flex-col gap-2">
            {open.map((row) => card(row, true))}
          </div>
        </section>
      ) : null}

      {history.length > 0 ? (
        <section>
          <SectionTitle icon={<SealCheck size={20} />}>
            <span className="text-lg">History ({history.length})</span>
          </SectionTitle>
          <div className="flex flex-col gap-2">
            {history.map((row) => card(row, false))}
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

      <ConfirmDialog
        open={withdrawTarget !== null}
        title="Withdraw this request?"
        note={
          withdrawTarget
            ? `Your request to join ${withdrawTarget.trek_title} will be withdrawn. The host won't see it anymore — you can always ask again later.`
            : undefined
        }
        confirmLabel="Withdraw"
        busy={withdraw.isPending}
        onConfirm={() => withdrawTarget && withdraw.mutate(withdrawTarget.id)}
        onCancel={() => setWithdrawTarget(null)}
      />
    </div>
  );
}
