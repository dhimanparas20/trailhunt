/**
 * App shell: floating glass top bar (brand, links, user), a thumb-reach dock
 * on phones, and the outer layout used by all pages.
 */

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { Compass, FlagBanner, MagnifyingGlass, Mountains, Moon, Plus, SignIn, SunDim, UserCircle, UsersThree, Warning } from "@phosphor-icons/react";

import { getSummary } from "../api/connections";
import { useAuth } from "../auth/AuthContext";
import { MONEY_SAFETY_NOTICE } from "../lib/format";
import { applyTheme } from "../lib/theme";
import { Avatar, Button, ConfirmDialog } from "./ui";
import { OfflineBanner } from "./Offline";
import { SiteNotice } from "./SiteNotice";
import { VerifyEmailBanner } from "./VerifyEmailBanner";
import { PageBoundary } from "./PageBoundary";
import { usePendingCount } from "../lib/offline";

/** Quick theme toggle shown to every visitor (no login required).
    Writes an explicit choice, which always beats the defaults. */
export function ThemeToggle() {
  const [dark, setDark] = useState(document.documentElement.dataset.theme !== "light");

  useEffect(() => {
    setDark(document.documentElement.dataset.theme !== "light");
  }, []);

  const flip = () => {
    const next = dark ? "light" : "dark";
    applyTheme(next);
    setDark(!dark);
  };

  return (
    <button
      type="button"
      onClick={flip}
      aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
      title={dark ? "Switch to light theme" : "Switch to dark theme"}
      className="press flex size-10 shrink-0 items-center justify-center rounded-full bg-glass-2 text-ink-2 hover:text-ink"
    >
      {dark ? <Moon size={16} weight="fill" /> : <SunDim size={16} />}
    </button>
  );
}

/** Badge counts for the connections hub; one shared query, polled gently. */
export function useConnectionSummary() {
  const { user } = useAuth();
  const { data } = useQuery({
    queryKey: ["connections", "summary"],
    queryFn: getSummary,
    enabled: Boolean(user),
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
  });
  return data;
}

/** One icon for requests, chats and activity, so phones spend a single slot. */
function ConnectionsLink() {
  const summary = useConnectionSummary();
  const total = summary ? summary.requests + summary.unread_messages + summary.unread_activity : 0;
  // Land where the news is.
  const tab = !summary || summary.unread_messages ? "" : summary.requests ? "?tab=requests" : summary.unread_activity ? "?tab=activity" : "";
  return (
    <NavLink
      to={`/connections${tab}`}
      aria-label={total ? `Connections, ${total} new` : "Connections"}
      title="Connections"
      className={({ isActive }) =>
        `press relative flex size-10 shrink-0 items-center justify-center rounded-full bg-glass-2 hover:text-ink ${
          isActive ? "text-accent" : "text-ink-2"
        }`
      }
    >
      <UsersThree size={19} />
      <CountBubble count={total} className="absolute -top-1 -right-1" />
    </NavLink>
  );
}

export function CountBubble({ count, className = "" }: { count: number; className?: string }) {
  if (!count) return null;
  return (
    <span
      className={`tabular flex h-[1.125rem] min-w-[1.125rem] items-center justify-center rounded-full bg-accent px-1 text-[10.5px] font-bold text-on-accent ${className}`}
    >
      {count > 99 ? "99+" : count}
    </span>
  );
}

const hostingLabel = (waiting: number) => (waiting ? `Hosting, ${waiting} waiting for you` : undefined);

const NAV_LINKS = [
  { to: "/treks", label: "Browse trips", icon: <MagnifyingGlass size={17} /> },
  { to: "/dashboard", label: "My trips", icon: <Compass size={17} /> },
  { to: "/organize", label: "Hosting", icon: <FlagBanner size={17} /> },
];

