/** One private chat, full height: header, scrolling messages, composer. */

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowBendUpLeft, ArrowLeft, PaperPlaneTilt, Smiley, TrashSimple, X } from "@phosphor-icons/react";

import { ApiError } from "../api/client";
import * as people from "../api/connections";
import { EmojiPicker } from "../components/EmojiPicker";
import { useToast } from "../components/Toast";
import { Avatar, Button, EmptyState, LoadError, Skeleton } from "../components/ui";
import { formatDate } from "../lib/format";

const PAGE = 50;
const POLL_MS = 5_000;
const RETRY_MS = 15_000;

/** One to three emojis and nothing else: shown large, without a bubble. */
const EMOJI_ONLY = /^(?:\p{Extended_Pictographic}(?:\uFE0F|\p{Emoji_Modifier}|\u200D\p{Extended_Pictographic})*\s*){1,3}$/u;

const timeOf = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

export function ConnectionChat() {
  const { userId = "" } = useParams();
  // A fresh component per person: drafts and scroll must not leak across chats.
  return <Chat key={userId} userId={userId} />;
}

function Chat({ userId }: { userId: string }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [limit, setLimit] = useState(PAGE);
  const [draft, setDraft] = useState("");
  const [emojis, setEmojis] = useState(false);
  const [replyTo, setReplyTo] = useState<people.ChatMessage | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const seen = useRef({ first: 0, last: 0, height: 0 });

  const chat = useQuery({
    queryKey: ["chat", userId, limit],
    queryFn: () => people.getChat(userId, limit),
    // A dropped signal only slows polling down; a refused chat stops it.
    refetchInterval: ({ state }) => {
      if (state.status !== "error") return POLL_MS;
      return state.error instanceof ApiError && [403, 404].includes(state.error.status) ? false : RETRY_MS;
    },
    placeholderData: keepPreviousData,
    retry: false,
  });
  const items = chat.data?.items ?? [];
  const first = items[0]?.id ?? 0;
  const last = items[items.length - 1]?.id ?? 0;

  // Stay at the bottom for new messages unless the reader scrolled up; keep
  // the same message in view when older ones are added above.
  useLayoutEffect(() => {
    const list = listRef.current;
    if (!list || !last) return;
    const before = seen.current;
    const grown = list.scrollHeight - before.height;
    if (last !== before.last) {
      const wasAtBottom = before.height - list.scrollTop - list.clientHeight < 120;
      if (!before.last || wasAtBottom || items[items.length - 1].mine) list.scrollTop = list.scrollHeight;
    } else if (first < before.first) {
      list.scrollTop += grown;
    }
    seen.current = { first, last, height: list.scrollHeight };
  }, [first, last, items]);

  // The box grows with its text, typed or picked, up to about five lines.
  useLayoutEffect(() => {
    const box = inputRef.current;
    if (!box) return;
    box.style.height = "auto";
    box.style.height = `${Math.min(box.scrollHeight, 136)}px`;
  }, [draft]);

  // At the caret, without focusing: that would pop the phone keyboard up.
  const addEmoji = (emoji: string) => {
    const box = inputRef.current;
    const start = box?.selectionStart ?? draft.length;
    const next = draft.slice(0, start) + emoji + draft.slice(box?.selectionEnd ?? start);
    if (next.length > 2000) return;
    setDraft(next);
    requestAnimationFrame(() => box?.setSelectionRange(start + emoji.length, start + emoji.length));
  };

  // Loading the thread marked it as read: refresh the badges.
  useEffect(() => {
    if (last) void queryClient.invalidateQueries({ queryKey: ["connections"] });
  }, [last, queryClient]);

  const reload = () => queryClient.invalidateQueries({ queryKey: ["chat", userId] });
  const onError = (error: unknown) =>
    toast.error(error instanceof ApiError ? error.message : "Could not send. Check your connection.");

  const send = useMutation({
    // Offline, fail at once and restore the text instead of pausing silently.
    networkMode: "always",
    mutationFn: (message: { body: string; replyTo: people.ChatMessage | null }) =>
      people.sendChat(userId, message.body, message.replyTo?.id),
    onSuccess: () => reload(),
    onError: (error, message) => {
      // Nothing typed is lost: put it back in front of whatever came after.
      setDraft((current) => (current ? `${message.body}\n${current}` : message.body));
      setReplyTo((current) => current ?? message.replyTo);
      onError(error);
    },
  });
  const unsend = useMutation({
    mutationFn: (id: number) => people.unsendChat(userId, id),
    onSuccess: () => {
      setSelected(null);
      void reload();
    },
    onError,
  });

  const submit = () => {
    const body = draft.trim();
    if (!body || send.isPending) return;
    send.mutate({ body, replyTo });
    // Cleared right away, so typing on while it sends is safe.
    setDraft("");
    setReplyTo(null);
    setEmojis(false);
    inputRef.current?.focus();
  };

  if (chat.isLoading) return <Skeleton className="flex-1" />;
  if (!chat.data) {
    const missing = chat.error instanceof ApiError && chat.error.status === 404;
    return (
      <div className="flex flex-col gap-4">
        {missing ? (
          <EmptyState title="This chat isn't available" note="You can message people once you're connected with them." />
        ) : (
          <LoadError title="Couldn't load this chat" busy={chat.isFetching} onRetry={() => void chat.refetch()} />
        )}
        <Link to="/connections" className="flex min-h-11 items-center justify-center font-semibold text-accent">
          Back to your chats
        </Link>
      </div>
    );
  }

  const { partner, can_send: canSend, has_more: hasMore } = chat.data;
  const lastMessage = items[items.length - 1];

  return (
    <section
      aria-label={`Chat with ${partner.display_name}`}
      className="surface flex min-h-0 flex-1 flex-col overflow-hidden rounded-3xl"
    >
      <header className="flex items-center gap-1.5 border-b border-line p-2.5">
        <Link
          to="/connections"
          aria-label="Back to chats"
          className="press flex size-11 shrink-0 items-center justify-center rounded-xl text-ink-2 hover:text-ink"
        >
          <ArrowLeft size={20} />
        </Link>
        <Link to={`/people/${partner.user_id}`} className="flex min-w-0 flex-1 items-center gap-3 rounded-xl">
          <Avatar name={partner.display_name} url={partner.avatar_url} size={40} />
          <span className="min-w-0">
            <span className="block truncate font-semibold text-ink">{partner.display_name}</span>
            <span className="block text-xs text-muted">View profile</span>
          </span>
        </Link>
      </header>

      <div ref={listRef} role="log" aria-label="Messages" className="flex min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain px-3 py-4 sm:px-5">
        {hasMore ? (
          <Button
            variant="ghost"
            className="self-center text-sm"
            busy={chat.isPlaceholderData}
            onClick={() => setLimit((current) => current + PAGE)}
          >
            Load earlier messages
          </Button>
        ) : null}
        {items.length === 0 ? (
          <p className="m-auto max-w-60 text-center text-sm text-muted">
            You're connected with {partner.display_name}. Say hello 👋
          </p>
        ) : null}
        {items.map((message, index) => {
          const day = formatDate(message.created_at);
          const previous = items[index - 1];
          const newDay = !previous || formatDate(previous.created_at) !== day;
          const grouped = !newDay && previous.mine === message.mine;
          const open = selected === message.id;
          return (
            <Fragment key={message.id}>
              {newDay ? <p className="my-3 text-center text-xs font-semibold text-muted">{day}</p> : null}
              <div className={`flex flex-col ${message.mine ? "items-end" : "items-start"} ${grouped ? "mt-1" : "mt-3"}`}>
                {message.deleted ? (
                  <p className="rounded-2xl border border-dashed border-line-strong px-4 py-2 text-sm text-muted italic">
                    Message unsent
                  </p>
                ) : (
                  <button
                    type="button"
                    aria-expanded={open}
                    aria-label={`${message.mine ? "You" : partner.display_name}: ${message.body}. Show options`}
                    onClick={() => setSelected(open ? null : message.id)}
                    className={`max-w-[82%] cursor-pointer rounded-3xl text-left select-text sm:max-w-[70%] ${
                      !message.reply_to && EMOJI_ONLY.test(message.body)
                        ? "px-1 py-1 text-[2.5rem] leading-tight"
                        : `px-4 py-2.5 text-[15px] leading-snug ${
                            message.mine
                              ? "rounded-br-lg bg-accent text-on-accent"
                              : "rounded-bl-lg bg-glass-3 text-ink"
                          }`
                    }`}
                  >
                    {message.reply_to ? (
                      <span className="mb-1.5 line-clamp-2 border-l-2 border-current pl-2.5 text-[13px] break-words opacity-85">
                        {message.reply_to.body || "Message unsent"}
                      </span>
                    ) : null}
                    <span className="block [overflow-wrap:anywhere] whitespace-pre-line">{message.body}</span>
                  </button>
                )}
                {open ? (
                  <span className="mt-1 flex items-center gap-1 text-xs text-muted">
                    <span className="px-1.5">{timeOf(message.created_at)}</span>
                    {canSend ? (
                      <button
                        type="button"
                        onClick={() => {
                          setReplyTo(message);
                          setSelected(null);
                          inputRef.current?.focus();
                        }}
                        className="press flex min-h-11 items-center gap-1.5 rounded-xl px-2.5 font-semibold text-ink-2 hover:text-ink"
                      >
                        <ArrowBendUpLeft size={15} /> Reply
                      </button>
                    ) : null}
                    {message.mine ? (
                      <button
                        type="button"
                        disabled={unsend.isPending}
                        onClick={() => unsend.mutate(message.id)}
                        className="press flex min-h-11 items-center gap-1.5 rounded-xl px-2.5 font-semibold text-danger"
                      >
                        <TrashSimple size={15} /> Unsend
                      </button>
                    ) : null}
                  </span>
                ) : null}
              </div>
            </Fragment>
          );
        })}
        {lastMessage?.mine && !lastMessage.deleted ? (
          <p className="mt-1 pr-1 text-right text-xs text-muted">{lastMessage.read ? "Seen" : "Sent"}</p>
        ) : null}
      </div>

      {canSend ? (
        <form
          className="border-t border-line p-2.5"
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
        >
          {replyTo ? (
            <div className="mb-2 flex items-center gap-2 rounded-2xl bg-glass-2 pl-4 text-[13px] text-ink-2">
              <span className="min-w-0 flex-1 truncate">
                Replying to {replyTo.mine ? "yourself" : partner.display_name}: {replyTo.body}
              </span>
              <button
                type="button"
                aria-label="Cancel reply"
                onClick={() => setReplyTo(null)}
                className="press flex size-11 shrink-0 items-center justify-center text-muted hover:text-ink"
              >
                <X size={15} />
              </button>
            </div>
          ) : null}
          {emojis ? <EmojiPicker onPick={addEmoji} /> : null}
          <div className="flex items-end gap-1.5">
            <button
              type="button"
              aria-label="Emojis"
              aria-expanded={emojis}
              onClick={() => setEmojis((open) => !open)}
              className={`press flex size-12 shrink-0 items-center justify-center rounded-full hover:text-ink ${
                emojis ? "neu-inset text-accent" : "text-ink-2"
              }`}
            >
              <Smiley size={24} />
            </button>
            <textarea
              ref={inputRef}
              rows={1}
              aria-label="Message"
              placeholder="Message…"
              maxLength={2000}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                // Enter is a new line, like the trip chat; Ctrl/Cmd+Enter sends.
                if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
                  event.preventDefault();
                  submit();
                }
              }}
              className="well min-h-12 min-w-0 flex-1 resize-none rounded-3xl px-4 py-3 text-base leading-6 text-ink placeholder:text-muted focus:ring-3 focus:ring-accent/20 focus:outline-none"
            />
            <Button
              type="submit"
              variant="primary"
              aria-label="Send"
              className="size-12 shrink-0 rounded-full !px-0"
              busy={send.isPending}
              disabled={!draft.trim()}
            >
              <PaperPlaneTilt size={20} weight="fill" />
            </Button>
          </div>
        </form>
      ) : (
        <p className="border-t border-line p-4 text-center text-sm text-muted">
          You're not connected any more, so you can't send messages.
        </p>
      )}
    </section>
  );
}
