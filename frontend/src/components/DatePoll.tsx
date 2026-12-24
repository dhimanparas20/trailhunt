/** "When shall we go?" — shown on a trip without dates. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarCheck, CalendarDots, Check, Trash } from "@phosphor-icons/react";
import { useState } from "react";

import { ApiError } from "../api/client";
import * as polls from "../api/datePoll";
import { formatDateRange } from "../lib/format";
import { useToast } from "./Toast";
import { Button, GlassCard, Input, SectionTitle } from "./ui";

export function DatePoll({ slug }: { slug: string }) {
  const toast = useToast();
  const client = useQueryClient();
  const key = ["date-poll", slug];
  const poll = useQuery({ queryKey: key, queryFn: () => polls.getDatePoll(slug) });
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");

  const run = useMutation({
    mutationFn: (action: () => Promise<unknown>) => action(),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "That did not work. Try again."),
  });

  if (!poll.data) return null;
  const { items, can_manage: canManage } = poll.data;
  if (!canManage && items.length === 0) return null;
  const most = Math.max(1, ...items.map((item) => item.votes));

  return (
    <GlassCard>
      <SectionTitle icon={<CalendarDots size={20} />}>When shall we go?</SectionTitle>
      <p className="mb-3 text-sm text-muted">
        {items.length ? "Tap every range that works for you." : "Offer a few date ranges and let the crew vote."}
      </p>
      <ul className="flex flex-col gap-2">
        {items.map((item) => (
          <li key={item.id} className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              aria-pressed={item.voted}
              disabled={run.isPending}
              onClick={() => run.mutate(() => polls.voteDateOption(slug, item.id))}
              className={`relative min-h-12 min-w-0 flex-1 basis-56 overflow-hidden rounded-2xl border px-4 py-2 text-left ${
                item.voted ? "border-accent/60" : "border-line"
              }`}
            >
              <span className="absolute inset-y-0 left-0 bg-accent/15" style={{ width: `${(item.votes / most) * 100}%` }} />
              <span className="relative flex items-center justify-between gap-3">
                <span className="flex items-center gap-2 text-sm font-semibold text-ink">
                  {item.voted ? <Check size={15} weight="bold" className="text-accent" /> : null}
                  {formatDateRange(item.start_date, item.end_date)}
                </span>
                <span className="tabular text-xs font-bold text-muted">
                  {item.votes} {item.votes === 1 ? "vote" : "votes"}
                </span>
              </span>
              {item.voters.length ? (
                <span className="relative mt-0.5 block truncate text-xs text-muted">{item.voters.join(", ")}</span>
              ) : null}
            </button>
            {canManage ? (
              <span className="flex gap-2">
                <Button
                  disabled={run.isPending}
                  onClick={() => {
                    if (!window.confirm(`Set the trip dates to ${formatDateRange(item.start_date, item.end_date)}?`)) return;
                    run.mutate(async () => {
                      await polls.chooseDateOption(slug, item.id);
                      await client.invalidateQueries({ queryKey: ["trek", slug] });
                      toast.success("Trip dates set.");
                    });
                  }}
                >
                  <CalendarCheck size={16} /> Choose
                </Button>
                <Button aria-label="Remove this choice" disabled={run.isPending} onClick={() => run.mutate(() => polls.deleteDateOption(slug, item.id))}>
                  <Trash size={16} />
                </Button>
              </span>
            ) : null}
          </li>
        ))}
      </ul>
      {canManage ? (
        <div className="mt-4 grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]">
          <Input label="From" type="date" value={start} onChange={(event) => setStart(event.target.value)} />
          <Input label="To" type="date" value={end} min={start} onChange={(event) => setEnd(event.target.value)} />
          <Button
            variant="primary"
            busy={run.isPending}
            disabled={!start || !end}
            onClick={() =>
              run.mutate(async () => {
                await polls.addDateOption(slug, start, end);
                setStart("");
                setEnd("");
              })
            }
          >
            Add choice
          </Button>
        </div>
      ) : null}
    </GlassCard>
  );
}
