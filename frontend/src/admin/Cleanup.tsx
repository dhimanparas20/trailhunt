/** Everything that frees space: files, old rows, and the Valkey store. */

import { useState, type ReactNode } from "react";

import { Button, Dialog, Select } from "../components/ui";
import { formatBytes, formatDateTime } from "../lib/format";
import { useAction, useAdmin } from "./client";
import { ago, count, Head, Panel, Ready, useAsk } from "./parts";

interface Older { days: number; count: number }
export interface CleanupState {
  older: Record<"requests" | "visits" | "notifications", Older[]>;
  bytes: Record<"requests" | "visits" | "notifications", number | null>;
  files: { files: number; bytes: number; at: string } | null;
  thumbnails: number; expired: number;
  tables: { dead: number; bytes: number; at: string | null };
  store: { ok: boolean; limits: number; saved: number; held: number | null };
  done: { id: number; at: string; by: string; name: string; detail: string }[];
}

const size = (bytes: number | null) => (bytes == null ? "" : ` The table uses ${formatBytes(bytes)}.`);

function Item({ title, text, children }: { title: string; text: ReactNode; children: ReactNode }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 py-3">
      <div className="min-w-0 flex-1 basis-56"><h3 className="text-sm font-bold text-ink">{title}</h3><p className="text-[13px] text-ink-2">{text}</p></div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </li>
  );
}

const Group = ({ title, note, children }: { title: string; note?: string; children: ReactNode }) => <Panel title={title} note={note}><ul className="divide-y divide-line">{children}</ul></Panel>;

function UnusedFiles({ onClose }: { onClose: () => void }) {
  const query = useAdmin<{ files: number; bytes: number; items: { name: string; bytes: number; at: string; url: string }[] }>("cleanup/files/");
  return (
    <Dialog title="Unused uploads" onClose={onClose} className="max-w-lg">
      <Ready of={query}>
        {({ files, bytes, items }) => files ? (
          <>
            <p className="mb-3 text-sm text-ink-2">{count(files)} files, {formatBytes(bytes)}. Nothing on the site points to them.{items.length < files ? ` The first ${count(items.length)} are listed.` : ""}</p>
            <ul className="max-h-[50dvh] divide-y divide-line overflow-y-auto">
              {items.map((file) => (
                <li key={file.name} className="flex justify-between gap-3 py-2 text-sm"><a href={file.url} target="_blank" rel="noreferrer" className="min-w-0 truncate text-accent">{file.name}</a><span className="shrink-0 text-muted">{formatBytes(file.bytes)}, {ago(file.at)}</span></li>
              ))}
            </ul>
          </>
        ) : <p className="text-sm text-ink-2">There are no unused uploads.</p>}
      </Ready>
    </Dialog>
  );
}