export function TopNav({ dock = true }: { dock?: boolean }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  // Accidental logouts were a real complaint, so always confirm first.
  const [confirmLogout, setConfirmLogout] = useState(false);
  const unsynced = usePendingCount();
  const waiting = useConnectionSummary()?.hosting ?? 0;

  return (
    <header className="sticky top-0 z-40 px-3 pt-[max(0.75rem,env(safe-area-inset-top))] sm:px-4">
      <div className="glass mx-auto flex h-15 max-w-6xl items-center gap-2 rounded-[1.375rem] px-2.5 sm:gap-3">
        <Link to="/" className="press flex items-center gap-2.5 rounded-xl pr-1" aria-label="TrailHunt home">
          <span className="btn-primary flex size-10 items-center justify-center rounded-[0.9rem]">
            <Mountains size={21} weight="fill" />
          </span>
          <span
            className={`hidden font-display text-[17px] font-bold tracking-tight text-ink ${
              dock ? "min-[360px]:block" : "min-[430px]:block"
            }`}
          >
            TrailHunt
          </span>
        </Link>

        <nav className="ml-3 hidden flex-1 items-center gap-1 md:flex" aria-label="Main">
          {NAV_LINKS.map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              className="tab-key max-lg:px-3"
              aria-label={link.to === "/organize" ? hostingLabel(waiting) : undefined}
            >
              <span aria-hidden="true" className="max-lg:hidden">{link.icon}</span>
              {link.label}
              {link.to === "/organize" ? <CountBubble count={waiting} /> : null}
            </NavLink>
          ))}
        </nav>
        <span className="flex-1 md:hidden" />

        {/* Inside a trip the dock belongs to the trip, so keep a way back here. */}
        {!dock ? (
          <Link
            to="/dashboard"
            aria-label="My trips"
            className="press flex size-10 shrink-0 items-center justify-center rounded-full bg-glass-2 text-ink-2 hover:text-ink md:hidden"
          >
            <Compass size={18} />
          </Link>
        ) : null}

        {/* Quick theme toggle for everyone; the full panel is in Profile > Appearance. */}
        <span className={dock ? "contents" : "max-sm:hidden"}>
          <ThemeToggle />
        </span>

        {user ? (
          <>
            <ConnectionsLink />
            <Link
              to="/profile"
              className={`press items-center gap-2 rounded-full bg-glass-2 p-1 lg:pr-3.5 ${dock ? "hidden md:flex" : "flex"}`}
              aria-label="Your profile"
            >
              <Avatar name={user.profile.display_name || user.email} url={user.profile.avatar_url} size={32} />
              <span className="hidden max-w-32 truncate text-sm font-semibold text-ink lg:block">
                {user.profile.display_name || user.email}
              </span>
            </Link>
            <button
              type="button"
              onClick={() => setConfirmLogout(true)}
              aria-label="Log out"
              title="Log out"
              className="press flex size-10 shrink-0 items-center justify-center rounded-full bg-glass-2 text-ink-2 hover:text-danger"
            >
              <SignIn size={17} className="rotate-180" />
            </button>
          </>
        ) : (
          <>
            <Button variant="ghost" onClick={() => navigate("/login")} className="min-h-10 px-3.5">
              Sign in
            </Button>
            <Button variant="primary" onClick={() => navigate("/register")} className="min-h-10 px-4.5 max-sm:hidden">
              Join free
            </Button>
          </>
        )}
      </div>

      {/* Portaled to <body>: the header's backdrop-filter creates a containing
          block that would otherwise clip the fixed dialog into the 56px bar. */}
      {createPortal(
        <ConfirmDialog
          open={confirmLogout}
          title="Log out of TrailHunt?"
          note={
            unsynced
              ? "Ticks you made offline have not synced yet and will be lost. Connect first to keep them."
              : "You'll need to sign in again to see your trips. Your data stays safe."
          }
          confirmLabel="Yes, log out"
          onCancel={() => setConfirmLogout(false)}
          onConfirm={() => {
            setConfirmLogout(false);
            // No navigate() here: on authed pages RequireAuth's render-time
            // <Navigate to="/login"> takes over (and wins any race); on public
            // pages staying put is fine. A manual navigate would fight it.
            logout();
          }}
        />,
        document.body,
      )}
    </header>
  );
}

