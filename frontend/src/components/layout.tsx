/**
 * App shell: sticky glass top bar (brand, links, user) and the outer layout
 * used by all pages.
 */

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { Compass, MagnifyingGlass, Mountains, Moon, Plus, SignIn, SunDim, UserCircle, Warning } from "@phosphor-icons/react";

import { useAuth } from "../auth/AuthContext";
import { MONEY_SAFETY_NOTICE } from "../lib/format";
import { applyTheme } from "../lib/theme";
import { Avatar, Button, ConfirmDialog } from "./ui";

/** Quick theme toggle shown to every visitor (no login required).
    Writes an explicit choice, which always beats the defaults. */
function ThemeToggle() {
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
      className="press neu-raised flex size-9 shrink-0 items-center justify-center rounded-full border border-line bg-glass-2 text-ink-2 hover:text-ink"
    >
      {dark ? <Moon size={16} weight="fill" /> : <SunDim size={16} />}
    </button>
  );
}

const NAV_LINKS = [
  { to: "/treks", label: "Browse trips", icon: <MagnifyingGlass size={17} /> },
  { to: "/dashboard", label: "My trips", icon: <Compass size={17} /> },
  { to: "/organize", label: "Organize", icon: <Plus size={17} /> },
];

export function TopNav() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  // Accidental logouts were a real complaint — always confirm first.
  const [confirmLogout, setConfirmLogout] = useState(false);

  return (
    <header className="sticky top-0 z-30 border-b border-line/60 bg-[var(--nav-bg)] backdrop-blur-2xl saturate-150 shadow-[inset_0_1px_0_rgb(255_255_255/0.05),0_8px_24px_rgb(0_0_0/0.25)]">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4">
        <Link to="/" className="flex items-center gap-2.5" aria-label="TrailHunt home">
          <span className="flex size-9 items-center justify-center rounded-xl bg-linear-to-b from-accent to-accent-strong text-on-accent">
            <Mountains size={20} weight="fill" />
          </span>
          <span className="hidden text-[15px] font-bold tracking-tight text-ink sm:block">TrailHunt</span>
        </Link>

        <nav className="ml-2 flex flex-1 items-center gap-1 overflow-x-auto no-scrollbar" aria-label="Main">
          {NAV_LINKS.map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              className={({ isActive }) =>
                `press flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-2 text-[13px] font-semibold ${
                  isActive ? "bg-accent/15 text-accent" : "text-ink-2 hover:bg-glass-2 hover:text-ink"
                }`
              }
            >
              {link.icon}
              <span className="hidden sm:block">{link.label}</span>
            </NavLink>
          ))}
        </nav>

        {/* Quick theme toggle: available to everyone (logged in or not);
            the full Appearance panel lives in Profile → Appearance. */}
        <ThemeToggle />

        {user ? (
          <div className="flex items-center gap-2">
            <Link
              to="/profile"
              className="press flex items-center gap-2 rounded-full border border-line bg-glass-2 py-1 pr-3.5 pl-1"
              aria-label="Your profile"
            >
              <Avatar name={user.profile.display_name || user.email} url={user.profile.avatar_url} size={28} />
              <span className="hidden max-w-32 truncate text-[13px] font-semibold text-ink sm:block">
                {user.profile.display_name || user.email}
              </span>
            </Link>
            <Button variant="secondary" onClick={() => setConfirmLogout(true)} className="min-h-9 px-3" aria-label="Log out">
              <SignIn size={15} className="rotate-180" />
            </Button>
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <Button variant="secondary" onClick={() => navigate("/login")} className="min-h-9 px-3.5">
              Sign in
            </Button>
            <Button variant="primary" onClick={() => navigate("/register")} className="hidden min-h-9 px-4 sm:inline-flex">
              Join
            </Button>
          </div>
        )}
      </div>

      {/* Portaled to <body>: the header's backdrop-filter creates a containing
          block that would otherwise clip the fixed dialog into the 56px bar. */}
      {createPortal(
        <ConfirmDialog
          open={confirmLogout}
          title="Log out of TrailHunt?"
          note="You'll need to sign in again to see your trips. Your data stays safe."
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

export function Shell({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <div className="flex min-h-[100dvh] flex-col">
      <TopNav />
      <main className={`mx-auto w-full max-w-6xl flex-1 px-4 pt-6 pb-24 ${className}`}>{children}</main>
      <footer className="border-t border-line/60 py-6 text-center text-xs text-muted">
        <p className="mx-auto max-w-2xl px-4 leading-relaxed">
          <Warning size={12} className="mr-1 inline text-warn" />
          {MONEY_SAFETY_NOTICE}
        </p>
        <p className="mt-3">TrailHunt — hunt your next trail, together.</p>
      </footer>
    </div>
  );
}

export function AnonymousHint({ onDark = false }: { onDark?: boolean }) {
  const { user } = useAuth();
  if (user) return null;
  /* onDark: rendered inside the landing hero — reads the hero scene vars so
     it follows the theme (night scene in dark, day scene in light). */
  if (onDark) {
    return (
      <Link
        to="/login"
        className="press flex items-center gap-2 rounded-full border px-4 py-2 text-[13px] font-semibold hover:brightness-110"
        style={{
          borderColor: "var(--hero-hint-border)",
          background: "var(--hero-hint-bg)",
          color: "var(--hero-hint-color)",
          backdropFilter: "blur(6px)",
        }}
      >
        <UserCircle size={16} /> Sign in to join trips
      </Link>
    );
  }
  return (
    <Link
      to="/login"
      className="press neu-raised flex items-center gap-2 rounded-full border border-line-strong bg-glass-2 px-4 py-2 text-[13px] font-semibold text-ink hover:border-accent/40 hover:text-ink"
    >
      <UserCircle size={16} className="text-accent" /> Sign in to join trips
    </Link>
  );
}
