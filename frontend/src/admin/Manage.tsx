/** People, trips, content, feedback, notices and blocked addresses. */

import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import type { Page } from "../api/client";
import { Avatar, Badge, Button, Input, Select, STATUS_TONES, StarRow, Textarea } from "../components/ui";
import { formatDate, formatDateTime } from "../lib/format";
import { everyRow, saveCsv, useAction, useAdmin } from "./client";
import { ago, Choice, count, ExportButton, Facts, Head, List, Panel, Ready, SearchBox, Tile, Tiles, useAsk, useParam } from "./parts";
import { EditRecord, NewRecord, TRIP_RECORDS } from "./Records";
import { ActivityList, TraceList } from "./Numbers";
import { LogRows, type LogRow } from "./System";

interface Person { id: number; name: string }

/* ---------------------------------- Users --------------------------------- */

interface UserRow extends Person {
  avatar_url: string | null; email: string; verified: boolean; admin: boolean; active: boolean;
  joined_at: string; last_login: string | null; hosted: number; joined: number;
}

const UserBadges = ({ user }: { user: { admin: boolean; active: boolean; verified: boolean } }) => (
  <>
    {user.admin ? <Badge tone="accent">Admin</Badge> : null}
    {user.active ? null : <Badge tone="danger">Disabled</Badge>}
    {user.verified ? null : <Badge tone="warn">Email not verified</Badge>}
  </>
);

