/** Expenses: log spends, balances, simplified transfers, settle up, CSV export. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  ArrowRight,
  CurrencyInr,
  DownloadSimple,
  Handshake,
  Plus,
  TrashSimple,
} from "@phosphor-icons/react";

import * as content from "../../api/content";
import * as api from "../../api/auth";
import { useAuth } from "../../auth/AuthContext";
import { useToast } from "../../components/Toast";
import { ApiError } from "../../api/client";
import { categoryLabel, formatDate, formatMoney } from "../../lib/format";
import { useWorkspace } from "./TrekWorkspace";
import { Avatar, Badge, Button, ConfirmDialog, EmptyState, GlassCard, Input, SectionTitle, Select, Skeleton, Textarea } from "../../components/ui";

/** Rough per-head amount for the split-between chips (display only). */
function splitHint(amount: string, people: number): string {
  const value = Number(amount);
  if (!value || !people) return "";
  return (value / people).toFixed(2);
}

const EXPENSE_CATEGORIES = [
  "TRAVEL", "FOOD", "PRETRIP", "RENTAL", "GEAR", "GUIDE", "PERMIT", "STAY", "FEES", "OTHER",
];

function AddExpenseForm({ slug, members }: { slug: string; members: api.TrekMemberRow[] }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    description: "",
    amount: "",
    category: "FOOD",
    split_type: "EQUAL",
    paid_by: "",
    notes: "",
  });
  const [shares, setShares] = useState<{ user_id: number; value: string }[]>([]);
  // null = split across everyone; otherwise the selected member ids only.
  const [included, setIncluded] = useState<number[] | null>(null);

  const includedIds = included ?? members.map((member) => member.user_id);
  const subsetEqual = form.split_type === "EQUAL" && includedIds.length < members.length;

  const toggleIncluded = (userId: number) => {
    setIncluded((current) => {
      const base = current ?? members.map((member) => member.user_id);
      return base.includes(userId) ? base.filter((id) => id !== userId) : [...base, userId];
    });
  };

  const create = useMutation({
    mutationFn: () => {
      const payload: Record<string, unknown> = {
        description: form.description.trim(),
        amount: form.amount,
        category: form.category,
        split_type: subsetEqual ? "EXACT" : form.split_type,
      };
      if (form.notes.trim()) payload.notes = form.notes.trim();
      if (form.paid_by) payload.paid_by = Number(form.paid_by);
      if (subsetEqual) {
        // Equal split over a subset: compute exact cents client-side so the
        // shares always sum to the expense (remainder cents to the first few).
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
      return content.createExpense(slug, payload);
    },
    onSuccess: () => {
      toast.success(subsetEqual ? "Expense logged (split across the selected crew)." : "Expense logged.");
      setOpen(false);
      setForm({ description: "", amount: "", category: "FOOD", split_type: "EQUAL", paid_by: "", notes: "" });
      setShares([]);
      setIncluded(null);
      void queryClient.invalidateQueries({ queryKey: ["expenses", slug] });
      void queryClient.invalidateQueries({ queryKey: ["balances", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not log the expense."),
  });

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="press flex items-center justify-center gap-2 rounded-2xl border border-dashed border-line px-4 py-3 text-sm font-semibold text-ink-2 hover:border-line-strong hover:text-ink"
      >
        <Plus size={16} /> Log an expense
      </button>
    );
  }

  return (
    <GlassCard>
      <SectionTitle icon={<CurrencyInr size={20} />}>Log an expense</SectionTitle>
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
          onChange={(event) => setForm((current) => ({ ...current, split_type: event.target.value }))}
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
                    {subsetEqual
                      ? formatMoney(splitHint(form.amount, includedIds.length), "INR")
                      : ""}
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
                  className="flex items-center gap-3 rounded-xl border border-line bg-glass-2 px-3 py-2.5"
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
        <Button onClick={() => setOpen(false)}>Cancel</Button>
        <Button
          variant="primary"
          busy={create.isPending}
          disabled={!form.amount || Number(form.amount) <= 0 || includedIds.length === 0}
          onClick={() => create.mutate()}
        >
          Save expense
        </Button>
      </div>
    </GlassCard>
  );
}

export function ExpensesPage() {
  const { trek, slug } = useWorkspace();
  const { user: me } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [settleTo, setSettleTo] = useState<number | null>(null);
  const [settleAmount, setSettleAmount] = useState("");
  const [settleNote, setSettleNote] = useState("");
  const [deleteId, setDeleteId] = useState<number | null>(null);
  const [deleteSettlementId, setDeleteSettlementId] = useState<number | null>(null);

  const expenses = useQuery({ queryKey: ["expenses", slug], queryFn: () => content.listExpenses(slug) });
  const balances = useQuery({ queryKey: ["balances", slug], queryFn: () => content.getBalances(slug) });
  const members = useQuery({ queryKey: ["members", slug], queryFn: () => api.listMembers(slug, 1) });
  const settlements = useQuery({ queryKey: ["settlements", slug], queryFn: () => content.listSettlements(slug) });

  const settle = useMutation({
    mutationFn: () => content.createSettlement(slug, { to_user: settleTo!, amount: settleAmount, note: settleNote.trim() }),
    onSuccess: () => {
      toast.success("Settlement recorded.");
      setSettleTo(null);
      setSettleAmount("");
      setSettleNote("");
      void queryClient.invalidateQueries({ queryKey: ["balances", slug] });
      void queryClient.invalidateQueries({ queryKey: ["settlements", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not record the settlement."),
  });

  const remove = useMutation({
    mutationFn: (id: number) => content.deleteExpense(slug, id),
    onSuccess: () => {
      toast.success("Expense deleted.");
      setDeleteId(null);
      void queryClient.invalidateQueries({ queryKey: ["expenses", slug] });
      void queryClient.invalidateQueries({ queryKey: ["balances", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not delete the expense."),
  });

  const clearSettlement = useMutation({
    mutationFn: (id: number) => content.deleteSettlement(slug, id),
    onSuccess: () => {
      toast.success("Settlement cleared.");
      setDeleteSettlementId(null);
      void queryClient.invalidateQueries({ queryKey: ["balances", slug] });
      void queryClient.invalidateQueries({ queryKey: ["settlements", slug] });
    },
    onError: (error) => toast.error(error instanceof ApiError ? error.message : "Could not clear the settlement."),
  });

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

  return (
    <div className="flex flex-col gap-6">
      <AddExpenseForm slug={slug} members={memberList} />

      <section>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <SectionTitle icon={<Handshake size={20} />}>
            <span className="text-lg">Balances</span>
          </SectionTitle>
          <div className="flex gap-2">
            <Button variant="secondary" className="min-h-9 px-3.5" onClick={copySummary}>
              Copy summary
            </Button>
            <a href={content.expenseExportUrl(slug)} target="_blank" rel="noopener noreferrer" hidden={!trek.is_host}>
              <Button variant="secondary" className="min-h-9 px-3.5">
                <DownloadSimple size={15} /> CSV
              </Button>
            </a>
          </div>
        </div>

        {balances.isLoading ? (
          <Skeleton className="h-40" />
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {balances.data!.balances.map((row) => (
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
                <li key={index} className="flex items-center gap-2 text-sm text-ink">
                  <span className="font-semibold">{transfer.from_user}</span>
                  <ArrowRight size={14} className="text-accent" />
                  <span className="font-semibold">{transfer.to_user}</span>
                  <span className="tabular ml-auto font-semibold text-ink-2">
                    {formatMoney(transfer.amount, trek.currency)}
                  </span>
                </li>
              ))}
            </ul>
          </GlassCard>
        ) : null}

        <div className="mt-3 flex flex-wrap gap-2">
          {memberList.map((member) => (
            <button
              key={member.user_id}
              type="button"
              onClick={() => {
                setSettleTo(member.user_id);
                setSettleAmount("");
              }}
              className="press flex items-center gap-2 rounded-full border border-line bg-glass-2 px-3 py-1.5 text-[13px] font-semibold text-ink-2 hover:text-ink"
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
        ) : (expenses.data?.items.length ?? 0) === 0 ? (
          <EmptyState title="No expenses yet" note="Log the first spend — cab, stay, snacks, anything shared." />
        ) : (
          <div className="flex flex-col gap-3">
            {expenses.data!.items.map((expense) => (
              <GlassCard key={expense.id} className="flex flex-wrap items-center gap-3">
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
                      {expense.shares.map((share) => `${share.member.display_name}: ${formatMoney(share.amount, trek.currency)}`).join(" · ")}
                    </p>
                  ) : null}
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone="accent">{categoryLabel(expense.category)}</Badge>
                  <span className="tabular text-lg font-bold text-ink">
                    {formatMoney(expense.amount, trek.currency)}
                  </span>
                  {trek.is_host ? (
                    <Button
                      variant="danger"
                      className="min-h-9 px-2.5"
                      aria-label="Delete expense"
                      onClick={() => setDeleteId(expense.id)}
                    >
                      <TrashSimple size={15} />
                    </Button>
                  ) : null}
                </div>
              </GlassCard>
            ))}
          </div>
        )}
      </section>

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
                  className="flex flex-wrap items-center gap-2 rounded-xl border border-line bg-glass-2 px-4 py-3 text-sm"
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

      {/* Settle-up dialog */}
      {settleTo !== null ? (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-40 flex items-center justify-center bg-black/60 p-4"
          onClick={() => setSettleTo(null)}
        >
          <GlassCard
            className="rise w-full max-w-sm"
          >
            <p className="text-lg font-bold text-ink">
              Paid back {memberList.find((member) => member.user_id === settleTo)?.display_name}
            </p>
            <Input
              label="Amount"
              type="number"
              min="0.01"
              step="0.01"
              className="mt-4"
              value={settleAmount}
              onChange={(event) => setSettleAmount(event.target.value)}
              autoFocus
            />
            <Textarea
              label="Note (optional)"
              rows={2}
              className="mt-3"
              value={settleNote}
              onChange={(event) => setSettleNote(event.target.value)}
            />
            <div className="mt-5 flex gap-3">
              <Button full onClick={() => setSettleTo(null)}>
                Cancel
              </Button>
              <Button
                full
                variant="primary"
                busy={settle.isPending}
                disabled={!settleAmount || Number(settleAmount) <= 0}
                onClick={(event) => {
                  event.stopPropagation();
                  settle.mutate();
                }}
              >
                Record payment
              </Button>
            </div>
          </GlassCard>
        </div>
      ) : null}
    </div>
  );
}
