/** My packing list: tick items, grouped by category, plus my carry assignments. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Backpack, CheckCircle, Circle, Package } from "@phosphor-icons/react";

import * as content from "../../api/content";
import type { ChecklistGroup, ChecklistItem } from "../../api/content";
import { useToast } from "../../components/Toast";
import { ApiError } from "../../api/client";
import { categoryLabel } from "../../lib/format";
import { useWorkspace } from "./TrekWorkspace";
import { Badge, EmptyState, GlassCard, SectionTitle, Skeleton } from "../../components/ui";

function ProgressRing({ packed, total }: { packed: number; total: number }) {
  const percent = total === 0 ? 0 : Math.round((packed / total) * 100);
  return (
    <div className="flex items-center gap-4">
      <div
        className="relative flex size-20 items-center justify-center rounded-full"
        style={{ background: `conic-gradient(var(--color-accent) ${percent * 3.6}deg, rgb(255 255 255 / 0.08) 0deg)` }}
        role="progressbar"
        aria-valuenow={percent}
        aria-label="Packing progress"
      >
        <div className="flex size-16 flex-col items-center justify-center rounded-full bg-panel">
          <span className="tabular text-lg font-bold text-ink">{percent}%</span>
        </div>
      </div>
      <div>
        <p className="font-bold text-ink">
          <span className="tabular">{packed}</span> of <span className="tabular">{total}</span> packed
        </p>
        <p className="text-sm text-muted">
          {total - packed === 0 ? "You're all set. See you at the trailhead!" : `${total - packed} items to go.`}
        </p>
      </div>
    </div>
  );
}

function ItemRow({ item, onToggle, busy }: { item: ChecklistItem; onToggle: () => void; busy: boolean }) {
  return (
    <li className={`press flex items-center gap-3 rounded-xl border px-4 py-3 ${item.checked ? "border-on/30 bg-on/10" : "border-line bg-glass-2"}`}>
      <button
        type="button"
        aria-label={item.checked ? `Unpack ${item.name}` : `Pack ${item.name}`}
        aria-pressed={item.checked}
        disabled={busy}
        onClick={onToggle}
        className={`press flex size-6 shrink-0 items-center justify-center rounded-full border ${
          item.checked ? "border-on bg-on/20 text-on" : "border-line-strong text-muted hover:text-ink"
        }`}
      >
        {item.checked ? <CheckCircle size={16} weight="fill" /> : <Circle size={13} />}
      </button>
      <span className={`flex-1 text-[15px] ${item.checked ? "text-muted line-through" : "text-ink"}`}>{item.name}</span>
      {item.member_specific ? <Badge tone="accent">for you</Badge> : null}
      {item.notes ? <span className="hidden text-xs text-muted sm:block">{item.notes}</span> : null}
    </li>
  );
}

export function ChecklistPage() {
  const { slug } = useWorkspace();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [grouped, setGrouped] = useState(true);

  const { data, isLoading } = useQuery({
    queryKey: ["my-checklist", slug, grouped],
    queryFn: () => content.getMyChecklist(slug, grouped),
  });

  const toggle = useMutation({
    mutationFn: ({ id, checked }: { id: number; checked: boolean }) => content.toggleChecklistItem(slug, id, checked),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["my-checklist", slug] }),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the item."),
  });

  const generalToggle = useMutation({
    mutationFn: ({ id, checked }: { id: number; checked: boolean }) =>
      content.updateGeneralItem(slug, id, { done: checked }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["my-checklist", slug] }),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the item."),
  });

  if (isLoading) {
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-28" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  if (!data) return null;

  const isGrouped = grouped && Array.isArray(data.items) && data.items.length > 0 && "category" in data.items[0];
  const flatItems: ChecklistItem[] = isGrouped
    ? (data.items as ChecklistGroup[]).flatMap((group) => group.items)
    : (data.items as ChecklistItem[]);

  return (
    <div className="flex flex-col gap-6">
      <GlassCard>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <ProgressRing packed={data.progress.packed} total={data.progress.total} />
          <button
            type="button"
            aria-pressed={grouped}
            onClick={() => setGrouped((current) => !current)}
            className="press rounded-full border border-line bg-glass-2 px-4 py-2 text-[13px] font-semibold text-ink-2 hover:text-ink"
          >
            {grouped ? "Show as one list" : "Group by category"}
          </button>
        </div>
      </GlassCard>

      {flatItems.length === 0 ? (
        <EmptyState
          icon={<Backpack size={28} />}
          title="Nothing to pack yet"
          note="The organizers haven't added personal items for this trek."
        />
      ) : isGrouped ? (
        <div className="flex flex-col gap-5">
          {(data.items as ChecklistGroup[]).map((group) => (
            <section key={group.category}>
              <div className="mb-2 flex items-center justify-between">
                <h3 className="text-sm font-bold tracking-wide text-ink-2 uppercase">{categoryLabel(group.category)}</h3>
                <span className="tabular text-xs text-muted">
                  {group.packed}/{group.total}
                </span>
              </div>
              <ul className="flex flex-col gap-2">
                {group.items.map((item) => (
                  <ItemRow
                    key={item.id}
                    item={item}
                    busy={toggle.isPending && toggle.variables?.id === item.id}
                    onToggle={() => toggle.mutate({ id: item.id, checked: !item.checked })}
                  />
                ))}
              </ul>
            </section>
          ))}
        </div>
      ) : (
        <ul className="flex flex-col gap-2">
          {flatItems.map((item) => (
            <ItemRow
              key={item.id}
              item={item}
              busy={toggle.isPending && toggle.variables?.id === item.id}
              onToggle={() => toggle.mutate({ id: item.id, checked: !item.checked })}
            />
          ))}
        </ul>
      )}

      {data.general_items.length > 0 ? (
        <section>
          <SectionTitle icon={<Package size={20} />}>You're carrying</SectionTitle>
          <ul className="flex flex-col gap-2">
            {data.general_items.map((item) => (
              <li
                key={item.id}
                className={`flex items-center gap-3 rounded-xl border px-4 py-3 ${item.done ? "border-on/30 bg-on/10" : "border-line bg-glass-2"}`}
              >
                <button
                  type="button"
                  aria-label={item.done ? `Unmark ${item.name}` : `Mark ${item.name} as done`}
                  aria-pressed={item.done}
                  onClick={() => generalToggle.mutate({ id: item.id, checked: !item.done })}
                  className={`press flex size-6 shrink-0 items-center justify-center rounded-full border ${
                    item.done ? "border-on bg-on/20 text-on" : "border-line-strong text-muted hover:text-ink"
                  }`}
                >
                  {item.done ? <CheckCircle size={16} weight="fill" /> : <Circle size={13} />}
                </button>
                <span className={`flex-1 text-[15px] ${item.done ? "text-muted line-through" : "text-ink"}`}>
                  {item.name}
                  {item.quantity ? <span className="ml-1.5 text-xs text-muted">({item.quantity})</span> : null}
                </span>
                {item.done && item.done_by_name ? <Badge tone="on">done</Badge> : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