export function UsersPage() {
  const [q] = useParam("q");
  const [filter] = useParam("filter");
  const [sort, setSort] = useParam("sort", "newest");
  const [page] = useParam("page", "1");
  const params = { q, filter, sort };
  const query = useAdmin<Page<UserRow>>("users/", { ...params, page });
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const rows = await everyRow<UserRow>("users/", params);
      saveCsv("users", ["Id", "Name", "Email (masked)", "Verified", "Active", "Joined", "Last sign-in", "Hosts", "Joined trips"], rows.map((row) => [row.id, row.name, row.email, row.verified, row.active, row.joined_at, row.last_login, row.hosted, row.joined]));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Head title="Users"><NewRecord kind="users">New user</NewRecord><ExportButton busy={busy} onClick={() => void save()} /></Head>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <SearchBox placeholder="Name, number or full email" />
        <Choice name="filter" label="Show" options={[["", "Everyone"], ["disabled", "Disabled"], ["admins", "Admins"]]} />
        <Select aria-label="Sort by" value={sort} onChange={(event) => setSort(event.target.value)}>
          <option value="newest">Newest first</option><option value="active">Latest sign-in</option><option value="trips">Most hosted</option><option value="name">Name</option>
        </Select>
      </div>
      <List of={query} empty="Nobody matches" row={(row) => (
        <Link to={`/admin/users/${row.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-2 hover:text-accent">
          <Avatar name={row.name} url={row.avatar_url} size={40} />
          <span className="min-w-0 flex-1 basis-40"><b className="block truncate text-ink">{row.name}</b><span className="block truncate text-[13px] text-muted">{row.email}</span></span>
          <UserBadges user={row} />
          <span className="text-[13px] text-ink-2">Hosts {row.hosted}, joined {row.joined}</span>
          <span className="text-xs text-muted">Since {formatDate(row.joined_at)}</span>
        </Link>
      )} />
    </>
  );
}

interface UserDetail extends UserRow {
  bio: string; place: string; has_password: boolean; push_browsers: number; requests: number; reviews: number; protected: boolean;
  trips: { id: number; title: string; slug: string; status: string; role: string }[]; sole_host_of: { title: string }[]; log: LogRow[];
}

export function UserPage() {
  const id = Number(useParams().id);
  const [tab] = useParam("tab", "about");
  const query = useAdmin<UserDetail>(`users/${id}/`);
  const act = useAction(`users/${id}/`);
  const [ask, question] = useAsk();
  const navigate = useNavigate();
  return (
    <Ready of={query}>
      {(user) => (
        <>
          <Head title={user.name}><EditRecord kind="users" id={user.id}>Edit</EditRecord><Link to="/admin/users" className="text-sm font-semibold text-accent">All users</Link></Head>
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <Avatar name={user.name} url={user.avatar_url} size={56} /><UserBadges user={user} />
            <Choice name="tab" label="Show" options={[["about", "About"], ["trace", "Trace"], ["visits", "Visits"]]} />
          </div>
          {tab === "trace" ? <TraceList user={id} /> : tab === "visits" ? <ActivityList user={id} /> : (
            <div className="flex flex-col gap-4">
              <Panel title="Account">
                <Facts rows={[
                  ["Number", `#${user.id}`], ["Email", user.email], ["Created", formatDateTime(user.joined_at)], ["Last password sign-in", ago(user.last_login)],
                  ["Signs in with", user.has_password ? "Password" : "Google only"], ["Place", user.place || "Not set"],
                  ["Browsers with notifications", user.push_browsers], ["Join requests", user.requests], ["Reviews written", user.reviews],
                ]} />
                {user.bio ? <p className="mt-3 text-sm break-words whitespace-pre-line text-ink-2">{user.bio}</p> : null}
              </Panel>
              <Panel title="Trips">
                {user.trips.length ? <ul className="divide-y divide-line">{user.trips.map((trip) => (
                  <li key={trip.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"><Link to={`/admin/trips/${trip.id}`} className="font-semibold text-ink hover:text-accent">{trip.title}</Link><span className="flex gap-2"><Badge tone={STATUS_TONES[trip.status]}>{trip.status.toLowerCase()}</Badge><Badge>{trip.role.toLowerCase()}</Badge></span></li>
                ))}</ul> : <p className="text-sm text-muted">No trips.</p>}
              </Panel>
              <Panel title="Actions" note={user.protected ? "Admin accounts are disabled and deleted in Django admin." : undefined}>
                <div className="flex flex-wrap gap-2">
                  {user.verified ? null : <Button onClick={() => act.mutate({ action: "verify_email" })}>Mark email verified</Button>}
                  <Button onClick={() => ask({ title: "Sign out everywhere?", note: `${user.name} has to sign in again on every device.`, button: "Sign out", run: () => act.mutate({ action: "sign_out" }) })}>Sign out everywhere</Button>
                  {user.protected ? null : (
                    <>
                      <Button onClick={() => ask({ title: "Remove photo and bio?", note: "Use this when a profile shows something it should not. The person can add new ones.", button: "Remove", run: () => act.mutate({ action: "clear_profile" }) })}>Remove photo and bio</Button>
                      {user.active
                        ? <Button variant="danger" onClick={() => ask({ title: "Disable this account?", note: `${user.name} is signed out and cannot sign in until you enable the account again.`, button: "Disable", reason: "Reason, for the admin log (optional)", run: ({ reason }) => act.mutate({ action: "disable", reason }) })}>Disable</Button>
                        : <Button onClick={() => act.mutate({ action: "enable" })}>Enable</Button>}
                      <Button variant="danger" onClick={() => ask({
                        title: "Delete this account?", word: "DELETE", button: "Delete account",
                        note: `This cannot be undone.${user.sole_host_of.length ? ` These trips have no other host and are deleted too: ${user.sole_host_of.map((trip) => trip.title).join(", ")}.` : ""}`,
                        run: ({ confirm }) => act.mutate({ action: "delete", confirm }, { onSuccess: () => navigate("/admin/users") }),
                      })}>Delete</Button>
                    </>
                  )}
                </div>
              </Panel>
              {user.log.length ? <Panel title="Admin changes"><LogRows rows={user.log} /></Panel> : null}
            </div>
          )}
          {question}
        </>
      )}
    </Ready>
  );
}

/* ---------------------------------- Trips --------------------------------- */

interface TripRow {
  id: number; title: string; slug: string; location: string; status: string; listed: boolean; host: Person; start_date: string | null;
  people: number; max_people: number | null; views: number; shares: number; created_at: string;
}
const STATUSES = Object.keys(STATUS_TONES);

