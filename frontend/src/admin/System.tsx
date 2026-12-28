/** Health, timings, storage, background jobs and the admin log. */

import type { ReactNode } from "react";

import type { Page } from "../api/client";
import { Badge, Button } from "../components/ui";
import { formatBytes, formatDate, formatDateTime } from "../lib/format";
import { saveCsv, useAction, useAdmin } from "./client";
import { ago, Bars, Columns, count, ExportButton, Facts, Head, List, ms, Panel, Ready, SearchBox, Tile, Tiles, useAsk, useParam } from "./parts";

const State = ({ ok, good = "Working", bad = "Not working" }: { ok: boolean; good?: string; bad?: string }) => <Badge tone={ok ? "on" : "danger"}>{ok ? good : bad}</Badge>;

function length(seconds: number | null | undefined): string {
  if (seconds == null) return "Unknown";
  if (seconds < 90) return `${Math.round(seconds)} s`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} min`;
  if (seconds < 172800) return `${Math.round(seconds / 3600)} h`;
  return `${Math.round(seconds / 86400)} days`;
}

/* --------------------------------- System --------------------------------- */

const TIMED = [["database", "Database"], ["store", "Valkey (Redis)"], ["website", "Website (frontend)"], ["storage", "Photos and files"]] as const;
type Sample = { t: string } & Record<(typeof TIMED)[number][0], number | null>;

interface System {
  version: string; built_at: string | null;
  app: { django: string; python: string; load: number | null; cpus: number; disk_used: number; disk_total: number; memory: { used: number; total: number } | null };
  now: Sample; samples: Sample[];
  database: { ok: boolean; ms: number; bytes?: number; connections?: number; max_connections?: number; version?: string; cache_hit_percent?: number | null; slow_queries?: number; tables?: { name: string; bytes: number; rows: number }[] };
  store: { ok: boolean; warnings: string[]; ms?: number; version?: string; bytes?: number; max_bytes?: number; policy?: string; hits?: number; misses?: number; evicted?: number; expired?: number; clients?: number; per_second?: number; up_seconds?: number; keys?: { groups: { name: string; count: number }[]; complete: boolean } };
  worker: { ok: boolean; seconds_ago: number | null };
  backup: { configured: boolean; ok?: boolean; hours?: number; problem?: string };
  email: boolean; error_mails: boolean; push: boolean; storage: string;
  requests: { day: string; all: number; failed: number; limited: number; ms: number; half: number | null; most: number | null }[];
  routes: { route: string; count: number; ms: number }[];
  errors: { error: string; where: string; origin: string; version: string; time: string; frames: string[] }[];
  sessions: { id: number; name: string; device: string; created_at: string; last_seen: string; current: boolean }[];
}

/** From this browser to the API and back, measured on the panel's own request. */
function browserTime(): number | null {
  const entries = performance.getEntriesByType("resource").filter((entry) => entry.name.includes("/api/v1/admin/me/"));
  const last = entries[entries.length - 1];
  return last ? Math.round(last.duration) : null;
}

function SessionItem({ row }: { row: System["sessions"][number] }) {
  const act = useAction(`sessions/${row.id}/`);
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
      <span className="text-ink-2"><b className="text-ink">{row.name}</b> · {row.device} · last seen {ago(row.last_seen)}</span>
      {row.current ? <Badge tone="on">This browser</Badge> : <Button onClick={() => act.mutate({ action: "end" })}>End</Button>}
    </li>
  );
}

export function SystemPage() {
  const query = useAdmin<System>("system/", {}, 60_000);
  const act = useAction("system/");
  const [ask, question] = useAsk();
  return (
    <>
      <Head title="System" note="Times are measured from the server every five minutes. This page refreshes each minute." />
      <Ready of={query}>
        {(data) => {
          const { database, store, app } = data;
          const asked = (store.hits ?? 0) + (store.misses ?? 0);
          const clock = (at: string) => new Date(at).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
          const today = data.requests[data.requests.length - 1];
          const browser = browserTime();
          return (
            <div className="flex flex-col gap-4">
              {store.warnings.length ? <Panel title="Watch out"><ul className="list-disc pl-5 text-sm text-warn">{store.warnings.map((text) => <li key={text}>{text}</li>)}</ul></Panel> : null}
              <Tiles>
                <Tile label="Your browser to the API" value={browser === null ? "No data" : ms(browser)} note="Latest request" />
                {TIMED.map(([key, name]) => <Tile key={key} label={name} value={ms(data.now[key])} note="Answer time now" />)}
                <Tile label="API today" value={today?.all ? ms(today.ms) : "No data"} note={today?.most ? `95 of 100 within ${ms(today.most)}` : undefined} />
                <Tile label="Requests today" value={today?.all ?? 0} note={`${count(today?.failed)} failed, ${count(today?.limited)} over a limit`} />
                <Tile label="Version" value={data.version} note={data.built_at ? `Built ${formatDateTime(data.built_at)}` : undefined} />
              </Tiles>
              <div className="grid gap-4 lg:grid-cols-2">
                {TIMED.map(([key, name]) => <Columns key={key} title={`${name}: answer time`} note="Last 24 hours" format={(value) => ms(value)} points={data.samples.map((row) => ({ label: clock(row.t), value: row[key] }))} />)}
                <Columns title="API requests per day" points={data.requests.map((row) => ({ label: formatDate(row.day), value: row.all }))} />
                <Columns title="API answer time per day" note="Average" format={(value) => ms(value)} points={data.requests.map((row) => ({ label: formatDate(row.day), value: row.ms }))} />
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <Panel title="Database" action={<State ok={database.ok} />}>
                  <Facts rows={[["Postgres", database.version ?? "Unknown"], ["Size", formatBytes(database.bytes ?? 0)], ["Connections", `${count(database.connections)} of ${count(database.max_connections)}`], ["Read from memory", database.cache_hit_percent == null ? "Unknown" : `${database.cache_hit_percent}%`], ["Queries over 5 s now", count(database.slow_queries)]]} />
                </Panel>
                <Panel title="Valkey (Redis)" action={<State ok={store.ok} />} note="The store may be shared with other sites; memory, hits and evictions count all of them.">
                  <Facts rows={[["Version", store.version ?? "Unknown"], ["Memory", `${formatBytes(store.bytes ?? 0)}${store.max_bytes ? ` of ${formatBytes(store.max_bytes)}` : ""}`], ["Found in the store", asked ? `${Math.round((100 * (store.hits ?? 0)) / asked)}% of ${count(asked)}` : "No data"], ["Dropped when full", count(store.evicted)], ["Expired", count(store.expired)], ["Connections", count(store.clients)], ["Commands per second", count(store.per_second)], ["Running for", length(store.up_seconds)]]} />
                </Panel>
                <Panel title="Server and app">
                  <Facts rows={[["Django", app.django], ["Python", app.python], ["Load", app.load === null ? "Unknown" : `${app.load} on ${app.cpus} CPUs`], ["Memory", app.memory ? `${formatBytes(app.memory.used)} of ${formatBytes(app.memory.total)}` : "Unknown"], ["Disk", `${formatBytes(app.disk_used)} of ${formatBytes(app.disk_total)}`], ["File storage", data.storage]]} />
                </Panel>
                <Panel title="Services">
                  <Facts rows={[
                    ["Background worker", <State key="w" ok={data.worker.ok} good={`Seen ${length(data.worker.seconds_ago)} ago`} />],
                    ["Backup", data.backup.configured ? (data.backup.ok ? <State key="b" ok good={`${data.backup.hours} h old`} /> : <State key="b" ok={false} bad={data.backup.problem ?? "Problem"} />) : "Not set up here"],
                    ["Email", <State key="e" ok={data.email} good="On" bad="Off" />], ["Error emails", <State key="m" ok={data.error_mails} good="On" bad="Off" />], ["Notifications", <State key="p" ok={data.push} good="On" bad="Off" />],
                  ]} />
                </Panel>
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <Bars title="Slowest API routes today" note="Average time, with the number of requests" format={(value) => ms(value)} rows={data.routes.map((row) => ({ key: row.route, count: row.ms, name: <span className="font-mono text-xs">{row.route.replace("api/v1/", "")} ({count(row.count)})</span> }))} />
                <Bars title="Largest tables" note="Size, with the number of rows" format={formatBytes} rows={(database.tables ?? []).map((row) => ({ key: row.name, count: row.bytes, name: `${row.name} (${count(row.rows)})` }))} />
                <Bars title="Keys in the store" note={store.keys?.complete === false ? "First 20,000 keys" : undefined} rows={store.keys?.groups ?? []} />
                <Panel title="Admin sessions"><ul className="divide-y divide-line">{data.sessions.map((row) => <SessionItem key={row.id} row={row} />)}</ul></Panel>
              </div>
              <Panel title="Latest errors" note="Where the code failed. Messages and personal data are never kept." action={data.errors.length ? <Button onClick={() => act.mutate({ action: "clear_errors" })}>Clear</Button> : undefined}>
                {data.errors.length ? data.errors.map((row, index) => (
                  <details key={index} className="border-t border-line py-2 text-sm"><summary className="min-h-8 break-words text-ink"><b>{row.error}</b> <span className="text-muted">{row.where} · {ago(row.time)} · {row.version}</span></summary><pre className="mt-2 overflow-x-auto text-xs text-ink-2">{row.frames.join("\n")}</pre></details>
                )) : <p className="text-sm text-muted">No errors.</p>}
              </Panel>
              <Panel title="Actions">
                <div className="flex flex-wrap gap-2">
                  <Button onClick={() => act.mutate({ action: "check" })}>Check the site now</Button>
                  <Button onClick={() => act.mutate({ action: "test_notification" })}>Send me a test notification</Button>
                  <Button onClick={() => ask({ title: "Back up now?", note: "Runs the nightly backup now. The oldest one is removed when there are more than allowed.", button: "Back up", run: () => act.mutate({ action: "backup" }) })}>Back up now</Button>
                  <Button onClick={() => ask({ title: "Clean up now?", note: "Runs the nightly clean-up now: expired sessions, old logs and visits past their keeping time.", button: "Clean up", run: () => act.mutate({ action: "cleanup" }) })}>Clean up now</Button>
                  <Button variant="danger" onClick={() => ask({ title: "Sign everyone out?", note: "Every person has to sign in again on every device. Other admin sessions end too.", button: "Sign everyone out", word: "SIGN OUT", run: ({ confirm }) => act.mutate({ action: "sign_out_everyone", confirm }) })}>Sign everyone out</Button>
                </div>
              </Panel>
              {question}
            </div>
          );
        }}
      </Ready>
    </>
  );
}

/* --------------------------------- Storage -------------------------------- */

interface Sized { name: string; files: number; bytes: number }
interface Storage {
  place: string; cdn: boolean; measured_at: string | null; files: number; bytes: number;
  detail: { folders: Sized[]; kinds: Sized[]; largest: { name: string; bytes: number }[]; unused: { files: number; bytes: number }; backups: { bytes: number; files: { at: string; bytes: number }[] } | null } | null;
  history: { day: string; files: number; bytes: number }[];
}

export function StoragePage() {
  const query = useAdmin<Storage>("storage/");
  const act = useAction("storage/");
  return (
    <>
      <Head title="Storage" note={query.data ? `${query.data.place}${query.data.cdn ? ", served through CloudFront" : ""}. Measured every night${query.data.measured_at ? `, last on ${formatDateTime(query.data.measured_at)}` : ""}.` : undefined}>
        <Button variant="primary" busy={act.isPending} onClick={() => act.mutate({ action: "measure" })}>Measure now</Button>
      </Head>
      <Ready of={query}>
        {({ detail, files, bytes, history }) => detail ? (
          <div className="flex flex-col gap-4">
            <Tiles>
              <Tile label="Used" value={formatBytes(bytes)} note={`${count(files)} files`} />
              <Tile label="Average file" value={formatBytes(files ? Math.round(bytes / files) : 0)} />
              <Tile label="Unused uploads" value={formatBytes(detail.unused.bytes)} note={`${count(detail.unused.files)} files nothing points to`} />
              <Tile label="Backups" value={detail.backups ? formatBytes(detail.backups.bytes) : "None here"} note={detail.backups ? `${detail.backups.files.length} kept` : undefined} />
            </Tiles>
            <div className="grid gap-4 lg:grid-cols-2">
              <Columns title="Size over time" format={formatBytes} points={history.map((row) => ({ label: formatDate(row.day), value: row.bytes }))} />
              <Columns title="Files over time" points={history.map((row) => ({ label: formatDate(row.day), value: row.files }))} />
              <Bars title="By folder" format={formatBytes} rows={detail.folders.map((row) => ({ name: `${row.name} (${count(row.files)})`, count: row.bytes }))} />
              <Bars title="By file type" format={formatBytes} rows={detail.kinds.map((row) => ({ name: `${row.name} (${count(row.files)})`, count: row.bytes }))} />
              <Bars title="Largest uploads" format={formatBytes} rows={detail.largest.map((row) => ({ name: row.name, count: row.bytes }))} />
              {detail.backups ? <Bars title="Backups" format={formatBytes} rows={detail.backups.files.map((row) => ({ name: formatDateTime(row.at), count: row.bytes }))} /> : null}
            </div>
          </div>
        ) : <Panel title="Not measured yet"><p className="text-sm text-ink-2">Press Measure now to count the files.</p></Panel>}
      </Ready>
    </>
  );
}

/* ---------------------------------- Jobs ---------------------------------- */

interface Job { id: string; name?: string; queue?: string; [key: string]: unknown }
interface Jobs {
  ok: boolean; paused: boolean; errors: string[]; executing_count: number; pending_count: number; scheduled_count: number;
  executing: Job[]; pending: Job[]; scheduled: Job[];
  notifications: { sent: number; failed: number; pending: number; skipped: number; sent_24h: number; success_rate: number | null; avg_latency_s: number | null };
  ledger: { pk: number; user: string; event: string; title: string; status: string; attempts: number; delivered: number; last_error: string; created_at: string; sent_at: string | null }[];
}
const SENT_TONE: Record<string, "on" | "danger" | "warn" | "muted"> = { SENT: "on", FAILED: "danger", PENDING: "warn" };

export function JobsPage() {
  const query = useAdmin<Jobs>("jobs/", {}, 15_000);
  const act = useAction("jobs/");
  const [ask, question] = useAsk();
  return (
    <>
      <Head title="Background jobs" note="Notifications, emails, backups and clean-ups. Refreshes every 15 seconds." />
      <Ready of={query}>
        {(data) => {
          const jobs = [...data.executing.map((job) => ({ ...job, state: "Running" })), ...data.pending.map((job) => ({ ...job, state: "Waiting" })), ...data.scheduled.map((job) => ({ ...job, state: "Scheduled" }))];
          return (
            <div className="flex flex-col gap-4">
              {data.paused ? <p role="status" className="surface rounded-3xl p-4 text-sm font-semibold text-warn">The queue is paused. New jobs wait until you resume it.</p> : null}
              {data.errors.length ? <p role="alert" className="surface rounded-3xl p-4 text-sm text-danger">The queue does not answer.</p> : null}
              <Tiles>
                <Tile label="Running" value={data.executing_count} /><Tile label="Waiting" value={data.pending_count} /><Tile label="Scheduled" value={data.scheduled_count} />
                <Tile label="Sent today" value={data.notifications.sent_24h} note="Notifications, 24 hours" /><Tile label="Sent in all" value={data.notifications.sent} />
                <Tile label="Failed" value={data.notifications.failed} note={data.notifications.success_rate === null ? undefined : `${data.notifications.success_rate}% delivered`} /><Tile label="Skipped" value={data.notifications.skipped} note="No browser to send to" />
                <Tile label="Time to send" value={data.notifications.avg_latency_s === null ? "No data" : `${data.notifications.avg_latency_s} s`} note="Average" />
              </Tiles>
              <Panel title="Queue" action={
                <div className="flex flex-wrap gap-2">
                  {data.paused ? <Button variant="primary" onClick={() => act.mutate({ action: "resume" })}>Resume</Button> : <Button onClick={() => ask({ title: "Pause the queue?", note: "Notifications and emails wait until you resume.", button: "Pause", run: () => act.mutate({ action: "pause" }) })}>Pause</Button>}
                  <Button onClick={() => act.mutate({ action: "run_sweep" })}>Retry stuck</Button>
                  <Button variant="danger" onClick={() => ask({ title: "Empty the queue?", note: "Waiting emails are lost. Notifications are queued again within five minutes.", button: "Empty queue", word: "EMPTY", run: () => act.mutate({ action: "flush_queue" }) })}>Empty</Button>
                </div>
              }>
                {jobs.length ? <ul className="divide-y divide-line">{jobs.map((job) => (
                  <li key={`${job.state}${job.id}`} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"><span className="min-w-0 break-all text-ink">{job.name ?? job.id}</span><span className="flex items-center gap-2"><Badge>{job.state}</Badge><Button onClick={() => act.mutate({ action: "cancel_job", task_id: job.id })}>Cancel</Button></span></li>
                ))}</ul> : <p className="text-sm text-muted">Nothing is waiting.</p>}
              </Panel>
              <Panel title="Latest notifications" note="The text stays private.">
                {data.ledger.length ? <ul className="divide-y divide-line">{data.ledger.map((row) => (
                  <li key={row.pk} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
                    <Badge tone={SENT_TONE[row.status]}>{row.status.toLowerCase()}</Badge>
                    <span className="min-w-0 flex-1 basis-40 break-words text-ink">{row.user}<span className="text-muted"> · {row.event.replace(/_/g, " ")} · {row.attempts} tries{row.last_error ? ` · ${row.last_error}` : ""}</span></span>
                    <time className="text-xs text-muted">{ago(row.created_at)}</time>
                    {row.status === "FAILED" ? <Button onClick={() => act.mutate({ action: "requeue_notification", pk: row.pk })}>Retry</Button> : row.status === "PENDING" ? <Button onClick={() => act.mutate({ action: "cancel_notification", pk: row.pk })}>Cancel</Button> : null}
                  </li>
                ))}</ul> : <p className="text-sm text-muted">No notifications yet.</p>}
              </Panel>
              {question}
            </div>
          );
        }}
      </Ready>
    </>
  );
}

/* ----------------------------------- Log ---------------------------------- */

export interface LogRow { id: number; at: string; by: string; action: string; kind: string; object_id: number | null; detail: string }

const LogLine = ({ row }: { row: LogRow }): ReactNode => (
  <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 text-sm">
    <span className="min-w-0 break-words text-ink-2"><b className="text-ink">{row.action}</b>{row.object_id ? ` · ${row.kind} #${row.object_id}` : ""}{row.detail ? ` · ${row.detail}` : ""}</span>
    <span className="text-xs text-muted">{row.by} · {formatDateTime(row.at)}</span>
  </div>
);
export const LogRows = ({ rows }: { rows: LogRow[] }) => <ul className="flex flex-col gap-2">{rows.map((row) => <li key={row.id}><LogLine row={row} /></li>)}</ul>;

export function LogPage() {
  const [q] = useParam("q");
  const [page] = useParam("page", "1");
  const query = useAdmin<Page<LogRow>>("log/", { q, page });
  return (
    <>
      <Head title="Admin log" note="Every sign-in and change made in this panel, kept for two years.">
        <ExportButton onClick={() => query.data && saveCsv("admin-log", ["When", "Who", "Action", "Kind", "Number", "Detail"], query.data.items.map((row) => [row.at, row.by, row.action, row.kind, row.object_id, row.detail]))} />
      </Head>
      <div className="mb-4"><SearchBox placeholder="Find a change" /></div>
      <List of={query} empty="Nothing here yet" row={(row) => <LogLine row={row} />} />
    </>
  );
}
