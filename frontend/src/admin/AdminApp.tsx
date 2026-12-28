/** The admin panel at /admin: its own sign-in, menu and pages. */

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import {
  ChartBar, ChatCircleDots, ClockCounterClockwise, Database, Footprints, Gauge, HardDrives, ListChecks, MagnifyingGlass, Megaphone,
  Broom, Mountains, PencilSimpleLine, Prohibit, SignOut, Star, TrendUp, UsersThree, Eye,
} from "@phosphor-icons/react";

import { ApiError } from "../api/client";
import { ThemeToggle } from "../components/layout";
import { PageBoundary } from "../components/PageBoundary";
import { Button, Input } from "../components/ui";
import { adminApi, adminToken, setSignedOutHandler, signIn, useAdmin } from "./client";
import { CleanupPage } from "./Cleanup";
import { ContentPage, FeedbackPage, LimitsPage, NoticesPage, TripPage, TripsPage, UserPage, UsersPage } from "./Manage";
import { GrowthPage, OverviewPage, SearchesPage, TracePage, VisitorsPage } from "./Numbers";
import { RecordsPage } from "./Records";
import { JobsPage, LogPage, StoragePage, SystemPage } from "./System";

const MENU = [
  { to: "", label: "Overview", icon: ChartBar }, { to: "growth", label: "Growth", icon: TrendUp }, { to: "trace", label: "People and trips", icon: Footprints },
  { to: "visitors", label: "Visitors", icon: Eye }, { to: "searches", label: "Searches", icon: MagnifyingGlass },
  { to: "users", label: "Users", icon: UsersThree }, { to: "trips", label: "Trips", icon: Mountains }, { to: "records", label: "Add and edit", icon: PencilSimpleLine }, { to: "content", label: "Reviews and photos", icon: Star },
  { to: "feedback", label: "Feedback", icon: ChatCircleDots }, { to: "notices", label: "Notices", icon: Megaphone },
  { to: "system", label: "System", icon: Gauge }, { to: "storage", label: "Storage", icon: HardDrives }, { to: "cleanup", label: "Clean-up", icon: Broom }, { to: "jobs", label: "Jobs", icon: Database },
  { to: "limits", label: "Limits", icon: Prohibit }, { to: "log", label: "Admin log", icon: ListChecks },
];

function SignIn({ onDone, ended }: { onDone: () => void; ended: boolean }) {
  const [form, setForm] = useState({ email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await signIn(form.email.trim(), form.password);
      onDone();
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "Could not reach the server.");
      setBusy(false);
    }
  };
  return (
    <main className="flex min-h-[100dvh] items-center justify-center p-4">
      <form onSubmit={submit} className="surface flex w-full max-w-sm flex-col gap-4 rounded-3xl p-6">
        <div>
          <h1 className="text-2xl font-extrabold text-ink">TrailHunt admin</h1>
          <p className="mt-1 text-sm text-ink-2">{ended ? "Your session has ended. Sign in again." : "Use your Django admin account."}</p>
        </div>
        <Input label="Email" type="email" required autoComplete="username" value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} />
        <Input label="Password" type="password" required autoComplete="current-password" value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} />
        {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
        <Button type="submit" variant="primary" full busy={busy}>Sign in</Button>
        <Link to="/" className="text-center text-sm font-semibold text-accent">Back to the site</Link>
      </form>
    </main>
  );
}