export function TripsPage() {
  const [q] = useParam("q");
  const [status, setStatus] = useParam("status");
  const [listed] = useParam("listed");
  const [sort, setSort] = useParam("sort", "newest");
  const [page] = useParam("page", "1");
  const params = { q, status, listed, sort };
  const query = useAdmin<Page<TripRow>>("trips/", { ...params, page });
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const rows = await everyRow<TripRow>("trips/", params);
      saveCsv("trips", ["Id", "Title", "Place", "Status", "Listed", "Host", "Starts", "People", "Limit", "Views", "Shares", "Created"], rows.map((row) => [row.id, row.title, row.location, row.status, row.listed, row.host.name, row.start_date, row.people, row.max_people, row.views, row.shares, row.created_at]));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Head title="Trips"><NewRecord kind="trips">New trip</NewRecord><ExportButton busy={busy} onClick={() => void save()} /></Head>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <SearchBox placeholder="Title, place or host" />
        <Choice name="listed" label="Show" options={[["", "All"], ["1", "Listed"], ["0", "Private"]]} />
        <Select aria-label="Status" value={status} onChange={(event) => setStatus(event.target.value)}>
          <option value="">Any status</option>{STATUSES.map((name) => <option key={name} value={name}>{name.charAt(0) + name.slice(1).toLowerCase()}</option>)}
        </Select>
        <Select aria-label="Sort by" value={sort} onChange={(event) => setSort(event.target.value)}>
          <option value="newest">Newest first</option><option value="views">Most viewed</option><option value="people">Most people</option><option value="start">Start date</option>
        </Select>
      </div>
      <List of={query} empty="No trips match" row={(row) => (
        <Link to={`/admin/trips/${row.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-2 hover:text-accent">
          <span className="min-w-0 flex-1 basis-48"><b className="block truncate text-ink">{row.title}</b><span className="block truncate text-[13px] text-muted">{row.location || "No place"} · by {row.host.name}</span></span>
          <Badge tone={STATUS_TONES[row.status]}>{row.status.toLowerCase()}</Badge>{row.listed ? null : <Badge>Private</Badge>}
          <span className="text-[13px] text-ink-2">{row.people}{row.max_people ? ` of ${row.max_people}` : ""} people, {count(row.views)} views</span>
          <span className="text-xs text-muted">{row.start_date ? formatDate(row.start_date) : "No dates"}</span>
        </Link>
      )} />
    </>
  );
}

interface TripDetail extends TripRow {
  description: string; end_date: string | null; hosts: Person[]; waiting: number; reviews: number; highlights: number; expenses: number; unsettled: boolean; log: LogRow[];
}

export function TripPage() {
  const id = Number(useParams().id);
  const query = useAdmin<TripDetail>(`trips/${id}/`);
  const act = useAction(`trips/${id}/`);
  const [ask, question] = useAsk();
  const navigate = useNavigate();
  const told = "Reason, sent to the hosts (optional)";
  return (
    <Ready of={query}>
      {(trip) => (
        <>
          <Head title={trip.title}><EditRecord kind="trips" id={trip.id}>Edit</EditRecord><Link to="/admin/trips" className="text-sm font-semibold text-accent">All trips</Link></Head>
          <div className="flex flex-col gap-4">
            <Tiles>
              <Tile label="People" value={trip.people} note={trip.max_people ? `Room for ${trip.max_people}` : "No limit"} /><Tile label="Waiting to join" value={trip.waiting} />
              <Tile label="Views" value={trip.views} /><Tile label="Shares" value={trip.shares} />
            </Tiles>
            <Panel title="Details">
              <Facts rows={[
                ["Number", `#${trip.id}`], ["Place", trip.location || "Not set"], ["Starts", trip.start_date ? formatDate(trip.start_date) : "To be decided"], ["Ends", trip.end_date ? formatDate(trip.end_date) : "To be decided"],
                ["Hosts", trip.hosts.map((host, index) => <span key={host.id}>{index ? ", " : ""}<Link to={`/admin/users/${host.id}`} className="hover:text-accent">{host.name}</Link></span>)],
                ["Created", formatDateTime(trip.created_at)], ["Photos and videos", trip.highlights], ["Reviews", trip.reviews], ["Expenses", trip.expenses],
                ["Public page", trip.listed ? <a href={`/treks/${trip.slug}`} target="_blank" rel="noreferrer" className="text-accent">Open</a> : "Private"],
              ]} />
              {trip.description ? <p className="mt-3 text-sm break-words whitespace-pre-line text-ink-2">{trip.description}</p> : null}
            </Panel>
            <Panel title="What is in it" note="Open a list to add, change or delete.">
              <div className="flex flex-wrap gap-2">
                {TRIP_RECORDS.map(([kind, label]) => <Link key={kind} to={`/admin/records?kind=${kind}&trip=${trip.id}`} className="press inline-flex min-h-10 items-center rounded-2xl bg-glass-2 px-4 text-sm font-semibold text-ink-2 hover:text-accent">{label}</Link>)}
              </div>
            </Panel>
            <Panel title="Actions">
              <div className="flex flex-wrap items-end gap-2">
                <Select label="Status" value={trip.status} onChange={(event) => { const status = event.target.value; ask({ title: `Change status to ${status.toLowerCase()}?`, note: "The hosts are told.", button: "Change", reason: told, run: ({ reason }) => act.mutate({ action: "status", status, reason }) }); }}>
                  {STATUSES.map((name) => <option key={name} value={name}>{name.charAt(0) + name.slice(1).toLowerCase()}</option>)}
                </Select>
                {trip.listed
                  ? <Button onClick={() => ask({ title: "Take off the public list?", note: "Only its members can see it then. The hosts are told.", button: "Unlist", reason: told, run: ({ reason }) => act.mutate({ action: "unlist", reason }) })}>Unlist</Button>
                  : <Button onClick={() => ask({ title: "Show on the public list?", note: "Everyone can find this trip then. Its hosts chose to keep it private or it was taken off the list.", button: "List", run: () => act.mutate({ action: "list" }) })}>List publicly</Button>}
                <Button variant="danger" onClick={() => ask({
                  title: "Delete this trip?", word: "DELETE", button: "Delete trip", reason: told,
                  note: `Its plan, chat, photos and expenses are deleted for all ${trip.people} people. This cannot be undone.${trip.unsettled ? " People on this trip still owe each other money, and that record goes too." : ""}`,
                  run: ({ confirm, reason }) => act.mutate({ action: "delete", confirm, reason }, { onSuccess: () => navigate("/admin/trips") }),
                })}>Delete</Button>
              </div>
            </Panel>
            {trip.log.length ? <Panel title="Admin changes"><LogRows rows={trip.log} /></Panel> : null}
          </div>
          {question}
        </>
      )}
    </Ready>
  );
}

