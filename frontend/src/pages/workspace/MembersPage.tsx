/** Members: the crew, each card opening a profile (never emails).
 * Hosts manage participants: promote to co-host, hold, activate, remove. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ArrowsClockwise, Crown, Heartbeat, MapPin, PauseCircle, PlayCircle, Prohibit, ShieldCheck, Users, XCircle } from "@phosphor-icons/react";

import * as api from "../../api/auth";
import { ApiError } from "../../api/client";
import { EXPERIENCE_LABELS, formatDate, GENDER_LABELS } from "../../lib/format";
import { useAuth } from "../../auth/AuthContext";
import { useToast } from "../../components/Toast";
import { useWorkspace } from "./TrekWorkspace";
import { GenderCounts, ConnectButton, GenderTag, PersonAvatar, placeOf } from "../../components/people";
import { Badge, Button, ConfirmDialog, Dialog, EmptyState, GlassCard, LoadError, Pagination, Skeleton } from "../../components/ui";
import { Link } from "react-router-dom";

export function MembersPage() {
  const { trek, slug } = useWorkspace();
  const { user: me } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [removeId, setRemoveId] = useState<number | null>(null);
  const [healthUserId, setHealthUserId] = useState<number | null>(null);
  const [confirmLeave, setConfirmLeave] = useState(false);

  const [page, setPage] = useState(1);
  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ["members", slug, page],
    queryFn: () => api.listMembers(slug, page),
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["members", slug] });
    void queryClient.invalidateQueries({ queryKey: ["trek", slug] });
  };

  const onError = (error: unknown) =>
    toast.error(error instanceof ApiError ? error.message : "That didn't work.");

  const promote = useMutation({
    mutationFn: (userId: number) => api.promoteMember(slug, userId),
    onSuccess: () => { toast.success("Promoted to co-host."); refresh(); },
    onError,
  });
  const demote = useMutation({
    mutationFn: (userId: number) => api.demoteMember(slug, userId),
    onSuccess: () => { toast.success("Demoted to participant."); refresh(); },
    onError,
  });
  const hold = useMutation({
    mutationFn: (userId: number) => api.holdMember(slug, userId),
    onSuccess: () => { toast.success("Put on hold — they lose access until reactivated."); refresh(); },
    onError,
  });
  const activate = useMutation({
    mutationFn: (userId: number) => api.activateMember(slug, userId),
    onSuccess: () => { toast.success("Access restored."); refresh(); },
    onError,
  });
  const remove = useMutation({
    mutationFn: (userId: number) => api.removeMember(slug, userId),
    onSuccess: () => { toast.success("Removed from the trip."); setRemoveId(null); refresh(); },
    onError,
  });
  const leaveTrip = useMutation({
    mutationFn: () => api.leaveTrek(slug, ""),
    onSuccess: () => {
      toast.success("You've left the trip — the host has been notified.");
      setConfirmLeave(false);
      // The workspace is member-only; bounce to the trip list.
      window.location.href = "/dashboard";
    },
    onError,
  });

  if (isLoading) {
    return (
      <div className="grid gap-3 sm:grid-cols-2">
        {[0, 1, 2, 3].map((key) => (
          <Skeleton key={key} className="h-24" />
        ))}
      </div>
    );
  }
  if (!data) return <LoadError title="Couldn't load the crew" busy={isFetching} onRetry={() => void refetch()} />;

  const canManage = trek.is_host || trek.is_platform_admin;
  // The creator runs the trip and cannot leave it; co-hosts can.
  const canLeave = trek.my_role === "PARTICIPANT" || (trek.my_role === "HOST" && trek.host_id !== me?.id);
  const busy =
    promote.isPending || demote.isPending || hold.isPending || activate.isPending || remove.isPending;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2 text-sm text-muted">
        <Users size={16} /> {data.total} {data.total === 1 ? "participant" : "participants"}
        <GenderCounts counts={trek.gender_counts} />
        {canManage ? <span className="ml-1">· you manage this crew</span> : null}
      </div>

      {data.items.length === 0 ? (
        <EmptyState title="No members yet" />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {data.items.map((member) => (
            <GlassCard key={member.user_id} className="flex flex-col gap-3">
              <Link
                to={`/people/${member.user_id}`}
                aria-label={`Open ${member.display_name}'s profile`}
                className="press flex flex-1 items-start gap-4 rounded-2xl"
              >
                <span className="pt-2.5 pl-0.5">
                  <PersonAvatar person={member} size={54} host={member.role === "HOST"} />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold text-ink">
                    {member.display_name}
                    {member.user_id === me?.id ? <span className="font-medium text-muted"> (you)</span> : null}
                  </p>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                    {member.role === "HOST" ? (
                      <Badge tone="warn">👑 {member.is_creator ? "Host" : "Co-host"}</Badge>
                    ) : member.role === "HELD" ? (
                      <Badge tone="warn">
                        <PauseCircle size={11} weight="fill" /> On hold
                      </Badge>
                    ) : null}
                    <GenderTag gender={member.gender} />
                  </div>
                  {placeOf(member) ? (
                    <p className="mt-2 flex items-center gap-1 text-[13px] text-ink-2">
                      <MapPin size={13} className="shrink-0 text-accent" />
                      <span className="truncate">{placeOf(member)}</span>
                    </p>
                  ) : null}
                  {member.bio ? <p className="mt-1 line-clamp-2 text-sm text-ink-2">{member.bio}</p> : null}
                  <p className="mt-1.5 text-xs text-muted">Joined {formatDate(member.joined_at)}</p>
                </div>
              </Link>
              <div className="flex flex-wrap gap-2 empty:hidden">
                <ConnectButton person={member} state={member.connection} />
              </div>

              {canManage && member.user_id !== me?.id && member.role !== "HELD" ? (
                <div className="flex flex-wrap gap-2 border-t border-line pt-3">
                  {member.role === "HOST" ? (
                    <ActionButton
                      icon={<ArrowsClockwise size={13} />}
                      label="Make participant"
                      busy={busy}
                      onClick={() => demote.mutate(member.user_id)}
                    />
                  ) : (
                    <ActionButton
                      icon={<Crown size={13} />}
                      label="Promote to host"
                      busy={busy}
                      tone="accent"
                      onClick={() => promote.mutate(member.user_id)}
                    />
                  )}
                  {member.role === "PARTICIPANT" ? (
                    <>
                      <ActionButton
                        icon={<PauseCircle size={13} />}
                        label="Put on hold"
                        busy={busy}
                        onClick={() => hold.mutate(member.user_id)}
                      />
                      <ActionButton
                        icon={<Prohibit size={13} />}
                        label="Remove"
                        busy={busy}
                        tone="danger"
                        onClick={() => setRemoveId(member.user_id)}
                      />
                    </>
                  ) : null}
                </div>
              ) : canManage && member.user_id !== me?.id && member.role === "HELD" ? (
                <div className="flex flex-wrap gap-2 border-t border-line pt-3">
                  <ActionButton
                    icon={<PlayCircle size={13} />}
                    label="Reactivate"
                    busy={busy}
                    tone="accent"
                    onClick={() => activate.mutate(member.user_id)}
                  />
                  <ActionButton
                    icon={<XCircle size={13} />}
                    label="Remove"
                    busy={busy}
                    tone="danger"
                    onClick={() => setRemoveId(member.user_id)}
                  />
                </div>
              ) : null}

              {/* Safety card: hosts open a participant's consented health details. */}
              {canManage && member.user_id !== me?.id && member.role !== "HELD" ? (
                <div className="mt-1">
                  <ActionButton
                    icon={<Heartbeat size={13} />}
                    label="Shared details"
                    busy={busy}
                    tone="accent"
                    onClick={() => setHealthUserId(member.user_id)}
                  />
                </div>
              ) : null}
            </GlassCard>
          ))}
        </div>
      )}

      {/* Host-only safety card: opens the consented member's details. */}
      {healthUserId !== null ? <SafetyCard slug={slug} userId={healthUserId} onClose={() => setHealthUserId(null)} /> : null}

      {canLeave ? (
        <GlassCard className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-semibold text-ink">Your membership</p>
            <p className="mt-0.5 text-xs text-muted">
              Leaving removes your workspace access immediately — the host is notified.
            </p>
          </div>
          <Button variant="danger" className="min-h-9 px-4" onClick={() => setConfirmLeave(true)}>
            Leave trip
          </Button>
        </GlassCard>
      ) : null}

      <ConfirmDialog
        open={removeId !== null}
        title="Remove this participant?"
        note="They lose access immediately, and the invite link stops working for them. They can only come back if a host approves their request."
        confirmLabel="Remove"
        danger
        busy={remove.isPending}
        onConfirm={() => removeId && remove.mutate(removeId)}
        onCancel={() => setRemoveId(null)}
      />

      <ConfirmDialog
        open={confirmLeave}
        title="Leave this trip?"
        note="You'll lose access to the crew chat, packing list, polls and expenses. The host keeps a record and is notified."
        confirmLabel="Leave trip"
        danger
        busy={leaveTrip.isPending}
        onConfirm={() => leaveTrip.mutate()}
        onCancel={() => setConfirmLeave(false)}
      />

      <Pagination page={page} pages={data.pages} onPage={setPage} />
    </div>
  );
}