export function CleanupPage() {
  const query = useAdmin<CleanupState>("cleanup/");
  const act = useAction("cleanup/");
  const nightly = useAction("system/");
  const [ask, question] = useAsk();
  const [look, setLook] = useState(false);
  const [keep, setKeep] = useState<Record<string, number>>({});
  const busy = act.isPending;
  const clean = (task: string, days?: number, confirm?: string) => act.mutate({ action: "clean", task, days, confirm });

  const old = (state: CleanupState, task: keyof CleanupState["older"], title: string, about: string) => {
    const choices = state.older[task];
    const days = keep[task] ?? choices[0].days;
    const rows = choices.find((choice) => choice.days === days)?.count ?? 0;
    return (
      <Item title={title} text={`${about}${size(state.bytes[task])}`}>
        <Select aria-label={`${title}: how much to keep`} value={days} onChange={(event) => setKeep({ ...keep, [task]: Number(event.target.value) })}>
          {choices.map((choice) => <option key={choice.days} value={choice.days}>Keep {choice.days} {choice.days === 1 ? "day" : "days"}</option>)}
        </Select>
        <Button variant="danger" disabled={!rows || busy} onClick={() => ask({
          title: `Delete ${count(rows)} rows?`, word: "DELETE", button: "Delete", note: `${title} older than ${days} ${days === 1 ? "day" : "days"} go for good. This cannot be undone.`,
          run: ({ confirm }) => clean(task, days, confirm),
        })}>{rows ? `Delete ${count(rows)}` : "Nothing to delete"}</Button>
      </Item>
    );
  };

  return (
    <>
      <Head title="Clean-up" note="Free space in files, the database and the memory store. Accounts, trips and queued jobs are never touched here.">
        <Button variant="primary" busy={nightly.isPending} onClick={() => ask({ title: "Run the nightly clean-up now?", note: "Deletes expired sessions, and old logs and visits past their keeping time. It does this every night anyway.", button: "Run", run: () => nightly.mutate({ action: "cleanup" }) })}>Run nightly clean-up</Button>
      </Head>
      <Ready of={query}>
        {(state) => (
          <div className="flex flex-col gap-4">
            <Group title="Files">
              <Item title="Unused uploads" text={state.files ? `${count(state.files.files)} files, ${formatBytes(state.files.bytes)}, that nothing points to. Counted ${ago(state.files.at)}.` : "Not measured yet. Press Measure now on the Storage page."}>
                <Button onClick={() => setLook(true)}>Look at them</Button>
                <Button variant="danger" disabled={busy || !state.files?.files} onClick={() => ask({ title: "Delete unused uploads?", word: "DELETE", button: "Delete files", note: "Files from the last day are kept, and up to 300 go at a time. Deleted files cannot be restored.", run: ({ confirm }) => clean("files", undefined, confirm) })}>Delete</Button>
              </Item>
              <Item title="Missing thumbnails" text={state.thumbnails ? `${count(state.thumbnails)} trip photos have no small version, so cards load the big one.` : "Every trip photo has a small version."}>
                <Button disabled={busy || !state.thumbnails} onClick={() => clean("thumbnails")}>Make them</Button>
              </Item>
            </Group>
            <Group title="Database" note="Old rows are also deleted every night once they pass their keeping time.">
              {old(state, "requests", "Request log", "One row for each API call.")}
              {old(state, "visits", "Visits", "Page views and searches. The Visitors page and long-term charts lose what you delete.")}
              {old(state, "notifications", "Notifications", "People lose these from their own list too. Unsent ones stay.")}
              <Item title="Expired sessions" text={state.expired ? `${count(state.expired)} old sign-ins that no longer work.` : "No expired sign-ins."}>
                <Button disabled={busy || !state.expired} onClick={() => clean("expired")}>Delete</Button>
              </Item>
              <Item title="Optimise" text={`Reuses the space of ${count(state.tables.dead)} deleted rows and refreshes the query statistics. The database is ${formatBytes(state.tables.bytes)}.${state.tables.at ? ` Last done ${ago(state.tables.at)}.` : ""}`}>
                <Button disabled={busy} onClick={() => clean("optimise")}>Optimise</Button>
              </Item>
            </Group>
            <Group title="Memory and cache" note={state.store.ok ? "Valkey (Redis). It is never emptied, because background jobs wait in it." : "Valkey (Redis) does not answer right now."}>
              <Item title="Rate limits" text={`${count(state.store.limits)} counters. Clearing them lets blocked people try again at once, also after too many wrong passwords.`}>
                <Button disabled={busy || !state.store.limits} onClick={() => ask({ title: "Clear all rate limits?", note: "Anyone slowed down for too many tries, including password guessing, can start again at once.", button: "Clear", run: () => clean("limits") })}>Clear</Button>
              </Item>
              <Item title="Saved answers" text={`${count(state.store.saved)} saved, from GitHub and the backup check. They are fetched again when needed.`}>
                <Button disabled={busy || !state.store.saved} onClick={() => clean("saved")}>Clear</Button>
              </Item>
              <Item title="Unused memory" text={state.store.held == null ? "Gives memory the store no longer needs back to the server." : `The store holds ${formatBytes(state.store.held)} it is not using.`}>
                <Button disabled={busy || !state.store.ok} onClick={() => clean("memory")}>Give back</Button>
              </Item>
            </Group>
            {state.done.length ? (
              <Panel title="Last clean-ups">
                <ul className="divide-y divide-line text-sm">{state.done.map((row) => (
                  <li key={row.id} className="flex flex-wrap justify-between gap-x-4 py-2"><span className="min-w-0 text-ink">{row.name}{row.detail ? <span className="text-ink-2">: {row.detail}</span> : null}</span><span className="text-muted" title={formatDateTime(row.at)}>{row.by}, {ago(row.at)}</span></li>
                ))}</ul>
              </Panel>
            ) : null}
          </div>
        )}
      </Ready>
      {look ? <UnusedFiles onClose={() => setLook(false)} /> : null}
      {question}
    </>
  );
}
