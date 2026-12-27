/** Expenses: log/edit spends, subset splits, balances, simplified transfers,
 * settle up, per-expense detail, category/member/date charts, CSV export. */

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  CurrencyInr,
  DownloadSimple,
  Handshake,
  PencilSimple,
  Plus,
  TrashSimple,
} from "@phosphor-icons/react";

import * as content from "../../api/content";
import * as api from "../../api/auth";
import { useAuth } from "../../auth/AuthContext";
import { useToast } from "../../components/Toast";
import { ApiError, type Identity } from "../../api/client";
import { downloadFile } from "../../lib/download";
import { categoryLabel, formatDate, formatDateTime, formatMoney } from "../../lib/format";
import { useWorkspace } from "./TrekWorkspace";
import {
  Avatar,
  Badge,
  Button,
  ConfirmDialog,
  Dialog,
  EmptyState,
  GlassCard,
  Input,
  LoadError,
  Pagination,
  SectionTitle,
  Select,
  Skeleton,
  Textarea,
} from "../../components/ui";

const EXPENSE_CATEGORIES = [
  "TRAVEL", "FOOD", "PRETRIP", "RENTAL", "GEAR", "GUIDE", "PERMIT", "STAY", "FEES", "OTHER",
];

/** Rough per-head amount for the split-between chips (display only). */
function splitHint(amount: string, people: number): string {
  const value = Number(amount);
  if (!value || !people) return "";
  return (value / people).toFixed(2);
}

