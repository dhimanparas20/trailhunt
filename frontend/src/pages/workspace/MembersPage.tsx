/** Members: the crew — display identity only (no emails, ever).
 * Hosts manage participants: promote to co-host, hold, activate, remove. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ArrowsClockwise, Crown, PauseCircle, PlayCircle, Prohibit, Users, XCircle } from "@phosphor-icons/react";

import * as api from "../../api/auth";
import { ApiError } from "../../api/client";
import { formatDate } from "../../lib/format";
import { useAuth } from "../../auth/AuthContext";
import { useToast } from "../../components/Toast";
import { useWorkspace } from "./TrekWorkspace";
import { Avatar, Badge, ConfirmDialog, EmptyState, GlassCard, Skeleton } from "../../components/ui";
import { Link } from "react-router-dom";

export function MembersPage() {
  const { trek, slug } = useWorkspace();
  const { user: me } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [removeId, setRemoveId] = useState<number | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["members", slug],
    queryFn: () => api.listMembers(slug),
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

  if (isLoading) {
    return (
      <div className="grid gap-3 sm:grid-cols-2">
        {[0, 1, 2, 3].map((key) => (
          <Skeleton key={key} className="h-24" />
        ))}
      </div>
    );
  }
  if (!data) return null;

  const canManage = trek.is_host || trek.is_platform_admin;
  const busy =
    promote.isPending || demote.isPending || hold.isPending || activate.isPending || remove.isPending;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2 text-sm text-muted">
        <Users size={16} /> {data.total} {data.total === 1 ? "participant" : "participants"}
        {canManage ? <span className="ml-1">· you manage this crew</span> : null}
      </div>

      {data.items.length === 0 ? (
        <EmptyState title="No members yet" />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {data.items.map((member) => (
            <GlassCard key={member.user_id} className="flex flex-col gap-3">
              <div className="flex items-start gap-3">
                <Avatar name={member.display_name} url={member.avatar_url} size={46} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="truncate font-semibold text-ink">{member.display_name}</p>
                    {member.role === "HOST" ? (
                      <Link to={`/host/${member.user_id}`}>
                        <Badge tone="accent">
                          <Crown size={11} weight="fill" /> Host · reviews
                        </Badge>
                      </Link>
                    ) : member.role === "HELD" ? (
                      <Badge tone="warn">
                        <PauseCircle size={11} weight="fill" /> On hold
                      </Badge>
                    ) : null}
                  </div>
                  {member.bio ? <p className="mt-1 line-clamp-2 text-sm text-ink-2">{member.bio}</p> : null}
                  <p className="mt-1.5 text-xs text-muted">Joined {formatDate(member.joined_at)}</p>
                </div>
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
            </GlassCard>
          ))}
        </div>
      )}

      <ConfirmDialog
        open={removeId !== null}
        title="Remove this participant?"
        note="They lose access to the trip immediately. They can request to rejoin."
        confirmLabel="Remove"
        danger
        busy={remove.isPending}
        onConfirm={() => removeId && remove.mutate(removeId)}
        onCancel={() => setRemoveId(null)}
      />

      {data.pages > 1 ? <p className="text-center text-xs text-muted">Showing page {data.page} of {data.pages}</p> : null}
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
