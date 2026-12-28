/** Building blocks of the admin panel: panels, tiles, plain charts, lists. */

import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { ArrowDown, ArrowUp, DownloadSimple, MagnifyingGlass, Table as TableIcon } from "@phosphor-icons/react";

import { Button, Dialog, EmptyState, Input, LoadError, Pagination, Skeleton } from "../components/ui";
import { formatDateTime } from "../lib/format";
import type { Page } from "../api/client";

export const count = (value: number | null | undefined) => (value ?? 0).toLocaleString("en-IN");
export const ms = (value: number | null | undefined) =>
  value == null ? "No answer" : value < 1 ? "Under 1 ms" : value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${value} ms`;

export function ago(value: string | null | undefined): string {
  if (!value) return "Never";
  const seconds = Math.max(0, (Date.now() - new Date(value).getTime()) / 1000);
  if (seconds < 60) return "Just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  if (seconds < 7 * 86400) return `${Math.floor(seconds / 86400)} d ago`;
  return formatDateTime(value);
}

export function Head({ title, note, children }: { title: string; note?: string; children?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-[clamp(1.6rem,5vw,2.2rem)] leading-tight font-extrabold tracking-[-0.025em] text-ink">{title}</h1>
        {note ? <p className="mt-1 max-w-2xl text-sm text-ink-2">{note}</p> : null}
      </div>
      {children ? <div className="flex max-w-full flex-wrap items-center gap-2">{children}</div> : null}
    </header>
  );
}

export function Panel({ title, note, action, children, className = "" }: { title?: string; note?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`surface min-w-0 rounded-3xl p-4 sm:p-5 ${className}`}>
      {title ? (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <h2 className="text-base font-bold text-ink">{title}</h2>
            {note ? <p className="mt-0.5 text-[13px] text-muted">{note}</p> : null}
          </div>
          {action}
        </div>
      ) : null}
      {children}
    </section>
  );
}

/** A choice kept in the address, so a view can be linked and Back works. */
export function useParam(name: string, fallback = ""): [string, (value: string) => void] {
  const [params, setParams] = useSearchParams();
  return [
    params.get(name) ?? fallback,
    (value) =>
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          if (value && value !== fallback) next.set(name, value);
          else next.delete(name);
          if (name !== "page") next.delete("page");
          return next;
        },
        { replace: true },
      ),
  ];
}

export function Choice({ name, options, fallback, label }: { name: string; options: [string, string][]; fallback?: string; label: string }) {
  const [value, set] = useParam(name, fallback ?? options[0][0]);
  return (
    <div className="tab-rail" role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <button key={key} type="button" className="tab-key" aria-pressed={value === key} onClick={() => set(key)}>
          {text}
        </button>
      ))}
    </div>
  );
}

export const RANGES: [string, string][] = [["1", "Today"], ["7", "7 days"], ["30", "30 days"], ["90", "90 days"]];
export const DaysChoice = () => <Choice name="days" options={RANGES} fallback="7" label="Time range" />;

export function SearchBox({ placeholder }: { placeholder: string }) {
  const [q, setQ] = useParam("q");
  const [text, setText] = useState(q);
  return (
    <form
      className="w-full sm:w-72"
      onSubmit={(event) => {
        event.preventDefault();
        setQ(text.trim());
      }}
    >
      <Input
        type="search"
        aria-label={placeholder}
        placeholder={placeholder}
        icon={<MagnifyingGlass size={17} />}
        value={text}
        onChange={(event) => {
          setText(event.target.value);
          if (!event.target.value) setQ("");
        }}
        onBlur={() => setQ(text.trim())}
      />
    </form>
  );
}

/* ---------------------------------- Tiles --------------------------------- */

export function Tiles({ children }: { children: ReactNode }) {
  return <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">{children}</div>;
}

export function Tile({ label, value, before, note }: { label: string; value: ReactNode; before?: number; note?: string }) {
  const change = typeof value === "number" && before !== undefined ? value - before : null;
  return (
    <div className="surface min-w-0 rounded-3xl p-4">
      <p className="text-[13px] font-semibold text-muted">{label}</p>
      <p className="tabular mt-1 text-[26px] leading-tight font-bold break-words text-ink">{typeof value === "number" ? count(value) : value}</p>
      {change !== null ? (
        <p className="mt-1 flex items-center gap-1 text-xs text-ink-2">
          {change ? (
            <span className={change > 0 ? "text-on" : "text-danger"} aria-hidden="true">
              {change > 0 ? <ArrowUp size={12} weight="bold" /> : <ArrowDown size={12} weight="bold" />}
            </span>
          ) : null}
          {change ? `${count(Math.abs(change))} ${change > 0 ? "more" : "fewer"} than before` : "Same as before"}
        </p>
      ) : note ? (
        <p className="mt-1 text-xs text-muted">{note}</p>
      ) : null}
    </div>
  );
}

/* --------------------------------- Charts --------------------------------- */

export interface Point {
  label: string;
  value: number | null;
}

/** One series over time. Hover or tap a column for its value; a table is one click away. */
export function Columns({ title, points, format = count, note }: { title: string; points: Point[]; format?: (value: number) => string; note?: string }) {
  const [at, setAt] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const top = Math.max(1, ...points.map((point) => point.value ?? 0));
  const shown = at === null ? null : points[at];
  const text = (point: Point) => (point.value === null ? "No answer" : format(point.value));
  return (
    <Panel
      title={title}
      note={note}
      action={
        <button type="button" aria-pressed={table} onClick={() => setTable(!table)} className="press inline-flex min-h-9 items-center gap-1.5 rounded-xl bg-glass-2 px-3 text-xs font-semibold text-ink-2">
          <TableIcon size={14} /> {table ? "Show chart" : "Show table"}
        </button>
      }
    >
      {table ? (
        <div className="max-h-64 overflow-y-auto">
          <table className="w-full text-sm">
            <thead className="sr-only"><tr><th>Time</th><th>{title}</th></tr></thead>
            <tbody>
              {points.map((point) => (
                <tr key={point.label} className="border-t border-line">
                  <td className="py-1.5 text-ink-2">{point.label}</td>
                  <td className="tabular py-1.5 text-right font-semibold text-ink">{text(point)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          <p className="tabular h-5 text-[13px] text-ink-2" aria-live="polite">
            {shown ? <>{shown.label}: <b className="text-ink">{text(shown)}</b></> : <>Highest: {format(top === 1 && !points.some((p) => p.value) ? 0 : top)}</>}
          </p>
          <div className="mt-2 flex h-36 items-stretch border-b border-line-strong" role="img" aria-label={`${title}, ${points.length} columns. Use Show table for the values.`} onMouseLeave={() => setAt(null)}>
            {points.map((point, index) => (
              <div key={point.label} className="flex max-w-14 min-w-0 flex-1 items-end px-px" onMouseEnter={() => setAt(index)} onClick={() => setAt(index)}>
                <div
                  className={`w-full rounded-t-[4px] ${at === index ? "bg-accent-strong" : "bg-accent"}`}
                  style={{ height: point.value ? `max(3px, ${(100 * point.value) / top}%)` : 0 }}
                />
              </div>
            ))}
          </div>
          <div className="mt-1.5 flex justify-between text-[11px] text-muted">
            <span>{points[0]?.label}</span>
            <span>{points[points.length - 1]?.label}</span>
          </div>
        </>
      )}
    </Panel>
  );
}

/** Names with a count, longest first. */
export function Bars({ title, rows, note, format = count }: { title: string; note?: string; rows: { name: ReactNode; count: number; key?: string }[]; format?: (value: number) => string }) {
  const top = Math.max(1, ...rows.map((row) => row.count));
  return (
    <Panel title={title} note={note}>
      {rows.length ? (
        <ul className="flex flex-col gap-2.5">
          {rows.map((row, index) => (
            <li key={row.key ?? index}>
              <div className="flex justify-between gap-3 text-sm">
                <span className="min-w-0 truncate text-ink-2">{row.name}</span>
                <span className="tabular shrink-0 font-semibold text-ink">{format(row.count)}</span>
              </div>
              <div className="mt-1 h-1.5 rounded-full bg-glass-3">
                <div className="h-full rounded-full bg-accent" style={{ width: `${(100 * row.count) / top}%` }} />
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="py-4 text-sm text-muted">Nothing yet.</p>
      )}
    </Panel>
  );
}

/* ---------------------------------- Lists --------------------------------- */

interface Loaded<T> {
  data?: T;
  isError: boolean;
  isFetching: boolean;
  refetch: () => unknown;
}

/** The loading, failed and ready states of one request. */
export function Ready<T>({ of, children }: { of: Loaded<T>; children: (data: T) => ReactNode }) {
  if (of.data) return <>{children(of.data)}</>;
  if (of.isError) return <LoadError onRetry={() => void of.refetch()} busy={of.isFetching} />;
  return <Skeleton className="h-64" />;
}

/** A page of rows with paging. */
export function List<T extends object>({ of, row, empty, rowKey }: { of: Loaded<Page<T>>; row: (item: T) => ReactNode; empty: string; rowKey?: (item: T) => string }) {
  const [, setPage] = useParam("page", "1");
  return (
    <Ready of={of}>
      {(data) =>
        data.items.length ? (
          <>
            <p className="mb-2 text-[13px] text-muted">{count(data.total)} in total</p>
            <ul className={`surface divide-y divide-line overflow-hidden rounded-3xl ${of.isFetching ? "opacity-70" : ""}`}>
              {data.items.map((item, index) => (
                <li key={rowKey?.(item) ?? ("id" in item ? String(item.id) : index)} className="px-4 py-3">{row(item)}</li>
              ))}
            </ul>
            <Pagination page={data.page} pages={data.pages} onPage={(page) => setPage(String(page))} />
          </>
        ) : (
          <EmptyState title={empty} />
        )
      }
    </Ready>
  );
}

export function ExportButton({ onClick, busy }: { onClick: () => void; busy?: boolean }) {
  return (
    <Button type="button" onClick={onClick} busy={busy}>
      <DownloadSimple size={16} /> CSV
    </Button>
  );
}

export function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid gap-x-6 text-sm sm:grid-cols-2">
      {rows.map(([name, value]) => (
        <div key={name} className="flex justify-between gap-4 border-t border-line py-2">
          <dt className="text-muted">{name}</dt>
          <dd className="min-w-0 text-right font-semibold break-words text-ink">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

/* -------------------------------- Questions ------------------------------- */

export interface Question {
  title: string;
  note: string;
  button: string;
  /** The word to type first; for what cannot be undone. */
  word?: string;
  /** Ask for a reason with this label. */
  reason?: string;
  run: (answers: { confirm?: string; reason?: string }) => void;
}

/** `ask(question)` opens one confirmation; the element goes anywhere in the page. */
export function useAsk(): [(question: Question) => void, ReactNode] {
  const [question, setQuestion] = useState<Question | null>(null);
  const [typed, setTyped] = useState("");
  const [reason, setReason] = useState("");
  const close = () => setQuestion(null);
  const ask = (next: Question) => {
    setTyped("");
    setReason("");
    setQuestion(next);
  };
  const element = question ? (
    <Dialog title={question.title} onClose={close} className="max-w-md">
      <form
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          close();
          question.run({ confirm: question.word, reason: reason.trim() });
        }}
      >
        <p className="text-sm text-ink-2">{question.note}</p>
        {question.reason ? <Input label={question.reason} maxLength={180} value={reason} onChange={(event) => setReason(event.target.value)} /> : null}
        {question.word ? <Input label={`Type ${question.word} to confirm`} autoComplete="off" value={typed} onChange={(event) => setTyped(event.target.value)} /> : null}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={close}>Cancel</Button>
          <Button type="submit" variant={question.word ? "danger" : "primary"} disabled={Boolean(question.word) && typed !== question.word}>
            {question.button}
          </Button>
        </div>
      </form>
    </Dialog>
  ) : null;
  return [ask, element];
}