/** The create/edit form — when `editing` is set it PATCHes an expense. */
function ExpenseForm({
  slug,
  members: current,
  editing,
  onDone,
  onCancel,
}: {
  slug: string;
  members: Identity[];
  editing?: content.ExpenseRow | null;
  onDone: () => void;
  onCancel: () => void;
}) {
  const toast = useToast();
  // People who left stay in the expenses they were part of.
  const members = [...current];
  for (const person of editing ? [editing.paid_by, ...editing.shares.map((share) => share.member)] : []) {
    if (!members.some((member) => member.user_id === person.user_id)) members.push(person);
  }
  const [form, setForm] = useState({
    description: editing?.description ?? "",
    amount: editing?.amount ?? "",
    category: editing?.category ?? "FOOD",
    split_type: editing?.split_type ?? "EQUAL",
    paid_by: editing ? String(editing.paid_by.user_id) : "",
    notes: editing?.notes ?? "",
  });
  // Subset of members the expense is split across (null = everyone).
  const editingIncluded = editing
    ? new Set(editing.shares.map((share) => share.member.user_id))
    : null;
  const [included, setIncluded] = useState<number[] | null>(
    editingIncluded && members.length > 0 && editingIncluded.size < members.length
      ? [...editingIncluded]
      : null,
  );
  const [shares, setShares] = useState<{ user_id: number; value: string }[]>(
    editing
      ? editing.shares.map((share) => ({
          user_id: share.member.user_id,
          value: editing.split_type === "WEIGHTS" ? String(share.weight) : String(share.amount ?? ""),
        }))
      : [],
  );

  const includedIds = included ?? members.map((member) => member.user_id);
  const subsetEqual = form.split_type === "EQUAL" && includedIds.length < members.length;

  const toggleIncluded = (userId: number) => {
    setIncluded((current) => {
      const base = current ?? members.map((member) => member.user_id);
      return base.includes(userId) ? base.filter((id) => id !== userId) : [...base, userId];
    });
  };

  const save = useMutation({
    mutationFn: () => {
      const payload: Record<string, unknown> = {
        description: form.description.trim(),
        amount: form.amount,
        category: form.category,
        split_type: subsetEqual ? "EXACT" : form.split_type,
      };
      if (form.notes.trim()) payload.notes = form.notes.trim();
      else payload.notes = "";
      if (form.paid_by) payload.paid_by = Number(form.paid_by);
      if (subsetEqual) {
        // Equal split over a subset: exact cents so shares always sum up.
        const cents = Math.round(Number(form.amount) * 100);
        const base = Math.floor(cents / includedIds.length);
        const remainder = cents - base * includedIds.length;
        payload.shares = includedIds.map((userId, index) => ({
          user_id: userId,
          exact_amount: ((base + (index < remainder ? 1 : 0)) / 100).toFixed(2),
        }));
      } else if (form.split_type !== "EQUAL" && shares.length > 0) {
        payload.shares = shares
          .filter((share) => share.value !== "" && includedIds.includes(share.user_id))
          .map((share) =>
            form.split_type === "EXACT"
              ? { user_id: share.user_id, exact_amount: share.value }
              : { user_id: share.user_id, weight: Number(share.value || 1) },
          );
      }
      return editing
        ? content.updateExpense(slug, editing.id, payload)
        : content.createExpense(slug, payload);
    },
    onSuccess: () => {
      toast.success(editing ? "Expense updated." : subsetEqual ? "Expense logged (split across the selected crew)." : "Expense logged.");
      onDone();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not save the expense."),
  });

  return (
    <GlassCard>
      <SectionTitle icon={<CurrencyInr size={20} />}>
        <span className="text-lg">{editing ? "Edit expense" : "Log an expense"}</span>
      </SectionTitle>
      <div className="grid gap-4 sm:grid-cols-2">
        <Input
          label="Description"
          placeholder="Cab from station, snacks for the trail…"
          value={form.description}
          onChange={(event) => setForm((current) => ({ ...current, description: event.target.value }))}
        />
        <Input
          label="Amount"
          type="number"
          min="0.01"
          step="0.01"
          placeholder="0.00"
          value={form.amount}
          onChange={(event) => setForm((current) => ({ ...current, amount: event.target.value }))}
        />
        <Select
          label="Category"
          value={form.category}
          onChange={(event) => setForm((current) => ({ ...current, category: event.target.value }))}
        >
          {EXPENSE_CATEGORIES.map((category) => (
            <option key={category} value={category}>
              {categoryLabel(category)}
            </option>
          ))}
        </Select>
        <Select
          label="Split"
          value={form.split_type}
          onChange={(event) => setForm((current) => ({ ...current, split_type: event.target.value as typeof current.split_type }))}
        >
          <option value="EQUAL">Equal</option>
          <option value="WEIGHTS">By weights</option>
          <option value="EXACT">Exact amounts</option>
        </Select>
        <Select
          label="Paid by"
          value={form.paid_by}
          onChange={(event) => setForm((current) => ({ ...current, paid_by: event.target.value }))}
        >
          <option value="">You</option>
          {members.map((member) => (
            <option key={member.user_id} value={member.user_id}>
              {member.display_name}
            </option>
          ))}
        </Select>
      </div>

      {/* Split between: pick who shares this expense (skip anyone, like Splitwise). */}
      <div className="mt-4">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <p className="text-[12.5px] font-semibold text-ink-2">
            Split between ({includedIds.length}/{members.length})
          </p>
          <button
            type="button"
            onClick={() => setIncluded(null)}
            className="press rounded-full border border-line bg-glass-2 px-2.5 py-0.5 text-[11.5px] font-semibold text-ink-2 hover:text-ink"
          >
            Everyone
          </button>
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          {members.map((member) => {
            const checked = includedIds.includes(member.user_id);
            return (
              <label
                key={member.user_id}
                className={`flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2.5 ${
                  checked ? "border-accent/40 bg-accent/10" : "border-line bg-glass-2 opacity-60"
                }`}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => toggleIncluded(member.user_id)}
                  className="size-4 accent-[var(--color-accent)]"
                />
                <Avatar name={member.display_name} url={member.avatar_url} size={28} />
                <span className="flex-1 truncate text-sm text-ink">{member.display_name}</span>
                {checked ? (
                  <span className="text-[11px] font-semibold text-accent">
                    {subsetEqual ? formatMoney(splitHint(form.amount, includedIds.length), "INR") : ""}
                  </span>
                ) : (
                  <span className="text-[11px] font-semibold text-muted">skipped</span>
                )}
              </label>
            );
          })}
        </div>
        {form.split_type === "EQUAL" ? (
          <p className="mt-2 text-xs text-muted">
            {subsetEqual
              ? "Splitting equally across the selected crew only."
              : "Everyone shares this equally — untick members to skip them."}
          </p>
        ) : null}
      </div>

      {form.split_type !== "EQUAL" ? (
        <div className="mt-4">
          <p className="mb-2 text-[12.5px] font-semibold text-ink-2">
            {form.split_type === "EXACT" ? "Exact amount per member" : "Weight per member (default 1)"}
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            {members.filter((member) => includedIds.includes(member.user_id)).map((member) => {
              const value = shares.find((share) => share.user_id === member.user_id)?.value ?? "";
              return (
                <label
                  key={member.user_id}
                  className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-3 py-2.5"
                >
                  <Avatar name={member.display_name} url={member.avatar_url} size={28} />
                  <span className="flex-1 truncate text-sm text-ink">{member.display_name}</span>
                  <input
                    type="number"
                    min={form.split_type === "EXACT" ? "0" : "1"}
                    step={form.split_type === "EXACT" ? "0.01" : "1"}
                    placeholder={form.split_type === "EXACT" ? "0.00" : "1"}
                    value={value}
                    onChange={(event) =>
                      setShares((current) => {
                        const rest = current.filter((share) => share.user_id !== member.user_id);
                        return event.target.value === "" ? rest : [...rest, { user_id: member.user_id, value: event.target.value }];
                      })
                    }
                    className="w-24 rounded-lg border border-line bg-panel px-2.5 py-1.5 text-right text-sm text-ink focus:border-accent focus:outline-none"
                  />
                </label>
              );
            })}
          </div>
        </div>
      ) : null}

      <div className="mt-4">
        <Textarea
          label="Notes (optional)"
          rows={2}
          placeholder="Anything worth remembering — who ordered what, why this was split this way…"
          value={form.notes}
          onChange={(event) => setForm((current) => ({ ...current, notes: event.target.value }))}
        />
        {form.notes.trim().split(/\s+/).length > 100 ? (
          <p className="mt-1 text-xs text-danger">Keep it under 100 words.</p>
        ) : null}
      </div>

      <div className="mt-5 flex justify-end gap-2">
        <Button onClick={onCancel}>Cancel</Button>
        <Button
          variant="primary"
          busy={save.isPending}
          disabled={!form.amount || Number(form.amount) <= 0 || includedIds.length === 0}
          onClick={() => save.mutate()}
        >
          {editing ? "Save changes" : "Save expense"}
        </Button>
      </div>
    </GlassCard>
  );
}