function Panel({ onSignOut }: { onSignOut: () => void }) {
  const me = useAdmin<{ name: string; online: number; waiting: { feedback: number; failed_notifications: number } }>("me/", {}, 60_000);
  const { pathname } = useLocation();
  const waiting: Record<string, number | undefined> = { feedback: me.data?.waiting.feedback, jobs: me.data?.waiting.failed_notifications };
  useEffect(() => {
    // Phones: the menu scrolls sideways; keep the open page's key in view.
    document.querySelector("#admin-menu [aria-current=page]")?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [pathname]);
  const links = MENU.map(({ to, label, icon: Icon }) => (
    <NavLink key={to} to={to ? `/admin/${to}` : "/admin"} end={!to} className="tab-key lg:w-full lg:justify-start">
      <Icon size={18} /> {label}
      {waiting[to] ? <span className="tabular rounded-full bg-accent px-1.5 text-[11px] font-bold text-on-accent">{waiting[to]}</span> : null}
    </NavLink>
  ));
  return (
    <div className="mx-auto max-w-[90rem] px-3 pt-3 pb-12 sm:px-5 lg:grid lg:grid-cols-[15rem_minmax(0,1fr)] lg:gap-6">
      <div className="lg:sticky lg:top-3 lg:flex lg:max-h-[calc(100dvh-1.5rem)] lg:flex-col lg:self-start">
        <header className="mb-3 flex items-center justify-between gap-2">
          <div className="min-w-0"><Link to="/" className="font-display text-lg font-extrabold text-ink">TrailHunt</Link><p className="truncate text-xs text-muted">{me.data ? `${me.data.name} · ${me.data.online} online` : "Admin"}</p></div>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <button type="button" onClick={onSignOut} aria-label="Sign out of the admin panel" title="Sign out" className="press flex size-10 items-center justify-center rounded-full bg-glass-2 text-ink-2 hover:text-ink"><SignOut size={17} /></button>
          </div>
        </header>
        <nav id="admin-menu" aria-label="Admin pages" className="tab-rail mb-5 lg:mb-0 lg:w-full lg:flex-col lg:overflow-y-auto">{links}</nav>
      </div>
      <main className="min-w-0 lg:pt-1">
        <PageBoundary resetKey={pathname}>
          <Routes>
            <Route index element={<OverviewPage />} /><Route path="growth" element={<GrowthPage />} /><Route path="trace" element={<TracePage />} />
            <Route path="visitors" element={<VisitorsPage />} /><Route path="searches" element={<SearchesPage />} />
            <Route path="users" element={<UsersPage />} /><Route path="users/:id" element={<UserPage />} />
            <Route path="trips" element={<TripsPage />} /><Route path="trips/:id" element={<TripPage />} />
            <Route path="content" element={<ContentPage />} /><Route path="feedback" element={<FeedbackPage />} /><Route path="notices" element={<NoticesPage />} />
            <Route path="system" element={<SystemPage />} /><Route path="storage" element={<StoragePage />} /><Route path="cleanup" element={<CleanupPage />} /><Route path="records" element={<RecordsPage />} /><Route path="jobs" element={<JobsPage />} />
            <Route path="limits" element={<LimitsPage />} /><Route path="log" element={<LogPage />} />
            <Route path="*" element={<p className="surface rounded-3xl p-6 text-ink-2"><ClockCounterClockwise size={18} className="mr-2 inline" />This page does not exist. <Link to="/admin" className="font-semibold text-accent">Go to the overview</Link></p>} />
          </Routes>
        </PageBoundary>
      </main>
    </div>
  );
}

export function AdminApp() {
  const client = useQueryClient();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(Boolean(adminToken.get()));
  const [ended, setEnded] = useState(false);

  useEffect(() => {
    document.title = "Admin · TrailHunt";
    const robots = document.createElement("meta");
    robots.name = "robots";
    robots.content = "noindex";
    document.head.appendChild(robots);
    setSignedOutHandler(() => {
      setEnded(true);
      setOpen(false);
    });
    return () => {
      robots.remove();
      setSignedOutHandler(() => {});
    };
  }, []);

  // Nothing an admin saw stays in memory after signing out.
  useEffect(() => {
    if (!open) client.removeQueries({ queryKey: ["admin"] });
  }, [open, client]);

  if (pathname === "/admin/") return <Navigate to="/admin" replace />;
  if (!open) return <SignIn ended={ended} onDone={() => setOpen(true)} />;
  return (
    <Panel onSignOut={() => {
      void adminApi("logout/", {}).catch(() => {}).finally(() => {
        adminToken.clear();
        setEnded(false);
        setOpen(false);
      });
    }} />
  );
}