/* ------------------------------ Reviews, photos ---------------------------- */

interface Review { id: number; rating: number; comment: string; reply: string; anonymous: boolean; author: Person; about: string; images: string[]; created_at: string }
interface Photo { id: number; image: string | null; video: string | null; caption: string; trip: { id: number; title: string }; author: Person; created_at: string }

function ReviewItem({ row }: { row: Review }) {
  const act = useAction(`reviews/${row.id}/`);
  const [ask, question] = useAsk();
  return (
    <article className="flex flex-col gap-2 text-sm">
      <div className="flex flex-wrap items-center gap-2"><StarRow rating={row.rating} /><Link to={`/admin/users/${row.author.id}`} className="font-semibold text-ink hover:text-accent">{row.author.name}</Link>{row.anonymous ? <Badge>Anonymous on the site</Badge> : null}<span className="text-muted">about {row.about} · {ago(row.created_at)}</span></div>
      {row.comment ? <p className="break-words whitespace-pre-line text-ink-2">{row.comment}</p> : null}
      {row.reply ? <p className="well rounded-2xl p-3 break-words text-ink-2"><b className="text-ink">Reply:</b> {row.reply}</p> : null}
      {row.images.length ? <div className="flex flex-wrap gap-2">{row.images.map((url) => <a key={url} href={url} target="_blank" rel="noreferrer"><img src={url} alt="From the review" loading="lazy" className="size-16 rounded-xl object-cover" /></a>)}</div> : null}
      <div className="flex flex-wrap gap-2">
        <Button variant="danger" onClick={() => ask({ title: "Delete this review?", note: "It cannot be restored.", button: "Delete", run: () => act.mutate({ action: "delete" }) })}>Delete review</Button>
        {row.reply ? <Button onClick={() => ask({ title: "Remove the reply?", note: "The host can write a new one.", button: "Remove", run: () => act.mutate({ action: "clear_reply" }) })}>Remove reply</Button> : null}
      </div>
      {question}
    </article>
  );
}

