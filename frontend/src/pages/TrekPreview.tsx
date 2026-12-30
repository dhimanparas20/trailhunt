/** Public trip preview: details + host-chosen sections + request-to-join + participant reviews. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Suspense, useEffect, useState } from "react";
import { Link, useNavigate, useParams, useLocation } from "react-router-dom";
import { ArrowLeft, BellSimpleRinging, CalendarDots, DownloadSimple, MapPin, ShareNetwork, Star, Users, Warning } from "@phosphor-icons/react";

import * as api from "../api/auth";
import * as reviewsApi from "../api/reviews";
import { useAuth } from "../auth/AuthContext";
import { DownloadDialog } from "../components/DownloadDialog";
import { JoinDetailsFields, PersonalConsent, SafetyConsent, useJoinDetails } from "../components/JoinDetails";
import { useToast } from "../components/Toast";
import { enablePush, getPushState, type PushState } from "../lib/notifications";
import { formatDateRange, formatDateTime, formatMoney, GENDER_LABELS, GENDER_POLICY_LABELS, MONEY_SAFETY_NOTICE } from "../lib/format";
import { breadcrumbs, setDocumentMeta, tripSummary } from "../lib/seo";
import { ApiError } from "../api/client";
import { Markdown } from "../components/Markdown";
import { lazyNamed } from "../lib/lazy";
import { GenderCounts, GenderPolicyBadge } from "../components/people";
import {
  Avatar,
  Badge,
  Button,
  Dialog,
  DIFFICULTY_TONES,
  EmptyState,
  GlassCard,
  LoadError,
  SectionTitle,
  Skeleton,
  StarRow,
  STATUS_TONES,
  Textarea,
} from "../components/ui";

const TrekMapCard = lazyNamed(() => import("../components/TrekMapCard"), "TrekMapCard");

const PREVIEW_TABS = [
  { key: "overview", label: "Overview" },
  { key: "highlights", label: "Highlights" },
  { key: "itinerary", label: "Itinerary" },
  { key: "packing", label: "Packing" },
  { key: "members", label: "Members" },
  { key: "polls", label: "Polls" },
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
  const [sharePersonal, setSharePersonal] = useState(false);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const [leaveReason, setLeaveReason] = useState("");

  const [downloads, setDownloads] = useState<api.TripHighlight[] | null>(null);
  const fromSearch = Boolean((useLocation().state as { fromSearch?: boolean } | null)?.fromSearch);
  const { data: trek, isLoading, error, isFetching, refetch } = useQuery({
    queryKey: ["public-trek", slug],
    queryFn: () => api.getPublicTrek(slug, fromSearch),
  });
  const details = useJoinDetails(
    { trek: slug },
    confirmJoin && Boolean(trek?.require_health_info || trek?.require_personal_info || (trek && trek.gender_policy !== "ANY")),
  );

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
    mutationFn: async () => {
      await details.save();
      return api.requestJoin(slug, message.trim(), { shareHealth, sharePersonal });
    },
    onSuccess: (request) => {
      if (request.status === "APPROVED") {
        toast.success("You're in! Welcome to the trip.");
        void queryClient.invalidateQueries({ queryKey: ["trek", slug] });
      } else toast.success("Join request sent. The host will review it.");
      setConfirmJoin(false);
      setShareHealth(false);
      setSharePersonal(false);
      void queryClient.invalidateQueries({ queryKey: ["my-join-requests"] });
    },
    onError: (error) => {
      toast.error(error instanceof ApiError ? error.message : "Could not send the request.");
      void details.refetch();
    },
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
    if (error instanceof ApiError && error.status === 404) {
      setDocumentMeta({ title: "Trip not found", description: "This trip is not public.", path: `/treks/${slug}`, noindex: true });
      return (
        <div className="flex flex-col items-center gap-5">
          <div className="w-full">
            <EmptyState title="Trip not found" note="It may have been deleted, or the host took it off the public list." />
          </div>
          <Link to="/treks" className="press flex min-h-11 items-center font-semibold text-accent">
            Browse other trips
          </Link>
        </div>
      );
    }
    return <LoadError title="Couldn't load this trip" busy={isFetching} onRetry={() => void refetch()} />;
  }
  const myGender = user?.profile.gender;
  const genderBlocked = trek.gender_policy !== "ANY" && Boolean(myGender) && myGender !== trek.gender_policy;

  const kindName = trek.kind === "TREK" ? "trek" : "trip";
  const summary = tripSummary(trek);
  const picture = trek.cover_image_url ? new URL(trek.cover_image_url, "https://trailhunt.in").toString() : undefined;
  setDocumentMeta({
    title: `${trek.title}: ${kindName} in ${trek.location || trek.state || "India"}`,
    description: summary,
    path: `/treks/${slug}`,
    image: picture,
    jsonLd: [
      {
        "@type": "TouristTrip",
        name: trek.title,
        description: summary,
        url: `https://trailhunt.in/treks/${slug}`,
        image: picture,
        itinerary: trek.itinerary_days.length
          ? {
              "@type": "ItemList",
              itemListElement: trek.itinerary_days.map((day, index) => ({
                "@type": "ListItem",
                position: index + 1,
                name: day.title || `Day ${day.day_number}`,
              })),
            }
          : undefined,
      },
      breadcrumbs(["Home", "/"], ["Trips", "/treks"], [trek.title, `/treks/${slug}`]),
    ],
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
        <figure className="surface rise relative rounded-[2rem] p-2.5 sm:p-3">
          <img
            src={trek.cover_image_url}
            alt={`${trek.title} — cover`}
            className="aspect-[4/3] w-full rounded-[1.4rem] object-cover sm:aspect-[21/9]"
          />
          {trek.location ? (
            <figcaption className="glass-photo absolute bottom-5 left-5 flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-semibold">
              <MapPin size={14} /> {trek.location}
            </figcaption>
          ) : null}
        </figure>
      ) : null}

      <header className="rise">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={DIFFICULTY_TONES[trek.difficulty] ?? "muted"}>{trek.difficulty}</Badge>
          <Badge tone={STATUS_TONES[trek.status] ?? "muted"}>{trek.status}</Badge>
          <GenderPolicyBadge policy={trek.gender_policy} />
          {trek.cost_estimate ? <Badge tone="accent">{formatMoney(trek.cost_estimate, trek.currency)}</Badge> : null}
          {trek.spots_left !== null ? <Badge tone="info">{trek.spots_left} spots left</Badge> : null}
        </div>
        <h1 className="mt-3 text-[clamp(2rem,7.5vw,3.5rem)] leading-[1.03] font-extrabold tracking-[-0.03em] text-ink">{trek.title}</h1>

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
            className="press flex items-center gap-1.5 min-h-10 rounded-full bg-glass-2 px-4 text-sm font-semibold text-ink-2 hover:text-ink"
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
            className="press flex items-center gap-1.5 min-h-10 rounded-full bg-on/10 px-4 text-sm font-semibold text-on hover:bg-on/20"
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
              className="press flex items-center gap-1.5 min-h-10 rounded-full bg-glass-2 px-4 text-sm font-semibold text-ink-2 hover:text-ink"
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
            <Users size={15} className="text-muted" /> {trek.member_count}{" "}
            {trek.member_count === 1 ? "participant" : "participants"}
            <GenderCounts counts={trek.gender_counts} className="ml-1" />
          </span>
        </p>
      </header>

      {/* Sectioned navigation */}
      <nav aria-label="Trip sections" className="tab-rail sticky top-[5.25rem] z-20">
        {PREVIEW_TABS.filter((entry) =>
          entry.key === "itinerary"
            ? hasItinerary
            : entry.key === "packing"
              ? hasPacking
              : entry.key === "highlights"
                ? hasHighlights
                : entry.key === "members"
                  ? trek.members.length > 0
                  : entry.key === "polls"
                    ? trek.polls.length > 0
                    : true,
        ).map((entry) => (
          <button
            key={entry.key}
            type="button"
            onClick={() => setTab(entry.key)}
            aria-current={tab === entry.key ? "page" : undefined}
            className="tab-key"
          >
            {entry.label}
          </button>
        ))}
      </nav>

      {/* Sidebar boxes (host, links, join) live on the Overview tab only —
          other sections get the full width. */}
      <div
        className={`grid items-start gap-6 ${
          tab === "overview" ? "lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]" : ""
        }`}
      >
        <div className="flex flex-col gap-6">
          {tab === "overview" ? (
            <>
              <GlassCard>
                <SectionTitle>About this trip</SectionTitle>
                <p className="whitespace-pre-line text-[15px] leading-relaxed text-ink-2">
                  {trek.description || "The host hasn't written a description yet."}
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
                        onClick={() => setDownloads([highlight])}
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
                    onClick={() => setDownloads(trek.highlights.filter((h) => !h.is_video))}
                    className="press flex items-center gap-1.5 rounded-full border border-line bg-glass-2 px-3.5 py-1.5 text-[13px] font-semibold text-ink-2 hover:border-line-strong hover:text-ink"
                  >
                    <DownloadSimple size={14} /> Download all {photoCount} photos
                  </button>
                ) : null}
              </div>
              {downloads ? (
                <DownloadDialog slug={trek.slug} items={downloads} isPublic onClose={() => setDownloads(null)} />
              ) : null}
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

          {tab === "members" ? (
            <GlassCard>
              <SectionTitle>Who's going</SectionTitle>
              <ul className="grid gap-3 sm:grid-cols-2">
                {trek.members.map((person, index) => (
                  <li key={index} className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
                    <Avatar name={person.display_name} url={person.avatar_url} size={40} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold text-ink">{person.display_name}</p>
                      <p className="text-xs text-muted">
                        {[person.is_host ? "👑 Host" : "", GENDER_LABELS[person.gender]].filter(Boolean).join(" · ") ||
                          "Participant"}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            </GlassCard>
          ) : null}

          {tab === "polls"
            ? trek.polls.map((poll) => {
                const total = poll.options.reduce((sum, option) => sum + option.votes, 0);
                return (
                  <GlassCard key={poll.id}>
                    <div className="flex items-start justify-between gap-3">
                      <p className="min-w-0 font-semibold break-words text-ink">{poll.question}</p>
                      <Badge tone={poll.closed ? "muted" : "accent"}>{poll.closed ? "Closed" : "Open"}</Badge>
                    </div>
                    <ul className="mt-3 flex flex-col gap-2">
                      {poll.options.map((option) => (
                        <li key={option.id} className="relative overflow-hidden rounded-xl border border-line px-4 py-2.5">
                          <span
                            aria-hidden
                            className="absolute inset-y-0 left-0 bg-accent/10"
                            style={{ width: `${total ? (option.votes / total) * 100 : 0}%` }}
                          />
                          <span className="relative flex justify-between gap-3 text-sm text-ink">
                            <span className="min-w-0 break-words">{option.text}</span>
                            <span className="tabular shrink-0 font-semibold text-ink-2">{option.votes}</span>
                          </span>
                        </li>
                      ))}
                    </ul>
                    <p className="mt-3 text-xs text-muted">Only people on the trip can vote.</p>
                  </GlassCard>
                );
              })
            : null}

          {tab === "reviews" ? <TrekReviews slug={slug} /> : null}
        </div>

        {/* Sidebar: map, host + join — Overview tab only */}
        {tab === "overview" ? (
          <div className="flex flex-col gap-4 lg:sticky lg:top-24">
            {trek.map_location ? (
              <div>
                <SectionTitle>Where</SectionTitle>
                <div className="mb-2">
                  <Suspense fallback={<Skeleton className="h-48" />}>
                    <TrekMapCard location={trek.map_location} label={trek.location || "Meeting point"} />
                  </Suspense>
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
                        className="press flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3 text-sm font-semibold text-ink hover:border-line-strong"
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
              <Link to={`/host/${trek.host_id}`} className="press flex items-center gap-3 rounded-2xl border border-line bg-glass-2 p-3 hover:border-line-strong">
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
                {/* Everyone can leave except the creator, who runs the trip. */}
                {myRole === "PARTICIPANT" || (myRole === "HOST" && trek.host_id !== user?.id) ? (
                  <Button variant="danger" full className="mt-2" onClick={() => setConfirmLeave(true)}>
                    Leave trip
                  </Button>
                ) : null}
              </GlassCard>
            ) : user ? (
              <GlassCard>
                <SectionTitle>Want to join?</SectionTitle>
                <p className="mb-3 text-sm text-ink-2">
                  {trek.removed_me
                    ? "The host removed you from this trip. You can rejoin once a host approves your request."
                    : "The host reviews every request. Have a join code instead? It adds you instantly."}
                </p>
                <Textarea
                  rows={3}
                  label=""
                  aria-label="Message to the host"
                  placeholder="Anything the host should know… (optional)"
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
                    {genderBlocked ? (
                      <p className="mt-3 text-sm font-semibold text-warn">
                        This trip is {GENDER_POLICY_LABELS[trek.gender_policy].toLowerCase()}, so you can't join it.
                      </p>
                    ) : null}
                    <Button
                      variant="primary"
                      full
                      busy={joinRequest.isPending}
                      disabled={genderBlocked}
                      onClick={() => setConfirmJoin(true)}
                      className="mt-3"
                    >
                      {trek.removed_me ? "Ask to rejoin" : trek.auto_accept ? "Join instantly" : "Request to join"}
                    </Button>
                    {trek.require_health_info || trek.require_personal_info ? (
                      <p className="mt-2 text-center text-xs text-muted">
                        The host requires{" "}
                        {[
                          trek.require_personal_info ? "gender and personal" : "",
                          trek.require_health_info ? "safety" : "",
                        ]
                          .filter(Boolean)
                          .join(" and ")}{" "}
                        details. You can add them in the next step.
                      </p>
                    ) : null}
                    {trek.auto_accept && !trek.removed_me ? (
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
        <Dialog title="Before you request to join" header={false} className="max-w-md" onClose={() => setConfirmJoin(false)}>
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

            {trek.require_personal_info ? <PersonalConsent checked={sharePersonal} onChange={setSharePersonal} /> : null}
            <SafetyConsent required={trek.require_health_info} checked={shareHealth} onChange={setShareHealth} />
            <JoinDetailsFields {...details.fields} />
            {details.failed ? (
              <p className="mt-3 text-sm text-danger">
                Couldn't check what's missing.{" "}
                <button type="button" className="min-h-11 font-semibold underline" onClick={() => void details.refetch()}>
                  Try again
                </button>
              </p>
            ) : null}

            <div className="mt-5 flex gap-3">
              <Button full onClick={() => setConfirmJoin(false)}>
                Not yet
              </Button>
              <Button
                full
                variant="primary"
                busy={joinRequest.isPending}
                disabled={
                  !details.ready ||
                  (trek.require_health_info && !shareHealth) ||
                  (trek.require_personal_info && !sharePersonal)
                }
                onClick={() => joinRequest.mutate()}
              >
                I understand — send request
              </Button>
            </div>
        </Dialog>
      ) : null}

      {/* Leave-trip confirmation — an optional note goes host-only. */}
      {confirmLeave ? (
        <Dialog title="Leave this trip" header={false} className="max-w-md" onClose={() => setConfirmLeave(false)}>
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
        </Dialog>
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
      ) : !reviews.data ? (
        <LoadError title="Couldn't load reviews" busy={reviews.isFetching} onRetry={() => void reviews.refetch()} />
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