/** One horizontal bar chart (pure CSS — no chart lib needed). */
function BarChart({
  rows,
  currency,
}: {
  rows: { label: string; value: number; hint?: string }[];
  currency: string;
}) {
  const max = Math.max(...rows.map((row) => row.value), 1);
  return (
    <ul className="flex flex-col gap-2.5">
      {rows.map((row) => (
        <li key={row.label} className="flex items-center gap-3">
          <span className="w-24 shrink-0 truncate text-[12.5px] sm:w-28 font-semibold text-ink-2" title={row.label}>
            {row.label}
          </span>
          <span className="h-2.5 flex-1 overflow-hidden rounded-full bg-line">
            <span
              className="block h-full rounded-full bg-accent/70"
              style={{ width: `${Math.max((row.value / max) * 100, 2)}%` }}
            />
          </span>
          <span className="tabular w-24 shrink-0 text-right text-[12px] font-semibold text-ink">
            {formatMoney(row.value, currency)}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** One repayment about to be recorded. */
interface Payment {
  from: { id: number; name: string };
  to: { id: number; name: string };
  amount: string;
}

function SettleDialog({ slug, payment, mine, onDone, onClose }: {
  slug: string;
  payment: Payment;
  /** I am the one who paid. */
  mine: boolean;
  onDone: () => void;
  onClose: () => void;
}) {
  const toast = useToast();
  const [amount, setAmount] = useState(payment.amount);
  const [note, setNote] = useState("");
  const settle = useMutation({
    mutationFn: () =>
      content.createSettlement(slug, {
        to_user: payment.to.id,
        ...(mine ? {} : { from_user: payment.from.id }),
        amount,
        note: note.trim(),
      }),
    onSuccess: () => {
      toast.success("Settlement recorded.");
      onDone();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not record the settlement."),
  });

  return (
    <Dialog title={mine ? `Paid back ${payment.to.name}` : `${payment.from.name} paid ${payment.to.name}`} onClose={onClose}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (Number(amount) > 0 && !settle.isPending) settle.mutate();
        }}
      >
        <Input
          label="Amount"
          type="number"
          inputMode="decimal"
          min="0.01"
          step="0.01"
          className="mt-4"
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
          autoFocus
        />
        <Textarea
          label="Note (optional)"
          rows={2}
          className="mt-3"
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
        <div className="mt-5 flex gap-3">
          <Button type="button" full onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" full variant="primary" busy={settle.isPending} disabled={!(Number(amount) > 0)}>
            Record payment
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function ExpensesPage() {
  const { trek, slug } = useWorkspace();
  const { user: me } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [settling, setSettling] = useState<Payment | null>(null);
  const [deleteId, setDeleteId] = useState<number | null>(null);
  const [deleteSettlementId, setDeleteSettlementId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<content.ExpenseRow | null>(null);
  const [detail, setDetail] = useState<content.ExpenseRow | null>(null);

  const [page, setPage] = useState(1);
  const expenses = useQuery({
    queryKey: ["expenses", slug, page],
    queryFn: () => content.listExpenses(slug, page),
    placeholderData: keepPreviousData,
  });
  const balances = useQuery({ queryKey: ["balances", slug], queryFn: () => content.getBalances(slug) });
  const members = useQuery({ queryKey: ["members", slug, "all"], queryFn: () => api.listAllMembers(slug) });
  const settlements = useQuery({ queryKey: ["settlements", slug], queryFn: () => content.listSettlements(slug) });
  const stats = useQuery({ queryKey: ["expense-stats", slug], queryFn: () => content.getExpenseStats(slug) });

  const refreshBalances = () => {
    void queryClient.invalidateQueries({ queryKey: ["balances", slug] });
    void queryClient.invalidateQueries({ queryKey: ["settlements", slug] });
  };
  const refreshExpenses = () => {
    void queryClient.invalidateQueries({ queryKey: ["expenses", slug] });
    void queryClient.invalidateQueries({ queryKey: ["expense-stats", slug] });
    refreshBalances();
  };

  const startEditing = (expense: content.ExpenseRow) => {
    setCreating(false);
    setEditing(expense);
  };
  // The form sits above the list, often off screen from the row that opened it.
  const formRef = useRef<HTMLDivElement>(null);
  const formOpen = creating || editing;
  useEffect(() => {
    if (formOpen) formRef.current?.scrollIntoView({ block: "start" });
  }, [formOpen]);

  const exportCsv = useMutation({
    mutationFn: () => downloadFile(content.expenseExportPath(slug), `${slug}-expenses.csv`),
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not download the file."),
  });

  const remove = useMutation({
    mutationFn: (id: number) => content.deleteExpense(slug, id),
    onSuccess: () => {
      toast.success("Expense deleted.");
      setDeleteId(null);
      setEditing(null);
      // That was the last one on this page.
      if (page > 1 && expenses.data?.items.length === 1) setPage(page - 1);
      refreshExpenses();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not delete the expense."),
  });

  const clearSettlement = useMutation({
    mutationFn: (id: number) => content.deleteSettlement(slug, id),
    onSuccess: () => {
      toast.success("Settlement cleared.");
      setDeleteSettlementId(null);
      refreshBalances();
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not clear the settlement."),
  });

  const afterSave = () => {
    setCreating(false);
    setEditing(null);
    refreshExpenses();
  };

  const copySummary = async () => {
    if (!balances.data) return;
    const lines = ["*Trip balances:*", ...balances.data.balances.map(
      (row) => `${row.user.display_name}: ${formatMoney(row.net, trek.currency)} ${Number(row.net) > 0 ? "(gets back)" : Number(row.net) < 0 ? "(owes)" : "(settled)"}`,
    )];
    if (balances.data.suggested_transfers.length > 0) {
      lines.push("*Settle like this:*", ...balances.data.suggested_transfers.map(
        (transfer) => `${transfer.from_user} → ${transfer.to_user}: ${formatMoney(transfer.amount, trek.currency)}`,
      ));
    }
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      toast.success("Summary copied — paste it in the group chat.");
    } catch {
      toast.error("Clipboard blocked by the browser.");
    }
  };

  const memberList = members.data?.items ?? [];
  const canManage = trek.is_host || trek.is_platform_admin;
  const canEdit = (expense: content.ExpenseRow) =>
    canManage || expense.paid_by.user_id === me?.id;

  const categoryRows = useMemo(
    () => (stats.data?.by_category ?? []).map((row) => ({ label: categoryLabel(row.category), value: Number(row.total) })),
    [stats.data],
  );
  const memberRows = useMemo(
    () => (stats.data?.by_member ?? []).map((row) => ({ label: row.user.display_name, value: Number(row.paid) })),
    [stats.data],
  );
  const dateRows = useMemo(
    () => (stats.data?.by_date ?? []).slice(-8).map((row) => ({ label: formatDate(row.date), value: Number(row.total) })),
    [stats.data],
  );

  return (
    <div className="flex flex-col gap-6">
      {!creating && !editing ? (
        <button
          type="button"
          onClick={() => setCreating(true)}
          className="press btn-primary flex min-h-12 items-center justify-center gap-2 rounded-2xl px-6 text-[15px] font-semibold sm:self-start"
        >
          <Plus size={16} /> Log an expense
        </button>
      ) : null}

      {formOpen ? (
        <div ref={formRef} className="scroll-mt-40">
          {members.data ? (
            <ExpenseForm
              // Another expense is another form: never keep the previous one's fields.
              key={editing?.id ?? "new"}
              slug={slug}
              members={memberList}
              editing={editing}
              onDone={afterSave}
              onCancel={() => {
                setCreating(false);
                setEditing(null);
              }}
            />
          ) : members.isError ? (
            <LoadError title="Couldn't load the crew" busy={members.isFetching} onRetry={() => void members.refetch()} />
          ) : (
            <Skeleton className="h-64" />
          )}
        </div>
      ) : null}

      {/* Stats */}
      {(stats.data?.count ?? 0) > 0 ? (
        <section>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <SectionTitle icon={<CurrencyInr size={20} />}>
              <span className="text-lg">Spending breakdown</span>
            </SectionTitle>
            <p className="text-sm text-muted">
              Total logged: <span className="tabular font-bold text-ink">{formatMoney(stats.data!.total, trek.currency)}</span> across{" "}
              {stats.data!.count} expense{stats.data!.count === 1 ? "" : "s"}
            </p>
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            {memberRows.length > 0 ? (
              <GlassCard>
                <p className="mb-3 text-xs font-semibold tracking-wide text-muted uppercase">Paid by member</p>
                <BarChart rows={memberRows} currency={trek.currency} />
              </GlassCard>
            ) : null}
            {categoryRows.length > 0 ? (
              <GlassCard>
                <p className="mb-3 text-xs font-semibold tracking-wide text-muted uppercase">By category</p>
                <BarChart rows={categoryRows} currency={trek.currency} />
              </GlassCard>
            ) : null}
            {dateRows.length > 0 ? (
              <GlassCard className="lg:col-span-2">
                <p className="mb-3 text-xs font-semibold tracking-wide text-muted uppercase">By date (latest 8)</p>
                <BarChart rows={dateRows} currency={trek.currency} />
              </GlassCard>
            ) : null}
          </div>
        </section>
      ) : null}

      <section>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <SectionTitle icon={<Handshake size={20} />}>
            <span className="text-lg">Balances</span>
          </SectionTitle>
          <div className="flex gap-2">
            <Button variant="secondary" className="min-h-9 px-3.5" disabled={!balances.data} onClick={copySummary}>
              Copy summary
            </Button>
            {canManage ? (
              <Button className="min-h-9 px-3.5" busy={exportCsv.isPending} onClick={() => exportCsv.mutate()}>
                <DownloadSimple size={15} /> CSV
              </Button>
            ) : null}
          </div>
        </div>

        {balances.isLoading ? (
          <Skeleton className="h-40" />
        ) : !balances.data ? (
          <LoadError title="Couldn't load balances" busy={balances.isFetching} onRetry={() => void balances.refetch()} />
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {balances.data.balances.map((row) => (
              <GlassCard key={row.user.user_id} className="flex items-center gap-3">
                <Avatar name={row.user.display_name} url={row.user.avatar_url} size={42} />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold text-ink">{row.user.display_name}</p>
                  <p className="text-xs text-muted">
                    paid {formatMoney(row.paid, trek.currency)} · owes {formatMoney(row.owed, trek.currency)}
                  </p>
                </div>
                <span
                  className={`tabular text-base font-bold ${
                    Number(row.net) > 0 ? "text-on" : Number(row.net) < 0 ? "text-danger" : "text-muted"
                  }`}
                >
                  {formatMoney(row.net, trek.currency)}
                </span>
              </GlassCard>
            ))}
          </div>
        )}

        {balances.data?.suggested_transfers.length ? (
          <GlassCard className="mt-3">
            <p className="mb-3 text-sm font-semibold text-ink-2">Fewest transfers to settle up</p>
            <ul className="flex flex-col gap-2">
              {balances.data.suggested_transfers.map((transfer, index) => (
                <li key={index} className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-ink">
                  <span className="flex min-w-0 flex-1 basis-40 flex-wrap items-center gap-2 font-semibold">
                    <span className="break-words">{transfer.from_user}</span>
                    <ArrowRight size={14} className="shrink-0 text-accent" />
                    <span className="break-words">{transfer.to_user}</span>
                  </span>
                  <span className="ml-auto flex items-center gap-3">
                    <span className="tabular font-semibold text-ink-2">
                      {formatMoney(transfer.amount, trek.currency)}
                    </span>
                    {canManage || transfer.from_user_id === me?.id || transfer.to_user_id === me?.id ? (
                      <Button
                        className="px-3.5 text-[13px]"
                        aria-label={`Mark as paid: ${transfer.from_user} to ${transfer.to_user}`}
                        onClick={() =>
                          setSettling({
                            from: { id: transfer.from_user_id, name: transfer.from_user },
                            to: { id: transfer.to_user_id, name: transfer.to_user },
                            amount: transfer.amount,
                          })
                        }
                      >
                        Mark as paid
                      </Button>
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
          </GlassCard>
        ) : null}

        <div className="mt-3 flex flex-wrap gap-2">
          {memberList.filter((member) => member.user_id !== me?.id).map((member) => (
            <button
              key={member.user_id}
              type="button"
              onClick={() =>
                me &&
                setSettling({
                  from: { id: me.id, name: me.profile.display_name || "You" },
                  to: { id: member.user_id, name: member.display_name },
                  amount: "",
                })
              }
              className="press flex min-h-11 items-center gap-2 rounded-full border border-line bg-glass-2 px-3 py-1.5 text-[13px] font-semibold text-ink-2 hover:text-ink"
            >
              <Avatar name={member.display_name} url={member.avatar_url} size={20} />
              Paid {member.display_name.split(" ")[0]} back
            </button>
          ))}
        </div>
      </section>

      <section>
        <SectionTitle icon={<CurrencyInr size={20} />}>
          <span className="text-lg">All expenses</span>
        </SectionTitle>
        {expenses.isLoading ? (
          <Skeleton className="h-48" />
        ) : !expenses.data ? (
          <LoadError title="Couldn't load expenses" busy={expenses.isFetching} onRetry={() => void expenses.refetch()} />
        ) : expenses.data.items.length === 0 ? (
          <EmptyState title="No expenses yet" note="Log the first spend — cab, stay, snacks, anything shared." />
        ) : (
          <div className="flex flex-col gap-3">
            {expenses.data.items.map((expense) => (
              <GlassCard
                key={expense.id}
                className="press cursor-pointer hover:border-line-strong"
              >
                <div
                  role="button"
                  tabIndex={0}
                  aria-label={`Expense details: ${expense.description || categoryLabel(expense.category)}`}
                  onClick={() => setDetail(expense)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") setDetail(expense);
                  }}
                  className="flex flex-wrap items-center gap-3"
                >
                  <Avatar name={expense.paid_by.display_name} url={expense.paid_by.avatar_url} size={40} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-semibold text-ink">
                      {expense.description || categoryLabel(expense.category)}
                    </p>
                    <p className="text-xs text-muted">
                      {expense.paid_by.display_name} paid · {formatDate(expense.expense_date)} ·{" "}
                      {expense.split_type === "EQUAL" ? "split equally" : expense.split_type === "WEIGHTS" ? "weighted split" : "exact split"}
                    </p>
                    {expense.notes ? (
                      <p className="mt-1 line-clamp-2 text-xs italic text-muted">{expense.notes}</p>
                    ) : null}
                    {expense.shares.length > 0 ? (
                      <p className="mt-1 truncate text-[11px] text-muted">
                        {expense.shares.map((share) => `${share.member.display_name.split(" ")[0]}: ${formatMoney(share.amount, trek.currency)}`).join(" · ")}
                      </p>
                    ) : null}
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone="accent">{categoryLabel(expense.category)}</Badge>
                    <span className="tabular text-lg font-bold text-ink">
                      {formatMoney(expense.amount, trek.currency)}
                    </span>
                    {canEdit(expense) ? (
                      <span className="flex gap-1">
                        <Button
                          variant="secondary"
                          className="min-h-9 px-2.5"
                          aria-label="Edit expense"
                          onClick={(event) => {
                            event.stopPropagation();
                            startEditing(expense);
                          }}
                        >
                          <PencilSimple size={15} />
                        </Button>
                        <Button
                          variant="danger"
                          className="min-h-9 px-2.5"
                          aria-label="Delete expense"
                          onClick={(event) => {
                            event.stopPropagation();
                            setDeleteId(expense.id);
                          }}
                        >
                          <TrashSimple size={15} />
                        </Button>
                      </span>
                    ) : null}
                  </div>
                </div>
              </GlassCard>
            ))}
            <Pagination page={page} pages={expenses.data.pages} onPage={setPage} />
          </div>
        )}
      </section>

      {settlements.isError && !settlements.data ? (
        <LoadError title="Couldn't load settlements" busy={settlements.isFetching} onRetry={() => void settlements.refetch()} />
      ) : null}
      {settlements.data && settlements.data.items.length > 0 ? (
        <section>
          <SectionTitle icon={<Handshake size={20} />}>
            <span className="text-lg">Settlements</span>
          </SectionTitle>
          <div className="flex flex-col gap-2">
            {settlements.data.items.map((settlement) => {
              const canClear =
                trek.is_host || trek.is_platform_admin || (me && settlement.from_user.user_id === me.id);
              return (
                <div
                  key={settlement.id}
                  className="flex flex-wrap items-center gap-2 rounded-2xl border border-line bg-glass-2 px-4 py-3 text-sm"
                >
                  <span className="font-semibold text-ink">{settlement.from_user.display_name}</span>
                  <ArrowRight size={14} className="text-accent" />
                  <span className="font-semibold text-ink">{settlement.to_user.display_name}</span>
                  <span className="tabular ml-auto font-semibold text-on">
                    {formatMoney(settlement.amount, trek.currency)}
                  </span>
                  {settlement.note ? <span className="text-xs text-muted">· {settlement.note}</span> : null}
                  {canClear ? (
                    <Button
                      variant="danger"
                      className="min-h-8 px-2"
                      aria-label="Clear settlement"
                      onClick={() => setDeleteSettlementId(settlement.id)}
                    >
                      <TrashSimple size={14} />
                    </Button>
                  ) : null}
                </div>
              );
            })}
          </div>
        </section>
      ) : null}

      {detail ? (
        <Dialog title="Expense details" header={false} className="max-w-md" onClose={() => setDetail(null)}>
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-lg font-bold break-words text-ink">
                {detail.description || categoryLabel(detail.category)}
              </p>
              <p className="mt-0.5 text-sm text-muted">
                {detail.paid_by.display_name} paid · {formatDateTime(detail.created_at)}
              </p>
            </div>
            <span className="tabular text-xl font-bold text-ink">{formatMoney(detail.amount, trek.currency)}</span>
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <Badge tone="accent">{categoryLabel(detail.category)}</Badge>
            <Badge tone="muted">
              {detail.split_type === "EQUAL" ? "Split equally" : detail.split_type === "WEIGHTS" ? "Weighted" : "Exact amounts"}
            </Badge>
            <Badge tone="muted">{formatDate(detail.expense_date)}</Badge>
          </div>

          {detail.notes ? (
            <p className="mt-3 rounded-2xl border border-line bg-glass-2 p-3 text-sm italic text-ink-2">{detail.notes}</p>
          ) : null}

          <div className="mt-4">
            <p className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">Who owes what</p>
            <ul className="flex flex-col gap-2">
              {detail.shares.map((share) => (
                <li key={share.member.user_id} className="flex items-center gap-3 rounded-2xl border border-line bg-glass-2 px-3 py-2">
                  <Avatar name={share.member.display_name} url={share.member.avatar_url} size={26} />
                  <span className="flex-1 truncate text-sm text-ink">{share.member.display_name}</span>
                  {share.weight > 1 ? <Badge tone="muted">×{share.weight}</Badge> : null}
                  <span className="tabular text-sm font-semibold text-ink-2">
                    {formatMoney(share.amount, trek.currency)}
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <div className="mt-5 flex flex-wrap justify-end gap-2">
            {canEdit(detail) ? (
              <>
                <Button
                  variant="danger"
                  onClick={() => {
                    setDeleteId(detail.id);
                    setDetail(null);
                  }}
                >
                  <TrashSimple size={15} /> Delete
                </Button>
                <Button
                  variant="primary"
                  onClick={() => {
                    startEditing(detail);
                    setDetail(null);
                  }}
                >
                  <PencilSimple size={15} /> Edit
                </Button>
              </>
            ) : null}
            <Button onClick={() => setDetail(null)}>Close</Button>
          </div>
        </Dialog>
      ) : null}

      <ConfirmDialog
        open={deleteId !== null}
        title="Delete this expense?"
        note="Balances will be recalculated immediately."
        confirmLabel="Delete"
        danger
        busy={remove.isPending}
        onConfirm={() => deleteId && remove.mutate(deleteId)}
        onCancel={() => setDeleteId(null)}
      />

      <ConfirmDialog
        open={deleteSettlementId !== null}
        title="Clear this settlement?"
        note="It will be removed from the ledger and balances recalculated immediately."
        confirmLabel="Clear"
        danger
        busy={clearSettlement.isPending}
        onConfirm={() => deleteSettlementId && clearSettlement.mutate(deleteSettlementId)}
        onCancel={() => setDeleteSettlementId(null)}
      />

      {settling ? (
        <SettleDialog
          slug={slug}
          payment={settling}
          mine={settling.from.id === me?.id}
          onClose={() => setSettling(null)}
          onDone={() => {
            setSettling(null);
            refreshBalances();
          }}
        />
      ) : null}
    </div>
  );
}
