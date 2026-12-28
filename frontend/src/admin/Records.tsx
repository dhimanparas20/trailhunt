/** Create, edit and delete: one list and one form for every kind of record.
 *  The server says which kinds and fields there are (backend/panel/records.py). */

import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { ApiError, type Page } from "../api/client";
import { Button, Dialog, Input, Select, Skeleton, Textarea } from "../components/ui";
import { useAction, useAdmin } from "./client";
import { ago, count, Head, List, Ready, SearchBox, useAsk, useParam } from "./parts";

export type Value = string | number | boolean | string[] | null;
export type Values = Record<string, Value>;

export interface Field {
  name: string; label: string; required: boolean; empty: boolean; help: string; max: number | null; default: Value;
  type: "text" | "long" | "password" | "bool" | "choice" | "date" | "datetime" | "number" | "decimal" | "lines" | "user" | "trip" | "question";
  choices: { value: string; label: string }[] | null;
}
export interface Kind {
  key: string; label: string; one: string; note: string; count: number; create: boolean; update: boolean; delete: boolean;
  once: string[]; later: string[]; fields: Field[];
}
interface Row { id: number; title: string; trip: { id: number; title: string } | null; person: { id: number; name: string } | null; at: string | null }

const REFS = { user: "users", trip: "trips", question: "questions" } as const;
const isRef = (type: Field["type"]): type is keyof typeof REFS => type in REFS;

