/** The panel's numbers: overview, growth, visitors, the trace and searches. */

import { useState } from "react";
import { Link } from "react-router-dom";

import type { Page } from "../api/client";
import { Badge, Button, Input } from "../components/ui";
import { formatDate, formatDateTime } from "../lib/format";
import { everyRow, saveCsv, useAction, useAdmin } from "./client";
import {
  ago, Bars, Choice, Columns, count, DaysChoice, ExportButton, Head, List, ms, Panel, Ready, SearchBox, Tile, Tiles,
  useAsk, useParam,
} from "./parts";

interface Named { name: string; count: number }
interface Pair { now: number; before: number }
interface Funnel { visited: number; looked: number; opened: number; joined: number; form: number; account: number }
interface Switches { signups: boolean; trips: boolean; joins: boolean; message: string }

interface Overview {
  days: number;
  online: number;
  load_ms: number | null;
  numbers: Record<"visitors" | "views" | "searches" | "signups" | "trips" | "requests" | "joins", Pair>;
  series: { at: string; visitors: number; views: number }[];
  attention: { feedback: number; failed_notifications: number; old_requests: number };
  totals: { users: number; disabled: number; trips: number; listed: number; open: number; reviews: number; rating: number | null };
  funnel: Funnel;
  funnel_by_device: Record<string, Funnel>;
  pages: Named[]; sources: Named[]; devices: Named[]; browsers: Named[]; systems: Named[];
  trips: (Named & { id: number })[];
  switches: Switches;
}

const slot = (at: string, hourly: boolean) =>
  hourly ? new Date(at).toLocaleTimeString("en-IN", { hour: "numeric", timeZone: "Asia/Kolkata" }) : formatDate(at);

