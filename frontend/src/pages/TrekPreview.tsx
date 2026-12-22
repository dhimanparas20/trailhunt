/** Public trip preview: details + host-chosen sections + request-to-join + participant reviews. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, BellSimpleRinging, CalendarDots, DownloadSimple, MapPin, ShareNetwork, Star, Users, Warning } from "@phosphor-icons/react";

import * as api from "../api/auth";
import * as reviewsApi from "../api/reviews";
import { useAuth } from "../auth/AuthContext";
import { useToast } from "../components/Toast";
import { enablePush, getPushState, type PushState } from "../lib/notifications";
import { formatDateRange, formatDateTime, formatMoney, MONEY_SAFETY_NOTICE } from "../lib/format";
import { setDocumentMeta } from "../lib/seo";
import { ApiError } from "../api/client";
import { Markdown } from "../components/Markdown";
import { TrekMapCard } from "../components/TrekMapCard";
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

const PREVIEW_TABS = [
  { key: "overview", label: "Overview" },
  { key: "highlights", label: "Highlights" },
  { key: "itinerary", label: "Itinerary" },
  { key: "packing", label: "Packing" },
  { key: "reviews", label: "Reviews" },
] as const;

type PreviewTab = (typeof PREVIEW_TABS)[number]["key"];

export function TrekPreview() {
  const { slug = "" } = useParams();
  const { user } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [message, setMessage] = useState("");
  const [tab, setTab] = useState<PreviewTab>("overview");
  const [confirmJoin, setConfirmJoin] = useState(false);
  const [shareHealth, setShareHealth] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const [leaveReason, setLeaveReason] = useState("");

  const { data: trek, isLoading } = useQuery({
    queryKey: ["public-trek", slug],
    queryFn: () => api.getPublicTrek(slug),
  });

  // Member detail (signed in only) — my_role drives the "You're in" card
  // so existing members never see a "Request to join" box again.
  const detail = useQuery({
    queryKey: ["trek", slug],
    queryFn: () => api.getTrek(slug),
    enabled: Boolean(user),
    retry: false,
  });
  const myRole: string | null | undefined = detail.data?.my_role;

  // My open join request on this trek (drives the Withdraw button). Shares
  // the exact cache key with the Requests page so mutations invalidate both.
  const myRequests = useQuery({
    queryKey: ["my-join-requests"],
    queryFn: () => api.listMyJoinRequests(),
    enabled: Boolean(user),
  });
  const openRequest = (myRequests.data?.items ?? []).find(
    (item) =>
      item.trek_slug === slug && (item.status === "PENDING" || item.status === "WAITLISTED"),
  );

  const withdraw = useMutation({
    mutationFn: () => api.withdrawJoinRequest(openRequest!.id),
    onSuccess: () => {
      toast.success("Request withdrawn.");
      void queryClient.invalidateQueries({ queryKey: ["my-join-requests"] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not withdraw."),
  });

  const joinRequest = useMutation({
    mutationFn: () => api.requestJoin(slug, message.trim(), shareHealth),
    onSuccess: () => {
      toast.success("Join request sent — the organizers will review it.");
      setConfirmJoin(false);
      setShareHealth(false);
      void queryClient.invalidateQueries({ queryKey: ["my-join-requests"] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not send the request."),
  });

  const leaveTrip = useMutation({
    mutationFn: () => api.leaveTrek(slug, leaveReason.trim()),
    onSuccess: () => {
      toast.success("You've left the trip — the host has been notified.");
      setConfirmLeave(false);
      setLeaveReason("");
      // Flip the sidebar back to the join box + refresh membership state.
      void queryClient.invalidateQueries({ queryKey: ["trek", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not leave the trip."),
  });

  if (isLoading) {
    return <Skeleton className="h-96" />;
  }
  if (!trek) {
    return null;
  }

  // AEO/SEO: every public trip page gets its own title/description/OG image.
  setDocumentMeta({
    title: `${trek.title} — ${trek.kind === "TREK" ? "trek" : "trip"} in ${trek.location || "India"}`,
    description:
      (trek.description || `Join ${trek.host_name}'s ${trek.kind === "TREK" ? "trek" : "trip"} on TrailHunt.`).slice(
        0,
        300,
      ),
    path: `/treks/${slug}`,
    image: trek.cover_image_url ? new URL(trek.cover_image_url, "https://trailhunt.in").toString() : undefined,
  });

  const hasItinerary = trek.itinerary_days.length > 0;
  const hasPacking = trek.shared_items.length > 0 || trek.personal_items.length > 0;
  const hasHighlights = trek.show_highlights && trek.highlights.length > 0;
  // Photos only — videos stay long-press/save-from-player.
  const highlightPhotos = hasHighlights ? trek.highlights.filter((h) => !h.is_video) : [];
  const photoCount = highlightPhotos.length;

  return (
    <div className="flex flex-col gap-6">
      <Link to="/treks" className="press flex w-fit items-center gap-1.5 text-sm font-semibold text-ink-2 hover:text-ink">
        <ArrowLeft size={15} /> All trips
      </Link>

      {/* Cover banner — the same image the browse cards use, big and inviting. */}
      {trek.cover_image_url ? (
        <figure className="rise relative overflow-hidden rounded-2xl border border-line">
          <img
            src={trek.cover_image_url}
            alt={`${trek.title} — cover`}
            className="h-52 w-full object-cover sm:h-72"
          />
          <div className="absolute inset-0 bg-gradient-to-t from-black/50 via-transparent to-transparent" />
          {trek.location ? (
            <figcaption className="absolute bottom-3 left-4 flex items-center gap-1.5 text-sm font-semibold text-white drop-shadow">
              <MapPin size={14} /> {trek.location}
            </figcaption>
          ) : null}
        </figure>
      ) : null}

      <header className="rise">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={DIFFICULTY_TONES[trek.difficulty] ?? "muted"}>{trek.difficulty}</Badge>
          <Badge tone={STATUS_TONES[trek.status] ?? "muted"}>{trek.status}</Badge>
          {trek.cost_estimate ? <Badge tone="accent">{formatMoney(trek.cost_estimate, trek.currency)}</Badge> : null}
          {trek.spots_left !== null ? <Badge tone="info">{trek.spots_left} spots left</Badge> : null}
        </div>
        <h1 className="mt-3 text-3xl font-bold tracking-tight text-ink">{trek.title}</h1>

        {/* Share this public listing — copy link, WhatsApp, native share */}
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={async () => {
              const url = window.location.origin + `/treks/${slug}`;
              try {
                await navigator.clipboard.writeText(url);
                toast.success("Public link copied — share it anywhere.");
              } catch {
                toast.error("Clipboard blocked — copy from the address bar.");
              }
            }}
            className="press flex items-center gap-1.5 rounded-full border border-line bg-glass-2 px-4 py-1.5 text-[13px] font-semibold text-ink-2 hover:text-ink"
          >
            <ShareNetwork size={14} /> Share trip
          </button>
          <a
            href={`https://wa.me/?text=${encodeURIComponent(`${trek.title} — plan, packing list, crew chat on TrailHunt: ${window.location.origin}/treks/${slug}`)}`}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => {
              void fetch(`${import.meta.env.VITE_API_BASE_URL || "http://localhost:8001"}/api/v1/treks/public/${slug}/share/`, { method: "POST" }).catch(() => null);
            }}
            className="press flex items-center gap-1.5 rounded-full border border-on/30 bg-on/10 px-4 py-1.5 text-[13px] font-semibold text-on hover:bg-on/20"
          >
            WhatsApp
          </a>
          {typeof navigator.share === "function" ? (
            <button
              type="button"
              onClick={() => {
                void navigator
                  .share({
                    title: trek.title,
                    text: trek.description?.slice(0, 120) ?? "Join this trip on TrailHunt.",
                    url: window.location.origin + `/treks/${slug}`,
                  })
                  .catch(() => null);
              }}
              className="press flex items-center gap-1.5 rounded-full border border-line bg-glass-2 px-4 py-1.5 text-[13px] font-semibold text-ink-2 hover:text-ink"
            >
              More…
            </button>
          ) : null}
        </div>
        <p className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-sm text-ink-2">
          {trek.map_location ? (
            <a
              href={`https://www.google.com/maps?q=${trek.map_location}`}
              target="_blank"
              rel="noopener noreferrer"
              className="press flex items-center gap-1.5 text-ink-2 underline decoration-accent/50 underline-offset-4 hover:text-accent hover:decoration-accent"
              aria-label={`Open ${trek.location || "the destination"} in Google Maps`}
            >
              <MapPin size={15} className="text-accent" /> {trek.location || "Location TBD"}
            </a>
          ) : (
            <span className="flex items-center gap-1.5">
              <MapPin size={15} className="text-muted" /> {trek.location || "Location TBD"}
            </span>
          )}
          <span className="flex items-center gap-1.5">
            <CalendarDots size={15} className="text-muted" /> {formatDateRange(trek.start_date, trek.end_date)}
          </span>
          <span className="flex items-center gap-1.5">
            <Users size={15} className="text-muted" /> {trek.member_count} participants
          </span>
        </p>
      </header>

      {/* Sectioned navigation */}
      <nav aria-label="Trip sections" className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-1">
        {PREVIEW_TABS.filter((entry) =>
          entry.key === "itinerary"
            ? hasItinerary
            : entry.key === "packing"
              ? hasPacking
              : entry.key === "highlights"
                ? hasHighlights
                : true,
        ).map((entry) => (
          <button
            key={entry.key}
            type="button"
            onClick={() => setTab(entry.key)}
            className={`press shrink-0 rounded-xl px-4 py-2.5 text-[13px] font-semibold ${
              tab === entry.key
                ? "bg-accent/15 text-accent ring-1 ring-accent/30 ring-inset"
                : "text-ink-2 hover:bg-glass-2 hover:text-ink"
            }`}
          >
            {entry.label}
          </button>
        ))}
      </nav>

      {/* Sidebar boxes (host, links, join) live on the Overview tab only —
          other sections get the full width. */}
      <div
        className={`grid items-start gap-6 ${
          tab === "overview" ? "lg:grid-cols-[2fr,1fr]" : ""
        }`}
      >
        <div className="flex flex-col gap-6">
          {tab === "overview" ? (
            <>
              <GlassCard>
                <SectionTitle>About this trip</SectionTitle>
                <p className="whitespace-pre-line text-[15px] leading-relaxed text-ink-2">
                  {trek.description || "The organizers haven't written a description yet."}
                </p>
              </GlassCard>

              {trek.announcements.length > 0 ? (
                <GlassCard>
                  <SectionTitle>Announcements</SectionTitle>
                  <ul className="flex flex-col gap-3">
                    {trek.announcements.map((item) => (
                      <li key={item.id} className="flex items-start gap-3">
                        <Avatar name={item.author_name} url={item.author_avatar} size={30} />
                        <div className="min-w-0 flex-1">
                          <p className="text-sm font-semibold text-ink">{item.author_name}</p>
                          <p className="text-[15px] leading-relaxed text-ink-2">{item.body}</p>
                          <p className="mt-0.5 text-xs text-muted">{formatDateTime(item.created_at)}</p>
                        </div>
                      </li>
                    ))}
                  </ul>
                </GlassCard>
              ) : null}
            </>
          ) : null}

          {tab === "highlights" && hasHighlights ? (
            <GlassCard>
              <SectionTitle>Trip highlights</SectionTitle>
              <div className="grid gap-4 sm:grid-cols-2">
                {trek.highlights.map((highlight) => (
                  <figure key={highlight.id} className="relative overflow-hidden rounded-2xl border border-line">
                    {highlight.is_video && highlight.video_url ? (
                      <video
                        src={highlight.video_url}
                        controls
                        playsInline
                        preload="metadata"
                        className="h-52 w-full bg-black object-cover sm:h-60"
                      />
                    ) : (
                      <img
                        src={highlight.image_url ?? ""}
                        alt={highlight.caption || "Trip highlight"}
                        className="h-52 w-full object-cover sm:h-60"
                      />
                    )}
                    {highlight.caption ? (
                      <figcaption className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/70 to-transparent p-3 text-sm font-semibold text-white">
                        {highlight.caption}
                      </figcaption>
                    ) : null}
                    {highlight.is_video ? null : (
                      <button
                        type="button"
                        aria-label="Download this photo"
                        title="Download"
                        onClick={() => void downloadHighlight(highlight.image_url, highlight.id)}
                        className="press absolute top-2 right-2 z-10 flex size-8 items-center justify-center rounded-full border border-line bg-black/45 text-white backdrop-blur-sm hover:border-line-strong hover:text-ink"
                      >
                        <DownloadSimple size={15} />
                      </button>
                    )}
                  </figure>
                ))}
              </div>
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs text-muted">Curated by the host — tap the ⤓ button on any photo to save it.</p>
                {photoCount > 1 ? (
                  <button
                    type="button"
                    onClick={() => void downloadAllHighlights(trek.highlights)}
                    className="press flex items-center gap-1.5 rounded-full border border-line bg-glass-2 px-3.5 py-1.5 text-[13px] font-semibold text-ink-2 hover:border-line-strong hover:text-ink"
                  >
                    <DownloadSimple size={14} /> Download all {photoCount} photos
                  </button>
                ) : null}
              </div>
            </GlassCard>
          ) : null}

          {tab === "itinerary" && hasItinerary ? (
            <GlassCard>
              <SectionTitle>Itinerary</SectionTitle>
              <ol className="flex flex-col gap-3">
                {trek.itinerary_days.map((day) => (
                  <li key={day.day_number} className="flex items-start gap-3">
                    <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-accent/15 font-mono text-xs font-semibold text-accent">
                      {day.day_number}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="flex flex-wrap items-center gap-2 font-semibold text-ink">
                        {day.title}
                        {day.altitude_m ? (
                          <Badge tone="muted">{day.altitude_m.toLocaleString("en-IN")} m</Badge>
                        ) : null}
                        {day.distance_km ? <Badge tone="muted">{day.distance_km} km</Badge> : null}
                        {day.stay ? <Badge tone="muted">{day.stay}</Badge> : null}
                      </p>
                      <div className="mt-1">
                        <Markdown>{day.description || "—"}</Markdown>
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
            </GlassCard>
          ) : null}

          {tab === "packing" && hasPacking ? (
            <GlassCard>
              <SectionTitle>What to bring</SectionTitle>
              {trek.shared_items.length > 0 ? (
                <>
                  <p className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">Shared gear</p>
                  <ul className="mb-4 flex flex-wrap gap-2">
                    {trek.shared_items.map((item, index) => (
                      <li key={index} className="rounded-full border border-line bg-glass-2 px-3.5 py-1.5 text-[13px] text-ink-2">
                        {item.name}
                        {item.quantity ? <span className="text-muted"> · {item.quantity}</span> : null}
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
              {trek.personal_items.length > 0 ? (
                <>
                  <p className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">Personal checklist</p>
                  <ul className="flex flex-wrap gap-2">
                    {trek.personal_items.map((item, index) => (
                      <li key={index} className="rounded-full border border-line bg-glass-2 px-3.5 py-1.5 text-[13px] text-ink-2">
                        {item.name}
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
            </GlassCard>
          ) : null}

          {tab === "reviews" ? <TrekReviews slug={slug} /> : null}
        </div>

        {/* Sidebar: map, host + join — Overview tab only */}
        {tab === "overview" ? (
          <div className="flex flex-col gap-4 lg:sticky lg:top-6">
            {trek.map_location ? (
              <div>
                <SectionTitle>Where</SectionTitle>
                <div className="mb-2">
                  <TrekMapCard location={trek.map_location} label={trek.location || "Meeting point"} />
                </div>
              </div>
            ) : null}
            {trek.links.length > 0 ? (
              <GlassCard>
                <SectionTitle>Links</SectionTitle>
                <ul className="flex flex-col gap-2">
                  {trek.links.map((link) => (
                    <li key={link.id}>
                      <a
                        href={link.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="press flex items-center gap-3 rounded-xl border border-line bg-glass-2 px-4 py-3 text-sm font-semibold text-ink hover:border-line-strong"
                      >
                        <span className="flex-1 truncate">{link.label}</span>
                        <span className="text-[11px] text-muted">{link.kind}</span>
                      </a>
                    </li>
                  ))}
                </ul>
              </GlassCard>
            ) : null}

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

            {myRole === "HOST" || myRole === "PARTICIPANT" || myRole === "HELD" ? (
              <GlassCard>
                <SectionTitle>
                  {myRole === "HELD" ? "Your spot is on hold" : "You're in this trip"}
                </SectionTitle>
                <p className="mb-3 text-sm text-ink-2">
                  {myRole === "HELD"
                    ? "The host put your participation on hold. You'll get access back the moment they reactivate you."
                    : "The trip workspace has everything — crew chat, packing, polls, expenses and announcements."}
                </p>
                <Button variant="primary" full onClick={() => navigate(`/trek/${slug}`)}>
                  {myRole === "HELD" ? "View the trip page" : "Open workspace"}
                </Button>
                {myRole !== "HELD" ? <PushOptIn context="crew updates" /> : null}
                {/* Participants can leave; hosts (incl. the creator) cannot. */}
                {myRole === "PARTICIPANT" ? (
                  <Button variant="danger" full className="mt-2" onClick={() => setConfirmLeave(true)}>
                    Leave trip
                  </Button>
                ) : null}
              </GlassCard>
            ) : user ? (
              <GlassCard>
                <SectionTitle>Want to join?</SectionTitle>
                <p className="mb-3 text-sm text-ink-2">
                  The organizers review every request. Have a join code instead? It adds you instantly.
                </p>
                <Textarea
                  rows={3}
                  label=""
                  aria-label="Message to the organizers"
                  placeholder="Anything the organizers should know… (optional)"
                  value={message}
                  onChange={(event) => setMessage(event.target.value)}
                />
                {openRequest ? (
                  <div className="mt-3">
                    <p className="mb-2 text-xs font-semibold text-accent">
                      Request {openRequest.status === "WAITLISTED" ? "waitlisted" : "pending"} — the host is reviewing it
                    </p>
                    <Button
                      variant="danger"
                      full
                      busy={withdraw.isPending}
                      onClick={() => withdraw.mutate()}
                    >
                      Withdraw request
                    </Button>
                    {/* The request is in — this is the natural moment to ask
                        for push permission (host approves → instant ping). */}
                    <PushOptIn context="the host's response" />
                  </div>
                ) : (
                  <>
                    <Button
                      variant="primary"
                      full
                      busy={joinRequest.isPending}
                      onClick={() => setConfirmJoin(true)}
                      className="mt-3"
                    >
                      {trek.auto_accept ? "Join instantly" : "Request to join"}
                    </Button>
                    {trek.auto_accept ? (
                      <p className="mt-2 text-center text-xs text-on">
                        Auto-accept is on — you join the moment you confirm.
                      </p>
                    ) : null}
                  </>
                )}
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
        ) : null}
      </div>

      {tab !== "reviews" ? <TrekReviews slug={slug} hidden /> : null}

      {/* Safety confirmation before actually sending a join request */}
      {confirmJoin ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Before you request to join"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onClick={(event) => {
            if (event.target === event.currentTarget) setConfirmJoin(false);
          }}
        >
          <GlassCard className="rise w-full max-w-md">
            <p className="flex items-center gap-2 text-lg font-bold text-ink">
              <Warning size={20} className="text-warn" /> Before you request to join
            </p>
            <p className="mt-3 rounded-xl border border-warn/30 bg-warn/10 p-3 text-sm leading-relaxed text-ink-2">
              {MONEY_SAFETY_NOTICE}
            </p>
            <p className="mt-3 text-sm text-muted">
              Verify <span className="font-semibold text-ink">{trek.host_name}</span> over a call or video chat before
              sharing any money, documents or personal details.
            </p>

            {/* Consent: the host may see my fitness/medical profile. */}
            <label
              className={`mt-3 flex cursor-pointer items-start gap-3 rounded-xl border p-3 ${
                trek.require_health_info && !shareHealth ? "border-warn/40 bg-warn/10" : "border-line bg-glass-2"
              }`}
            >
              <input
                type="checkbox"
                checked={shareHealth}
                onChange={(event) => setShareHealth(event.target.checked)}
                className="mt-0.5 size-4 shrink-0 accent-[var(--color-accent)]"
              />
              <span className="text-sm text-ink-2">
                Share my fitness & medical details with the host
                {trek.require_health_info ? (
                  <span className="ml-1.5 rounded-full bg-warn/20 px-2 py-0.5 text-[10px] font-bold text-warn uppercase tracking-wide">
                    Required
                  </span>
                ) : null}
                <span className="mt-0.5 block text-xs text-muted">
                  {trek.require_health_info
                    ? "This host requires it: your trekking experience, fitness ratings and medical notes go to this host. You cannot request to join without sharing."
                    : "Optional and off by default — your trekking experience, fitness ratings and medical notes (from your profile) go to this host only if you tick this. Nothing is shared otherwise."}
                </span>
              </span>
            </label>

            <div className="mt-5 flex gap-3">
              <Button full onClick={() => setConfirmJoin(false)}>
                Not yet
              </Button>
              <Button
                full
                variant="primary"
                busy={joinRequest.isPending}
                disabled={trek.require_health_info && !shareHealth}
                onClick={() => joinRequest.mutate()}
              >
                I understand — send request
              </Button>
            </div>
          </GlassCard>
        </div>
      ) : null}

      {/* Leave-trip confirmation — an optional note goes host-only. */}
      {confirmLeave ? (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Leave this trip"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onClick={(event) => {
            if (event.target === event.currentTarget) setConfirmLeave(false);
          }}
        >
          <GlassCard className="rise w-full max-w-md">
            <p className="flex items-center gap-2 text-lg font-bold text-ink">
              <Warning size={20} className="text-danger" /> Leave {trek.title}?
            </p>
            <p className="mt-3 text-sm text-ink-2">
              You'll lose access to the crew chat, packing list, polls and expenses. The host
              keeps a record that you left and is notified immediately.
            </p>
            <Textarea
              rows={3}
              label=""
              aria-label="Reason for leaving (optional, host-only)"
              placeholder="Anything the host should know… (optional, private to them)"
              value={leaveReason}
              onChange={(event) => setLeaveReason(event.target.value)}
              className="mt-3"
            />
            <div className="mt-5 flex gap-3">
              <Button full onClick={() => setConfirmLeave(false)}>
                Stay in the trip
              </Button>
              <Button
                full
                variant="danger"
                busy={leaveTrip.isPending}
                onClick={() => leaveTrip.mutate()}
              >
                Leave trip
              </Button>
            </div>
          </GlassCard>
        </div>
      ) : null}
    </div>
  );
}

/* ------------------------------- Trip reviews ------------------------------ */

function TrekReviews({ slug, hidden = false }: { slug: string; hidden?: boolean }) {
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

  if (hidden) return null;

  return (
    <section className="flex flex-col gap-4">
      <SectionTitle>
        <span className="text-lg">
          Trip reviews {reviews.data?.total ? `(${reviews.data.total})` : ""}
        </span>
      </SectionTitle>

      {reviews.isLoading ? (
        <Skeleton className="h-32" />
      ) : items.length === 0 && !isParticipant ? (
        <EmptyState title="No reviews yet" note="Participants rate this trip here after it's done." />
      ) : (
        <div className="flex flex-col gap-3">
          {isParticipant ? (
            <GlassCard>
              <p className="mb-2 text-sm font-semibold text-ink-2">Rate this trip</p>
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

/* ------------------------------- Downloads -------------------------------- */

/** Save a highlight photo. CORS-safe: fetch → blob → anchor; if the CDN
    blocks a cross-origin fetch, fall back to opening it in a new tab
    (desktop right-click / mobile long-press saves there). */
async function downloadHighlight(url: string | null, id: number) {
  if (!url) return;
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error("Fetch failed");
    const blob = await response.blob();
    const href = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = href;
    anchor.download = `trailhunt-highlight-${id}.jpg`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(href);
  } catch {
    window.open(url, "_blank", "noopener");
  }
}

/** Save every highlight photo in one tap. Downloads are staggered a beat
    apart so browsers don't swallow rapid-fire anchor clicks (Chrome asks
    once for "allow multiple downloads"). */
async function downloadAllHighlights(highlights: { id: number; image_url: string | null; is_video: boolean }[]) {
  const photos = highlights.filter((h) => !h.is_video && h.image_url);
  for (const photo of photos) {
    await downloadHighlight(photo.image_url, photo.id);
    await new Promise((resolve) => window.setTimeout(resolve, 450));
  }
}

/* ------------------------------- Push opt-in ------------------------------- */

const PUSH_DISMISS_KEY = "trailhunt-notif-dismissed";

/** Contextual "notify me" block — appears right where it matters (a pending
    join request, or the You're-in card). Shares the dismissal key with the
    landing banner: one "Not now" quiets every surface. */
function PushOptIn({ context }: { context: string }) {
  const toast = useToast();
  const [state, setState] = useState<PushState | null>(null);
  const [dismissed, setDismissed] = useState(true);

  useEffect(() => {
    if (localStorage.getItem(PUSH_DISMISS_KEY) === "1") return;
    setDismissed(false);
    let cancelled = false;
    void getPushState().then((next) => {
      if (!cancelled) setState(next);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  if (dismissed || !state || !state.supported || state.permission !== "default") return null;

  const enable = async () => {
    try {
      await enablePush();
      toast.success("Notifications on — you'll get a ping right here.");
      setState(await getPushState());
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not enable notifications.");
    }
  };

  return (
    <div className="mt-3 rounded-xl border border-info/30 bg-info/10 p-3">
      <p className="flex items-center gap-2 text-[13px] font-semibold text-ink">
        <BellSimpleRinging size={15} className="text-info shrink-0" /> Get pinged about {context}
      </p>
      <div className="mt-2 flex gap-2">
        <Button variant="primary" className="min-h-9 flex-1" onClick={() => void enable()}>
          Notify me
        </Button>
        <Button
          variant="secondary"
          className="min-h-9 px-3.5"
          onClick={() => {
            localStorage.setItem(PUSH_DISMISS_KEY, "1");
            setDismissed(true);
          }}
        >
          Not now
        </Button>
      </div>
    </div>
  );
}

