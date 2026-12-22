/** Host public profile: identity, links, past trips, participant reviews. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Camera,
  ChatCircleDots,
  EnvelopeSimple,
  Globe,
  InstagramLogo,
  Mountains,
  Phone,
  Star,
  WhatsappLogo,
  XLogo,
  YoutubeLogo,
} from "@phosphor-icons/react";

import { getHostProfile, createReview, replyToReview, type HostLinkKind } from "../api/host";
import { useAuth } from "../auth/AuthContext";
import { useToast } from "../components/Toast";
import { ApiError } from "../api/client";
import { formatDate } from "../lib/format";
import { setDocumentMeta } from "../lib/seo";
import { TrekCard } from "../components/TrekCard";
import { Avatar, Badge, Button, EmptyState, GlassCard, SectionTitle, Skeleton, StarRow, Textarea } from "../components/ui";

const LINK_META: Record<HostLinkKind, { label: string; icon: React.ReactNode; href: (value: string) => string }> = {
  WEBSITE: { label: "Website", icon: <Globe size={17} />, href: (v) => (v.startsWith("http") ? v : `https://${v}`) },
  INSTAGRAM: { label: "Instagram", icon: <InstagramLogo size={17} />, href: (v) => `https://instagram.com/${v.replace(/^@/, "")}` },
  YOUTUBE: { label: "YouTube", icon: <YoutubeLogo size={17} />, href: (v) => (v.startsWith("http") ? v : `https://youtube.com/@${v}`) },
  X: { label: "X", icon: <XLogo size={17} />, href: (v) => `https://x.com/${v.replace(/^@/, "")}` },
  WHATSAPP: { label: "WhatsApp", icon: <WhatsappLogo size={17} />, href: (v) => `https://wa.me/${v.replace(/[^\d]/g, "")}` },
  EMAIL: { label: "Email", icon: <EnvelopeSimple size={17} />, href: (v) => `mailto:${v}` },
  PHONE: { label: "Phone", icon: <Phone size={17} />, href: (v) => `tel:${v}` },
  OTHER: { label: "Link", icon: <Globe size={17} />, href: (v) => (v.startsWith("http") ? v : `https://${v}`) },
};

// StarRow now lives in components/ui.tsx (shared with the trip review UI).

function ReviewForm({ hostId, onDone }: { hostId: number; onDone: () => void }) {
  const toast = useToast();
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [anonymous, setAnonymous] = useState(false);
  const [images, setImages] = useState<File[]>([]);
  const fileRef = useRef<HTMLInputElement>(null);

  const submit = useMutation({
    mutationFn: () => createReview(hostId, { rating, comment: comment.trim(), is_anonymous: anonymous }, images),
    onSuccess: () => {
      toast.success("Review posted — thanks for the signal!");
      onDone();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not post the review."),
  });

  return (
    <GlassCard>
      <SectionTitle icon={<Star size={20} />}>Leave a review</SectionTitle>
      <p className="-mt-2 mb-3 text-xs text-muted">Only participants of this host's trips can review.</p>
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
            <Star size={26} weight={slot <= rating ? "fill" : "regular"} className={slot <= rating ? "text-warn" : "text-muted"} />
          </button>
        ))}
      </div>
      <Textarea
        rows={3}
        placeholder="How was the host's planning, communication, on-trail decisions?"
        value={comment}
        onChange={(event) => setComment(event.target.value)}
        className="mt-3"
      />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => fileRef.current?.click()}
          className="press flex items-center gap-2 rounded-2xl border border-line bg-glass-2 px-3.5 py-2 text-[13px] font-semibold text-ink-2 hover:text-ink"
        >
          <Camera size={15} /> {images.length ? `${images.length} photo(s)` : "Add photos"}
        </button>
        <input
          ref={fileRef}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          multiple
          className="hidden"
          onChange={(event) => setImages(Array.from(event.target.files ?? []).slice(0, 3))}
        />
        <label className="flex items-center gap-2 text-[13px] text-ink-2">
          <input
            type="checkbox"
            checked={anonymous}
            onChange={(event) => setAnonymous(event.target.checked)}
            className="size-4 accent-accent"
          />
          Post anonymously
        </label>
      </div>
      <div className="mt-4 flex justify-end">
        <Button
          variant="primary"
          busy={submit.isPending}
          disabled={!comment.trim() || rating === 0}
          onClick={() => submit.mutate()}
        >
          Post review
        </Button>
      </div>
    </GlassCard>
  );
}

function HostReplyForm({ reviewId, onDone }: { reviewId: number; onDone: () => void }) {
  const toast = useToast();
  const [reply, setReply] = useState("");

  const submit = useMutation({
    mutationFn: () => replyToReview(reviewId, reply.trim()),
    onSuccess: () => {
      toast.success("Reply posted.");
      onDone();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not reply."),
  });

  return (
    <div className="mt-3 border-t border-line/60 pt-3">
      <Textarea
        rows={2}
        placeholder="Respond to this review as the host…"
        value={reply}
        onChange={(event) => setReply(event.target.value)}
      />
      <div className="mt-2 flex justify-end">
        <Button
          variant="primary"
          className="min-h-9"
          busy={submit.isPending}
          disabled={!reply.trim()}
          onClick={() => submit.mutate()}
        >
          Reply
        </Button>
      </div>
    </div>
  );
}

export function HostProfile() {
  const { userId = "" } = useParams();
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [replyTo, setReplyTo] = useState<number | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["host-profile", userId, page],
    queryFn: () => getHostProfile(userId, page),
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["host-profile", userId] });
  };

  if (isLoading) {
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-40" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  if (!data) return null;

  // AEO/SEO: host profiles get their own indexable summary.
  setDocumentMeta({
    title: `${data.display_name} — trip host profile`,
    description: `${data.display_name} hosts treks and trips on TrailHunt${data.bio ? ` — ${data.bio.slice(0, 160)}` : ""}. ${data.stats.treks_hosted} trips hosted, ${data.stats.avg_rating ?? "—"} average rating.`,
    path: `/host/${userId}`,
  });

  return (
    <div className="flex flex-col gap-6">
      <GlassCard className="flex flex-col items-start gap-5 sm:flex-row">
        <Avatar name={data.display_name} url={data.avatar_url} size={84} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.025em] sm:text-4xl text-ink">{data.display_name}</h1>
            <Badge tone="accent">
              <Mountains size={11} weight="fill" /> Host
            </Badge>
          </div>
          {data.stats.avg_rating ? (
            <p className="mt-1 flex items-center gap-2 text-sm text-ink-2">
              <StarRow rating={Math.round(Number(data.stats.avg_rating))} />
              {Number(data.stats.avg_rating).toFixed(1)} · {data.stats.review_count} review
              {data.stats.review_count === 1 ? "" : "s"}
            </p>
          ) : null}
          <p className="mt-2 max-w-xl text-[15px] leading-relaxed text-ink-2">{data.bio || "This host hasn't written a bio yet."}</p>

          {data.links.length > 0 ? (
            <div className="mt-4 flex flex-wrap gap-2">
              {data.links.map((link) => {
                const meta = LINK_META[link.kind] ?? LINK_META.OTHER;
                return (
                  <a
                    key={link.id}
                    href={meta.href(link.value)}
                    target={link.kind === "EMAIL" || link.kind === "PHONE" ? undefined : "_blank"}
                    rel="noopener noreferrer"
                    className="press flex items-center gap-2 rounded-full border border-line bg-glass-2 px-3.5 py-2 text-[13px] font-semibold text-ink-2 hover:border-line-strong hover:text-ink"
                  >
                    <span className="text-on">{meta.icon}</span>
                    {link.label || meta.label}
                  </a>
                );
              })}
            </div>
          ) : null}
        </div>
        <div className="well flex w-full items-baseline justify-center gap-2 rounded-2xl px-5 py-3 text-center sm:w-auto sm:flex-col sm:items-center sm:gap-0.5">
          <p className="tabular text-2xl font-bold text-ink">{data.stats.treks_hosted}</p>
          <p className="text-sm whitespace-nowrap text-ink-2">Trips hosted</p>
        </div>
      </GlassCard>

      {data.treks.length > 0 ? (
        <section>
          <SectionTitle icon={<Mountains size={20} />}>
            <span className="text-lg">Hosted trips</span>
          </SectionTitle>
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {data.treks.map((trek) => (
              <TrekCard key={trek.slug} trek={trek} />
            ))}
          </div>
        </section>
      ) : null}

      <section>
        <SectionTitle icon={<ChatCircleDots size={20} />}>
          <span className="text-lg">Participant reviews</span>
        </SectionTitle>

        <div className="flex flex-col gap-4">
          {data.can_review ? <ReviewForm hostId={data.user_id} onDone={refresh} /> : null}

          {data.reviews.items.length === 0 && !data.can_review ? (
            <EmptyState title="No reviews yet" note="Reviews appear here once participants rate this host." />
          ) : null}

          {data.reviews.items.map((review) => (
            <GlassCard key={review.id}>
              <div className="flex items-start gap-3">
                {review.is_anonymous || !review.author ? (
                  <Avatar name="Anonymous" size={40} />
                ) : (
                  <Avatar name={review.author.display_name} url={review.author.avatar_url} size={40} />
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-ink">
                      {review.is_anonymous || !review.author ? "Anonymous participant" : review.author.display_name}
                    </span>
                    <StarRow rating={review.rating} />
                    {review.trek_title ? <Badge tone="muted">{review.trek_title}</Badge> : null}
                    <span className="text-[11px] text-muted">{formatDate(review.created_at)}</span>
                  </div>
                  <p className="mt-1.5 text-[15px] leading-relaxed text-ink-2">{review.comment}</p>

                  {review.images.length > 0 ? (
                    <div className="mt-3 flex gap-2 overflow-x-auto no-scrollbar">
                      {review.images.map((image) => (
                        <img
                          key={image}
                          src={image}
                          alt="Review photo"
                          loading="lazy"
                          className="h-24 w-32 shrink-0 rounded-xl border border-line object-cover"
                        />
                      ))}
                    </div>
                  ) : null}

                  {review.host_reply ? (
                    <div className="mt-3 rounded-xl border border-accent/25 bg-accent/10 p-3">
                      <p className="text-[11px] font-semibold tracking-wide text-accent uppercase">Host replied</p>
                      <p className="mt-1 text-sm text-ink-2">{review.host_reply}</p>
                    </div>
                  ) : data.is_my_profile && user ? (
                    replyTo === review.id ? (
                      <HostReplyForm reviewId={review.id} onDone={() => { setReplyTo(null); refresh(); }} />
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

        {data.reviews.pages > 1 ? (
          <div className="mt-4 flex items-center justify-center gap-3">
            <Button variant="secondary" disabled={page <= 1} onClick={() => setPage((current) => current - 1)}>
              Newer
            </Button>
            <span className="tabular text-sm text-ink-2">
              {page} / {data.reviews.pages}
            </span>
            <Button
              variant="secondary"
              disabled={page >= data.reviews.pages}
              onClick={() => setPage((current) => current + 1)}
            >
              Older
            </Button>
          </div>
        ) : null}
      </section>
    </div>
  );
}

export const _keepLink = Link;
