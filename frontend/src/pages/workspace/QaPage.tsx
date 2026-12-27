/** Q&A: ask the host, thread replies (host-only or open per question),
 * host answers highlighted, emoji reactions on every reply. */

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ChatCircleDots, Chats, CheckCircle, SealCheck, ShieldStar } from "@phosphor-icons/react";

import * as content from "../../api/content";
import { useAuth } from "../../auth/AuthContext";
import { useToast } from "../../components/Toast";
import { ApiError } from "../../api/client";
import { formatDateTime } from "../../lib/format";
import { useWorkspace } from "./TrekWorkspace";
import { EmojiBar } from "../../components/Reactions";
import { Avatar, Button, EmptyState, GlassCard, LoadError, Pagination, Skeleton, Textarea } from "../../components/ui";

function ReplyRow({ slug, questionId, reply, mine, canReply }: {
  slug: string;
  questionId: number;
  reply: content.Reply;
  mine: boolean;
  canReply: boolean;
}) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [body, setBody] = useState("");
  const [replying, setReplying] = useState(false);
  const [editing, setEditing] = useState(false);

  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["questions", slug] });

  const send = useMutation({
    mutationFn: () => content.createReply(slug, questionId, body.trim()),
    onSuccess: () => {
      setBody("");
      setReplying(false);
      refresh();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not post the reply."),
  });

  const editReply = useMutation({
    mutationFn: () => content.updateReply(slug, questionId, reply.id, body.trim()),
    onSuccess: () => {
      toast.success("Reply updated.");
      setEditing(false);
      setBody("");
      refresh();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update."),
  });

  const removeReply = useMutation({
    mutationFn: () => content.deleteReply(slug, questionId, reply.id),
    onSuccess: () => {
      toast.success("Reply deleted.");
      refresh();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not delete."),
  });

  return (
    <div className="flex flex-col gap-2">
      <li className={`flex gap-3 rounded-xl border p-4 ${reply.is_answer ? "border-on/30 bg-on/10" : "border-line bg-glass-2"}`}>
        <Avatar name={reply.author.display_name} url={reply.author.avatar_url} size={34} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-ink">{reply.author.display_name}</span>
            {reply.is_answer ? (
              <span className="flex items-center gap-1 text-[11px] font-semibold text-on">
                <SealCheck size={13} weight="fill" /> Host answer
              </span>
            ) : null}
            {reply.edited ? <span className="text-[11px] text-muted italic">(edited)</span> : null}
            <span className="text-[11px] text-muted">{formatDateTime(reply.created_at)}</span>
            {mine && !editing ? (
              <span className="ml-auto flex gap-1">
                <button
                  type="button"
                  onClick={() => { setEditing(true); setBody(reply.body); }}
                  className="press text-[11.5px] font-semibold text-muted hover:text-ink"
                >
                  Edit
                </button>
                <button
                  type="button"
                  onClick={() => removeReply.mutate()}
                  className="press text-[11.5px] font-semibold text-muted hover:text-danger"
                >
                  Delete
                </button>
              </span>
            ) : null}
          </div>
          {editing ? (
            <div className="mt-1 flex flex-col gap-2">
              <Textarea
                rows={2}
                label=""
                aria-label="Edit reply"
                value={body}
                onChange={(event) => setBody(event.target.value)}
              />
              <div className="flex gap-2">
                <Button variant="primary" className="min-h-9" busy={editReply.isPending} disabled={!body.trim()} onClick={() => editReply.mutate()}>
                  Save edit
                </Button>
                <Button className="min-h-9" onClick={() => { setEditing(false); setBody(""); }}>
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <p className="mt-1 text-sm leading-relaxed text-ink-2">{reply.body}</p>
          )}
          <div className="mt-2">
            <EmojiBar slug={slug} target="reply" id={reply.id} reactions={reply.reactions} />
          </div>
        </div>
      </li>

      {canReply ? <div className="pl-4">
        {replying ? (
          <div className="flex flex-col gap-2">
            <Textarea
              rows={2}
              label=""
              aria-label="Reply"
              placeholder="Write a reply…"
              value={body}
              onChange={(event) => setBody(event.target.value)}
            />
            <div className="flex gap-2">
              <Button variant="primary" className="min-h-9" busy={send.isPending} disabled={!body.trim()} onClick={() => send.mutate()}>
                Reply
              </Button>
              <Button className="min-h-9" onClick={() => setReplying(false)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <button
            type="button"
            onClick={() => setReplying(true)}
            className="press min-h-11 text-[13px] font-semibold text-accent hover:underline"
          >
            Reply
          </button>
        )}
      </div> : null}
    </div>
  );
}

export function QaPage() {
  const { trek, slug } = useWorkspace();
  const { user } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [question, setQuestion] = useState("");

  const [page, setPage] = useState(1);
  const { data, isLoading, isFetching, refetch } = useQuery({
    queryKey: ["questions", slug, page],
    queryFn: () => content.listQuestions(slug, page),
    placeholderData: keepPreviousData,
  });
  const [editing, setEditing] = useState<{ id: number; body: string } | null>(null);

  const ask = useMutation({
    mutationFn: () => content.createQuestion(slug, question.trim()),
    onSuccess: () => {
      setQuestion("");
      setPage(1);
      toast.success("Question posted.");
      void queryClient.invalidateQueries({ queryKey: ["questions", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not post the question."),
  });

  const edit = useMutation({
    mutationFn: (target: { id: number; body: string }) => content.updateQuestion(slug, target.id, target.body.trim()),
    onSuccess: () => {
      toast.success("Question updated.");
      setEditing(null);
      void queryClient.invalidateQueries({ queryKey: ["questions", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the question."),
  });

  const setPolicy = useMutation({
    mutationFn: ({ id, policy }: { id: number; policy: "MEMBERS" | "HOSTS_ONLY" }) =>
      content.setReplyPolicy(slug, id, policy),
    onSuccess: () => {
      toast.success("Reply setting saved.");
      void queryClient.invalidateQueries({ queryKey: ["questions", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not save the setting."),
  });

  const canReply = (item: content.Question) =>
    trek.is_host || trek.is_platform_admin || item.reply_policy === "MEMBERS";

  return (
    <div className="flex flex-col gap-6">
      <GlassCard>
        <h2 className="mb-3 flex items-center gap-2.5 font-bold text-ink">
          <ChatCircleDots size={20} className="text-accent" /> Ask anything
        </h2>
        <Textarea
          rows={3}
          label=""
          aria-label="Your question"
          placeholder="Gear doubts, travel plans, network questions — the host will answer here."
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
        />
        <div className="mt-3 flex justify-end">
          <Button variant="primary" busy={ask.isPending} disabled={!question.trim()} onClick={() => ask.mutate()}>
            Post question
          </Button>
        </div>
      </GlassCard>

      {isLoading ? (
        <div className="flex flex-col gap-4">
          {[0, 1].map((key) => (
            <Skeleton key={key} className="h-32" />
          ))}
        </div>
      ) : !data ? (
        <LoadError title="Couldn't load questions" busy={isFetching} onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <EmptyState icon={<Chats size={28} />} title="No questions yet" note="Be the first to ask something." />
      ) : (
        <div className="flex flex-col gap-4">
          {data.items.map((item) => (
            <GlassCard key={item.id}>
              <div className="flex gap-3">
                <Avatar name={item.author.display_name} url={item.author.avatar_url} size={38} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-ink">{item.author.display_name}</span>
                    <span className="text-[11px] text-muted">{formatDateTime(item.created_at)}</span>
                    {item.edited ? <span className="text-[11px] text-muted italic">(edited)</span> : null}
                    {item.author.user_id === user?.id ? (
                      <span className="ml-auto flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => setEditing({ id: item.id, body: item.body })}
                          className="press min-h-11 px-2 text-[11.5px] font-semibold text-muted hover:text-ink"
                        >
                          Edit
                        </button>
                      </span>
                    ) : null}
                    {item.reply_policy === "HOSTS_ONLY" ? (
                      <span className="flex items-center gap-1 rounded-full border border-line px-2 py-0.5 text-[11px] font-semibold text-muted">
                        <ShieldStar size={11} /> hosts-only replies
                      </span>
                    ) : null}
                    {trek.is_host || trek.is_platform_admin ? (
                      <button
                        type="button"
                        onClick={() =>
                          setPolicy.mutate({
                            id: item.id,
                            policy: item.reply_policy === "HOSTS_ONLY" ? "MEMBERS" : "HOSTS_ONLY",
                          })
                        }
                        className="press ml-auto rounded-full border border-line bg-glass-2 px-2.5 py-1 text-[11px] font-semibold text-ink-2 hover:text-ink"
                      >
                        {item.reply_policy === "HOSTS_ONLY" ? "Open replies to everyone" : "Restrict replies to hosts"}
                      </button>
                    ) : null}
                  </div>
                  {editing?.id === item.id ? (
                    <div className="mt-2 flex flex-col gap-2">
                      <Textarea
                        rows={3}
                        label=""
                        aria-label="Edit question"
                        value={editing.body}
                        onChange={(event) => setEditing({ id: item.id, body: event.target.value })}
                      />
                      <div className="flex gap-2">
                        <Button variant="primary" busy={edit.isPending} disabled={!editing.body.trim()} onClick={() => edit.mutate(editing)}>
                          Save
                        </Button>
                        <Button onClick={() => setEditing(null)}>Cancel</Button>
                      </div>
                    </div>
                  ) : (
                    <p className="mt-1.5 text-[15px] leading-relaxed [overflow-wrap:anywhere] whitespace-pre-line text-ink">{item.body}</p>
                  )}
                </div>
              </div>

              {item.replies.length > 0 ? (
                <ul className="mt-4 flex flex-col gap-3 border-t border-line/60 pl-2 pt-4">
                  {item.replies.map((reply) => (
                    <ReplyRow key={reply.id} slug={slug} questionId={item.id} reply={reply} mine={reply.author.user_id === user?.id} canReply={canReply(item)} />
                  ))}
                </ul>
              ) : trek.is_host ? (
                <OrganizerQuickReply slug={slug} questionId={item.id} />
              ) : (
                <p className="mt-3 flex items-center gap-1.5 text-xs text-muted">
                  <CheckCircle size={13} />
                  {item.reply_policy === "HOSTS_ONLY" ? "Waiting for the host to answer." : "No answers yet — anyone on this trip can reply."}
                </p>
              )}

              {/* A host answers an open question in the box above. */}
              {canReply(item) && (item.replies.length > 0 || !trek.is_host) ? (
                <div className="mt-3">
                  <QuestionReplyBox slug={slug} questionId={item.id} />
                </div>
              ) : null}
            </GlassCard>
          ))}
          <Pagination page={page} pages={data.pages} onPage={setPage} />
        </div>
      )}
    </div>
  );
}

/** Inline reply box under a question (anyone allowed to reply). */
function QuestionReplyBox({ slug, questionId }: { slug: string; questionId: number }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [body, setBody] = useState("");

  const send = useMutation({
    mutationFn: () => content.createReply(slug, questionId, body.trim()),
    onSuccess: () => {
      setBody("");
      void queryClient.invalidateQueries({ queryKey: ["questions", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not post the reply."),
  });

  return (
    <div className="flex items-end gap-2">
      <Textarea
        rows={1}
        label=""
        aria-label="Reply to this question"
        placeholder="Add a reply…"
        value={body}
        onChange={(event) => setBody(event.target.value)}
        className="flex-1"
      />
      <Button className="min-h-10" busy={send.isPending} disabled={!body.trim()} onClick={() => send.mutate()}>
        Send
      </Button>
    </div>
  );
}

function OrganizerQuickReply({ slug, questionId }: { slug: string; questionId: number }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [body, setBody] = useState("");

  const send = useMutation({
    mutationFn: () => content.createReply(slug, questionId, body.trim()),
    onSuccess: () => {
      setBody("");
      toast.success("Answer posted.");
      void queryClient.invalidateQueries({ queryKey: ["questions", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not post the answer."),
  });

  return (
    <div className="mt-4 border-t border-line/60 pt-4">
      <Textarea
        rows={2}
        label=""
        aria-label="Answer as the host"
        placeholder="Answer as the host…"
        value={body}
        onChange={(event) => setBody(event.target.value)}
      />
      <div className="mt-2 flex justify-end">
        <Button variant="primary" className="min-h-9" busy={send.isPending} disabled={!body.trim()} onClick={() => send.mutate()}>
          Answer
        </Button>
      </div>
    </div>
  );
}