function ActionButton({
  icon,
  label,
  onClick,
  busy,
  tone,
}: {
  icon: React.ReactNode;
  label: string;
  onClick: () => void;
  busy: boolean;
  tone?: "accent" | "danger";
}) {
  return (
    <button
      type="button"
      disabled={busy}
      onClick={onClick}
      className={`press flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12.5px] font-semibold transition-colors disabled:opacity-50 ${
        tone === "accent"
          ? "border-accent/30 bg-accent/10 text-accent hover:border-accent/60"
          : tone === "danger"
            ? "border-danger/30 bg-danger/10 text-danger hover:border-danger/60"
            : "border-line bg-glass-2 text-ink-2 hover:border-line-strong hover:text-ink"
      }`}
    >
      {icon} {label}
    </button>
  );
}

/** Host-only dialog: the consented safety & fitness details of one member. */
function SafetyCard({ slug, userId, onClose }: { slug: string; userId: number; onClose: () => void }) {
  const health = useQuery({
    queryKey: ["member-health", slug, userId],
    queryFn: () => api.getMemberHealth(slug, userId),
    retry: false,
  });

  // Only a refusal says something about the member; anything else is our failure.
  const denied = health.error instanceof ApiError && health.error.status === 403;

  return (
    <Dialog title="Shared details" header={false} className="max-w-md" onClose={onClose}>
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="flex items-center gap-2 text-lg font-bold text-ink">
              <ShieldCheck size={20} className="text-accent" /> Shared details
            </p>
            <p className="mt-0.5 text-sm text-muted">
              {health.data?.display_name ?? "…"} · shared with you at join time
            </p>
          </div>
          <button type="button" aria-label="Close" onClick={onClose} className="press -mt-2 -mr-2 flex size-11 shrink-0 items-center justify-center rounded-xl text-muted hover:text-ink">
            <XCircle size={16} />
          </button>
        </div>

        {health.isLoading ? (
          <div className="mt-5"><Skeleton className="h-40" /></div>
        ) : denied ? (
          <div className="mt-5 rounded-2xl border border-line bg-glass-2 p-4 text-center">
            <p className="text-sm font-semibold text-ink-2">This member chose not to share their details</p>
            <p className="mt-1 text-xs text-muted">
              You only see details people agreed to share when they joined.
            </p>
          </div>
        ) : !health.data ? (
          <div className="mt-5">
            <LoadError title="Couldn't load the details" busy={health.isFetching} onRetry={() => void health.refetch()} />
          </div>
        ) : (
          <div className="mt-5 flex flex-col gap-3">
            {health.data.personal ? (
              <>
                {health.data.personal.full_name ? <DetailRow label="Name" value={health.data.personal.full_name} /> : null}
                {health.data.personal.gender ? (
                  <DetailRow label="Gender" value={GENDER_LABELS[health.data.personal.gender] ?? health.data.personal.gender} />
                ) : null}
                {health.data.personal.age ? <DetailRow label="Age" value={`${health.data.personal.age} years`} /> : null}
                {health.data.personal.city || health.data.personal.state ? (
                  <DetailRow
                    label="From"
                    value={[health.data.personal.city, health.data.personal.state].filter(Boolean).join(", ")}
                  />
                ) : null}
              </>
            ) : null}
            {health.data.trekking_experience ? (
              <DetailRow label="Experience" value={EXPERIENCE_LABELS[health.data.trekking_experience] ?? health.data.trekking_experience} />
            ) : null}
            {Object.keys(health.data.fitness_ratings ?? {}).length > 0 ? (
              <div className="rounded-2xl border border-line bg-glass-2 px-4 py-3">
                <p className="text-xs font-semibold tracking-wide text-muted uppercase">Self-rated fitness (1-10)</p>
                <div className="mt-2 flex flex-wrap gap-4">
                  {Object.entries(health.data.fitness_ratings ?? {}).map(([key, value]) => (
                    <div key={key} className="text-center">
                      <p className="tabular text-lg font-bold text-accent">{value}</p>
                      <p className="text-[11px] text-muted capitalize">{key}</p>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}
            {health.data.blood_group ? <DetailRow label="Blood group" value={health.data.blood_group} /> : null}
            {health.data.allergies ? <DetailRow label="Allergies" value={health.data.allergies} /> : null}
            {health.data.medications ? <DetailRow label="Medications" value={health.data.medications} /> : null}
            {health.data.medical_notes ? <DetailRow label="Medical notes" value={health.data.medical_notes} /> : null}
            {health.data.phone ? <DetailRow label="Phone" value={health.data.phone} /> : null}
            {health.data.emergency_contact ? <DetailRow label="Emergency contact" value={health.data.emergency_contact} /> : null}
            {(health.data.height_cm && health.data.weight_kg) ? (
              <DetailRow label="Build" value={`${health.data.height_cm} cm · ${health.data.weight_kg} kg`} />
            ) : null}
          </div>
        )}

        <div className="mt-5 flex justify-end">
          <Button onClick={onClose}>Close</Button>
        </div>
    </Dialog>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-start justify-between gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
      <p className="shrink-0 text-xs font-semibold tracking-wide text-muted uppercase">{label}</p>
      <p className="min-w-0 flex-1 text-right text-sm font-semibold text-ink">{value}</p>
    </div>
  );
}