function PhotoItem({ row }: { row: Photo }) {
  const act = useAction(`photos/${row.id}/`);
  const [ask, question] = useAsk();
  return (
    <div className="flex flex-wrap items-center gap-4 text-sm">
      {row.image ? <a href={row.image} target="_blank" rel="noreferrer"><img src={row.image} alt={row.caption || "Trip photo"} loading="lazy" className="h-24 w-32 rounded-2xl object-cover" /></a> : row.video ? <video src={row.video} controls preload="none" className="h-24 w-32 rounded-2xl bg-black" /> : null}
      <div className="min-w-0 flex-1 basis-40"><Link to={`/admin/trips/${row.trip.id}`} className="font-semibold text-ink hover:text-accent">{row.trip.title}</Link><p className="break-words text-ink-2">{row.caption}</p><p className="text-muted">by {row.author.name} · {ago(row.created_at)}</p></div>
      <Button variant="danger" onClick={() => ask({ title: "Delete this photo or video?", note: "It is removed from the trip and cannot be restored.", button: "Delete", run: () => act.mutate({ action: "delete" }) })}>Delete</Button>
      {question}
    </div>
  );
}

export function ContentPage() {
  const [view] = useParam("view", "reviews");
  const [rating] = useParam("rating");
  const [q] = useParam("q");
  const [page] = useParam("page", "1");
  const query = useAdmin<Page<Review | Photo>>(view === "photos" ? "photos/" : "reviews/", view === "photos" ? { page } : { page, rating, q });
  return (
    <>
      <Head title="Reviews and photos" note="Photos are only shown here when the trip shows them to everyone."><Choice name="view" label="Show" options={[["reviews", "Reviews"], ["photos", "Photos"]]} /></Head>
      {view === "photos" ? null : <div className="mb-4 flex flex-wrap items-center gap-3"><SearchBox placeholder="Words in a review" /><Choice name="rating" label="Stars" options={[["", "All"], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"], ["5", "5"]]} /></div>}
      <List of={query} empty={view === "photos" ? "No public photos" : "No reviews match"} row={(row) => ("rating" in row ? <ReviewItem row={row} /> : "trip" in row ? <PhotoItem row={row} /> : null)} />
    </>
  );
}

/* -------------------------------- Feedback -------------------------------- */

interface FeedbackRow { id: number; name: string; email: string; subject: string; content: string; done: boolean; created_at: string }

function FeedbackItem({ row }: { row: FeedbackRow }) {
  const act = useAction(`feedback/${row.id}/`);
  const [ask, question] = useAsk();
  return (
    <article className="flex flex-col gap-2 text-sm">
      <div className="flex flex-wrap items-center gap-2"><h2 className="text-base font-bold break-words text-ink">{row.subject}</h2>{row.done ? <Badge tone="on">Done</Badge> : <Badge tone="accent">New</Badge>}</div>
      <p className="break-words whitespace-pre-line text-ink-2">{row.content}</p>
      <p className="break-words text-muted">{row.name}{row.email ? <> · <a href={`mailto:${row.email}`} className="text-accent">{row.email}</a></> : null} · {formatDateTime(row.created_at)}</p>
      <div className="flex flex-wrap gap-2">
        <Button busy={act.isPending} onClick={() => act.mutate({ action: row.done ? "reopen" : "done" })}>{row.done ? "Mark as new" : "Mark as done"}</Button>
        <Button variant="danger" onClick={() => ask({ title: "Delete this feedback?", note: "It cannot be restored.", button: "Delete", run: () => act.mutate({ action: "delete" }) })}>Delete</Button>
      </div>
      {question}
    </article>
  );
}

export function FeedbackPage() {
  const [state] = useParam("state");
  const [q] = useParam("q");
  const [page] = useParam("page", "1");
  const query = useAdmin<Page<FeedbackRow>>("feedback/", { state, q, page });
  return (
    <>
      <Head title="Feedback"><Choice name="state" label="Show" options={[["", "All"], ["new", "New"], ["done", "Done"]]} /></Head>
      <div className="mb-4"><SearchBox placeholder="Find feedback" /></div>
      <List of={query} empty="No feedback here" row={(row) => <FeedbackItem row={row} />} />
    </>
  );
}

/* --------------------------------- Notices -------------------------------- */

interface Notice { id: number; level: string; title: string; body: string; ends_at: string | null; live: boolean; notified: number; created_at: string }
const LEVEL = { INFO: "info", WARNING: "warn", URGENT: "danger" } as const;

function NoticeItem({ row }: { row: Notice }) {
  const act = useAction(`alerts/${row.id}/`);
  const [ask, question] = useAsk();
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
      <div className="min-w-0 flex-1 basis-52">
        <p className="flex flex-wrap items-center gap-2 font-semibold text-ink">{row.title} <Badge tone={LEVEL[row.level as keyof typeof LEVEL]}>{row.level.toLowerCase()}</Badge>{row.live ? <Badge tone="on">On the site</Badge> : null}</p>
        <p className="break-words text-ink-2">{row.body}</p>
        <p className="text-[13px] text-muted">{row.live ? (row.ends_at ? `Until ${formatDateTime(row.ends_at)}` : "Until you end it") : `Ended ${formatDateTime(row.ends_at)}`}{row.notified ? ` · ${count(row.notified)} people notified` : ""}</p>
      </div>
      <EditRecord kind="notices" id={row.id}>Edit</EditRecord>
      {row.live ? <Button onClick={() => act.mutate({ action: "end" })}>End now</Button> : null}
      <Button variant="danger" onClick={() => ask({ title: "Delete this notice?", note: "It disappears from the site and from this list.", button: "Delete", run: () => act.mutate({ action: "delete" }) })}>Delete</Button>
      {question}
    </div>
  );
}

export function NoticesPage() {
  const [page] = useParam("page", "1");
  const query = useAdmin<Page<Notice>>("alerts/", { page });
  const act = useAction("alerts/");
  const [ask, question] = useAsk();
  const blank = { title: "", body: "", level: "INFO", hours: "24", notify: false };
  const [form, setForm] = useState(blank);
  const send = () => act.mutate({ action: "post", ...form, hours: Number(form.hours) }, { onSuccess: () => setForm(blank) });
  return (
    <>
      <Head title="Notices" note="A notice shows at the top of every page until it ends or the visitor closes it." />
      <Panel title="New notice" className="mb-6">
        <form className="flex flex-col gap-3" onSubmit={(event) => {
          event.preventDefault();
          if (form.notify) ask({ title: "Notify everyone?", note: "Every active account gets a notification with this text. It cannot be called back.", button: "Post and notify", run: send });
          else send();
        }}>
          <Input label="Title" required maxLength={80} value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} />
          <Textarea label="Text (optional)" rows={3} maxLength={300} value={form.body} onChange={(event) => setForm({ ...form, body: event.target.value })} />
          <div className="grid gap-3 sm:grid-cols-2">
            <Select label="Kind" value={form.level} onChange={(event) => setForm({ ...form, level: event.target.value })}><option value="INFO">Information</option><option value="WARNING">Warning</option><option value="URGENT">Urgent</option></Select>
            <Select label="Show for" value={form.hours} onChange={(event) => setForm({ ...form, hours: event.target.value })}><option value="1">1 hour</option><option value="6">6 hours</option><option value="24">1 day</option><option value="72">3 days</option><option value="168">1 week</option><option value="0">Until I end it</option></Select>
          </div>
          <label className="flex min-h-11 items-center gap-2.5 text-sm font-semibold text-ink"><input type="checkbox" checked={form.notify} onChange={(event) => setForm({ ...form, notify: event.target.checked })} /> Also notify every account</label>
          <Button type="submit" variant="primary" busy={act.isPending} className="self-start">Post notice</Button>
        </form>
      </Panel>
      <List of={query} empty="No notices yet" row={(row) => <NoticeItem row={row} />} />
      {question}
    </>
  );
}

/* --------------------------------- Limits --------------------------------- */

interface BlockRow { id: number; address: string; reason: string; until: string; created_at: string }
type Blocks = Page<BlockRow> & { refused: { address: string; limit: number; login: number }[]; own: string };

function BlockItem({ row }: { row: BlockRow }) {
  const act = useAction(`blocks/${row.id}/`);
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <div className="min-w-0"><p className="font-mono font-semibold break-all text-ink">{row.address}</p><p className="text-muted">{row.reason ? `${row.reason} · ` : ""}until {formatDateTime(row.until)}</p></div>
      <EditRecord kind="blocks" id={row.id}>Edit</EditRecord><Button onClick={() => act.mutate({ action: "lift" })}>Unblock</Button>
    </div>
  );
}

