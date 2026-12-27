/**
 * Polls: WhatsApp-style group polls. Members create them
 * while the host allows it; only the creator (and hosts) can close/reopen/delete. Anonymous polls show counts
 * only; polls can auto-close at a chosen time.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ChartBar, CheckCircle, Clock, Lock, Plus, TrashSimple, X } from "@phosphor-icons/react";

import * as interactions from "../../api/interactions";
import { ApiError } from "../../api/client";
import { formatDateTime } from "../../lib/format";
import { useToast } from "../../components/Toast";
import { useWorkspace } from "./TrekWorkspace";
import { Avatar, Badge, Button, EmptyState, GlassCard, Input, LoadError, SectionTitle, Skeleton, Textarea } from "../../components/ui";

export function PollsPage() {
  const { slug, trek } = useWorkspace();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [creating, setCreating] = useState(false);

  const polls = useQuery({ queryKey: ["polls", slug], queryFn: () => interactions.listPolls(slug) });

  // Visiting the page clears the tab badge (per browser).
  useEffect(() => {
    try {
      localStorage.setItem(`trailhunt.pollsSeen.${slug}`, new Date().toISOString());
    } catch {
      /* private mode — badge simply stays */
    }
    void queryClient.invalidateQueries({ queryKey: ["trek-summary", slug] });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug]);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["polls", slug] });
    void queryClient.invalidateQueries({ queryKey: ["trek-summary", slug] });
  };

  const remove = useMutation({
    mutationFn: (pollId: number) => interactions.deletePoll(slug, pollId),
    onSuccess: () => {
      toast.success("Poll deleted.");
      refresh();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not delete the poll."),
  });

  const canCreate = trek.allow_member_polls || trek.is_host || trek.is_platform_admin;
  const canManage = (poll: interactions.Poll) =>
    poll.is_mine || trek.is_host || trek.is_platform_admin;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted">Decide things together — dinner spot, departure time, anything.</p>
        {canCreate ? (
          <Button variant={creating ? "secondary" : "primary"} onClick={() => setCreating((open) => !open)}>
            {creating ? <X size={15} /> : <Plus size={15} />} {creating ? "Cancel" : "New poll"}
          </Button>
        ) : null}
      </div>

      {creating && canCreate ? <CreatePoll slug={slug} onDone={() => { setCreating(false); refresh(); }} /> : null}

      {polls.isLoading ? (
        <Skeleton className="h-40" />
      ) : !polls.data ? (
        <LoadError title="Couldn't load polls" busy={polls.isFetching} onRetry={() => void polls.refetch()} />
      ) : polls.data.items.length === 0 ? (
        <EmptyState title="No polls yet" note={canCreate ? "Create the first one. Everyone on this trip can vote." : "The host creates polls on this trip. They show up here for you to vote."} />
      ) : (
        polls.data.items.map((poll) => (
          <PollCard
            key={poll.id}
            slug={slug}
            poll={poll}
            canManage={canManage(poll)}
            onChanged={refresh}
            onDelete={() => remove.mutate(poll.id)}
          />
        ))
      )}
    </div>
  );
}

