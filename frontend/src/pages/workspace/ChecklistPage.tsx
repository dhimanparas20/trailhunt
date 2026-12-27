/** Checklist: my packing list (ticks, private items CRUD), shared items and —
 * for hosts — everyone's packing progress on the host's templates. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Backpack, CheckCircle, Circle, Package, PencilSimple, Plus, TrashSimple, Users, X } from "@phosphor-icons/react";

import * as content from "../../api/content";
import type { ChecklistGroup, ChecklistItem, PersonalItem } from "../../api/content";
import { useToast } from "../../components/Toast";
import { ApiError, type Page } from "../../api/client";
import { categoryLabel } from "../../lib/format";
import { useWorkspace } from "./TrekWorkspace";
import { applyChecklist, applyShared, forgetTick, queueTick, type Tick } from "../../lib/offline";
import { tripQueries } from "../../lib/tripQueries";
import { Avatar, Badge, Button, EmptyState, GlassCard, Input, LoadError, SectionTitle, Select, Skeleton } from "../../components/ui";

const PERSONAL_CATEGORY_KEYS = ["CLOTHING", "FOOTWEAR", "TOILETRIES", "DOCUMENTS", "ELECTRONICS", "MEDS", "FOOD", "OTHER"];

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

function ItemRow({
  item,
  onToggle,
  busy,
  actions,
}: {
  item: ChecklistItem;
  onToggle: () => void;
  busy: boolean;
  actions?: React.ReactNode;
}) {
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
      {actions}
    </li>
  );
}

export function ChecklistPage() {
  const { trek, slug } = useWorkspace();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [grouped, setGrouped] = useState(true);
  const canManageShared = trek.is_host || trek.is_platform_admin;

  const { data, isLoading, isFetching, refetch } = useQuery(tripQueries.checklist(slug, grouped));

  // My own private packing items (CRUD-able; never visible to the host).
  const personal = useQuery(tripQueries.personal(slug));

  // All shared items with their done state, so the crew knows what's covered.
  const shared = useQuery(tripQueries.shared(slug));

  // Hosts: who has packed the applies-to-all templates.
  const progress = useQuery({
    queryKey: ["checklist-progress", slug],
    queryFn: () => content.getChecklistProgress(slug),
    enabled: canManageShared,
  });

  const toggle = useMutation({
    ...useTick(slug, "item"),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the item."),
  });

  const generalToggle = useMutation({
    ...useTick(slug, "shared"),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the item."),
  });

  const refreshPersonal = () => {
    void queryClient.invalidateQueries({ queryKey: ["my-personal-items", slug] });
    void queryClient.invalidateQueries({ queryKey: ["my-checklist", slug] });
  };

  if (isLoading) {
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-28" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  if (!data) {
    return <LoadError title="Couldn't load your checklist" busy={isFetching} onRetry={() => void refetch()} />;
  }

  const isGrouped = grouped && Array.isArray(data.items) && data.items.length > 0 && "category" in data.items[0];
  const flatItems: ChecklistItem[] = isGrouped
    ? (data.items as ChecklistGroup[]).flatMap((group) => group.items)
    : (data.items as ChecklistItem[]);

  const myPrivate = (personal.data?.items ?? []).filter((item) => item.is_private);
  const sharedItems = shared.data?.items ?? [];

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

      {canManageShared && progress.data ? (
        <GlassCard>
          <SectionTitle icon={<Users size={20} />}>
            <span className="text-lg">Who has packed ({progress.data.items.length})</span>
          </SectionTitle>
          <p className="-mt-2 mb-3 text-xs text-muted">
            Based on the items you set for everyone. Members' private items are never shown to anyone.
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            {progress.data.items.map((row) => (
              <div key={row.user_id} className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-4 py-3">
                <Avatar name={row.display_name} url={row.avatar_url} size={34} />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-ink">
                    {row.display_name} {row.role === "HOST" ? "· host" : ""}
                  </p>
                  <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-line">
                    <div
                      className="h-full rounded-full bg-accent"
                      style={{ width: `${row.total === 0 ? 100 : Math.round((row.packed / row.total) * 100)}%` }}
                    />
                  </div>
                </div>
                <span className="tabular shrink-0 text-xs font-semibold text-ink-2">
                  {row.packed}/{row.total}
                </span>
              </div>
            ))}
          </div>
        </GlassCard>
      ) : null}

      {flatItems.length === 0 ? (
        <EmptyState
          icon={<Backpack size={28} />}
          title="Nothing to pack yet"
          note="The host hasn't added personal items for this trip — add your own below."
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

      <PrivateItems
        slug={slug}
        items={myPrivate}
        checkedMap={Object.fromEntries(flatItems.map((item) => [item.id, item.checked]))}
        onChanged={refreshPersonal}
      />

      {sharedItems.length > 0 ? (
        <section>
          <SectionTitle icon={<Package size={20} />}>Shared items (who carries what)</SectionTitle>
          <p className="-mt-2 mb-3 text-xs text-muted">
            Ticked means it's already taken care of — visible to the whole crew.
          </p>
          <ul className="flex flex-col gap-2">
            {sharedItems.map((item) => {
              const mineToCarry = data.general_items.some((entry) => entry.id === item.id);
              const canToggle = canManageShared || mineToCarry;
              return (
                <li
                  key={item.id}
                  className={`flex flex-wrap items-center gap-3 rounded-xl border px-4 py-3 ${item.done ? "border-on/30 bg-on/10" : "border-line bg-glass-2"}`}
                >
                  <button
                    type="button"
                    aria-label={item.done ? `Unmark ${item.name}` : `Mark ${item.name} as done`}
                    aria-pressed={item.done}
                    disabled={!canToggle || generalToggle.isPending}
                    onClick={() => generalToggle.mutate({ id: item.id, checked: !item.done })}
                    className={`press flex size-6 shrink-0 items-center justify-center rounded-full border ${
                      item.done ? "border-on bg-on/20 text-on" : "border-line-strong text-muted hover:text-ink"
                    } ${canToggle ? "" : "opacity-40"}`}
                  >
                    {item.done ? <CheckCircle size={16} weight="fill" /> : <Circle size={13} />}
                  </button>
                  <span className={`flex-1 text-[15px] ${item.done ? "text-muted line-through" : "text-ink"}`}>
                    {item.name}
                    {item.quantity ? <span className="ml-1.5 text-xs text-muted">({item.quantity})</span> : null}
                  </span>
                  {item.assigned_to_name ? (
                    <Badge tone={mineToCarry ? "accent" : "muted"}>carried by {item.assigned_to_name.split(" ")[0]}</Badge>
                  ) : null}
                  {item.done ? <Badge tone="on">done{item.done_by_name ? ` · ${item.done_by_name.split(" ")[0]}` : ""}</Badge> : null}
                </li>
              );
            })}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

/** A tick that is kept on the device when there is no signal, and sent later. */
function useTick(slug: string, kind: Tick["kind"]) {
  const queryClient = useQueryClient();
  return {
    networkMode: "always" as const,
    mutationFn: async ({ id, checked }: { id: number; checked: boolean }) => {
      const entry: Tick = { slug, kind, id, value: checked };
      if (navigator.onLine === false) return queueTick(entry);
      try {
        await (kind === "item"
          ? content.toggleChecklistItem(slug, id, checked)
          : content.updateGeneralItem(slug, id, { done: checked }));
        forgetTick(entry);
      } catch (error) {
        if (error instanceof ApiError && error.status < 500) throw error;
        queueTick(entry);
      }
    },
    onSuccess: () => {
      queryClient.setQueriesData<content.ChecklistResponse>({ queryKey: ["my-checklist", slug] }, (old) =>
        old ? applyChecklist(slug, old) : old,
      );
      queryClient.setQueryData<Page<content.GeneralItem>>(["all-shared-items", slug], (old) =>
        old ? applyShared(slug, old) : old,
      );
      void queryClient.invalidateQueries({ queryKey: ["my-checklist", slug] });
      void queryClient.invalidateQueries({ queryKey: ["all-shared-items", slug] });
    },
  };
}

