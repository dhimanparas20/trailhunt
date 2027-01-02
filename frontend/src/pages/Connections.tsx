/**
 * Connections hub: Chats, Friends, Requests, Activity behind one icon.
 * Tab, request box, search and page all live in the URL.
 */

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Bell, ChatCircleDots, HandWaving, MagnifyingGlass, Prohibit, UsersThree } from "@phosphor-icons/react";

import { ApiError } from "../api/client";
import * as people from "../api/connections";
import { useToast } from "../components/Toast";
import { useConnectionSummary } from "../components/layout";
import { ConnectButton, PersonAvatar, placeOf, useRefreshConnections } from "../components/people";
import { Avatar, Button, EmptyState, GlassCard, Input, LoadError, Pagination, Skeleton } from "../components/ui";
import { formatDate, formatDateTime } from "../lib/format";

const BOXES: { key: people.RequestBox; label: string }[] = [
  { key: "received", label: "Received" },
  { key: "sent", label: "Sent" },
  { key: "declined", label: "Declined" },
];

export function Connections() {
  const [params, setParams] = useSearchParams();
  const summary = useConnectionSummary();
  const tab = params.get("tab") ?? "chats";

  const tabs = [
    { key: "chats", label: "Chats", count: summary?.unread_messages },
    { key: "friends", label: "Friends" },
    { key: "requests", label: "Friend requests", count: summary?.requests },
    { key: "activity", label: "Activity", count: summary?.unread_activity },
  ];

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-5">
      <header>
        <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.025em] text-ink sm:text-4xl">
          Connections
        </h1>
        <p className="mt-1 text-sm text-ink-2">The people you've met on the trail, and what they're up to.</p>
      </header>

      <nav aria-label="Connections sections" className="sticky top-[5.25rem] z-20">
        <div className="tab-rail max-sm:w-full">
          {tabs.map((item) => (
            <button
              key={item.key}
              type="button"
              aria-current={tab === item.key ? "page" : undefined}
              onClick={() => setParams(item.key === "chats" ? {} : { tab: item.key }, { replace: true })}
              className="tab-key max-sm:flex-auto max-sm:gap-1 max-sm:px-1.5 max-sm:text-[13px]"
            >
              {item.label}
              <CountDot count={item.count} />
            </button>
          ))}
        </div>
      </nav>

      <div key={tab} className="rise">
        {tab === "friends" ? <Friends /> : tab === "requests" ? <Requests /> : tab === "activity" ? <Activity /> : <Chats />}
      </div>
    </div>
  );
}

export function CountDot({ count }: { count?: number }) {
  if (!count) return null;
  return (
    <span className="tabular flex h-5 min-w-5 items-center justify-center rounded-full bg-accent px-1.5 text-[11px] font-bold text-on-accent">
      {count > 99 ? "99+" : count}
    </span>
  );
}

function usePage() {
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get("page")) || 1);
  const setPage = (next: number) => {
    const copy = new URLSearchParams(params);
    copy.set("page", String(next));
    setParams(copy, { replace: true });
    window.scrollTo({ top: 0 });
  };
  return [page, setPage] as const;
}

function Rows() {
  return (
    <div className="flex flex-col gap-3">
      {[0, 1, 2].map((key) => (
        <Skeleton key={key} className="h-20" />
      ))}
    </div>
  );
}

/** A person row: the identity links to their profile, actions sit beside it. */
function PersonRow({
  person,
  note,
  children,
}: {
  person: people.PersonCard;
  note?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <GlassCard padded={false} className="flex flex-wrap items-center gap-x-4 gap-y-3 p-4">
      <Link to={`/people/${person.user_id}`} className="flex min-w-[9rem] flex-1 items-center gap-3.5">
        <PersonAvatar person={person} size={44} />
        <span className="min-w-0">
          <span className="block truncate font-semibold text-ink">{person.display_name}</span>
          <span className="block truncate text-[13px] text-muted">{note ?? (placeOf(person) || "View profile")}</span>
        </span>
      </Link>
      {children}
    </GlassCard>
  );
}

/* ----------------------------------- chats --------------------------------- */

