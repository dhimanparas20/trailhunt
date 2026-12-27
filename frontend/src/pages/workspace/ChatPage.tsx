/**
 * Chat: private 1:1 threads between members and hosts (never member↔member).
 * Any message can be reacted to with the famous emoji set.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import * as interactions from "../../api/interactions";
import { ApiError } from "../../api/client";
import { formatDate, formatDateTime } from "../../lib/format";
import { useAuth } from "../../auth/AuthContext";
import { useToast } from "../../components/Toast";
import { useWorkspace } from "./TrekWorkspace";
import { Avatar, Button, EmptyState, GlassCard, LoadError, Skeleton } from "../../components/ui";

export function ChatPage() {
  const { trek, slug } = useWorkspace();
  const queryClient = useQueryClient();
  const [openWith, setOpenWith] = useState<number | null>(null);

  const conversations = useQuery({
    queryKey: ["conversations", slug],
    queryFn: () => interactions.listConversations(slug),
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["conversations", slug] });
    void queryClient.invalidateQueries({ queryKey: ["trek-summary", slug] });
  };

  if (conversations.isLoading) {
    return (
      <div className="grid gap-3 sm:grid-cols-2">
        {[0, 1, 2, 3].map((key) => (
          <Skeleton key={key} className="h-20" />
        ))}
      </div>
    );
  }

  if (!conversations.data) {
    return <LoadError title="Couldn't load your chats" busy={conversations.isFetching} onRetry={() => void conversations.refetch()} />;
  }
  const rows = conversations.data.items;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-muted">
          Private threads with {trek.is_host || trek.is_platform_admin ? "hosts and participants" : "the hosts"} — nobody else ever sees these.
        </p>
      </div>

      {openWith !== null ? (
        <Thread slug={slug} partnerId={openWith} onBack={() => { setOpenWith(null); refresh(); }} />
      ) : rows.length === 0 ? (
        <EmptyState
          title="No chats yet"
          note={
            trek.is_host
              ? "Your participants can reach you here — share the trip so they can join first."
              : "Message a host to ask questions privately before or during the trip."
          }
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {rows.map((row) => (
            <button
              key={row.user.user_id}
              type="button"
              onClick={() => setOpenWith(row.user.user_id)}
              className="press text-left"
            >
              <GlassCard
                className={`flex items-center gap-3 ${row.unread > 0 ? "border-accent/40 ring-1 ring-accent/25" : ""}`}
              >
                <Avatar name={row.user.display_name} url={row.user.avatar_url} size={44} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <p className="truncate font-semibold text-ink">{row.user.display_name}</p>
                    {row.is_host ? (
                      <span className="shrink-0 rounded-full bg-warn/15 px-2 py-0.5 text-[11px] font-bold text-warn">👑 Host</span>
                    ) : null}
                    {row.unread > 0 ? (
                      <span className="tabular rounded-full bg-danger/20 px-2 py-0.5 text-[11px] font-bold text-danger">
                        +{row.unread} new
                      </span>
                    ) : null}
                  </div>
                  <p className={`truncate text-sm ${row.unread > 0 ? "font-semibold text-ink" : "text-ink-2"}`}>
                    {row.unread > 0 && row.last_message_from
                      ? `New from ${row.last_message_from}: ${row.last_message}`
                      : row.last_message
                        ? `${row.last_message_from ? `${row.last_message_from}: ` : ""}${row.last_message}`
                        : "Say hello 👋"}
                  </p>
                  {row.last_message_at ? (
                    <p className="text-xs text-muted">{formatDate(row.last_message_at)}</p>
                  ) : null}
                </div>
              </GlassCard>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Thread({ slug, partnerId, onBack }: { slug: string; partnerId: number; onBack: () => void }) {
  const { user: me } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState("");
  const [replyTo, setReplyTo] = useState<interactions.DirectMessage | null>(null);

  const thread = useQuery({
    queryKey: ["thread", slug, partnerId],
    queryFn: () => interactions.getThread(slug, partnerId),
    refetchInterval: 15000,
  });

  const messagesEndRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ block: "end" });
  }, [thread.data?.items.length]);

  // The box grows with its text, up to about five lines.
  const inputRef = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const box = inputRef.current;
    if (!box) return;
    box.style.height = "auto";
    box.style.height = `${Math.min(box.scrollHeight, 136)}px`;
  }, [draft]);

  const unsend = useMutation({
    mutationFn: (messageId: number) => interactions.unsendMessage(slug, messageId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["thread", slug, partnerId] });
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "Could not unsend."),
  });

  const send = useMutation({
    mutationFn: () =>
      interactions.sendMessage(slug, partnerId, draft.trim(), replyTo?.id ?? undefined),
    onSuccess: () => {
      setDraft("");
      setReplyTo(null);
      void queryClient.invalidateQueries({ queryKey: ["thread", slug, partnerId] });
      void queryClient.invalidateQueries({ queryKey: ["conversations", slug] });
    },
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "Could not send the message."),
  });

  const refreshThread = () =>
    void queryClient.invalidateQueries({ queryKey: ["thread", slug, partnerId] });

  if (thread.isLoading) return <Skeleton className="h-96" />;
  if (!thread.data) {
    return (
      <div className="flex flex-col gap-3">
        <Button className="self-start" onClick={onBack}>
          ← Back
        </Button>
        <LoadError title="Couldn't load this chat" busy={thread.isFetching} onRetry={() => void thread.refetch()} />
      </div>
    );
  }
  const { partner, items } = thread.data;

  return (
    <GlassCard className="flex flex-col gap-3">
      <div className="flex items-center gap-3 border-b border-line pb-3">
        <Button className="min-h-9 px-3" onClick={onBack}>
          ← Back
        </Button>
        {partner ? <Avatar name={partner.display_name} url={partner.avatar_url} size={32} /> : null}
        <div>
          {partner ? (
            <Link to={`/people/${partner.user_id}`} className="font-semibold text-ink hover:text-accent">
              {partner.display_name}
            </Link>
          ) : (
            <p className="font-semibold text-ink">Chat</p>
          )}
          <p className="text-xs text-muted">Private — only you two can read this</p>
        </div>
      </div>

      <div className="flex max-h-[55vh] flex-col gap-3 overflow-y-auto pr-1">
        {items.length === 0 ? (
          <p className="py-8 text-center text-sm text-muted">No messages yet — say hello 👋</p>
        ) : (
          items.map((message) => {
            const mine = message.sender.user_id === me?.id;
            return (
              <div key={message.id} className={`flex flex-col ${mine ? "items-end" : "items-start"}`}>
                <div
                  className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-[14.5px] leading-relaxed ${
                    message.deleted
                      ? "border border-dashed border-line bg-glass-2 text-muted"
                      : mine
                        ? "bg-accent/15 text-ink"
                        : "border border-line bg-glass-2 text-ink-2"
                  }`}
                >
                  {message.deleted ? (
                    <p className="flex items-center gap-1.5 italic">🚫 This message was deleted</p>
                  ) : (
                    <>
                      {mine ? null : <p className="mb-0.5 text-[11px] font-semibold text-accent">{message.sender.display_name}</p>}
                      {message.reply_preview ? (
                        <p className="mb-1.5 rounded-lg border-l-2 border-accent/50 bg-black/10 px-2.5 py-1 text-[12px] text-muted">
                          ↩ {message.reply_preview.sender}: {message.reply_preview.body}
                        </p>
                      ) : null}
                      <p className="[overflow-wrap:anywhere] whitespace-pre-line">{message.body}</p>
                    </>
                  )}
                  <p className="mt-1 text-right text-[11px] text-muted">{formatDateTime(message.created_at)}</p>
                </div>
                <div className="mt-1 flex items-center gap-1.5">
                  {message.deleted ? null : (
                    <>
                      <button
                        type="button"
                        aria-label="Reply to this message"
                        onClick={() => setReplyTo(message)}
                        className="press rounded-full border border-line bg-glass-2 px-2.5 py-0.5 text-[11px] font-semibold text-muted hover:text-ink"
                      >
                        ↩ Reply
                      </button>
                      {mine ? (
                        <button
                          type="button"
                          aria-label="Unsend this message"
                          disabled={unsend.isPending && unsend.variables === message.id}
                          onClick={() => unsend.mutate(message.id)}
                          className="press rounded-full border border-danger/30 bg-danger/10 px-2.5 py-0.5 text-[11px] font-semibold text-danger hover:bg-danger/20"
                        >
                          Unsend
                        </button>
                      ) : null}
                    </>
                  )}
                  <EmojiRow
                    slug={slug}
                    messageId={message.id}
                    reactions={message.reactions}
                    onChanged={refreshThread}
                  />
                </div>
              </div>
            );
          })
        )}
        <div ref={messagesEndRef} />
      </div>

      {replyTo ? (
        <div className="flex items-center gap-2 rounded-xl border border-accent/30 bg-accent/10 px-3 py-2 text-[12px]">
          <span className="min-w-0 flex-1 truncate text-ink-2">
            ↩ Replying to <span className="font-semibold text-ink">{replyTo.sender.display_name}:</span>{" "}
            {replyTo.body.slice(0, 80)}
          </span>
          <button
            type="button"
            aria-label="Cancel reply"
            onClick={() => setReplyTo(null)}
            className="press shrink-0 font-semibold text-muted hover:text-ink"
          >
            cancel
          </button>
        </div>
      ) : null}

      <div className="flex items-end gap-2 border-t border-line pt-3">
        <textarea
          ref={inputRef}
          rows={1}
          aria-label="Message"
          placeholder={replyTo ? "Write a reply…" : "Write a private message…"}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            // Enter is a new line, like the connection chat; Ctrl/Cmd+Enter sends.
            if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
              event.preventDefault();
              if (draft.trim() && !send.isPending) send.mutate();
            }
          }}
          className="well min-h-12 min-w-0 flex-1 resize-none rounded-3xl px-4 py-3 text-base leading-6 text-ink placeholder:text-muted focus:ring-3 focus:ring-accent/20 focus:outline-none"
        />
        <Button variant="primary" className="min-h-11 px-4" busy={send.isPending} disabled={!draft.trim()} onClick={() => send.mutate()}>
          Send
        </Button>
      </div>
    </GlassCard>
  );
}

function EmojiRow({
  slug,
  messageId,
  reactions,
  onChanged,
}: {
  slug: string;
  messageId: number;
  reactions: { emoji: string; count: number; mine: boolean }[];
  onChanged: () => void;
}) {
  const toast = useToast();
  const [active, setActive] = useState(false);

  const toggle = useMutation({
    mutationFn: (emoji: interactions.EmojiKey) => interactions.toggleReaction(slug, "message", messageId, emoji),
    onSuccess: onChanged,
    onError: (error) =>
      toast.error(error instanceof ApiError ? error.message : "Could not save the reaction."),
  });

  const byKey = new Map(reactions.map((row) => [row.emoji, row]));

  return (
    <div className="flex flex-wrap items-center gap-1">
      {reactions.length > 0 || active ? null : (
        <button
          type="button"
          aria-label="Add reaction"
          onClick={() => setActive(true)}
          className="press rounded-full border border-line bg-glass-2 px-2 py-0.5 text-[11px] text-muted hover:text-ink"
        >
          🙂 +
        </button>
      )}
      {(active || reactions.length > 0
        ? interactions.EMOJIS
        : []
      ).map((emoji) => {
        const state = byKey.get(emoji.key);
        return (
          <button
            key={emoji.key}
            type="button"
            title={emoji.label}
            disabled={toggle.isPending}
            onClick={() => {
              toggle.mutate(emoji.key);
              setActive(false);
            }}
            className={`press flex items-center gap-0.5 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
              state?.mine ? "border-accent/50 bg-accent/15 text-accent" : "border-line bg-glass-2 text-ink-2"
            }`}
          >
            <span aria-hidden>{emoji.symbol}</span>
            {state && state.count > 0 ? state.count : null}
          </button>
        );
      })}
      {[...reactions]
        .filter((row) => !interactions.EMOJIS.some((emoji) => emoji.key === row.emoji))
        .map((row) => (
          <span key={row.emoji} className="rounded-full border border-line bg-glass-2 px-2 py-0.5 text-[11px]">
            {row.emoji} {row.count}
          </span>
        ))}
      {active ? (
        <button
          type="button"
          onClick={() => setActive(false)}
          className="press text-[11px] font-semibold text-muted hover:text-ink"
        >
          cancel
        </button>
      ) : null}
    </div>
  );
}