/* ---------------------- my own private packing items --------------------- */

function PrivateItems({
  slug,
  items,
  checkedMap,
  onChanged,
}: {
  slug: string;
  items: PersonalItem[];
  checkedMap: Record<number, boolean>;
  onChanged: () => void;
}) {
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<PersonalItem | null>(null);
  const [draft, setDraft] = useState({ name: "", category: "OTHER", notes: "" });

  const create = useMutation({
    mutationFn: () =>
      content.createPersonalItem(slug, { ...draft, is_private: true, applies_to_all: false }),
    onSuccess: () => {
      toast.success("Added to your packing list.");
      setAdding(false);
      setDraft({ name: "", category: "OTHER", notes: "" });
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not add the item."),
  });

  const update = useMutation({
    mutationFn: () => content.updatePersonalItem(slug, editing!.id, { ...draft, is_private: true }),
    onSuccess: () => {
      toast.success("Item updated.");
      setEditing(null);
      setDraft({ name: "", category: "OTHER", notes: "" });
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the item."),
  });

  const remove = useMutation({
    mutationFn: (id: number) => content.deletePersonalItem(slug, id),
    onSuccess: () => {
      toast.success("Item removed.");
      onChanged();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not remove the item."),
  });

  const tick = useMutation({
    ...useTick(slug, "item"),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not update the item."),
  });

  const startEdit = (item: PersonalItem) => {
    setEditing(item);
    setAdding(false);
    setDraft({ name: item.name, category: item.category, notes: item.notes });
  };

  const form = editing || adding;

  return (
    <section>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SectionTitle icon={<Backpack size={20} />}>
          <span className="text-lg">My private packing list</span>
        </SectionTitle>
        {!form ? (
          <Button
            className="min-h-9 px-3.5"
            onClick={() => {
              setAdding(true);
              setEditing(null);
              setDraft({ name: "", category: "OTHER", notes: "" });
            }}
          >
            <Plus size={15} /> Add my own item
          </Button>
        ) : null}
      </div>
      <p className="mt-3 mb-4 text-xs text-muted sm:-mt-1">
        Only you ever see these — hosts and other members can't. Great for meds, documents, that secret snack stash.
      </p>

      {form ? (
        <GlassCard className="mb-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Input
              label="Item"
              placeholder="Power bank, ID card, Diamox…"
              value={draft.name}
              onChange={(event) => setDraft((current) => ({ ...current, name: event.target.value }))}
            />
            <Select
              label="Category"
              value={draft.category}
              onChange={(event) => setDraft((current) => ({ ...current, category: event.target.value }))}
            >
              {PERSONAL_CATEGORY_KEYS.map((key) => (
                <option key={key} value={key}>
                  {categoryLabel(key)}
                </option>
              ))}
            </Select>
            <Input
              label="Notes (optional)"
              className="sm:col-span-2"
              placeholder="Where to buy it, reminders…"
              value={draft.notes}
              onChange={(event) => setDraft((current) => ({ ...current, notes: event.target.value }))}
            />
          </div>
          <div className="mt-4 flex justify-end gap-2">
            <Button onClick={() => { setAdding(false); setEditing(null); }}>
              <X size={15} /> Cancel
            </Button>
            <Button
              variant="primary"
              busy={create.isPending || update.isPending}
              disabled={!draft.name.trim()}
              onClick={() => (editing ? update.mutate() : create.mutate())}
            >
              {editing ? <PencilSimple size={15} /> : <Plus size={15} />} {editing ? "Save item" : "Add item"}
            </Button>
          </div>
        </GlassCard>
      ) : null}

      {items.length === 0 && !form ? (
        <p className="text-sm text-muted">No private items yet — add anything the host's list doesn't cover.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {items.map((item) => {
            const checked = checkedMap[item.id] ?? false;
            return (
              <li
                key={item.id}
                className={`flex items-center gap-3 rounded-xl border px-4 py-3 ${
                  checked ? "border-on/30 bg-on/10" : "border-dashed border-line bg-glass-2"
                }`}
              >
                <button
                  type="button"
                  aria-label={checked ? `Unpack ${item.name}` : `Pack ${item.name}`}
                  aria-pressed={checked}
                  onClick={() => tick.mutate({ id: item.id, checked: !checked })}
                  className={`press flex size-6 shrink-0 items-center justify-center rounded-full border ${
                    checked ? "border-on bg-on/20 text-on" : "border-line-strong text-muted hover:text-ink"
                  }`}
                >
                  {checked ? <CheckCircle size={16} weight="fill" /> : <Circle size={13} />}
                </button>
                <span className={`flex-1 text-[15px] ${checked ? "text-muted line-through" : "text-ink"}`}>
                  {item.name}
                  {item.notes ? <span className="ml-2 text-xs text-muted">{item.notes}</span> : null}
                </span>
                <Badge tone="muted">{categoryLabel(item.category)}</Badge>
                <button
                  type="button"
                  aria-label={`Edit ${item.name}`}
                  onClick={() => startEdit(item)}
                  className="press rounded-lg p-1.5 text-muted hover:text-ink"
                >
                  <PencilSimple size={15} />
                </button>
                <button
                  type="button"
                  aria-label={`Remove ${item.name}`}
                  onClick={() => remove.mutate(item.id)}
                  className="press rounded-lg p-1.5 text-muted hover:text-danger"
                >
                  <TrashSimple size={15} />
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