function Chats() {
  const [page, setPage] = usePage();
  const chats = useQuery({
    queryKey: ["connections", "chats", page],
    queryFn: () => people.listChats(page),
    refetchInterval: 15_000,
  });

  if (chats.isLoading) return <Rows />;
  if (!chats.data) return <LoadError title="Couldn't load this list" busy={chats.isFetching} onRetry={() => void chats.refetch()} />;
  if (chats.data.items.length === 0) {
    return (
      <div className="flex flex-col gap-5">
        <EmptyState
          icon={<ChatCircleDots size={26} />}
          title="No chats yet"
          note="Once someone accepts your request, you can message them from here or from their profile."
        />
        <Suggestions />
      </div>
    );
  }
  return (
    <>
      <GlassCard padded={false} className="overflow-hidden">
        <ul className="divide-y divide-line">
          {chats.data.items.map((row) => (
            <li key={row.user.user_id}>
              <Link
                to={`/connections/chat/${row.user.user_id}`}
                className="flex items-center gap-3.5 px-4 py-3.5 transition-colors hover:bg-glass-2"
              >
                <Avatar name={row.user.display_name} url={row.user.avatar_url} size={48} />
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline justify-between gap-3">
                    <span className="truncate font-semibold text-ink">{row.user.display_name}</span>
                    <span className="shrink-0 text-xs text-muted">{formatDateTime(row.last_at)}</span>
                  </span>
                  <span className="mt-0.5 flex items-center justify-between gap-3">
                    <span className={`truncate text-sm ${row.unread ? "font-semibold text-ink" : "text-ink-2"}`}>
                      {row.last_mine ? "You: " : ""}
                      {row.last_deleted ? "Message unsent" : row.last_message}
                    </span>
                    <CountDot count={row.unread} />
                  </span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </GlassCard>
      <Pagination page={page} pages={chats.data.pages} onPage={setPage} />
    </>
  );
}

/* ---------------------------------- friends -------------------------------- */

function Friends() {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = usePage();
  const q = params.get("q") ?? "";
  const [draft, setDraft] = useState(q);

  // Search as you type, one request per pause.
  useEffect(() => {
    if (draft.trim() === q) return;
    const timer = setTimeout(() => {
      setParams({ tab: "friends", ...(draft.trim() ? { q: draft.trim() } : {}) }, { replace: true });
    }, 300);
    return () => clearTimeout(timer);
  }, [draft, q, setParams]);

  const friends = useQuery({
    queryKey: ["connections", "friends", q, page],
    queryFn: () => people.listConnections(q, page),
    placeholderData: keepPreviousData,
  });

  if (friends.isLoading) return <Rows />;
  if (!friends.data) return <LoadError title="Couldn't load this list" busy={friends.isFetching} onRetry={() => void friends.refetch()} />;
  const { items, pages } = friends.data;
  const none = items.length === 0 && !q;

  return (
    <div className="flex flex-col gap-3">
      {none ? (
        <EmptyState
          icon={<UsersThree size={26} />}
          title="No friends here yet"
          note="Open a trip, tap someone in the member list, and send them a request."
        />
      ) : (
        <Input
          type="search"
          aria-label="Search friends"
          placeholder="Search friends"
          icon={<MagnifyingGlass size={17} />}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
      )}
      {q && items.length === 0 ? <p className="py-6 text-center text-sm text-muted">No friends match "{q}".</p> : null}
      {items.map((person) => (
        <PersonRow key={person.user_id} person={person}>
          <ConnectButton person={person} state={{ status: "connected", message: "", since: null, retry_at: null }} />
        </PersonRow>
      ))}
      <Pagination page={page} pages={pages} onPage={setPage} />
      <div className="mt-3 flex flex-col gap-6">
        <Suggestions />
        <Blocked />
      </div>
    </div>
  );
}

function Suggestions() {
  const { data } = useQuery({ queryKey: ["connections", "suggestions"], queryFn: people.listSuggestions });
  if (!data?.items.length) return null;
  return (
    <section>
      <h2 className="mb-3 text-lg font-bold text-ink">From your trips</h2>
      <div className="flex flex-col gap-3">
        {data.items.map((person) => (
          <PersonRow
            key={person.user_id}
            person={person}
            note={`${person.shared_trips} ${person.shared_trips === 1 ? "trip" : "trips"} together`}
          >
            <ConnectButton person={person} state={{ status: "none", message: "", since: null, retry_at: null }} />
          </PersonRow>
        ))}
      </div>
    </section>
  );
}

function Blocked() {
  const toast = useToast();
  const refresh = useRefreshConnections();
  const { data } = useQuery({ queryKey: ["connections", "blocked"], queryFn: people.listBlocked });
  const unblock = useMutation({
    mutationFn: people.unblockPerson,
    onSuccess: () => {
      toast.success("Unblocked.");
      refresh();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not unblock."),
  });
  if (!data?.items.length) return null;
  return (
    <details>
      <summary className="flex min-h-11 items-center gap-2 text-sm font-semibold text-ink-2">
        <Prohibit size={16} /> Blocked people ({data.total})
      </summary>
      <ul className="mt-2 flex flex-col gap-2">
        {data.items.map((person) => (
          <li key={person.user_id} className="well flex items-center gap-3 rounded-2xl p-3">
            <Avatar name={person.display_name} url={person.avatar_url} size={36} />
            <span className="min-w-0 flex-1 truncate text-sm font-semibold text-ink">{person.display_name}</span>
            <Button
              className="px-4 text-sm"
              busy={unblock.isPending && unblock.variables === person.user_id}
              onClick={() => unblock.mutate(person.user_id)}
            >
              Unblock
            </Button>
          </li>
        ))}
      </ul>
    </details>
  );
}

/* --------------------------------- requests -------------------------------- */

const EMPTY_BOX: Record<people.RequestBox, [string, string]> = {
  received: ["No requests waiting", "When someone wants to connect, you can look at their profile and decide here."],
  sent: ["Nothing pending", "Requests you send wait here until they're answered."],
  declined: ["Nothing declined", "Requests that were turned down, by you or by them, are listed here."],
};

function Requests() {
  const [params, setParams] = useSearchParams();
  const [page, setPage] = usePage();
  const box = BOXES.find((item) => item.key === params.get("box"))?.key ?? "received";
  const requests = useQuery({
    queryKey: ["connections", "requests", box, page],
    queryFn: () => people.listRequests(box, page),
  });

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-ink-2">
        Looking for trip join requests?{" "}
        <Link to="/organize?tab=requests" className="font-semibold text-accent">
          See Hosting
        </Link>
      </p>
      <div className="flex gap-2">
        {BOXES.map((item) => (
          <button
            key={item.key}
            type="button"
            aria-pressed={box === item.key}
            onClick={() => setParams({ tab: "requests", box: item.key }, { replace: true })}
            className={`press min-h-11 rounded-full border px-4 text-[13px] font-semibold ${
              box === item.key ? "neu-inset border-transparent text-accent" : "border-line bg-glass-2 text-ink-2"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {requests.isLoading ? (
        <Rows />
      ) : !requests.data ? (
        <LoadError title="Couldn't load this list" busy={requests.isFetching} onRetry={() => void requests.refetch()} />
      ) : requests.data.items.length === 0 ? (
        <EmptyState icon={<HandWaving size={26} />} title={EMPTY_BOX[box][0]} note={EMPTY_BOX[box][1]} />
      ) : (
        <div className="flex flex-col gap-3">
          {requests.data.items.map((request) => (
            <PersonRow
              key={request.user.user_id}
              person={request.user}
              note={
                box === "declined"
                  ? `${request.sent_by_me ? "They declined" : "You declined"} on ${formatDate(request.responded_at)}`
                  : [placeOf(request.user), formatDate(request.requested_at)].filter(Boolean).join(" · ")
              }
            >
              {request.message && box !== "declined" ? (
                <p className="well w-full rounded-2xl px-4 py-3 text-sm break-words text-ink-2">"{request.message}"</p>
              ) : null}
              <ConnectButton person={request.user} state={request.connection} />
            </PersonRow>
          ))}
        </div>
      )}
      {requests.data ? <Pagination page={page} pages={requests.data.pages} onPage={setPage} /> : null}
    </div>
  );
}

/* --------------------------------- activity -------------------------------- */

function Activity() {
  const [page, setPage] = usePage();
  const queryClient = useQueryClient();
  const activity = useQuery({ queryKey: ["activity", page], queryFn: () => people.listActivity(page) });
  const loaded = activity.isSuccess;

  // Opening the list counts as reading it. The rows on screen keep their "new"
  // mark because only the badge is refetched.
  useEffect(() => {
    if (!loaded) return;
    void people
      .markActivityRead()
      .then(() => queryClient.invalidateQueries({ queryKey: ["connections", "summary"] }))
      .catch(() => undefined);
  }, [loaded, queryClient]);

  if (activity.isLoading) return <Rows />;
  if (!activity.data) return <LoadError title="Couldn't load this list" busy={activity.isFetching} onRetry={() => void activity.refetch()} />;
  if (activity.data.items.length === 0) {
    return (
      <EmptyState
        icon={<Bell size={26} />}
        title="Nothing new"
        note="Requests, trips your friends post, and updates from your trips show up here."
      />
    );
  }
  return (
    <>
      <GlassCard padded={false} className="overflow-hidden">
        <ul className="divide-y divide-line">
          {activity.data.items.map((row) => (
            <li key={row.id}>
              <Link to={row.url || "/connections"} className="flex gap-3 px-4 py-3.5 transition-colors hover:bg-glass-2">
                <span
                  className={`mt-1.5 size-2 shrink-0 rounded-full ${row.read ? "bg-transparent" : "bg-accent"}`}
                />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-semibold break-words text-ink">
                    {row.title}
                    {row.read ? null : <span className="sr-only"> (new)</span>}
                  </span>
                  {row.body ? <span className="mt-0.5 line-clamp-2 text-sm break-words text-ink-2">{row.body}</span> : null}
                  <span className="mt-1 block text-xs text-muted">{formatDateTime(row.created_at)}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </GlassCard>
      <Pagination page={page} pages={activity.data.pages} onPage={setPage} />
      <p className="mt-4 text-center text-xs text-muted">
        Choose what you hear about in{" "}
        <Link to="/profile?tab=notifications" className="font-semibold text-accent hover:underline">
          notification settings
        </Link>
        .
      </p>
    </>
  );
}