export function LimitsPage() {
  const [page] = useParam("page", "1");
  const query = useAdmin<Blocks>("blocks/", { page });
  const act = useAction("blocks/");
  const blank = { address: "", hours: "24", reason: "" };
  const [form, setForm] = useState(blank);
  return (
    <>
      <Head title="Limits" note="A blocked address gets no answer from the site. Phone networks share one address between many people, so block for a short time." />
      <div className="mb-6 grid gap-4 lg:grid-cols-2">
        <Panel title="Block an address" note={query.data ? `You are on ${query.data.own}` : undefined}>
          <form className="flex flex-col gap-3" onSubmit={(event) => { event.preventDefault(); act.mutate({ action: "block", ...form, hours: Number(form.hours) }, { onSuccess: () => setForm(blank) }); }}>
            <Input label="Address" required autoComplete="off" placeholder="203.0.113.7" value={form.address} onChange={(event) => setForm({ ...form, address: event.target.value })} />
            <Select label="For" value={form.hours} onChange={(event) => setForm({ ...form, hours: event.target.value })}><option value="1">1 hour</option><option value="24">1 day</option><option value="168">1 week</option><option value="720">30 days</option></Select>
            <Input label="Reason (optional)" maxLength={120} value={form.reason} onChange={(event) => setForm({ ...form, reason: event.target.value })} />
            <Button type="submit" variant="danger" busy={act.isPending} className="self-start">Block</Button>
          </form>
        </Panel>
        <Panel title="Turned away most" note="Since yesterday: too many requests, and wrong passwords">
          {query.data?.refused.length ? <ul className="divide-y divide-line">{query.data.refused.map((row) => (
            <li key={row.address} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"><span className="font-mono break-all text-ink">{row.address}</span><span className="text-ink-2">{count(row.limit)} too fast, {count(row.login)} wrong passwords</span><Button onClick={() => setForm({ ...form, address: row.address })}>Choose</Button></li>
          ))}</ul> : <p className="py-4 text-sm text-muted">Nobody hit a limit.</p>}
        </Panel>
      </div>
      <h2 className="mb-3 text-lg font-bold text-ink">Blocked now</h2>
      <List of={query} empty="No address is blocked" row={(row) => <BlockItem row={row} />} />
    </>
  );
}