function CreatePoll({ slug, onDone }: { slug: string; onDone: () => void }) {
  const toast = useToast();
  const [question, setQuestion] = useState("");
  const [allowMultiple, setAllowMultiple] = useState(false);
  const [isAnonymous, setIsAnonymous] = useState(false);
  const [closesIn, setClosesIn] = useState("");
  const [options, setOptions] = useState<string[]>(["", ""]);

  const create = useMutation({
    mutationFn: () => {
      const cleaned = options.map((option) => option.trim()).filter(Boolean);
      let closes_at: string | null = null;
      if (closesIn && Number(closesIn) > 0) {
        closes_at = new Date(Date.now() + Number(closesIn) * 3600 * 1000).toISOString();
      }
      return interactions.createPoll(slug, {
        question: question.trim(),
        options: cleaned,
        allow_multiple: allowMultiple,
        is_anonymous: isAnonymous,
        closes_at,
      });
    },
    onSuccess: () => {
      toast.success("Poll created.");
      onDone();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not create the poll."),
  });

  const validOptions = options.map((option) => option.trim()).filter(Boolean).length >= 2;

  return (
    <GlassCard>
      <SectionTitle icon={<ChartBar size={20} />}>Create a poll</SectionTitle>
      <Textarea
        label="Question"
        rows={2}
        placeholder="Which café for the Day 2 breakfast?"
        value={question}
        onChange={(event) => setQuestion(event.target.value)}
      />
      <div className="mt-3 flex flex-col gap-2">
        {options.map((option, index) => (
          <div key={index} className="flex items-center gap-2">
            <Input
              label=""
              aria-label={`Option ${index + 1}`}
              placeholder={`Option ${index + 1}`}
              value={option}
              onChange={(event) =>
                setOptions((current) => current.map((entry, i) => (i === index ? event.target.value : entry)))
              }
              className="flex-1"
            />
            {options.length > 2 ? (
              <button
                type="button"
                aria-label={`Remove option ${index + 1}`}
                onClick={() => setOptions((current) => current.filter((_, i) => i !== index))}
                className="press shrink-0 rounded-lg p-2 text-muted hover:text-danger"
              >
                <TrashSimple size={15} />
              </button>
            ) : null}
          </div>
        ))}
        {options.length < 10 ? (
          <button
            type="button"
            onClick={() => setOptions((current) => [...current, ""])}
            className="press flex w-fit items-center gap-1.5 rounded-full border border-line bg-glass-2 px-3.5 py-1.5 text-[12.5px] font-semibold text-ink-2 hover:text-ink"
          >
            <Plus size={13} /> Add option
          </button>
        ) : null}
      </div>
      <div className="mt-4 grid gap-2 sm:grid-cols-2">
        <label className="flex cursor-pointer items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
          <input
            type="checkbox"
            checked={allowMultiple}
            onChange={(event) => setAllowMultiple(event.target.checked)}
            className="size-4 accent-[var(--color-accent)]"
          />
          <span className="text-sm text-ink-2">Allow multiple selections</span>
        </label>
        <label className="flex cursor-pointer items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
          <input
            type="checkbox"
            checked={isAnonymous}
            onChange={(event) => setIsAnonymous(event.target.checked)}
            className="size-4 accent-[var(--color-accent)]"
          />
          <span className="flex items-center gap-1.5 text-sm text-ink-2">
            <Lock size={13} className="text-muted" /> Anonymous votes (names hidden)
          </span>
        </label>
        <Input
          label="Auto-close after (hours, optional)"
          type="number"
          min="1"
          placeholder="e.g. 24"
          value={closesIn}
          onChange={(event) => setClosesIn(event.target.value)}
          className="sm:col-span-2"
        />
      </div>
      <div className="mt-4 flex justify-end">
        <Button
          variant="primary"
          busy={create.isPending}
          disabled={!question.trim() || !validOptions}
          onClick={() => create.mutate()}
        >
          Create poll
        </Button>
      </div>
    </GlassCard>
  );
}

function PollCard({
  slug,
  poll,
  canManage,
  onChanged,
  onDelete,
}: {
  slug: string;
  poll: interactions.Poll;
  canManage: boolean;
  onChanged: () => void;
  onDelete: () => void;
}) {
  const toast = useToast();
  const [selected, setSelected] = useState<number[]>(poll.my_votes);

  const vote = useMutation({
    mutationFn: (optionIds: number[]) => interactions.votePoll(slug, poll.id, optionIds),
    onSuccess: () => {
      toast.success("Vote saved.");
      onChanged();
    },
    onError: (error) => {
      setSelected(poll.my_votes);
      toast.error(error instanceof ApiError ? error.message : "Could not save the vote.");
    },
  });

  const close = useMutation({
    mutationFn: () => interactions.closePoll(slug, poll.id),
    onSuccess: () => {
      toast.success("Poll closed.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not close the poll."),
  });

  const reopen = useMutation({
    mutationFn: () => interactions.reopenPoll(slug, poll.id),
    onSuccess: () => {
      toast.success("Poll reopened.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not reopen the poll."),
  });

  const totalVotes = poll.options.reduce((sum, option) => sum + option.votes.length, 0);

  const pick = (optionId: number) => {
    if (poll.closed || vote.isPending) return;
    let next: number[];
    if (poll.allow_multiple) {
      next = selected.includes(optionId)
        ? selected.filter((id) => id !== optionId)
        : [...selected, optionId];
    } else {
      next = selected.includes(optionId) ? [] : [optionId];
    }
    setSelected(next);
    vote.mutate(next);
  };

  return (
    <GlassCard>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-semibold text-ink">{poll.question}</p>
          <p className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-muted">
            {poll.created_by.display_name} · {formatDateTime(poll.created_at)} · {totalVotes} vote
            {totalVotes === 1 ? "" : "s"}
            {poll.is_anonymous ? <Badge tone="muted">anonymous</Badge> : null}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {poll.closed ? (
            <>
              <Badge tone="muted">Closed</Badge>
              {canManage ? (
                <Button className="min-h-8 px-3 text-[12px]" onClick={() => reopen.mutate()}>
                  Reopen
                </Button>
              ) : null}
            </>
          ) : poll.closes_at ? (
            <Badge tone="warn">
              <Clock size={11} /> closes {formatDateTime(poll.closes_at)}
            </Badge>
          ) : (
            <Badge tone="accent">Open</Badge>
          )}
          {/* Only the creator (or a host) ever sees these controls. */}
          {!poll.closed && canManage ? (
            <Button className="min-h-8 px-3 text-[12px]" onClick={() => close.mutate()}>
              Close
            </Button>
          ) : null}
          {canManage ? (
            <Button variant="danger" className="min-h-8 px-2.5" aria-label="Delete poll" onClick={onDelete}>
              <TrashSimple size={14} />
            </Button>
          ) : null}
        </div>
      </div>

      <div className="mt-4 flex flex-col gap-2.5">
        {poll.options.map((option) => {
          const votes = option.votes.length;
          const percent = totalVotes ? Math.round((votes / totalVotes) * 100) : 0;
          const mine = selected.includes(option.id);
          return (
            <button
              key={option.id}
              type="button"
              disabled={poll.closed}
              onClick={() => pick(option.id)}
              className={`press relative overflow-hidden rounded-xl border px-4 py-2.5 text-left ${
                mine ? "border-accent/50" : "border-line hover:border-line-strong"
              }`}
            >
              <span
                aria-hidden
                className={`absolute inset-y-0 left-0 ${mine ? "bg-accent/15" : "bg-accent/8"}`}
                style={{ width: `${percent}%` }}
              />
              <span className="relative flex items-center justify-between gap-3">
                <span className="flex items-center gap-2 text-sm font-semibold text-ink">
                  {mine ? <CheckCircle size={15} className="shrink-0 text-accent" weight="fill" /> : null}
                  {option.text}
                </span>
                <span className="tabular shrink-0 text-[12px] font-semibold text-ink-2">{votes} · {percent}%</span>
              </span>
              {!poll.is_anonymous && option.votes.length > 0 ? (
                <span className="relative mt-2 flex flex-wrap gap-1.5">
                  {option.votes.slice(0, 8).map((voteRow, index) => (
                    <span key={index} className="flex items-center gap-1 rounded-full border border-line bg-glass-2 px-2 py-0.5 text-[11px] text-ink-2">
                      <Avatar name={voteRow.user?.display_name ?? "?"} url={voteRow.user?.avatar_url ?? null} size={14} />
                      {voteRow.user?.display_name.split(" ")[0] ?? "Anonymous"}
                    </span>
                  ))}
                  {option.votes.length > 8 ? <span className="text-[11px] text-muted">+{option.votes.length - 8} more</span> : null}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>
      {poll.is_anonymous ? (
        <p className="mt-3 text-xs text-muted">🔒 Anonymous poll — only vote counts are shown, never who voted.</p>
      ) : null}
    </GlassCard>
  );
}
