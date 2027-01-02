/** One open join request with Approve and Reject: on the Hosting page and in a trip's Requests tab. */

import { useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle, X } from "@phosphor-icons/react";

import type { JoinRequest } from "../api/auth";
import { formatDateTime, GENDER_LABELS } from "../lib/format";
import { Avatar, Badge, Button, GlassCard } from "./ui";

export function JoinRequestCard({
  request,
  tripFull,
  showTrip = false,
  busy,
  onDecide,
}: {
  request: JoinRequest;
  tripFull: boolean;
  /** Names the trip, for lists that mix several. */
  showTrip?: boolean;
  busy: boolean;
  onDecide: (action: "approve" | "reject", note?: string) => void;
}) {
  const [note, setNote] = useState<string>();
  const waitlisted = request.status === "WAITLISTED";
  return (
    <GlassCard>
      <div className="flex flex-wrap items-center gap-3">
        <Avatar name={request.display_name} url={request.avatar_url} size={42} />
        {/* The basis makes the buttons wrap below on phones. */}
        <div className="min-w-0 flex-1 basis-48">
          <div className="flex flex-wrap items-center gap-2">
            <Link to={`/people/${request.user_id}`} className="min-w-0 font-semibold break-words text-ink underline decoration-line-strong underline-offset-4 hover:text-accent">
              {request.display_name}
            </Link>
            <Badge tone={waitlisted ? "warn" : "accent"}>{waitlisted ? "Waitlisted" : "Pending"}</Badge>
            {request.was_removed ? <Badge tone="danger">Removed earlier</Badge> : null}
          </div>
          {showTrip ? (
            <p className="mt-0.5 text-sm break-words text-ink-2">
              wants to join{" "}
              <Link to={`/organize/${request.trek_slug}?tab=requests`} className="font-semibold text-ink hover:text-accent">
                {request.trek_title}
              </Link>
            </p>
          ) : null}
          {request.message ? <p className="mt-0.5 text-sm break-words text-ink-2">{request.message}</p> : null}
          {request.share_health_info ? (
            <p className="mt-0.5 text-xs font-semibold text-on">✔ Shares safety details with you</p>
          ) : null}
          {request.personal ? (
            <p className="mt-0.5 text-xs break-words text-ink-2">
              {[
                request.personal.full_name,
                GENDER_LABELS[request.personal.gender],
                request.personal.age ? `${request.personal.age} years` : "",
                request.personal.city,
                request.personal.state,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          ) : null}
          <p className="text-xs text-muted">{formatDateTime(request.created_at)}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="primary"
            className="min-h-9 px-3.5"
            disabled={waitlisted && tripFull}
            busy={busy}
            onClick={() => onDecide("approve", note)}
          >
            <CheckCircle size={15} /> Approve
          </Button>
          <Button variant="danger" className="min-h-9 px-3.5" disabled={busy} onClick={() => onDecide("reject", note)}>
            <X size={15} /> Reject
          </Button>
        </div>
      </div>
      <input
        type="text"
        aria-label={`Note for ${request.display_name}`}
        placeholder="Note to them (optional)"
        value={note ?? ""}
        onChange={(event) => setNote(event.target.value)}
        className="mt-3 min-h-11 w-full rounded-2xl border border-line bg-glass-2 px-4 py-2.5 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none focus:ring-3 focus:ring-accent/20"
      />
      {waitlisted && tripFull ? (
        <p className="mt-1.5 text-xs text-warn">
          Trip is full — free a seat (raise max participants or remove a participant) to approve.
        </p>
      ) : null}
    </GlassCard>
  );
}
