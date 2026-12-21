/** Public trek preview: details + request-to-join for listed treks. */

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, CalendarDots, MapPin, Users } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { useAuth } from "../auth/AuthContext";
import { useToast } from "../components/Toast";
import { formatDateRange, formatMoney } from "../lib/format";
import { ApiError } from "../api/client";
import { Avatar, Badge, Button, DIFFICULTY_TONES, GlassCard, SectionTitle, Skeleton, STATUS_TONES, Textarea } from "../components/ui";

export function TrekPreview() {
  const { slug = "" } = useParams();
  const { user } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const [message, setMessage] = useState("");

  const { data: trek, isLoading } = useQuery({
    queryKey: ["public-trek", slug],
    queryFn: () => api.getPublicTrek(slug),
  });

  const joinRequest = useMutation({
    mutationFn: () => api.requestJoin(slug, message.trim()),
    onSuccess: () => toast.success("Join request sent — the organizers will review it."),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not send the request."),
  });

  if (isLoading) {
    return <Skeleton className="h-96" />;
  }
  if (!trek) {
    return null;
  }

  return (
    <div className="flex flex-col gap-6">
      <Link to="/treks" className="press flex w-fit items-center gap-1.5 text-sm font-semibold text-ink-2 hover:text-ink">
        <ArrowLeft size={15} /> All treks
      </Link>

      <header className="rise">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={DIFFICULTY_TONES[trek.difficulty] ?? "muted"}>{trek.difficulty}</Badge>
          <Badge tone={STATUS_TONES[trek.status] ?? "muted"}>{trek.status}</Badge>
          {trek.cost_estimate ? <Badge tone="accent">{formatMoney(trek.cost_estimate, trek.currency)}</Badge> : null}
          {trek.spots_left !== null ? <Badge tone="info">{trek.spots_left} spots left</Badge> : null}
        </div>
        <h1 className="mt-3 text-3xl font-bold tracking-tight text-ink">{trek.title}</h1>
        <p className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-sm text-ink-2">
          <span className="flex items-center gap-1.5">
            <MapPin size={15} className="text-muted" /> {trek.location || "Location TBD"}
          </span>
          <span className="flex items-center gap-1.5">
            <CalendarDots size={15} className="text-muted" /> {formatDateRange(trek.start_date, trek.end_date)}
          </span>
          <span className="flex items-center gap-1.5">
            <Users size={15} className="text-muted" /> {trek.member_count} participants
          </span>
        </p>
      </header>

      <div className="grid gap-6 lg:grid-cols-[2fr,1fr]">
        <GlassCard>
          <SectionTitle>About this trek</SectionTitle>
          <p className="whitespace-pre-line text-[15px] leading-relaxed text-ink-2">
            {trek.description || "The organizers haven't written a description yet."}
          </p>
        </GlassCard>

        <div className="flex flex-col gap-4">
          <GlassCard>
            <SectionTitle>Hosted by</SectionTitle>
            <Link to={`/host/${trek.host_id}`} className="press flex items-center gap-3 rounded-xl border border-line bg-glass-2 p-3 hover:border-line-strong">
              <Avatar name={trek.host_name} url={trek.host_avatar} size={44} />
              <div>
                <p className="font-semibold text-ink">{trek.host_name}</p>
                <p className="text-xs text-accent">View host profile & reviews →</p>
              </div>
            </Link>
          </GlassCard>

          {user ? (
            <GlassCard>
              <SectionTitle>Want to join?</SectionTitle>
              <p className="mb-3 text-sm text-ink-2">
                The organizers review every request. Have a join code instead? It adds you instantly.
              </p>
              <Textarea
                rows={3}
                placeholder="Anything the organizers should know… (optional)"
                value={message}
                onChange={(event) => setMessage(event.target.value)}
              />
              <Button
                variant="primary"
                full
                busy={joinRequest.isPending}
                onClick={() => joinRequest.mutate()}
                className="mt-3"
              >
                Request to join
              </Button>
            </GlassCard>
          ) : (
            <GlassCard>
              <SectionTitle>Want to join?</SectionTitle>
              <p className="mb-3 text-sm text-ink-2">Sign in to request a spot or use a join link.</p>
              <Button variant="primary" full onClick={() => navigate("/login", { state: { next: `/treks/${slug}` } })}>
                Sign in to continue
              </Button>
            </GlassCard>
          )}
        </div>
      </div>
    </div>
  );
}
