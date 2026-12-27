/**
 * Manage trip: join link, join requests, links, announcements, itinerary
 * editor and checklist editor — the host's cockpit.
 */

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  CalendarDots,
  ChartBar,
  CheckCircle,
  CopySimple,
  Eye,
  EyeSlash,
  FilePdf,
  FileText,
  FlagBanner,
  HandTap,
  Image,
  Images,
  Link as LinkIcon,
  Megaphone,
  PencilSimple,
  Plus,
  TrashSimple,
  UploadSimple,
  VideoCamera,
  WhatsappLogo,
  X,
} from "@phosphor-icons/react";

import * as api from "../../api/auth";
import * as content from "../../api/content";
import { useToast } from "../../components/Toast";
import { ApiError } from "../../api/client";
import { categoryLabel, formatDateRange, formatDateTime, GENDER_LABELS } from "../../lib/format";
import { Markdown } from "../../components/Markdown";
import { GenderCounts } from "../../components/people";
import {
  Avatar,
  Badge,
  Button,
  ConfirmDialog,
  EmptyState,
  GlassCard,
  Input,
  LoadError,
  Pagination,
  SectionTitle,
  Select,
  Skeleton,
  Spinner,
  Textarea,
} from "../../components/ui";

const GENERAL_CATEGORIES = ["GEAR", "FOOD", "FIRST_AID", "TRANSPORT", "DOCUMENTS", "OTHER"];
const PERSONAL_CATEGORIES = [
  "CLOTHING",
  "FOOTWEAR",
  "TOILETRIES",
  "DOCUMENTS",
  "ELECTRONICS",
  "MEDS",
  "FOOD",
  "OTHER",
];
const LINK_KINDS = ["WHATSAPP", "DRIVE", "MAPS", "OTHER"];

/** Tabs for the host console — URL-addressable (?tab=). */
const TABS = [
  { key: "overview", label: "Overview", icon: <Megaphone size={16} /> },
  { key: "requests", label: "Requests", icon: <HandTap size={16} /> },
  { key: "highlights", label: "Highlights", icon: <Images size={16} /> },
  { key: "itinerary", label: "Itinerary", icon: <CalendarDots size={16} /> },
  { key: "lists", label: "Lists", icon: <FlagBanner size={16} /> },
  { key: "links", label: "Links", icon: <LinkIcon size={16} /> },
  { key: "danger", label: "Danger", icon: <TrashSimple size={16} /> },
] as const;

type TabKey = (typeof TABS)[number]["key"];