/** An ISO time as the browser's date-time box wants it, in local time. */
function localTime(iso: string): string {
  const at = new Date(iso);
  return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

/** What each box shows: always text, except switches and picked records. */
export function toForm(fields: Field[], values: Values): Values {
  return Object.fromEntries(fields.map(({ name, type, default: start }) => {
    const value = name in values ? values[name] : start;
    if (type === "bool") return [name, Boolean(value)];
    if (isRef(type)) return [name, value ?? null];
    if (Array.isArray(value)) return [name, value.join("\n")];
    if (type === "datetime" && typeof value === "string") return [name, localTime(value)];
    return [name, value == null ? "" : String(value)];
  }));
}

function toServer({ type }: Field, value: Value): Value {
  if (type === "lines") return String(value ?? "").split("\n").map((line) => line.trim()).filter(Boolean);
  if (type === "datetime") return value ? new Date(String(value)).toISOString() : null;
  if (type === "date" || type === "number" || type === "decimal") return value === "" ? null : value;
  return value;
}

/** What to send: everything filled in for a new record, only what changed for an old one. */
export function toSend(fields: Field[], form: Values, before: Values | null): Values {
  const sent = fields.filter(({ name }) => (before ? form[name] !== before[name] : form[name] !== "" && form[name] !== null));
  return Object.fromEntries(sent.map((field) => [field.name, toServer(field, form[field.name])]));
}

/* ---------------------------------- Form ---------------------------------- */

function Pick({ field, value, error, onPick }: { field: Field; value: Value; error?: string; onPick: (id: number | null) => void }) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [title, setTitle] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setQ(text.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [text]);
  const found = useAdmin<Page<Row>>(`records/${REFS[field.type as keyof typeof REFS]}/`, { q, page_size: 5 });
  if (value !== null) {
    return (
      <div>
        <p className="mb-1.5 text-[13px] font-semibold text-ink-2">{field.label}</p>
        <div className="well flex min-h-12 items-center justify-between gap-3 rounded-2xl px-4 py-2 text-[15px] text-ink">
          <span className="min-w-0 truncate">{title || "Number"} #{String(value)}</span>
          <button type="button" className="shrink-0 text-sm font-semibold text-accent" onClick={() => { setTitle(""); onPick(null); }}>Change</button>
        </div>
        {error ? <p className="mt-1.5 text-xs text-danger">{error}</p> : null}
      </div>
    );
  }
  return (
    <div>
      <Input label={field.label} type="search" placeholder="Search, then choose" autoComplete="off" value={text} error={error} onChange={(event) => setText(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") event.preventDefault(); }} />
      <ul className="mt-2 flex flex-col gap-1">
        {found.data?.items.map((row) => (
          <li key={row.id}>
            <button type="button" className="w-full truncate rounded-xl bg-glass-2 px-3 py-2.5 text-left text-sm text-ink hover:text-accent" onClick={() => { setTitle(row.title); onPick(row.id); }}>
              {row.title} <span className="text-muted">#{row.id}{row.trip ? `, ${row.trip.title}` : ""}</span>
            </button>
          </li>
        ))}
        {found.data && !found.data.items.length ? <li className="text-sm text-muted">Nothing found.</li> : null}
      </ul>
    </div>
  );
}

function Box({ field, value, error, hint, required, set }: { field: Field; value: Value; error?: string; hint?: string; required: boolean; set: (value: Value) => void }) {
  const text = String(value ?? "");
  const common = { label: field.label, required, error, hint: hint ?? (field.help || undefined) };
  if (isRef(field.type)) return <Pick field={field} value={value} error={error} onPick={set} />;
  if (field.type === "bool") {
    return (
      <label className="flex min-h-11 cursor-pointer items-start gap-3 py-2 text-[15px] text-ink">
        <input type="checkbox" className="mt-0.5 size-5 shrink-0 accent-accent" checked={Boolean(value)} onChange={(event) => set(event.target.checked)} />
        <span>{field.label}{error || common.hint ? <span className={`block text-xs ${error ? "text-danger" : "text-muted"}`}>{error || common.hint}</span> : null}</span>
      </label>
    );
  }
  if (field.type === "choice") {
    return (
      <div>
        <Select label={field.label} required={required} value={text} onChange={(event) => set(event.target.value)}>
          {field.choices?.some((choice) => choice.value === "") ? null : <option value="" disabled={required}>{required ? "Choose" : "Not set"}</option>}
          {field.choices?.map((choice) => <option key={choice.value} value={choice.value}>{choice.label}</option>)}
        </Select>
        {error ? <p className="mt-1.5 text-xs text-danger">{error}</p> : null}
      </div>
    );
  }
  if (field.type === "long" || field.type === "lines") {
    return <Textarea {...common} hint={field.type === "lines" ? "One per line." : common.hint} rows={4} maxLength={field.max ?? undefined} value={text} onChange={(event) => set(event.target.value)} />;
  }
  const type = { password: "password", date: "date", datetime: "datetime-local", number: "number", decimal: "number" }[field.type as string] ?? "text";
  return (
    <Input
      {...common} type={type} step={field.type === "decimal" ? "any" : undefined} maxLength={field.max ?? undefined}
      autoComplete={type === "password" ? "new-password" : "off"} value={text} onChange={(event) => set(event.target.value)}
    />
  );
}

/** Only what someone may type: a record that is already there cannot move to another trip. */
const shown = (kind: Kind, isNew: boolean) => kind.fields.filter(({ name }) => !(isNew ? kind.later : kind.once).includes(name));

function Form({ kind, id, values, start, onClose }: { kind: Kind; id?: number; values: Values; start: Values; onClose: () => void }) {
  const isNew = id === undefined;
  const fields = shown(kind, isNew);
  const [before] = useState(() => toForm(fields, values));
  const [form, setForm] = useState<Values>({ ...before, ...start });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [word, setWord] = useState("");
  const act = useAction(isNew ? `records/${kind.key}/` : `records/${kind.key}/${id}/`);
  const access = kind.key === "users" && form.admin !== before.admin;
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const missing = fields.filter((field) => isRef(field.type) && field.required && form[field.name] === null);
    if (missing.length) return setErrors(Object.fromEntries(missing.map((field) => [field.name, "Choose one."])));
    const sent = toSend(fields, form, isNew ? null : before);
    if (!Object.keys(sent).length) return onClose();
    setErrors({});
    act.mutate({ action: isNew ? "create" : "update", values: sent, ...(access ? { confirm: word } : {}) }, {
      onSuccess: onClose,
      onError: (error) => {
        if (error instanceof ApiError) setErrors(Object.fromEntries(Object.entries(error.errors).map(([name, text]) => [name, [text].flat(3).join(" ")])));
      },
    });
  };
  return (
    <form className="flex flex-col gap-4" onSubmit={submit}>
      {kind.note ? <p className="text-sm text-ink-2">{kind.note}</p> : null}
      {fields.map((field) => (
        <Box
          key={field.name} field={field} value={form[field.name]} error={errors[field.name]}
          required={field.required && (isNew || field.name in values)}
          hint={!isNew && (field.name === "email" || field.name === "password") ? "Leave empty to keep the present one." : undefined}
          set={(value) => setForm((current) => ({ ...current, [field.name]: value }))}
        />
      ))}
      {access ? <Input label="Type ADMIN to change admin access" autoComplete="off" value={word} onChange={(event) => setWord(event.target.value)} /> : null}
      <div className="flex justify-end gap-2">
        <Button type="button" onClick={onClose}>Cancel</Button>
        <Button type="submit" variant="primary" busy={act.isPending} disabled={access && word !== "ADMIN"}>{isNew ? "Create" : "Save"}</Button>
      </div>
    </form>
  );
}

const useKinds = () => useAdmin<{ kinds: Kind[] }>("records/");

function EditForm({ kind, id, onClose }: { kind: Kind; id: number; onClose: () => void }) {
  const query = useAdmin<{ id: number; values: Values }>(`records/${kind.key}/${id}/`);
  // A form opened twice must start from what is stored now, not from last time.
  const [fresh, setFresh] = useState(false);
  useEffect(() => { if (!query.isFetching) setFresh(true); }, [query.isFetching]);
  if (!fresh) return <Skeleton className="h-64" />;
  return <Ready of={query}>{({ values }) => <Form kind={kind} id={id} values={values} start={{}} onClose={onClose} />}</Ready>;
}

function RecordDialog({ name, id, start = {}, onClose }: { name: string; id?: number; start?: Values; onClose: () => void }) {
  const kinds = useKinds();
  const kind = kinds.data?.kinds.find(({ key }) => key === name);
  return (
    <Dialog title={kind ? `${id === undefined ? "New" : "Edit"} ${kind.one}` : "Loading"} onClose={onClose} className="max-w-lg">
      {!kind ? <Skeleton className="h-64" /> : id === undefined ? <Form kind={kind} values={{}} start={start} onClose={onClose} /> : <EditForm kind={kind} id={id} onClose={onClose} />}
    </Dialog>
  );
}

export function EditRecord({ kind, id, children }: { kind: string; id: number; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return <><Button onClick={() => setOpen(true)}>{children}</Button>{open ? <RecordDialog name={kind} id={id} onClose={() => setOpen(false)} /> : null}</>;
}

export function NewRecord({ kind, start, children }: { kind: string; start?: Values; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return <><Button variant="primary" onClick={() => setOpen(true)}>{children}</Button>{open ? <RecordDialog name={kind} start={start} onClose={() => setOpen(false)} /> : null}</>;
}

/* ---------------------------------- Page ---------------------------------- */

/** The lists a trip's page links to. */
export const TRIP_RECORDS: [string, string][] = [
  ["members", "Members"], ["requests", "Join requests"], ["days", "Itinerary"], ["files", "Files"], ["shared-items", "Shared items"], ["personal-items", "Packing list"],
  ["links", "Links"], ["announcements", "Announcements"], ["questions", "Questions"], ["replies", "Replies"], ["polls", "Polls"], ["expenses", "Expenses"], ["settlements", "Settlements"], ["photos", "Highlights"],
];
/** Kinds with a page of their own, where they are also deleted. */
const PAGES: Record<string, (id: number) => string> = { users: (id) => `/admin/users/${id}`, trips: (id) => `/admin/trips/${id}` };

function RecordItem({ kind, row }: { kind: Kind; row: Row }) {
  const act = useAction(`records/${kind.key}/${row.id}/`);
  const [ask, question] = useAsk();
  const page = PAGES[kind.key]?.(row.id);
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
      <div className="min-w-0 flex-1 basis-52">
        <p className="font-semibold break-words text-ink">{page ? <Link to={page} className="hover:text-accent">{row.title}</Link> : row.title}</p>
        <p className="text-[13px] break-words text-muted">
          #{row.id}
          {row.trip ? <> · <Link to={`/admin/trips/${row.trip.id}`} className="hover:text-accent">{row.trip.title}</Link></> : null}
          {row.person ? <> · <Link to={`/admin/users/${row.person.id}`} className="hover:text-accent">{row.person.name}</Link></> : null}
          {row.at ? ` · ${ago(row.at)}` : ""}
        </p>
      </div>
      <div className="flex gap-2">
      {kind.update ? <EditRecord kind={kind.key} id={row.id}>{kind.key === "requests" ? "Decide" : "Edit"}</EditRecord> : null}
      {kind.delete ? (
        <Button variant="danger" onClick={() => ask({ title: `Delete this ${kind.one}?`, note: `"${row.title}" is deleted for good. This cannot be undone.`, word: "DELETE", button: "Delete", run: ({ confirm }) => act.mutate({ action: "delete", confirm }) })}>Delete</Button>
      ) : null}
      </div>
      {question}
    </div>
  );
}

function Rows({ kind }: { kind: Kind }) {
  const [q] = useParam("q");
  const [trip] = useParam("trip");
  const [page] = useParam("page", "1");
  const query = useAdmin<Page<Row>>(`records/${kind.key}/`, { q, trip, page });
  return <List of={query} empty={`No ${kind.label.toLowerCase()} here`} row={(row) => <RecordItem kind={kind} row={row} />} />;
}

export function RecordsPage() {
  const [name, setName] = useParam("kind", "trips");
  const [trip, setTrip] = useParam("trip");
  const kinds = useKinds();
  return (
    <Ready of={kinds}>
      {({ kinds: all }) => {
        const kind = all.find(({ key }) => key === name) ?? all[0];
        const inTrip = trip && kind.fields.some((field) => field.type === "trip");
        return (
          <>
            <Head title="Add and edit" note="Private messages, health details, phone numbers and birth dates are never shown here.">
              {kind.create ? <NewRecord key={kind.key} kind={kind.key} start={inTrip ? { trek: Number(trip) } : undefined}>{`New ${kind.one}`}</NewRecord> : null}
            </Head>
            <div className="mb-3 flex flex-wrap items-center gap-3">
              <Select aria-label="Kind of record" value={kind.key} onChange={(event) => setName(event.target.value)}>
                {all.map((one) => <option key={one.key} value={one.key}>{one.label} ({count(one.count)})</option>)}
              </Select>
              <SearchBox key={kind.key} placeholder="Words or number" />
              {trip ? <Button onClick={() => setTrip("")}>Trip #{trip} only: show all</Button> : null}
            </div>
            {kind.note ? <p className="mb-4 text-sm text-ink-2">{kind.note}</p> : null}
            <Rows key={kind.key} kind={kind} />
          </>
        );
      }}
    </Ready>
  );
}