function FunnelPanel({ title, steps }: { title: string; steps: [string, number][] }) {
  const first = steps[0][1];
  return (
    <Panel title={title} note="Different visitors who got at least this far on one day">
      <ol className="flex flex-col gap-3">
        {steps.map(([name, value]) => (
          <li key={name}>
            <div className="flex justify-between gap-3 text-sm">
              <span className="text-ink-2">{name}</span>
              <span className="tabular font-semibold text-ink">{count(value)}{first ? ` (${Math.round((100 * value) / first)}%)` : ""}</span>
            </div>
            <div className="mt-1 h-2 rounded-full bg-glass-3"><div className="h-full rounded-full bg-accent" style={{ width: first ? `${(100 * value) / first}%` : 0 }} /></div>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

function PausePanel({ state }: { state: Switches }) {
  const [form, setForm] = useState(state);
  const save = useAction("overview/");
  const boxes: ["signups" | "trips" | "joins", string][] = [["signups", "New accounts"], ["trips", "New trips"], ["joins", "Joining trips"]];
  return (
    <Panel title="Pause parts of the site" note="People see your message on every page. Admin accounts are not affected.">
      <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); save.mutate({ action: "pause", ...form }); }}>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          {boxes.map(([key, label]) => (
            <label key={key} className="flex min-h-11 items-center gap-2.5 text-sm font-semibold text-ink">
              <input type="checkbox" checked={form[key]} onChange={(event) => setForm({ ...form, [key]: event.target.checked })} /> {label}
            </label>
          ))}
        </div>
        <Input label="Message (optional)" maxLength={300} placeholder="Back at 6 pm" value={form.message} onChange={(event) => setForm({ ...form, message: event.target.value })} />
        <Button type="submit" variant="primary" busy={save.isPending} className="self-start">Save</Button>
      </form>
    </Panel>
  );
}

export function OverviewPage() {
  const [days] = useParam("days", "7");
  const query = useAdmin<Overview>("overview/", { days }, 60_000);
  return (
    <>
      <Head title="Overview" note="Compared with the same length of time before."><DaysChoice /></Head>
      <Ready of={query}>
        {(data) => {
          const { numbers, attention, totals, funnel } = data;
          const hourly = data.days === 1;
          const waiting: [number, string, string][] = [
            [attention.feedback, "new feedback", "/admin/feedback?state=new"],
            [attention.failed_notifications, "notifications failed today", "/admin/jobs"],
            [attention.old_requests, "join requests older than 3 days", "/admin/trips"],
          ];
          const devices = Object.entries(data.funnel_by_device);
          return (
            <div className="flex flex-col gap-4">
              {waiting.some(([number]) => number) ? (
                <Panel title="Needs attention">
                  <ul className="flex flex-wrap gap-2">
                    {waiting.filter(([number]) => number).map(([number, text, to]) => (
                      <li key={to}><Link to={to} className="press inline-flex min-h-11 items-center gap-2 rounded-2xl bg-glass-2 px-4 text-sm text-ink"><b className="text-accent">{number}</b> {text}</Link></li>
                    ))}
                  </ul>
                </Panel>
              ) : null}
              <Tiles>
                <Tile label="Online now" value={data.online} note="Seen in the last 5 minutes" />
                <Tile label="Visitors" value={numbers.visitors.now} before={numbers.visitors.before} />
                <Tile label="Page views" value={numbers.views.now} before={numbers.views.before} />
                <Tile label="Searches" value={numbers.searches.now} before={numbers.searches.before} />
                <Tile label="New accounts" value={numbers.signups.now} before={numbers.signups.before} />
                <Tile label="New trips" value={numbers.trips.now} before={numbers.trips.before} />
                <Tile label="Join requests" value={numbers.requests.now} before={numbers.requests.before} />
                <Tile label="People who joined trips" value={numbers.joins.now} before={numbers.joins.before} />
              </Tiles>
              <div className="grid gap-4 lg:grid-cols-2">
                <Columns title="Visitors" points={data.series.map((row) => ({ label: slot(row.at, hourly), value: row.visitors }))} />
                <Columns title="Page views" points={data.series.map((row) => ({ label: slot(row.at, hourly), value: row.views }))} />
                <FunnelPanel title="From visit to trip" steps={[["Visited", funnel.visited], ["Looked at trips", funnel.looked], ["Opened a trip", funnel.opened], ["Joined or asked to", funnel.joined]]} />
                <FunnelPanel title="From visit to account" steps={[["Visited", funnel.visited], ["Opened the sign-up page", funnel.form], ["Created an account", funnel.account]]} />
              </div>
              <Panel title="By device">
                <div className="overflow-x-auto">
                  <table className="w-full min-w-md text-sm">
                    <thead><tr className="text-left text-muted"><th className="py-1.5 font-semibold">Device</th>{["Visited", "Looked", "Opened a trip", "Joined", "Accounts"].map((name) => <th key={name} className="py-1.5 text-right font-semibold">{name}</th>)}</tr></thead>
                    <tbody>{devices.map(([name, row]) => (
                      <tr key={name} className="border-t border-line text-ink"><td className="py-2">{name}</td>{[row.visited, row.looked, row.opened, row.joined, row.account].map((value, index) => <td key={index} className="tabular py-2 text-right">{count(value)}</td>)}</tr>
                    ))}</tbody>
                  </table>
                </div>
              </Panel>
              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                <Bars title="Pages" rows={data.pages} />
                <Bars title="Most opened trips" rows={data.trips.map((row) => ({ key: String(row.id), count: row.count, name: <Link to={`/admin/trips/${row.id}`} className="hover:text-accent">{row.name}</Link> }))} />
                <Bars title="Where visits come from" rows={data.sources} />
                <Bars title="Devices" rows={data.devices} />
                <Bars title="Browsers" rows={data.browsers} />
                <Bars title="Systems" rows={data.systems} />
              </div>
              <Tiles>
                <Tile label="All accounts" value={totals.users} note={`${count(totals.disabled)} disabled`} />
                <Tile label="All trips" value={totals.trips} note={`${count(totals.listed)} listed, ${count(totals.open)} open`} />
                <Tile label="Reviews" value={totals.reviews} note={totals.rating ? `${totals.rating} stars on average` : "No rating yet"} />
                <Tile label="Page load" value={data.load_ms ? ms(data.load_ms) : "No data"} note="First page, average" />
              </Tiles>
              <PausePanel state={data.switches} />
            </div>
          );
        }}
      </Ready>
    </>
  );
}

/* --------------------------------- Growth --------------------------------- */

const MEASURES: [string, string][] = [
  ["signup", "New accounts"], ["account_deleted", "Deleted accounts"], ["login", "Sign-ins"],
  ["trip_created", "New trips"], ["trip_deleted", "Deleted trips"], ["requested", "Join requests"],
  ["joined", "Joined a trip"], ["left", "Left a trip"], ["removed", "Removed from a trip"],
  ["reviews", "Reviews"], ["questions", "Questions"], ["announcements", "Announcements"], ["photos", "Photos and videos"],
  ["polls", "Polls"], ["expenses", "Expenses"], ["trip_messages", "Trip messages"], ["private_messages", "Private messages"],
  ["connections", "Connection requests"], ["feedback", "Feedback"],
];

interface Growth {
  by: string;
  rows: ({ at: string } & Record<string, number | string>)[];
  totals: Record<string, number>;
  active: { day: number; week: number; month: number };
  mix: {
    people: Record<"all" | "verified" | "photo" | "hosted" | "joined" | "push", number>;
    genders: Named[]; home_states: Named[]; trip_kinds: Named[]; trip_status: Named[]; trip_states: Named[];
  };
}

const words = (text: string) => text.charAt(0) + text.slice(1).toLowerCase().replace(/_/g, " ");

export function GrowthPage() {
  const [by] = useParam("by", "day");
  const [measure, setMeasure] = useParam("show", "signup");
  const query = useAdmin<Growth>("growth/", { by });
  const label = (at: string) =>
    by === "month" ? new Date(at).toLocaleDateString("en-IN", { month: "short", year: "numeric" }) : by === "week" ? `Week of ${formatDate(at)}` : formatDate(at);
  return (
    <>
      <Head title="Growth" note="Sign-ins, removals and deletions are counted since this panel went live.">
        <Choice name="by" label="Step" options={[["day", "Daily"], ["week", "Weekly"], ["month", "Monthly"]]} />
        <ExportButton onClick={() => query.data && saveCsv(`growth-${by}`, ["Start", ...MEASURES.map(([, name]) => name)], query.data.rows.map((row) => [row.at, ...MEASURES.map(([key]) => row[key])]))} />
      </Head>
      <Ready of={query}>
        {(data) => {
          const { people } = data.mix;
          return (
            <div className="flex flex-col gap-4">
              <Tiles>
                <Tile label="Active today" value={data.active.day} note="Signed-in people, last 24 hours" />
                <Tile label="Active this week" value={data.active.week} note="Last 7 days" />
                <Tile label="Active this month" value={data.active.month} note="Last 30 days" />
                <Tile label="Accounts gained" value={data.totals.signup - data.totals.account_deleted} note="Created minus deleted" />
              </Tiles>
              <Columns title={MEASURES.find(([key]) => key === measure)?.[1] ?? "New accounts"} points={data.rows.map((row) => ({ label: label(row.at), value: Number(row[measure] ?? 0) }))} />
              <Panel title="Everything counted" note={`Pick a row to see it over time. Totals for the last ${data.rows.length} ${by}s.`}>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead><tr className="text-left text-muted"><th className="py-1.5 font-semibold">What</th><th className="py-1.5 text-right font-semibold">{by === "day" ? "Today" : `This ${by}`}</th><th className="py-1.5 text-right font-semibold">{by === "day" ? "Yesterday" : `Last ${by}`}</th><th className="py-1.5 text-right font-semibold">Total</th></tr></thead>
                    <tbody>{MEASURES.map(([key, name]) => (
                      <tr key={key} className="border-t border-line">
                        <td><button type="button" aria-pressed={measure === key} onClick={() => setMeasure(key)} className={`min-h-10 w-full text-left hover:text-accent ${measure === key ? "font-bold text-accent" : "text-ink"}`}>{name}</button></td>
                        {[data.rows.at(-1)?.[key], data.rows.at(-2)?.[key], data.totals[key]].map((value, index) => <td key={index} className="tabular text-right text-ink">{count(Number(value ?? 0))}</td>)}
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
              </Panel>
              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                <Bars title="Accounts" rows={[
                  { name: "Active accounts", count: people.all }, { name: "Email verified", count: people.verified }, { name: "Hosted a trip", count: people.hosted },
                  { name: "Joined a trip", count: people.joined }, { name: "Profile photo", count: people.photo }, { name: "Notifications on", count: people.push },
                ]} />
                <Bars title="Gender" rows={data.mix.genders.map((row) => ({ ...row, name: words(row.name) }))} />
                <Bars title="Home states" rows={data.mix.home_states} />
                <Bars title="Trip status" rows={data.mix.trip_status.map((row) => ({ ...row, name: words(row.name) }))} />
                <Bars title="Trek or trip" rows={data.mix.trip_kinds.map((row) => ({ ...row, name: words(row.name) }))} />
                <Bars title="Trip states" rows={data.mix.trip_states} />
              </div>
            </div>
          );
        }}
      </Ready>
    </>
  );
}

/* ---------------------------------- Trace --------------------------------- */

interface Trace {
  id: number; kind: string; at: string; by: string;
  user: { id: number; name: string | null } | null;
  trip: { id: number; title: string; exists: boolean } | null;
}

const TRACE: Record<string, [string, "on" | "danger" | "info" | "accent" | "muted" | "warn"]> = {
  SIGNUP: ["Created an account", "on"], LOGIN: ["Signed in", "muted"], ACCOUNT_DELETED: ["Account deleted", "danger"],
  TRIP_CREATED: ["Created a trip", "accent"], TRIP_DELETED: ["Trip deleted", "danger"], REQUESTED: ["Asked to join", "info"],
  JOINED: ["Joined a trip", "on"], LEFT: ["Left a trip", "warn"], REMOVED: ["Removed from a trip", "warn"],
};

const person = (user: Trace["user"]) => (user ? user.name ?? `Deleted account #${user.id}` : "");

export function TraceList({ user }: { user?: number }) {
  const [kind] = useParam("kind");
  const [page] = useParam("page", "1");
  const query = useAdmin<Page<Trace>>("trace/", { kind: user ? "" : kind, user, page });
  return (
    <List of={query} empty="Nothing recorded yet" row={(row) => (
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <Badge tone={TRACE[row.kind]?.[1]}>{TRACE[row.kind]?.[0] ?? row.kind}</Badge>
        <span className="min-w-0 flex-1 basis-40 break-words text-ink">
          {row.user && !user ? (row.user.name ? <Link to={`/admin/users/${row.user.id}`} className="font-semibold hover:text-accent">{row.user.name}</Link> : person(row.user)) : null}
          {row.trip ? <span className="text-ink-2"> {user ? "" : "· "}{row.trip.exists ? <Link to={`/admin/trips/${row.trip.id}`} className="hover:text-accent">{row.trip.title}</Link> : row.trip.title}</span> : null}
          {row.by ? <span className="text-muted"> · by {row.by}</span> : null}
        </span>
        <time className="text-xs text-muted" title={formatDateTime(row.at)}>{ago(row.at)}</time>
      </div>
    )} />
  );
}

export function TracePage() {
  const [kind, setKind] = useParam("kind");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const rows = await everyRow<Trace>("trace/", { kind });
      saveCsv("trace", ["When", "What", "Person", "Person id", "Trip", "Trip id", "By"], rows.map((row) => [row.at, TRACE[row.kind]?.[0], person(row.user), row.user?.id, row.trip?.title, row.trip?.id, row.by]));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Head title="People and trips" note="Who joined, left, signed in or was deleted, newest first. Deleted accounts keep only their number.">
        <ExportButton busy={busy} onClick={() => void save()} />
      </Head>
      <div className="mb-4 flex flex-wrap gap-2">
        {[["", "Everything"], ...Object.entries(TRACE).map(([key, [name]]) => [key, name])].map(([key, name]) => (
          <button key={key} type="button" aria-pressed={kind === key} onClick={() => setKind(key)} className={`press min-h-10 rounded-xl px-3 text-[13px] font-semibold ${kind === key ? "btn-primary" : "bg-glass-2 text-ink-2"}`}>{name}</button>
        ))}
      </div>
      <TraceList />
    </>
  );
}

/* -------------------------------- Visitors -------------------------------- */

interface Visitor {
  visitor: string; first: string; last: string; views: number; searches: number; joined: number; signed_up: number;
  source: string; device: string; browser: string; system: string; user: { id: number; name: string } | null;
}
interface Activity {
  id: number; at: string; kind: string; visitor: string; page: string; term: string; results: number | null; source: string;
  user: { id: number; name: string } | null; trip: { id: number; title: string } | null;
}

const ACTIVITY: Record<string, string> = { VIEW: "Opened", SEARCH: "Searched for", SIGNUP: "Created an account", TRIP: "Created a trip", JOIN: "Joined or asked to join" };

export function ActivityList({ visitor, user }: { visitor?: string; user?: number }) {
  const [page] = useParam("page", "1");
  const query = useAdmin<Page<Activity>>("activity/", { visitor, user, page });
  return (
    <List of={query} empty="No visits recorded" row={(row) => (
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-sm">
        <span className="min-w-0 break-words text-ink-2">
          {ACTIVITY[row.kind]} <b className="text-ink">{row.kind === "SEARCH" ? row.term : row.kind === "VIEW" ? row.page : ""}</b>
          {row.trip ? <> · <Link to={`/admin/trips/${row.trip.id}`} className="text-ink hover:text-accent">{row.trip.title}</Link></> : null}
          {row.kind === "SEARCH" ? ` · ${count(row.results)} results` : ""}{row.source ? ` · from ${row.source}` : ""}
        </span>
        <time className="text-xs text-muted">{formatDateTime(row.at)}</time>
      </div>
    )} />
  );
}

export function VisitorsPage() {
  const [days] = useParam("days", "7");
  const [page] = useParam("page", "1");
  const [visitor, setVisitor] = useParam("visitor");
  const query = useAdmin<Page<Visitor>>("visitors/", { days, page }, 60_000);
  const reset = useAction("visitors/");
  const [ask, question] = useAsk();
  if (visitor) {
    return (
      <>
        <Head title="One visitor's day"><Button onClick={() => setVisitor("")}>Back to visitors</Button></Head>
        <ActivityList visitor={visitor} />
      </>
    );
  }
  return (
    <>
      <Head title="Visitors" note="Signed-out visitors are anonymous and count again each day."><DaysChoice /></Head>
      <List of={query} empty="No visitors in this time" rowKey={(row) => row.visitor} row={(row) => (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div className="min-w-0 flex-1 basis-52">
            <p className="font-semibold text-ink">{row.user ? <Link to={`/admin/users/${row.user.id}`} className="hover:text-accent">{row.user.name}</Link> : `Visitor ${row.visitor.slice(0, 6)}`}</p>
            <p className="text-[13px] text-muted">{[row.device, row.browser, row.system, row.source && `from ${row.source}`].filter(Boolean).join(" · ")}</p>
          </div>
          <p className="text-[13px] text-ink-2">{count(row.views)} pages, {count(row.searches)} searches</p>
          {row.signed_up ? <Badge tone="on">New account</Badge> : null}{row.joined ? <Badge tone="accent">Joined</Badge> : null}
          <span className="text-xs text-muted">{ago(row.last)}</span>
          <Button onClick={() => setVisitor(row.visitor)}>Timeline</Button>
        </div>
      )} />
      <div className="mt-6 flex justify-end">
        <Button variant="ghost" onClick={() => ask({ title: "Delete all visit records?", note: "This deletes every visit and search ever counted. It cannot be undone. Accounts, trips and the trace stay.", button: "Delete records", word: "RESET", run: ({ confirm }) => reset.mutate({ action: "reset", confirm }) })}>Delete all visit records</Button>
      </div>
      {question}
    </>
  );
}

/* -------------------------------- Searches -------------------------------- */

interface Term { term: string; searches: number; people: number; empty: number; results: number; last: string }

export function SearchesPage() {
  const [days] = useParam("days", "7");
  const [page] = useParam("page", "1");
  const [q] = useParam("q");
  const [view] = useParam("view", "searches");
  const params = { days, q, sort: view === "empty" ? "empty" : view, empty: view === "empty" ? 1 : undefined };
  const query = useAdmin<Page<Term> & { numbers: { searches: number; people: number; terms: number; empty: number } }>("searches/", { ...params, page });
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const rows = await everyRow<Term>("searches/", params);
      saveCsv("searches", ["Search", "Times", "People", "Without results", "Average results", "Last"], rows.map((row) => [row.term, row.searches, row.people, row.empty, Math.round(row.results), row.last]));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Head title="Searches" note="What people type in Browse trips. Searches that look like an email or phone number are not stored."><DaysChoice /><ExportButton busy={busy} onClick={() => void save()} /></Head>
      {query.data ? (
        <div className="mb-4"><Tiles>
          <Tile label="Searches" value={query.data.numbers.searches} /><Tile label="People" value={query.data.numbers.people} />
          <Tile label="Different searches" value={query.data.numbers.terms} /><Tile label="Found nothing" value={query.data.numbers.empty} />
        </Tiles></div>
      ) : null}
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <SearchBox placeholder="Find a search" />
        <Choice name="view" label="Order" options={[["searches", "Most searched"], ["empty", "Found nothing"], ["recent", "Latest"]]} />
      </div>
      <List of={query} empty="No searches in this time" rowKey={(row) => row.term} row={(row) => (
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-sm">
          <span className="min-w-0 flex-1 basis-40 font-semibold break-words text-ink">{row.term}</span>
          <span className="text-ink-2">{count(row.searches)} times by {count(row.people)}</span>
          {row.empty ? <Badge tone="warn">{count(row.empty)} found nothing</Badge> : <span className="text-muted">about {Math.round(row.results)} results</span>}
          <time className="text-xs text-muted">{ago(row.last)}</time>
        </div>
      )} />
    </>
  );
}