/** Phone dock: the main destinations within thumb reach, "start a trip" raised. */
function Dock() {
  const { user } = useAuth();
  const waiting = useConnectionSummary()?.hosting ?? 0;
  const item = ({ isActive }: { isActive: boolean }) =>
    `press flex min-w-0 flex-1 flex-col items-center justify-center gap-1 rounded-2xl py-2 text-[11px] font-semibold ${
      isActive ? "neu-inset text-accent" : "text-ink-2"
    }`;
  return (
    <nav
      aria-label="Quick navigation"
      className="glass fixed inset-x-3 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-40 mx-auto flex max-w-md items-center gap-1 rounded-[1.625rem] p-1.5 md:hidden"
    >
      <NavLink to="/treks" className={item}>
        <MagnifyingGlass size={21} /> Browse
      </NavLink>
      <NavLink to="/dashboard" className={item}>
        <Compass size={21} /> My trips
      </NavLink>
      <Link
        to="/organize/new"
        aria-label="Start a trip"
        className="press btn-primary mx-1 flex size-13 shrink-0 items-center justify-center rounded-[1.2rem]"
      >
        <Plus size={23} weight="bold" />
      </Link>
      <NavLink to="/organize" end className={item} aria-label={hostingLabel(waiting)}>
        <span className="relative">
          <FlagBanner size={21} />
          <CountBubble count={waiting} className="absolute -top-2 left-3.5" />
        </span>
        Hosting
      </NavLink>
      <NavLink to={user ? "/profile" : "/login"} className={item}>
        <UserCircle size={21} /> {user ? "Profile" : "Sign in"}
      </NavLink>
    </nav>
  );
}

export function Shell({
  children,
  className = "",
  bleed = false,
  dock = true,
  focus = false,
}: {
  children: React.ReactNode;
  className?: string;
  /** Full-width pages (landing) handle their own gutters and slide under the bar. */
  bleed?: boolean;
  /** Off inside a trip, where the trip's own dock takes the slot. */
  dock?: boolean;
  /** One full-height screen (a chat): no footer, no dock, no page scroll. */
  focus?: boolean;
}) {
  const { pathname } = useLocation();
  // A trip keeps its header and dock while its tabs change.
  const page = <PageBoundary resetKey={dock || focus ? pathname : "trip"}>{children}</PageBoundary>;
  if (focus) {
    return (
      <div className="focus-page flex h-[100dvh] flex-col">
        <TopNav dock={false} />
        <OfflineBanner />
        <main className="mx-auto flex min-h-0 w-full max-w-3xl flex-1 flex-col px-3 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
          {page}
        </main>
      </div>
    );
  }
  return (
    <div className="flex min-h-[100dvh] flex-col">
      <TopNav dock={dock} />
      {bleed ? null : <OfflineBanner />}
      {bleed ? null : <VerifyEmailBanner />}
      <SiteNotice />
      <main className={`w-full flex-1 ${bleed ? "-mt-[4.5rem]" : "mx-auto max-w-6xl px-4 pt-7 pb-16"} ${className}`}>
        {page}
      </main>
      <footer className="mt-6 px-4 pb-32 md:pb-8">
        <div className="well mx-auto grid max-w-6xl gap-6 rounded-3xl p-6 text-sm sm:p-8 md:grid-cols-[1fr_auto] md:items-end">
          <div>
            <p className="font-display text-lg font-bold text-ink">TrailHunt</p>
            <p className="mt-1 text-ink-2">Hunt your next trail, together.</p>
            <p className="mt-4 max-w-2xl text-[13px] leading-relaxed text-muted">
              <Warning size={14} className="mr-1.5 inline text-warn" />
              {MONEY_SAFETY_NOTICE}
            </p>
          </div>
          <nav aria-label="Footer" className="flex flex-wrap gap-x-5 gap-y-2 font-semibold text-ink-2">
            <Link to="/treks" className="hover:text-accent">Browse trips</Link>
            <Link to="/dashboard" className="hover:text-accent">My trips</Link>
            <Link to="/connections" className="hover:text-accent">Connections</Link>
            <Link to="/organize/new" className="hover:text-accent">Start a trip</Link>
            <Link to="/uptime" className="hover:text-accent">Site status</Link>
          </nav>
        </div>
      </footer>
      {dock ? <Dock /> : null}
    </div>
  );
}
