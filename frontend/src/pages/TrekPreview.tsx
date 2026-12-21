/** Public trek preview: details + request-to-join + participant reviews. */

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, CalendarDots, MapPin, Star, Users } from "@phosphor-icons/react";

import * as api from "../api/auth";
import * as reviewsApi from "../api/reviews";
import { useAuth } from "../auth/AuthContext";
import { useToast } from "../components/Toast";
import { formatDateRange, formatDateTime, formatMoney } from "../lib/format";
import { ApiError } from "../api/client";
import {
  Avatar,
  Badge,
  Button,
  DIFFICULTY_TONES,
  EmptyState,
  GlassCard,
  SectionTitle,
  Skeleton,
  StarRow,
  STATUS_TONES,
  Textarea,
} from "../components/ui";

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

      <TrekReviews slug={slug} />
    </div>
  );
}

/* ------------------------------- Trek reviews ------------------------------ */

function TrekReviews({ slug }: { slug: string }) {
  const { user } = useAuth();
  const toast = useToast();
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [replyTo, setReplyTo] = useState<number | null>(null);
  const [replyText, setReplyText] = useState("");

  const reviews = useQuery({
    queryKey: ["trek-reviews", slug],
    queryFn: () => reviewsApi.listTrekReviews(slug),
  });

  // my_role arrives with the member detail (only when signed in).
  const detail = useQuery({
    queryKey: ["trek", slug],
    queryFn: () => api.getTrek(slug),
    enabled: Boolean(user),
    retry: false,
  });

  const submit = useMutation({
    mutationFn: () => reviewsApi.createTrekReview(slug, { rating, comment: comment.trim() }),
    onSuccess: () => {
      toast.success("Review posted — thanks!");
      setComment("");
      void reviews.refetch();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not post the review."),
  });

  const reply = useMutation({
    mutationFn: (reviewId: number) => reviewsApi.replyToTrekReview(reviewId, replyText.trim()),
    onSuccess: () => {
      toast.success("Reply posted.");
      setReplyTo(null);
      setReplyText("");
      void reviews.refetch();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not reply."),
  });

  const isParticipant = detail.data?.my_role === "PARTICIPANT";
  const isTrekHost = detail.data?.is_host === true;
  const items = reviews.data?.items ?? [];

  return (
    <section className="flex flex-col gap-4">
      <SectionTitle>
        <span className="text-lg">
          Trek reviews {reviews.data?.total ? `(${reviews.data.total})` : ""}
        </span>
      </SectionTitle>

      {reviews.isLoading ? (
        <Skeleton className="h-32" />
      ) : items.length === 0 && !isParticipant ? (
        <EmptyState title="No reviews yet" note="Participants rate this trek here after it's done." />
      ) : (
        <div className="flex flex-col gap-3">
          {isParticipant ? (
            <GlassCard>
              <p className="mb-2 text-sm font-semibold text-ink-2">Rate this trek</p>
              <div className="flex items-center gap-1" role="radiogroup" aria-label="Rating">
                {[1, 2, 3, 4, 5].map((slot) => (
                  <button
                    key={slot}
                    type="button"
                    role="radio"
                    aria-checked={rating === slot}
                    aria-label={`${slot} star${slot > 1 ? "s" : ""}`}
                    onClick={() => setRating(slot)}
                    className="press"
                  >
                    <Star size={24} weight={slot <= rating ? "fill" : "regular"} className={slot <= rating ? "text-warn" : "text-muted"} />
                  </button>
                ))}
              </div>
              <Textarea
                rows={2}
                placeholder="How was the route, the pace, the views?"
                value={comment}
                onChange={(event) => setComment(event.target.value)}
                className="mt-3"
              />
              <div className="mt-3 flex justify-end">
                <Button
                  variant="primary"
                  className="min-h-9"
                  busy={submit.isPending}
                  disabled={!comment.trim()}
                  onClick={() => submit.mutate()}
                >
                  Post review
                </Button>
              </div>
            </GlassCard>
          ) : null}

          {items.map((review) => (
            <GlassCard key={review.id}>
              <div className="flex items-start gap-3">
                <Avatar
                  name={review.is_anonymous || !review.author ? "Anonymous" : review.author.display_name}
                  url={review.is_anonymous ? null : review.author?.avatar_url}
                  size={38}
                />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-ink">
                      {review.is_anonymous || !review.author ? "Anonymous participant" : review.author.display_name}
                    </span>
                    <StarRow rating={review.rating} />
                    <span className="text-[11px] text-muted">{formatDateTime(review.created_at)}</span>
                  </div>
                  <p className="mt-1.5 text-[15px] leading-relaxed text-ink-2">{review.comment}</p>

                  {review.host_reply ? (
                    <div className="mt-3 rounded-xl border border-accent/25 bg-accent/10 p-3">
                      <p className="text-[11px] font-semibold tracking-wide text-accent uppercase">Host replied</p>
                      <p className="mt-1 text-sm text-ink-2">{review.host_reply}</p>
                    </div>
                  ) : isTrekHost ? (
                    replyTo === review.id ? (
                      <div className="mt-3">
                        <Textarea
                          rows={2}
                          placeholder="Reply as the host…"
                          value={replyText}
                          onChange={(event) => setReplyText(event.target.value)}
                        />
                        <div className="mt-2 flex justify-end gap-2">
                          <Button className="min-h-9" onClick={() => setReplyTo(null)}>Cancel</Button>
                          <Button
                            variant="primary"
                            className="min-h-9"
                            busy={reply.isPending}
                            disabled={!replyText.trim()}
                            onClick={() => reply.mutate(review.id)}
                          >
                            Reply
                          </Button>
                        </div>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setReplyTo(review.id)}
                        className="press mt-2 text-[13px] font-semibold text-accent hover:underline"
                      >
                        Reply as host
                      </button>
                    )
                  ) : null}
                </div>
              </div>
            </GlassCard>
          ))}
        </div>
      )}
    </section>
  );
}