export function ManageTrek() {
  const { slug = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = (searchParams.get("tab") ?? "overview") as TabKey;
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [notes, setNotes] = useState<Record<number, string>>({});

  const trek = useQuery({ queryKey: ["trek", slug], queryFn: () => api.getTrek(slug) });
  // Everyone, because items can be given to any member.
  const members = useQuery({ queryKey: ["members", slug, "all"], queryFn: () => api.listAllMembers(slug) });
  // Open requests come first, then the decided ones.
  const [requestPage, setRequestPage] = useState(1);
  const requests = useQuery({
    queryKey: ["join-requests", slug, requestPage],
    queryFn: () => api.listJoinRequests(slug, requestPage),
    placeholderData: keepPreviousData,
  });
  const summary = useQuery({ queryKey: ["trek-summary", slug], queryFn: () => api.getTrekSummary(slug) });
  const links = useQuery({ queryKey: ["links", slug], queryFn: () => api.listLinks(slug) });
  const days = useQuery({ queryKey: ["itinerary-days", slug], queryFn: () => content.listDays(slug) });
  const general = useQuery({
    queryKey: ["general-items", slug],
    queryFn: () => content.listGeneralItems(slug),
  });
  const personal = useQuery({
    queryKey: ["personal-items", slug],
    queryFn: () => content.listPersonalItems(slug),
  });

  const decide = useMutation({
    mutationFn: ({ id, action, note }: { id: number; action: "approve" | "reject"; note?: string }) =>
      api.decideJoinRequest(slug, id, action, note),
    onSuccess: (result) => {
      toast.success(result.status === "APPROVED" ? "Request approved — they're in." : "Request rejected.");
      setRequestPage(1);
      void queryClient.invalidateQueries({ queryKey: ["join-requests", slug] });
      void queryClient.invalidateQueries({ queryKey: ["trek-summary", slug] });
      void queryClient.invalidateQueries({ queryKey: ["members", slug] });
      void queryClient.invalidateQueries({ queryKey: ["trek", slug] });
      void queryClient.invalidateQueries({ queryKey: ["my-treks", "upcoming"] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not decide the request."),
  });

  const toggleVisibility = useMutation({
    mutationFn: (patch: Partial<Record<"show_itinerary" | "show_announcements" | "show_shared_items" | "show_personal_items" | "show_highlights" | "show_polls" | "show_members" | "allow_member_polls", boolean>>) =>
      api.updateTrek(slug, patch),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["trek", slug] });
      void queryClient.invalidateQueries({ queryKey: ["public-trek", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not save the setting."),
  });

  const removeTrek = useMutation({
    mutationFn: () => api.deleteTrek(slug),
    onSuccess: () => {
      toast.success("Trip deleted.");
      navigate("/organize", { replace: true });
    },
    onError: (error) => {
      // Closed first, so the reason (such as open balances) isn't behind it.
      setConfirmDelete(false);
      toast.error(error instanceof ApiError ? error.message : "Could not delete the trip.");
    },
  });

  const invalidate = (keys: string[]) => keys.forEach((key) => void queryClient.invalidateQueries({ queryKey: [key, slug] }));

  // Request history toggle. Hoisted BEFORE early returns — React #310
  // ("fewer hooks than expected") fires if the hook count varies by render.
  const [showHistory, setShowHistory] = useState(false);

  // QR of the join link. Hooks must live BEFORE any early return — the
  // component renders a skeleton while loading and React error #310
  // ("fewer hooks than expected") fires if hook count varies by render.
  const [qrDataUrl, setQrDataUrl] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    const render = async () => {
      const joinUrl = trek.data?.join_url;
      if (!joinUrl) return;
      const QRCode = (await import("qrcode")).default;
      const dataUrl = await QRCode.toDataURL(joinUrl, {
        margin: 1,
        width: 288,
        color: { dark: "#0b1220", light: "#ffffff" },
      });
      if (!cancelled) setQrDataUrl(dataUrl);
    };
    void render().catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [trek.data?.join_url]);

  if (trek.isLoading) {
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-24" />
        <Skeleton className="h-96" />
      </div>
    );
  }
  if (!trek.data && !(trek.error instanceof ApiError && [403, 404].includes(trek.error.status))) {
    return <LoadError title="Couldn't load this trip" busy={trek.isFetching} onRetry={() => void trek.refetch()} />;
  }
  if (!trek.data) {
    return <EmptyState title="Not found." note="You're not a member of this trip, or it doesn't exist." />;
  }
  if (!trek.data.is_host && !trek.data.is_platform_admin) {
    return (
      <EmptyState
        title="Hosts only"
        note="You're a participant on this trip. Only hosts can manage it. If you need something changed, ask your host."
      />
    );
  }

  const data = trek.data;
  const pending = (requests.data?.items ?? []).filter(
    (request) => request.status === "PENDING" || request.status === "WAITLISTED",
  );
  const decided = (requests.data?.items ?? []).filter(
    (request) => request.status !== "PENDING" && request.status !== "WAITLISTED",
  );

  const openRequests = summary.data?.pending_requests ?? pending.length;
  // Later pages hold only decided requests, once the open ones run out.
  const historyOpen = showHistory || requestPage > 1;

  const setTab = (key: TabKey) => {
    const next = new URLSearchParams(searchParams);
    if (key === "overview") next.delete("tab");
    else next.set("tab", key);
    setSearchParams(next, { replace: true });
  };

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.025em] sm:text-4xl text-ink">{data.title}</h1>
          <p className="mt-1 text-sm text-muted">
            {formatDateRange(data.start_date, data.end_date)} · {data.member_count}{" "}
            {data.member_count === 1 ? "participant" : "participants"}{" "}
            <GenderCounts counts={data.gender_counts} className="ml-1 align-middle" />
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to={`/trek/${slug}`}>
            <Button variant="secondary">Participant view</Button>
          </Link>
          <Link to={`/organize/${slug}/edit`}>
            <Button variant="secondary">
              <PencilSimple size={15} /> Edit details
            </Button>
          </Link>
        </div>
      </header>

      {/* Tab nav (desktop pills + mobile bottom nav) */}
      <nav aria-label="Host console sections" className="sticky top-[5.25rem] z-20">
        <div className="tab-rail">
          {TABS.map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => setTab(item.key)}
              aria-current={tab === item.key ? "page" : undefined}
              className="tab-key"
            >
              {item.icon}
              {item.label}
              {item.key === "requests" && openRequests > 0 ? (
                <span className="tabular rounded-full bg-warn/20 px-1.5 py-0.5 text-[11px] font-bold text-warn">
                  {openRequests}
                </span>
              ) : null}
            </button>
          ))}
        </div>
      </nav>

      {/* Tab panels */}
      {tab === "overview" ? (
        <div className="rise flex flex-col gap-6">
          {/* Host analytics */}
          <div className="grid gap-3 grid-cols-2 sm:grid-cols-4">
            {[
              { label: "Page views", value: data.view_count },
              { label: "Shares", value: data.share_count },
              { label: "Open requests", value: openRequests },
              { label: "Participants", value: data.member_count },
            ].map((stat) => (
              <GlassCard key={stat.label} className="text-center">
                <p className="tabular text-2xl font-bold text-ink">{stat.value}</p>
                <p className="mt-1 text-[11px] font-semibold tracking-wide text-muted uppercase">
                  {stat.label}
                </p>
              </GlassCard>
            ))}
          </div>

          {/* Join link */}
          <GlassCard className="flex flex-col gap-4">
            <SectionTitle icon={<LinkIcon size={20} />}>
              <span className="text-lg">Invite people</span>
            </SectionTitle>
            {data.join_code ? (
              <>
                <p className="text-sm text-ink-2">
                  Share this link in your WhatsApp group — friends who open it join instantly
                  {data.spots_left !== null ? ` (${data.spots_left} spots left)` : ""}.
                </p>
                <div className="flex flex-wrap items-center gap-3">
                  <code className="min-w-0 flex-1 truncate rounded-2xl border border-line bg-glass-2 px-4 py-3 font-mono text-sm text-accent">
                    {data.join_url}
                  </code>
                  <Button
                    variant="secondary"
                    onClick={async () => {
                      await navigator.clipboard.writeText(data.join_url ?? "");
                      toast.success("Join link copied.");
                    }}
                  >
                    <CopySimple size={15} /> Copy
                  </Button>
                  <a
                    href={`https://wa.me/?text=${encodeURIComponent(`Join my trip: ${data.title}\n${data.join_url}`)}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={() => {
                      void fetch(
                        `${import.meta.env.VITE_API_BASE_URL || "http://localhost:8001"}/api/v1/treks/public/${slug}/share/`,
                        { method: "POST" },
                      ).catch(() => null);
                    }}
                  >
                    <Button variant="primary">
                      <WhatsappLogo size={16} weight="fill" /> Share
                    </Button>
                  </a>
                </div>
                <p className="text-xs text-muted">
                  Join code <span className="font-mono text-ink-2">{data.join_code}</span> · QR below — anyone scanning
                  it joins instantly.
                </p>
                {qrDataUrl ? (
                  <div className="flex flex-wrap items-center gap-4">
                    <img
                      src={qrDataUrl}
                      alt={`QR code to join ${data.title}`}
                      className="size-36 rounded-2xl border border-line bg-white p-2"
                    />
                    <div className="flex flex-col gap-2">
                      <Button
                        variant="secondary"
                        className="min-h-9 px-3.5"
                        onClick={async () => {
                          await navigator.clipboard.writeText(data.join_url ?? "");
                          toast.success("Join link copied.");
                        }}
                      >
                        <CopySimple size={15} /> Copy link
                      </Button>
                      <a href={qrDataUrl} download={`${slug}-join-qr.png`}>
                        <Button variant="secondary" className="min-h-9 px-3.5">
                          <Image size={15} /> Download QR
                        </Button>
                      </a>
                    </div>
                  </div>
                ) : null}
              </>
            ) : null}
          </GlassCard>

          {/* Public page visibility */}
          <GlassCard>
            <SectionTitle icon={<Eye size={20} />}>
              <span className="text-lg">Public page visibility</span>
            </SectionTitle>
            <p className="-mt-2 mb-4 text-xs text-muted">
              Choose what anyone can see on the public trip preview. Links are per-link (Links tab).
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              {(
                [
                  ["show_itinerary", "Itinerary (day-by-day plan)"],
                  ["show_announcements", "Announcements"],
                  ["show_shared_items", "Shared gear list"],
                  ["show_personal_items", "Personal packing list"],
                  ["show_polls", "Polls (totals, not who voted)"],
                  ["show_members", "Members (name, photo, gender)"],
                ] as const
              ).map(([flag, label]) => (
                <label
                  key={flag}
                  className="press flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3"
                >
                  <input
                    type="checkbox"
                    checked={data[flag]}
                    disabled={toggleVisibility.isPending && toggleVisibility.variables?.[flag] !== undefined}
                    onChange={(event) => toggleVisibility.mutate({ [flag]: event.target.checked })}
                    className="size-4 accent-accent"
                  />
                  <span className="flex-1 text-sm text-ink-2">{label}</span>
                  <Badge tone={data[flag] ? "on" : "muted"}>{data[flag] ? "public" : "hidden"}</Badge>
                </label>
              ))}
            </div>
          </GlassCard>

          <GlassCard>
            <SectionTitle icon={<ChartBar size={20} />}>
              <span className="text-lg">Polls</span>
            </SectionTitle>
            <label className="press flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
              <input
                type="checkbox"
                checked={data.allow_member_polls}
                disabled={toggleVisibility.isPending && toggleVisibility.variables?.allow_member_polls !== undefined}
                onChange={(event) => toggleVisibility.mutate({ allow_member_polls: event.target.checked })}
                className="size-4 accent-accent"
              />
              <span className="flex-1 text-sm text-ink-2">
                Participants can create polls
                <span className="block text-xs text-muted">
                  Off: only hosts can. Polls participants already made stay as they are.
                </span>
              </span>
            </label>
          </GlassCard>

          <AnnouncementsEditor
            slug={slug}
            onChanged={() => invalidate(["announcements"])}
          />
        </div>
      ) : null}

      {tab === "requests" ? (
        <section className="rise">
          <SectionTitle icon={<HandTap size={20} />}>
            <span className="text-lg">
              Join requests {openRequests ? `(${openRequests})` : ""}
            </span>
          </SectionTitle>
          {requests.isLoading ? (
            <Skeleton className="h-28" />
          ) : !requests.data ? (
            <LoadError title="Couldn't load the requests" busy={requests.isFetching} onRetry={() => void requests.refetch()} />
          ) : pending.length === 0 && !historyOpen ? (
            <EmptyState
              title="No open requests"
              note="Public join requests land here; full trips get waitlisted automatically."
            />
          ) : (
            <div className="flex flex-col gap-3">
              {pending.map((request) => (
                <GlassCard key={request.id}>
                  <div className="flex flex-wrap items-center gap-3">
                    <Avatar name={request.display_name} url={request.avatar_url} size={42} />
                    {/* The basis makes the buttons wrap below on phones. */}
                    <div className="min-w-0 flex-1 basis-48">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link to={`/people/${request.user_id}`} className="font-semibold text-ink underline decoration-line-strong underline-offset-4 hover:text-accent">
                          {request.display_name}
                        </Link>
                        <Badge tone={request.status === "WAITLISTED" ? "warn" : "accent"}>
                          {request.status === "WAITLISTED" ? "Waitlisted" : "Pending"}
                        </Badge>
                        {request.was_removed ? <Badge tone="danger">Removed earlier</Badge> : null}
                      </div>
                      {request.message ? (
                        <p className="mt-0.5 text-sm break-words text-ink-2">{request.message}</p>
                      ) : null}
                      {request.share_health_info ? (
                        <p className="mt-0.5 text-xs font-semibold text-on">✔ Shares safety details with you</p>
                      ) : null}
                      {request.personal ? (
                        <p className="mt-0.5 text-xs text-ink-2">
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
                        disabled={request.status === "WAITLISTED" && data.is_full}
                        busy={decide.isPending && decide.variables?.id === request.id}
                        onClick={() => decide.mutate({ id: request.id, action: "approve", note: notes[request.id] })}
                      >
                        <CheckCircle size={15} /> Approve
                      </Button>
                      <Button
                        variant="danger"
                        className="min-h-9 px-3.5"
                        onClick={() => decide.mutate({ id: request.id, action: "reject", note: notes[request.id] })}
                      >
                        <X size={15} /> Reject
                      </Button>
                    </div>
                  </div>
                  <input
                    type="text"
                    placeholder="Optional note with your decision (they'll see it)…"
                    value={notes[request.id] ?? ""}
                    onChange={(event) => setNotes((current) => ({ ...current, [request.id]: event.target.value }))}
                    className="mt-3 w-full rounded-2xl border border-line bg-glass-2 px-4 py-2.5 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none focus:ring-3 focus:ring-accent/20"
                  />
                  {request.status === "WAITLISTED" && data.is_full ? (
                    <p className="mt-1.5 text-xs text-warn">
                      Trip is full — free a seat (raise max participants or remove a participant) to approve.
                    </p>
                  ) : null}
                </GlassCard>
              ))}
            </div>
          )}

          {/* Decided request history: everything the host ever approved/rejected. */}
          {decided.length > 0 ? (
            <div className="mt-6">
              <button
                type="button"
                aria-expanded={historyOpen}
                onClick={() => setShowHistory((open) => !open)}
                className={`press flex items-center gap-2 rounded-full border px-4 py-2 text-[13px] font-semibold ${
                  historyOpen
                    ? "border-transparent neu-inset text-accent"
                    : "border-line bg-glass-2 text-ink-2 hover:text-ink"
                }`}
              >
                History {historyOpen ? "↑" : "↓"}
              </button>
              {historyOpen ? (
                <div className="mt-3 flex flex-col gap-2">
                  {decided.map((request) => (
                    <div
                      key={request.id}
                      className="flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3 text-sm"
                    >
                      <Avatar name={request.display_name} url={request.avatar_url} size={34} />
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-semibold text-ink">{request.display_name}</p>
                        {request.message ? (
                          <p className="truncate text-xs text-ink-2">{request.message}</p>
                        ) : null}
                      </div>
                      <Badge
                        tone={request.status === "APPROVED" ? "on" : request.status === "WITHDRAWN" ? "muted" : "danger"}
                      >
                        {request.status === "APPROVED" ? "Approved" : request.status === "WITHDRAWN" ? "Withdrew" : "Rejected"}
                      </Badge>
                      {request.decided_note ? (
                        <span className="text-xs text-muted">"{request.decided_note}"</span>
                      ) : null}
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          ) : null}
          <Pagination page={requestPage} pages={requests.data?.pages ?? 1} onPage={setRequestPage} />
        </section>
      ) : null}

      {tab === "itinerary" ? (
        <div className="rise flex flex-col gap-5">
          <ItineraryEditor slug={slug} days={days.data?.items ?? []} kind={data.kind} onChanged={() => invalidate(["itinerary-days", "trek"])} />
          <PlanFilesEditor slug={slug} onChanged={() => invalidate(["itinerary-files", "trek"])} />
        </div>
      ) : null}

      {tab === "lists" ? (
        <div className="rise">
          <ChecklistEditor
            slug={slug}
            members={members.data?.items ?? []}
            general={general.data?.items ?? []}
            personal={personal.data?.items ?? []}
            onChanged={() => invalidate(["general-items", "personal-items"])}
          />
        </div>
      ) : null}

      {tab === "links" ? (
        <div className="rise">
          <LinksEditor slug={slug} links={links.data?.items ?? []} onChanged={() => invalidate(["links", "trek"])} />
        </div>
      ) : null}

      {tab === "highlights" ? (
        <div className="rise">
          <HighlightsEditor
            slug={slug}
            showPublic={data.show_highlights}
            onTogglePublic={() => toggleVisibility.mutate({ show_highlights: !data.show_highlights })}
            onChanged={() => invalidate(["trek", "public-trek", "highlights"])}
          />
        </div>
      ) : null}

      {tab === "danger" ? (
        <div className="rise flex flex-col gap-4">
          {data.status === "CONFIRMED" ? (
            <GlassCard className="border-warn/30">
              <p className="font-semibold text-warn">Confirmed trips cannot be deleted</p>
              <p className="mt-1 text-sm text-ink-2">
                This trip is confirmed — members have locked plans around it. Set it back to <strong>Planning</strong> (or
                Cancelled) from Edit details first, then come back here to delete.
              </p>
              <Link to={`/organize/${slug}/edit`} className="mt-3 inline-block">
                <Button variant="secondary">
                  <PencilSimple size={15} /> Edit details
                </Button>
              </Link>
            </GlassCard>
          ) : null}
          <GlassCard className="border-danger/30">
            <p className="font-semibold text-danger">Delete this trip</p>
            <p className="mt-1 text-sm text-ink-2">
              Removes members, itineraries, checklists, Q&A and expense records. Cannot be undone. Settle everyone's balances first.
            </p>
            <Button
              variant="danger"
              className="mt-3"
              disabled={data.status === "CONFIRMED"}
              onClick={() => setConfirmDelete(true)}
            >
              <TrashSimple size={15} /> Delete trip
            </Button>
          </GlassCard>
        </div>
      ) : null}

      <ConfirmDialog
        open={confirmDelete}
        title="Delete this trip permanently?"
        note="All member data, plans and expenses go with it."
        confirmLabel="Delete"
        danger
        busy={removeTrek.isPending}
        onConfirm={() => removeTrek.mutate()}
        onCancel={() => setConfirmDelete(false)}
      />
    </div>
  );
}

/* ------------------------------ Links editor ------------------------------ */

function LinksEditor({ slug, links, onChanged }: { slug: string; links: api.TrekLink[]; onChanged: () => void }) {
  const toast = useToast();
  const [draft, setDraft] = useState({ kind: "WHATSAPP", label: "", url: "" });

  const create = useMutation({
    mutationFn: () => api.createLink(slug, draft),
    onSuccess: () => {
      setDraft({ kind: "WHATSAPP", label: "", url: "" });
      toast.success("Link added.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not add the link."),
  });

  const togglePublic = useMutation({
    mutationFn: ({ id, is_public }: { id: number; is_public: boolean }) => api.updateLink(slug, id, { is_public }),
    onSuccess: (result) => {
      toast.success(result.is_public ? "Now visible on the public page." : "Hidden from the public page.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the link."),
  });

  const remove = useMutation({
    mutationFn: (id: number) => api.deleteLink(slug, id),
    onSuccess: () => {
      toast.success("Link removed.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not remove the link."),
  });

  return (
    <section>
      <SectionTitle icon={<LinkIcon size={20} />}>
        <span className="text-lg">Group links</span>
      </SectionTitle>
      <p className="mb-3 text-xs text-muted">
        Eye = shown on the public trip page. Links stay members-only until you make them public.
      </p>
      <div className="flex flex-col gap-3">
        {links.map((link) => (
          <div key={link.id} className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
            <Badge tone="on">{link.kind}</Badge>
            <a href={link.url} target="_blank" rel="noopener noreferrer" className="flex-1 truncate text-sm font-semibold text-ink hover:text-accent">
              {link.label}
            </a>
            <Button
              variant={link.is_public ? "primary" : "secondary"}
              className="min-h-9 px-2.5"
              aria-label={link.is_public ? `Hide ${link.label} from the public page` : `Show ${link.label} on the public page`}
              busy={togglePublic.isPending && togglePublic.variables?.id === link.id}
              onClick={() => togglePublic.mutate({ id: link.id, is_public: !link.is_public })}
            >
              {link.is_public ? <Eye size={14} /> : <EyeSlash size={14} />}
            </Button>
            <Button variant="danger" className="min-h-9 px-2.5" aria-label={`Remove ${link.label}`} onClick={() => remove.mutate(link.id)}>
              <TrashSimple size={14} />
            </Button>
          </div>
        ))}
        <div className="grid gap-2 sm:grid-cols-[auto_minmax(0,1fr)_minmax(0,2fr)_auto]">
          <Select
            value={draft.kind}
            onChange={(event) => setDraft((current) => ({ ...current, kind: event.target.value }))}
            className="sm:w-36"
          >
            {LINK_KINDS.map((kind) => (
              <option key={kind} value={kind}>
                {kind === "DRIVE" ? "Drive album" : kind === "MAPS" ? "Map" : kind === "WHATSAPP" ? "WhatsApp" : "Other"}
              </option>
            ))}
          </Select>
          <Input placeholder="Label (Kedarkantha group)" value={draft.label} onChange={(event) => setDraft((current) => ({ ...current, label: event.target.value }))} />
          <Input placeholder="https://chat.whatsapp.com/…" value={draft.url} onChange={(event) => setDraft((current) => ({ ...current, url: event.target.value }))} />
          <Button variant="primary" disabled={!draft.label || !draft.url} busy={create.isPending} onClick={() => create.mutate()}>
            <Plus size={15} />
          </Button>
        </div>
      </div>
    </section>
  );
}

/* --------------------------- Announcements editor ------------------------- */

function AnnouncementsEditor({ slug, onChanged }: { slug: string; onChanged: () => void }) {
  const toast = useToast();
  const [page, setPage] = useState(1);
  const announcements = useQuery({
    queryKey: ["announcements", slug, page],
    queryFn: () => api.listAnnouncements(slug, page),
    placeholderData: keepPreviousData,
  });
  const items = announcements.data?.items ?? [];
  const [body, setBody] = useState("");

  const create = useMutation({
    mutationFn: () => api.createAnnouncement(slug, body.trim()),
    onSuccess: () => {
      setBody("");
      setPage(1);
      toast.success("Announcement posted.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not post."),
  });

  const remove = useMutation({
    mutationFn: (id: number) => api.deleteAnnouncement(slug, id),
    onSuccess: () => {
      // Removing the last one on a page would leave that page missing.
      if (items.length === 1) setPage((current) => Math.max(1, current - 1));
      toast.success("Announcement removed.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not remove the announcement."),
  });

  return (
    <section>
      <SectionTitle icon={<Megaphone size={20} />}>
        <span className="text-lg">Announcements</span>
      </SectionTitle>
      <div className="flex flex-col gap-3">
        {announcements.isError && !announcements.data ? (
          <LoadError title="Couldn't load announcements" busy={announcements.isFetching} onRetry={() => void announcements.refetch()} />
        ) : announcements.isLoading ? (
          <Skeleton className="h-16" />
        ) : items.length === 0 ? (
          <p className="text-sm text-muted">No announcements yet. Members see these in the trip overview.</p>
        ) : (
          items.map((item) => (
            <div key={item.id} className="flex items-start gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
              <Avatar name={item.author_name} url={item.author_avatar} size={28} />
              <p className="flex-1 text-sm text-ink-2">{item.body}</p>
              <Button variant="danger" className="min-h-8 px-2" aria-label="Remove announcement" onClick={() => remove.mutate(item.id)}>
                <TrashSimple size={13} />
              </Button>
            </div>
          ))
        )}
        <Pagination page={page} pages={announcements.data?.pages ?? 1} onPage={setPage} />
        <div className="flex flex-col gap-2 sm:flex-row">
          <Input
            placeholder="Bus leaves 6 AM sharp from the station…"
            value={body}
            onChange={(event) => setBody(event.target.value)}
            className="flex-1"
          />
          <Button variant="primary" disabled={!body.trim()} busy={create.isPending} onClick={() => create.mutate()}>
            Post
          </Button>
        </div>
      </div>
    </section>
  );
}

/* ---------------------------- Itinerary editor ---------------------------- */

interface DayDraft {
  day_number: string;
  title: string;
  description: string;
  stay: string;
  altitude_m: string;
  distance_km: string;
}

function ItineraryEditor({ slug, days, onChanged, kind }: { slug: string; days: content.ItineraryDay[]; onChanged: () => void; kind: string }) {
  const toast = useToast();
  const [draft, setDraft] = useState<DayDraft>({
    day_number: String(days.length + 1),
    title: "",
    description: "",
    stay: "",
    altitude_m: "",
    distance_km: "",
  });
  const [editing, setEditing] = useState<number | null>(null);
  const [editBody, setEditBody] = useState("");
  const [uploadingDay, setUploadingDay] = useState<number | null>(null);
  const [dayImageTarget, setDayImageTarget] = useState<number | null>(null);
  const imageInputRef = useRef<HTMLInputElement>(null);

  const create = useMutation({
    mutationFn: () =>
      content.createDay(slug, {
        day_number: Number(draft.day_number),
        title: draft.title.trim(),
        description: draft.description.trim(),
        stay: draft.stay.trim(),
        altitude_m: draft.altitude_m ? Number(draft.altitude_m) : null,
        distance_km: draft.distance_km || null,
        date: null,
        notes: "",
        image: null,
      }),
    onSuccess: () => {
      toast.success("Day added.");
      setDraft({ day_number: String(days.length + 2), title: "", description: "", stay: "", altitude_m: "", distance_km: "" });
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not add the day."),
  });

  const update = useMutation({
    mutationFn: (id: number) => content.updateDay(slug, id, { description: editBody }),
    onSuccess: () => {
      setEditing(null);
      toast.success("Day updated.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the day."),
  });

  const uploadImage = useMutation({
    mutationFn: ({ id, file }: { id: number; file: File }) => content.updateDay(slug, id, {}, file),
    onSuccess: () => {
      setUploadingDay(null);
      toast.success("Day photo uploaded.");
      onChanged();
    },
    onError: (error) => {
      setUploadingDay(null);
      toast.error(error instanceof ApiError ? error.message : "Could not upload the photo.");
    },
  });

  const remove = useMutation({
    mutationFn: (id: number) => content.deleteDay(slug, id),
    onSuccess: () => {
      toast.success("Day removed.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not remove the day."),
  });

  const handleImageSelect = (dayId: number, file: File | null) => {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      toast.error("Photo must be under 5 MB.");
      return;
    }
    if (!/\.(png|jpe?g|webp)$/i.test(file.name)) {
      toast.error("Only PNG, JPG, or WebP photos.");
      return;
    }
    setUploadingDay(dayId);
    uploadImage.mutate({ id: dayId, file });
  };

  return (
    <section>
      <SectionTitle icon={<CalendarDots size={20} />}>
        <span className="text-lg">Itinerary</span>
      </SectionTitle>
      <div className="flex flex-col gap-3">
        {days.length === 0 ? (
          <p className="text-sm text-muted">No days yet — add the first one below.</p>
        ) : (
          days.map((day) => (
            <div key={day.id} className="overflow-hidden rounded-2xl border border-line bg-glass-2">
              <div className="p-4">
                <div className="flex items-center gap-3">
                  <span className="flex size-8 items-center justify-center rounded-lg bg-accent/15 font-mono text-xs font-semibold text-accent">
                    {day.day_number}
                  </span>
                  <p className="flex-1 font-semibold text-ink">{day.title}</p>
                  <button
                    type="button"
                    aria-label={`Upload photo for day ${day.day_number}`}
                    onClick={() => {
                      setDayImageTarget(day.id);
                      imageInputRef.current?.click();
                    }}
                    className="press rounded-lg border border-line bg-glass-2 p-2 text-muted hover:text-accent"
                  >
                    <Image size={14} />
                  </button>
                  <Button variant="secondary" className="min-h-8 px-2.5" aria-label="Edit description" onClick={() => { setEditing(day.id); setEditBody(day.description); }}>
                    <PencilSimple size={14} />
                  </Button>
                  <Button variant="danger" className="min-h-8 px-2.5" aria-label="Delete day" onClick={() => remove.mutate(day.id)}>
                    <TrashSimple size={14} />
                  </Button>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-2 text-[11px] text-muted">
                  {day.altitude_m ? <span>⛰ {day.altitude_m.toLocaleString("en-IN")} m</span> : null}
                  {day.distance_km ? <span>→ {day.distance_km} km</span> : null}
                  {day.stay ? <span>🛏 {day.stay}</span> : null}
                </div>
                {editing === day.id ? (
                  <div className="mt-3 flex flex-col gap-2">
                    <Textarea rows={4} value={editBody} onChange={(event) => setEditBody(event.target.value)} />
                    <div className="flex justify-end gap-2">
                      <Button className="min-h-9" onClick={() => setEditing(null)}>Cancel</Button>
                      <Button variant="primary" className="min-h-9" busy={update.isPending} onClick={() => update.mutate(day.id)}>Save</Button>
                    </div>
                  </div>
                ) : (
                  <div className="mt-2">
                    {day.description ? <Markdown>{day.description}</Markdown> : <p className="text-sm text-muted">No description.</p>}
                  </div>
                )}
              </div>
              {day.image_url ? (
                <img
                  src={day.image_url}
                  alt={`Day ${day.day_number}: ${day.title}`}
                  loading="lazy"
                  className="h-40 w-full object-cover"
                />
              ) : null}
              {uploadingDay === day.id ? (
                <div className="flex items-center justify-center gap-2 bg-glass-3 py-3 text-sm text-muted">
                  <Spinner /> Uploading photo…
                </div>
              ) : null}
            </div>
          ))
        )}

        {/* Hidden input for day image upload */}
        <input
          ref={imageInputRef}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          className="hidden"
          onChange={(event) => {
            if (dayImageTarget !== null) {
              handleImageSelect(dayImageTarget, event.target.files?.[0] ?? null);
            }
          }}
        />

        <div className="grid gap-2 rounded-xl border border-dashed border-line p-4 sm:grid-cols-2">
          <Input label="Day #" type="number" min="1" value={draft.day_number} onChange={(event) => setDraft((current) => ({ ...current, day_number: event.target.value }))} />
          <Input label="Title" placeholder="Sankri → Juda ka Talab" value={draft.title} onChange={(event) => setDraft((current) => ({ ...current, title: event.target.value }))} />
          <Textarea label="Description (markdown)" rows={3} className="sm:col-span-2" value={draft.description} onChange={(event) => setDraft((current) => ({ ...current, description: event.target.value }))} />
          <Input label="Stay" placeholder="Camp / homestay" value={draft.stay} onChange={(event) => setDraft((current) => ({ ...current, stay: event.target.value }))} />
          {kind === "TREK" ? (
            <div className="grid grid-cols-2 gap-2">
              <Input label="Altitude (m)" type="number" value={draft.altitude_m} onChange={(event) => setDraft((current) => ({ ...current, altitude_m: event.target.value }))} />
              <Input label="Distance (km)" type="number" step="0.1" value={draft.distance_km} onChange={(event) => setDraft((current) => ({ ...current, distance_km: event.target.value }))} />
            </div>
          ) : null}
          <div className="sm:col-span-2 sm:justify-self-end">
            <Button variant="primary" busy={create.isPending} disabled={!draft.title.trim()} onClick={() => create.mutate()}>
              <Plus size={15} /> Add day
            </Button>
          </div>
        </div>
      </div>
    </section>
  );
}

/* ------------------------------ Plan files -------------------------------- */

function PlanFilesEditor({ slug, onChanged }: { slug: string; onChanged: () => void }) {
  const toast = useToast();
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<content.ItineraryFile | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const files = useQuery({
    queryKey: ["itinerary-files", slug],
    queryFn: () => content.listFiles(slug),
  });
  const rows = files.data?.items ?? [];

  const upload = useMutation({
    mutationFn: () => content.uploadFile(slug, title.trim() || file!.name, file!),
    onSuccess: () => {
      toast.success("Plan file uploaded — participants can open it from the itinerary tab.");
      setTitle("");
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      void files.refetch();
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not upload the file."),
  });

  const remove = useMutation({
    mutationFn: (id: number) => content.deleteFile(slug, id),
    onSuccess: () => {
      toast.success("Plan file removed.");
      setDeleteTarget(null);
      void files.refetch();
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not remove the file."),
  });

  const startUpload = () => {
    if (!file) {
      toast.error("Pick a .md or .pdf file first.");
      return;
    }
    upload.mutate();
  };

  return (
    <section className="surface rounded-3xl p-5 sm:p-6">
      <SectionTitle>
        <FilePdf size={20} /> Plan files <span className="text-sm font-normal text-muted">({rows.length}/10 · max 10 MB each)</span>
      </SectionTitle>

      <div className="grid gap-2 rounded-xl border border-dashed border-line p-4 sm:grid-cols-[1fr_auto_auto] sm:items-end">
        <Input label="Title" placeholder="Full trek plan (PDF)" value={title} onChange={(event) => setTitle(event.target.value)} />
        <div>
          <span className="mb-1.5 block text-xs font-semibold text-ink-2">Document</span>
          <input
            ref={fileInputRef}
            type="file"
            accept=".md,.markdown,.mdown,.pdf"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            className="text-sm text-ink-2 file:mr-3 file:cursor-pointer file:rounded-full file:border file:border-line file:bg-glass-2 file:px-4 file:py-2 file:text-[13px] file:font-semibold file:text-ink-2 hover:file:border-line-strong"
          />
        </div>
        <Button variant="primary" busy={upload.isPending} onClick={startUpload}>
          <UploadSimple size={15} /> Upload
        </Button>
      </div>

      {rows.length > 0 ? (
        <ul className="mt-4 flex flex-col gap-2">
          {rows.map((item) => (
            <li key={item.id} className="flex flex-wrap items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
              {item.kind === "PDF" ? <FilePdf size={18} className="shrink-0 text-warn" /> : <FileText size={18} className="shrink-0 text-accent" />}
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold text-ink">{item.title}</p>
                <p className="mt-0.5 truncate text-xs text-muted">
                  {item.filename} · {Math.max(1, Math.round(item.size_bytes / 1024))} KB · {item.uploaded_by_name}
                </p>
              </div>
              <Button variant="secondary" className="shrink-0" onClick={() => setDeleteTarget(item)}>
                <TrashSimple size={14} /> Remove
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-4 text-sm text-muted">
          No plan documents yet — upload the detailed route plan, packing guide, or permit copies (.md or .pdf).
        </p>
      )}

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Remove this plan file?"
        note={deleteTarget ? `Members will lose access to "${deleteTarget.title}".` : undefined}
        confirmLabel="Remove"
        busy={remove.isPending}
        onConfirm={() => deleteTarget && remove.mutate(deleteTarget.id)}
        onCancel={() => setDeleteTarget(null)}
      />
    </section>
  );
}

/* ----------------------------- Checklist editor --------------------------- */

function ChecklistEditor({
  slug,
  members,
  general,
  personal,
  onChanged,
}: {
  slug: string;
  members: api.TrekMemberRow[];
  general: content.GeneralItem[];
  personal: content.PersonalItem[];
  onChanged: () => void;
}) {
  const toast = useToast();
  const [generalDraft, setGeneralDraft] = useState({ name: "", category: "GEAR", quantity: "", assigned_to: "" });
  const [personalDraft, setPersonalDraft] = useState({ name: "", category: "CLOTHING", member: "" });
  // Inline edit state (host can rename/re-assign existing items).
  const [editGeneral, setEditGeneral] = useState<content.GeneralItem | null>(null);
  const [editGeneralDraft, setEditGeneralDraft] = useState({ name: "", quantity: "", assigned_to: "" });
  const [editPersonal, setEditPersonal] = useState<content.PersonalItem | null>(null);
  const [editPersonalDraft, setEditPersonalDraft] = useState({ name: "", category: "OTHER", member: "" });

  const saveGeneralEdit = useMutation({
    mutationFn: () =>
      content.updateGeneralItem(slug, editGeneral!.id, {
        name: editGeneralDraft.name.trim(),
        quantity: editGeneralDraft.quantity.trim(),
        assigned_to: editGeneralDraft.assigned_to ? Number(editGeneralDraft.assigned_to) : null,
      }),
    onSuccess: () => {
      toast.success("Shared item updated.");
      setEditGeneral(null);
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update."),
  });

  const savePersonalEdit = useMutation({
    mutationFn: () =>
      content.updatePersonalItem(slug, editPersonal!.id, {
        name: editPersonalDraft.name.trim(),
        category: editPersonalDraft.category,
        applies_to_all: !editPersonalDraft.member,
        member: editPersonalDraft.member ? Number(editPersonalDraft.member) : null,
      }),
    onSuccess: () => {
      toast.success("Packing item updated.");
      setEditPersonal(null);
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update."),
  });

  const addGeneral = useMutation({
    mutationFn: () =>
      content.createGeneralItem(slug, {
        name: generalDraft.name.trim(),
        category: generalDraft.category,
        quantity: generalDraft.quantity.trim(),
        assigned_to: generalDraft.assigned_to ? Number(generalDraft.assigned_to) : null,
      }),
    onSuccess: () => {
      setGeneralDraft({ name: "", category: "GEAR", quantity: "", assigned_to: "" });
      toast.success("Shared item added.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not add."),
  });

  const removeGeneral = useMutation({
    mutationFn: (id: number) => content.deleteGeneralItem(slug, id),
    onSuccess: () => {
      toast.success("Item removed.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not remove the item."),
  });

  const toggleGeneral = useMutation({
    mutationFn: ({ id, done }: { id: number; done: boolean }) => content.updateGeneralItem(slug, id, { done }),
    onSuccess: () => onChanged(),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the item."),
  });

  const addPersonal = useMutation({
    mutationFn: () =>
      content.createPersonalItem(slug, {
        name: personalDraft.name.trim(),
        category: personalDraft.category,
        applies_to_all: !personalDraft.member,
        member: personalDraft.member ? Number(personalDraft.member) : null,
      }),
    onSuccess: () => {
      setPersonalDraft({ name: "", category: "CLOTHING", member: "" });
      toast.success("Packing item added.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not add."),
  });

  const removePersonal = useMutation({
    mutationFn: (id: number) => content.deletePersonalItem(slug, id),
    onSuccess: () => {
      toast.success("Item removed.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not remove the item."),
  });

  return (
    <section className="flex flex-col gap-6">
      <div>
        <SectionTitle icon={<FlagBanner size={20} />}>
          <span className="text-lg">Shared items (who carries what)</span>
        </SectionTitle>
        <div className="flex flex-col gap-2">
          {general.length === 0 ? (
            <p className="text-sm text-muted">Tents, stoves, first-aid kits — add the group gear here.</p>
          ) : (
            general.map((item) =>
              editGeneral?.id === item.id ? (
                <div key={item.id} className="grid gap-2 rounded-xl border border-accent/40 bg-accent/5 p-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_auto_auto]">
                  <Input
                    label=""
                    aria-label="Item name"
                    value={editGeneralDraft.name}
                    onChange={(event) => setEditGeneralDraft((current) => ({ ...current, name: event.target.value }))}
                  />
                  <Input
                    label=""
                    aria-label="Quantity"
                    value={editGeneralDraft.quantity}
                    onChange={(event) => setEditGeneralDraft((current) => ({ ...current, quantity: event.target.value }))}
                  />
                  <Select
                    label=""
                    aria-label="Assigned to"
                    value={editGeneralDraft.assigned_to}
                    onChange={(event) => setEditGeneralDraft((current) => ({ ...current, assigned_to: event.target.value }))}
                  >
                    <option value="">Unassigned</option>
                    {members.map((member) => (
                      <option key={member.user_id} value={member.user_id}>
                        {member.display_name}
                      </option>
                    ))}
                  </Select>
                  <Button
                    variant="primary"
                    className="min-h-10 px-3"
                    busy={saveGeneralEdit.isPending}
                    disabled={!editGeneralDraft.name.trim()}
                    onClick={() => saveGeneralEdit.mutate()}
                  >
                    Save
                  </Button>
                  <Button className="min-h-10 px-3" onClick={() => setEditGeneral(null)}>
                    <X size={14} />
                  </Button>
                </div>
              ) : (
              <div key={item.id} className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
                <button
                  type="button"
                  aria-pressed={item.done}
                  onClick={() => toggleGeneral.mutate({ id: item.id, done: !item.done })}
                  className={`press flex size-6 shrink-0 items-center justify-center rounded-full border ${item.done ? "border-on bg-on/20 text-on" : "border-line-strong text-muted"}`}
                >
                  <CheckCircle size={14} weight={item.done ? "fill" : undefined} />
                </button>
                <div className="min-w-0 flex-1">
                  <p className={`truncate text-sm font-semibold ${item.done ? "text-muted line-through" : "text-ink"}`}>
                    {item.name} {item.quantity ? <span className="font-normal text-muted">({item.quantity})</span> : null}
                  </p>
                  <p className="text-xs text-muted">
                    {item.assigned_to_name ? `→ ${item.assigned_to_name} carries this` : "unassigned"} · {categoryLabel(item.category)}
                  </p>
                </div>
                <Button
                  variant="secondary"
                  className="min-h-8 px-2"
                  aria-label="Edit item"
                  onClick={() => {
                    setEditGeneral(item);
                    setEditGeneralDraft({
                      name: item.name,
                      quantity: item.quantity,
                      assigned_to: item.assigned_to_user_id ? String(item.assigned_to_user_id) : "",
                    });
                  }}
                >
                  <PencilSimple size={13} />
                </Button>
                <Button variant="danger" className="min-h-8 px-2" aria-label="Remove" onClick={() => removeGeneral.mutate(item.id)}>
                  <TrashSimple size={13} />
                </Button>
              </div>
              ),
            )
          )}
          <div className="grid gap-2 sm:grid-cols-[minmax(0,2fr)_auto_minmax(0,1fr)_minmax(0,1fr)_auto]">
            <Input placeholder="Dome tent x2" value={generalDraft.name} onChange={(event) => setGeneralDraft((current) => ({ ...current, name: event.target.value }))} />
            <Select value={generalDraft.category} onChange={(event) => setGeneralDraft((current) => ({ ...current, category: event.target.value }))} className="sm:w-32">
              {GENERAL_CATEGORIES.map((category) => (
                <option key={category} value={category}>
                  {categoryLabel(category)}
                </option>
              ))}
            </Select>
            <Input placeholder="Qty (2 tents)" value={generalDraft.quantity} onChange={(event) => setGeneralDraft((current) => ({ ...current, quantity: event.target.value }))} />
            <Select value={generalDraft.assigned_to} onChange={(event) => setGeneralDraft((current) => ({ ...current, assigned_to: event.target.value }))}>
              <option value="">Unassigned</option>
              {members.map((member) => (
                <option key={member.user_id} value={member.user_id}>
                  {member.display_name}
                </option>
              ))}
            </Select>
            <Button variant="primary" disabled={!generalDraft.name.trim()} busy={addGeneral.isPending} onClick={() => addGeneral.mutate()}>
              <Plus size={15} />
            </Button>
          </div>
        </div>
      </div>

      <div>
        <SectionTitle icon={<FlagBanner size={20} />}>
          <span className="text-lg">Personal packing items</span>
        </SectionTitle>
        <div className="flex flex-col gap-2">
          {personal.length === 0 ? (
            <p className="text-sm text-muted">The per-person list every participant ticks off. Add common items or one for a specific member.</p>
          ) : (
            personal.map((item) =>
              editPersonal?.id === item.id ? (
                <div key={item.id} className="grid gap-2 rounded-xl border border-accent/40 bg-accent/5 p-3 sm:grid-cols-[minmax(0,2fr)_auto_minmax(0,1fr)_auto_auto]">
                  <Input
                    label=""
                    aria-label="Item name"
                    value={editPersonalDraft.name}
                    onChange={(event) => setEditPersonalDraft((current) => ({ ...current, name: event.target.value }))}
                  />
                  <Select
                    label=""
                    aria-label="Category"
                    value={editPersonalDraft.category}
                    onChange={(event) => setEditPersonalDraft((current) => ({ ...current, category: event.target.value }))}
                    className="sm:w-32"
                  >
                    {PERSONAL_CATEGORIES.map((category) => (
                      <option key={category} value={category}>
                        {categoryLabel(category)}
                      </option>
                    ))}
                  </Select>
                  <Select
                    label=""
                    aria-label="Applies to"
                    value={editPersonalDraft.member}
                    onChange={(event) => setEditPersonalDraft((current) => ({ ...current, member: event.target.value }))}
                  >
                    <option value="">Everyone</option>
                    {members.map((member) => (
                      <option key={member.user_id} value={member.user_id}>
                        {member.display_name}
                      </option>
                    ))}
                  </Select>
                  <Button
                    variant="primary"
                    className="min-h-10 px-3"
                    busy={savePersonalEdit.isPending}
                    disabled={!editPersonalDraft.name.trim()}
                    onClick={() => savePersonalEdit.mutate()}
                  >
                    Save
                  </Button>
                  <Button className="min-h-10 px-3" onClick={() => setEditPersonal(null)}>
                    <X size={14} />
                  </Button>
                </div>
              ) : (
              <div key={item.id} className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-ink">{item.name}</p>
                  <p className="text-xs text-muted">
                    {item.applies_to_all ? "everyone" : `only ${item.member_name}`} · {categoryLabel(item.category)}
                  </p>
                </div>
                <Button
                  variant="secondary"
                  className="min-h-8 px-2"
                  aria-label="Edit item"
                  onClick={() => {
                    setEditPersonal(item);
                    setEditPersonalDraft({
                      name: item.name,
                      category: item.category,
                      member: item.member ? String(item.member) : "",
                    });
                  }}
                >
                  <PencilSimple size={13} />
                </Button>
                <Button variant="danger" className="min-h-8 px-2" aria-label="Remove" onClick={() => removePersonal.mutate(item.id)}>
                  <TrashSimple size={13} />
                </Button>
              </div>
              ),
            )
          )}
          <div className="grid gap-2 sm:grid-cols-[minmax(0,2fr)_auto_minmax(0,1fr)_auto]">
            <Input placeholder="Thermal inners (top + bottom)" value={personalDraft.name} onChange={(event) => setPersonalDraft((current) => ({ ...current, name: event.target.value }))} />
            <Select value={personalDraft.category} onChange={(event) => setPersonalDraft((current) => ({ ...current, category: event.target.value }))} className="sm:w-32">
              {PERSONAL_CATEGORIES.map((category) => (
                <option key={category} value={category}>
                  {categoryLabel(category)}
                </option>
              ))}
            </Select>
            <Select value={personalDraft.member} onChange={(event) => setPersonalDraft((current) => ({ ...current, member: event.target.value }))}>
              <option value="">For everyone</option>
              {members.map((member) => (
                <option key={member.user_id} value={member.user_id}>
                  Only {member.display_name}
                </option>
              ))}
            </Select>
            <Button variant="primary" disabled={!personalDraft.name.trim()} busy={addPersonal.isPending} onClick={() => addPersonal.mutate()}>
              <Plus size={15} />
            </Button>
          </div>
        </div>
      </div>
    </section>
  );
}

/* ----------------------------- Highlights editor -------------------------- */

function HighlightsEditor({
  slug,
  showPublic,
  onTogglePublic,
  onChanged,
}: {
  slug: string;
  showPublic: boolean;
  onTogglePublic: () => void;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [caption, setCaption] = useState("");
  const [uploading, setUploading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const videoInputRef = useRef<HTMLInputElement>(null);

  const highlights = useQuery({ queryKey: ["highlights", slug], queryFn: () => api.listHighlights(slug) });
  const items = highlights.data?.items ?? [];
  const imageCount = items.filter((item) => !item.is_video).length;
  const videoCount = items.filter((item) => item.is_video).length;

  const uploadVideo = useMutation({
    mutationFn: (file: File) => {
      if (file.size > 100 * 1024 * 1024) {
        throw new Error("Video is over the 100 MB cap — trim or compress it first.");
      }
      if (!/\.(mp4|webm|mov|m4v)$/i.test(file.name)) {
        throw new Error("Only MP4, WebM or MOV videos.");
      }
      setUploading(true);
      return api.createHighlight(slug, file, caption.trim(), true);
    },
    onSuccess: () => {
      toast.success("Video highlight added.");
      setCaption("");
      setUploading(false);
      onChanged();
      void highlights.refetch();
    },
    onError: (error) => {
      setUploading(false);
      toast.error(error instanceof Error ? error.message : "Could not upload the video.");
    },
  });

  const upload = useMutation({
    mutationFn: (file: File) => {
      if (file.size > 50 * 1024 * 1024) {
        throw new Error("Image is over the 50 MB cap — compress it first.");
      }
      if (!/\.(png|jpe?g|webp|gif|heic)$/i.test(file.name)) {
        throw new Error("Only PNG, JPG, WebP, GIF or HEIC images.");
      }
      setUploading(true);
      return api.createHighlight(slug, file, caption.trim());
    },
    onSuccess: () => {
      toast.success("Highlight added.");
      setCaption("");
      setUploading(false);
      onChanged();
      void highlights.refetch();
    },
    onError: (error) => {
      setUploading(false);
      toast.error(error instanceof Error ? error.message : "Could not upload the image.");
    },
  });

  const editCaption = useMutation({
    mutationFn: ({ id, text }: { id: number; text: string }) => api.updateHighlight(slug, id, { caption: text }),
    onSuccess: () => {
      toast.success("Caption saved.");
      onChanged();
      void highlights.refetch();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not save the caption."),
  });

  const remove = useMutation({
    mutationFn: (id: number) => api.deleteHighlight(slug, id),
    onSuccess: () => {
      toast.success("Highlight removed.");
      onChanged();
      void highlights.refetch();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not remove the image."),
  });

  return (
    <section className="flex flex-col gap-4">
      <div>
        <SectionTitle icon={<Images size={20} />}>
          <span className="text-lg">Trip highlights</span>
        </SectionTitle>
        <p className="-mt-2 text-xs text-muted">
          Up to 7 showcase images ({imageCount}/7 used) and 3 short videos ({videoCount}/3 used, max 100 MB each).
          Members see them in the workspace carousel and can download them; the toggle below decides whether the
          public preview shows them too. Max 50 MB per image.
        </p>
      </div>

      <label className="press flex cursor-pointer items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
        <input
          type="checkbox"
          checked={showPublic}
          onChange={onTogglePublic}
          className="size-4 accent-accent"
        />
        <span className="flex-1 text-sm text-ink-2">
          Show highlights publicly
          <span className="block text-xs text-muted">
            On: anyone viewing the trip page sees them. Off: members only.
          </span>
        </span>
        <Badge tone={showPublic ? "on" : "muted"}>{showPublic ? "public" : "members only"}</Badge>
      </label>

      <GlassCard className="flex flex-col gap-3">
        <Input
          label="Caption (optional)"
          placeholder="Summit sunrise, Day 3 waterfall…"
          value={caption}
          onChange={(event) => setCaption(event.target.value)}
        />
        <input
          ref={inputRef}
          type="file"
          accept="image/*"
          className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0] ?? null;
            if (file) upload.mutate(file);
            if (inputRef.current) inputRef.current.value = "";
          }}
        />
        <input
          ref={videoInputRef}
          type="file"
          accept="video/mp4,video/webm,video/quicktime,.mp4,.webm,.mov,.m4v"
          className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0] ?? null;
            if (file) uploadVideo.mutate(file);
            if (videoInputRef.current) videoInputRef.current.value = "";
          }}
        />
        <div className="grid gap-2 sm:grid-cols-2">
          <Button
            variant="primary"
            disabled={uploading || imageCount >= 7}
            onClick={() => inputRef.current?.click()}
          >
            <Plus size={15} /> {uploading ? "Uploading…" : imageCount >= 7 ? "Image limit (7)" : "Add image"}
          </Button>
          <Button
            variant="secondary"
            disabled={uploading || videoCount >= 3}
            onClick={() => videoInputRef.current?.click()}
          >
            <VideoCamera size={15} /> {videoCount >= 3 ? "Video limit (3)" : "Add video (≤100 MB)"}
          </Button>
        </div>
      </GlassCard>

      {items.length === 0 ? (
        <p className="text-sm text-muted">No highlights yet — the workspace carousel appears once you add the first one.</p>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {items.map((highlight) => (
            <GlassCard key={highlight.id} className="overflow-hidden p-0!">
              {highlight.is_video && highlight.video_url ? (
                <video src={highlight.video_url} controls preload="metadata" className="h-44 w-full bg-black object-cover" />
              ) : (
                <img src={highlight.image_url ?? ""} alt={highlight.caption || "Highlight"} className="h-44 w-full object-cover" />
              )}
              <div className="flex items-center gap-2 p-3">
                <input
                  type="text"
                  aria-label="Highlight caption"
                  placeholder="Add a caption…"
                  defaultValue={highlight.caption}
                  onBlur={(event) => {
                    if (event.target.value.trim() !== highlight.caption) {
                      editCaption.mutate({ id: highlight.id, text: event.target.value.trim() });
                    }
                  }}
                  className="min-w-0 flex-1 rounded-lg border border-line bg-glass-2 px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
                />
                <Button variant="danger" className="min-h-9 px-2.5" aria-label="Remove highlight" onClick={() => remove.mutate(highlight.id)}>
                  <TrashSimple size={15} />
                </Button>
              </div>
            </GlassCard>
          ))}
        </div>
      )}
    </section>
  );
}
