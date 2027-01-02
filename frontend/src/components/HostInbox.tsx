/** Top of the Hosting page: join requests and unanswered questions from every trip I host. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ChatCircleDots, HandTap } from "@phosphor-icons/react";

import * as api from "../api/auth";
import { ApiError } from "../api/client";
import { createReply } from "../api/content";
import { formatDateTime } from "../lib/format";
import { JoinRequestCard } from "./JoinRequestCard";
import { useToast } from "./Toast";
import { Avatar, Badge, Button, GlassCard, LoadError, SectionTitle } from "./ui";

/** Shown before "Show all", so a busy host still sees their trips below. */
const FIRST = 3;

/** After a request is decided or a question answered: every place that counts them. */
export function useRefreshHosting() {
  const queryClient = useQueryClient();
  return (slug: string) => {
    for (const queryKey of [
      ["host-inbox"],
      ["connections", "summary"],
      ["organized-treks"],
      ["my-treks", "upcoming"],
      ["join-requests", slug],
      ["trek-summary", slug],
      ["members", slug],
      ["trek", slug],
      ["questions", slug],
    ])
      void queryClient.invalidateQueries({ queryKey });
  };
}

export function HostInbox() {
  const inbox = useQuery({ queryKey: ["host-inbox"], queryFn: api.getHostInbox, refetchInterval: 30_000 });
  const toast = useToast();
  const refresh = useRefreshHosting();

  const decide = useMutation({
    mutationFn: ({ request, action, note }: { request: api.JoinRequest; action: "approve" | "reject"; note?: string }) =>
      api.decideJoinRequest(request.trek_slug, request.id, action, note),
    onSuccess: (result) =>
      toast.success(
        result.status === "APPROVED" ? `${result.display_name} is in ${result.trek_title}.` : "Request rejected.",
      ),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not decide the request."),
    // Also after an error: a co-host may have answered first.
    onSettled: (_result, _error, { request }) => refresh(request.trek_slug),
  });

  if (inbox.isLoading) return null;
  if (!inbox.data) {
    return (
      <LoadError
        title="Couldn't load your join requests"
        busy={inbox.isFetching}
        onRetry={() => void inbox.refetch()}
      />
    );
  }

  const { requests, requests_total, questions, questions_total } = inbox.data;
  if (!requests_total && !questions_total) {
    return (
      <p className="well rounded-2xl px-4 py-3 text-sm text-ink-2">
        Nothing is waiting for you. Join requests and questions from all your trips show up here.
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-6">
      {requests_total ? (
        <section aria-label="Join requests">
          <SectionTitle icon={<HandTap size={20} />}>
            <span className="text-lg">Join requests ({requests_total})</span>
          </SectionTitle>
          <Folded total={requests_total}>
            {requests.map((request) => (
              <JoinRequestCard
                key={request.id}
                request={request}
                tripFull={request.trek_is_full}
                showTrip
                busy={decide.isPending && decide.variables?.request.id === request.id}
                onDecide={(action, note) => decide.mutate({ request, action, note })}
              />
            ))}
          </Folded>
        </section>
      ) : null}
      {questions_total ? (
        <section aria-label="Unanswered questions">
          <SectionTitle icon={<ChatCircleDots size={20} />}>
            <span className="text-lg">Unanswered questions ({questions_total})</span>
          </SectionTitle>
          <Folded total={questions_total}>
            {questions.map((question) => (
              <QuestionCard key={`${question.kind}-${question.id}`} question={question} />
            ))}
          </Folded>
        </section>
      ) : null}
    </div>
  );
}

function Folded({ children, total }: { children: React.ReactNode[]; total: number }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex flex-col gap-3">
      {open ? children : children.slice(0, FIRST)}
      {children.length > FIRST ? (
        <Button className="self-start" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Show fewer" : `Show all ${children.length}`}
        </Button>
      ) : null}
      {open && total > children.length ? (
        <p className="text-xs text-muted">The oldest {children.length} of {total}. The rest follow as you answer these.</p>
      ) : null}
    </div>
  );
}

function QuestionCard({ question }: { question: api.HostQuestion }) {
  const toast = useToast();
  const refresh = useRefreshHosting();
  const [answer, setAnswer] = useState("");
  const inTrip = question.kind === "TRIP";

  const send = useMutation({
    mutationFn: async () => {
      const text = answer.trim();
      if (inTrip) await createReply(question.trek_slug, question.id, text);
      else await api.replyToInquiry(question.trek_slug, question.id, text);
    },
    onSuccess: () => {
      toast.success("Answer sent.");
      refresh(question.trek_slug);
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not send the answer."),
  });

  return (
    <GlassCard>
      <div className="flex items-start gap-3">
        <Avatar name={question.display_name} url={question.avatar_url} size={42} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link to={`/people/${question.user_id}`} className="font-semibold text-ink underline decoration-line-strong underline-offset-4 hover:text-accent">
              {question.display_name}
            </Link>
            {inTrip ? null : <Badge tone="accent">Before joining</Badge>}
          </div>
          <p className="mt-0.5 text-sm break-words text-ink-2">
            asked about{" "}
            <Link
              to={inTrip ? `/trek/${question.trek_slug}/qa` : `/organize/${question.trek_slug}`}
              className="font-semibold text-ink hover:text-accent"
            >
              {question.trek_title}
            </Link>
          </p>
          <p className="mt-1.5 break-words whitespace-pre-line text-ink">{question.body}</p>
          <p className="mt-0.5 text-xs text-muted">{formatDateTime(question.created_at)}</p>
        </div>
      </div>
      <form
        className="mt-3 flex gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (answer.trim()) send.mutate();
        }}
      >
        <input
          type="text"
          aria-label={`Answer ${question.display_name}`}
          placeholder={inTrip ? "Your answer (everyone on the trip sees it)…" : "Your answer (only they see it)…"}
          maxLength={600}
          value={answer}
          onChange={(event) => setAnswer(event.target.value)}
          className="min-w-0 flex-1 rounded-2xl border border-line bg-glass-2 px-4 py-2.5 text-sm text-ink placeholder:text-muted focus:border-accent focus:outline-none focus:ring-3 focus:ring-accent/20"
        />
        <Button type="submit" variant="primary" className="shrink-0" busy={send.isPending} disabled={!answer.trim()}>
          Answer
        </Button>
      </form>
    </GlassCard>
  );
}
