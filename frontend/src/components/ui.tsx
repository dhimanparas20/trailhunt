/**
 * UI kit: Button, Input, GlassCard, Badge, Stat, Avatar, Skeleton, EmptyState,
 * LoadError, Spinner, Dialog, ConfirmDialog, Pagination — one place, glass styling.
 */

import { useEffect, useRef, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from "react";
import { createPortal } from "react-dom";
import { CaretDown, CaretLeft, CaretRight, Star as StarIcon, X } from "@phosphor-icons/react";

/* --------------------------------- Button -------------------------------- */

type ButtonVariant = "primary" | "secondary" | "danger" | "ghost";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  busy?: boolean;
  full?: boolean;
  /** React 19: ref is a regular prop for function components. */
  ref?: React.Ref<HTMLButtonElement>;
}

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary: "btn-primary font-semibold hover:brightness-[1.06]",
  secondary:
    "bg-panel font-semibold text-ink neu-raised hover:text-accent active:neu-pressed",
  danger:
    "bg-panel font-semibold text-danger neu-raised hover:bg-danger/10 active:neu-pressed",
  ghost: "bg-transparent font-semibold text-ink-2 hover:text-ink hover:bg-glass-2",
};

export function Button({ variant = "secondary", busy, full, className = "", children, disabled, ...rest }: ButtonProps) {
  return (
    <button
      {...rest}
      disabled={disabled || busy}
      className={`press inline-flex min-h-11 items-center justify-center gap-2 rounded-2xl px-5 text-[15px] whitespace-nowrap ${
        full ? "w-full" : ""
      } ${BUTTON_VARIANTS[variant]} disabled:cursor-not-allowed disabled:opacity-60 ${className}`}
    >
      {busy ? <Spinner /> : children}
    </button>
  );
}

export function Spinner() {
  return (
    <span
      aria-hidden="true"
      className="inline-block size-4 animate-spin rounded-full border-2 border-current border-t-transparent"
    />
  );
}

/* ---------------------------------- Input --------------------------------- */

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: ReactNode;
  hint?: string;
  error?: string;
  icon?: ReactNode;
}

export function Input({ label, hint, error, icon, className = "", ...rest }: InputProps) {
  return (
    <label className={`block ${className}`}>
      {label ? <span className="mb-1.5 block text-[13px] font-semibold text-ink-2">{label}</span> : null}
      <span className="relative block">
        {icon ? <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-muted">{icon}</span> : null}
        <input
          {...rest}
          className={`w-full rounded-2xl border border-transparent well px-4 py-3 text-[15px] text-ink placeholder:text-muted focus:border-accent/40 focus:outline-none focus:ring-3 focus:ring-accent/20 ${
            icon ? "pl-11" : ""
          } ${error ? "!border-danger/60" : ""}`}
        />
      </span>
      {error ? <span className="mt-1.5 block text-xs text-danger">{error}</span> : null}
      {!error && hint ? <span className="mt-1.5 block text-xs text-muted">{hint}</span> : null}
    </label>
  );
}

export function Textarea({
  label,
  hint,
  error,
  className = "",
  ...rest
}: TextareaHTMLAttributes<HTMLTextAreaElement> & { label?: ReactNode; hint?: string; error?: string }) {
  return (
    <label className={`block ${className}`}>
      {label ? <span className="mb-1.5 block text-[13px] font-semibold text-ink-2">{label}</span> : null}
      <textarea
        {...rest}
        className={`w-full rounded-2xl border border-transparent well px-4 py-3 text-[15px] text-ink placeholder:text-muted focus:border-accent/40 focus:outline-none focus:ring-3 focus:ring-accent/20 ${
          error ? "!border-danger/60" : ""
        }`}
      />
      {error ? <span className="mt-1.5 block text-xs text-danger">{error}</span> : null}
      {!error && hint ? <span className="mt-1.5 block text-xs text-muted">{hint}</span> : null}
    </label>
  );
}

export function Select({
  label,
  children,
  className = "",
  ...rest
}: InputHTMLAttributes<HTMLSelectElement> & { label?: ReactNode; children: ReactNode }) {
  return (
    <label className={`block ${className}`}>
      {label ? <span className="mb-1.5 block text-[13px] font-semibold text-ink-2">{label}</span> : null}
      <span className="relative block">
        <select
          {...rest}
          className="w-full cursor-pointer appearance-none truncate rounded-2xl border border-transparent well py-3 pr-10 pl-4 text-[15px] text-ink focus:border-accent/40 focus:outline-none focus:ring-3 focus:ring-accent/20 [&>option]:bg-panel"
        >
          {children}
        </select>
        <CaretDown
          size={14}
          weight="bold"
          aria-hidden="true"
          className="pointer-events-none absolute top-1/2 right-3.5 -translate-y-1/2 text-muted"
        />
      </span>
    </label>
  );
}

/* --------------------------------- Surfaces ------------------------------- */

export function GlassCard({
  className = "",
  children,
  padded = true,
  onClick,
}: {
  className?: string;
  children: ReactNode;
  padded?: boolean;
  onClick?: (event: React.MouseEvent<HTMLDivElement>) => void;
}) {
  return (
    <div
      onClick={onClick}
      className={`surface rounded-3xl ${padded ? "p-5 sm:p-6" : ""} ${className}`}
    >
      {children}
    </div>
  );
}

/** Large heading for marketing sections; SectionTitle is the in-card one. */
export function SectionHead({ title, note, action }: { title: string; note?: string; action?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3 sm:mb-8">
      <div>
        <h2 className="text-[clamp(1.75rem,5vw,2.6rem)] leading-tight font-extrabold tracking-[-0.025em] text-ink">{title}</h2>
        {note ? <p className="mt-1.5 max-w-xl text-base text-ink-2">{note}</p> : null}
      </div>
      {action}
    </header>
  );
}

export function SectionTitle({ icon, children }: { icon?: ReactNode; children: ReactNode }) {
  return (
    <h2 className="mb-4 flex items-center gap-3 text-xl font-bold tracking-tight text-ink">
      {icon ? (
        <span aria-hidden="true" className="neu-xs flex size-9 shrink-0 items-center justify-center rounded-xl bg-panel text-accent">
          {icon}
        </span>
      ) : null}
      {children}
    </h2>
  );
}

/* ---------------------------------- Badge --------------------------------- */

type BadgeTone = "accent" | "on" | "danger" | "warn" | "info" | "muted";

const BADGE_TONES: Record<BadgeTone, string> = {
  accent: "bg-accent/15 text-accent",
  on: "bg-on/15 text-on",
  danger: "bg-danger/15 text-danger",
  warn: "bg-warn/15 text-warn",
  info: "bg-info/15 text-info",
  muted: "bg-glass-3 text-ink-2",
};

export function Badge({ tone = "muted", children }: { tone?: BadgeTone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11.5px] font-semibold whitespace-nowrap ${BADGE_TONES[tone]}`}>
      {children}
    </span>
  );
}

export const STATUS_TONES: Record<string, BadgeTone> = {
  DRAFT: "muted",
  PLANNING: "accent",
  CONFIRMED: "on",
  ONGOING: "on",
  COMPLETED: "info",
  CANCELLED: "danger",
};

export const DIFFICULTY_TONES: Record<string, BadgeTone> = {
  EASY: "on",
  MODERATE: "info",
  HARD: "warn",
  EXTREME: "danger",
};

/* ---------------------------------- Stat ---------------------------------- */

export function StarRow({ rating, size = 15 }: { rating: number; size?: number }) {
  return (
    <span className="inline-flex items-center gap-0.5" aria-label={`${rating} out of 5 stars`}>
      {[1, 2, 3, 4, 5].map((slot) => (
        <StarIcon
          key={slot}
          size={size}
          weight={slot <= rating ? "fill" : "regular"}
          className={slot <= rating ? "text-warn" : "text-muted"}
        />
      ))}
    </span>
  );
}

export function Stat({ label, value, icon }: { label: string; value: string | number; icon?: ReactNode }) {
  return (
    <GlassCard className="min-w-0">
      {icon ? <span className="text-accent">{icon}</span> : null}
      <p className="tabular mt-2 text-[26px] leading-none font-bold text-ink">{value}</p>
      <p className="mt-1.5 text-xs font-semibold tracking-wide text-muted uppercase">{label}</p>
    </GlassCard>
  );
}

/* ---------------------------------- Avatar -------------------------------- */

export function Avatar({ name, url, size = 40 }: { name: string; url?: string | null; size?: number }) {
  // The address that failed, so a new picture gets its own try.
  const [broken, setBroken] = useState<string | null>(null);
  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");

  if (url && broken !== url) {
    return (
      <img
        src={url}
        alt={name}
        width={size}
        height={size}
        onError={() => setBroken(url)}
        className="shrink-0 rounded-full border border-line object-cover"
        style={{ width: size, height: size }}
      />
    );
  }
  return (
    <span
      aria-hidden="true"
      className="flex shrink-0 items-center justify-center rounded-full border border-line bg-linear-to-b from-accent/25 to-accent-strong/20 font-semibold text-accent"
      style={{ width: size, height: size, fontSize: size * 0.34 }}
    >
      {initials || "?"}
    </span>
  );
}

/* --------------------------- Skeleton & empty state ------------------------ */

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`th-shimmer rounded-3xl bg-glass-3 ${className}`} />;
}

export function EmptyState({ icon, title, note }: { icon?: ReactNode; title: string; note?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 well rounded-3xl px-6 py-14 text-center">
      {icon ? <span className="surface mb-2 flex size-16 items-center justify-center rounded-2xl text-accent">{icon}</span> : null}
      <p className="font-display text-lg font-bold text-ink">{title}</p>
      {note ? <p className="max-w-sm text-sm text-muted">{note}</p> : null}
    </div>
  );
}

/** A list or page that failed to load: never shown as "empty". */
export function LoadError({
  title = "Couldn't load this",
  note = "Check your connection, then try again.",
  onRetry,
  busy,
}: {
  title?: string;
  note?: string;
  onRetry: () => void;
  busy?: boolean;
}) {
  return (
    <div role="alert" className="well flex flex-col items-center gap-2 rounded-3xl px-6 py-10 text-center">
      <p className="font-display text-lg font-bold text-ink">{title}</p>
      <p className="max-w-sm text-sm text-muted">{note}</p>
      <Button className="mt-3" busy={busy} onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}

/* ---------------------------------- Dialog --------------------------------- */

/** Open dialogs, oldest first: only the last one reacts to the keyboard. */
const openDialogs: object[] = [];

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), video[controls], [tabindex]:not([tabindex="-1"])';

/**
 * The one dialog: portaled to <body>, traps and restores focus, locks page
 * scroll and closes on Escape or a tap outside. Render it only while open.
 */
export function Dialog({
  title,
  onClose,
  children,
  header = true,
  className = "max-w-sm",
  bare = false,
}: {
  /** Names the dialog; also its visible heading unless `header` is false. */
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** False when the content brings its own heading and close button. */
  header?: boolean;
  className?: string;
  /** No card, on a near-black backdrop: for photos and videos. */
  bare?: boolean;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });
  const [opener] = useState(() => document.activeElement as HTMLElement | null);
  // A drag that starts inside (selecting text) and ends outside is not a tap outside.
  const startedOutside = useRef(true);

  useEffect(() => {
    const self = {};
    const root = document.documentElement;
    if (openDialogs.length === 0) {
      const scrollbar = window.innerWidth - root.clientWidth;
      root.style.overflow = "hidden";
      if (scrollbar > 0) root.style.paddingRight = `${scrollbar}px`;
    }
    openDialogs.push(self);

    const node = panel.current!;
    if (!node.contains(document.activeElement)) {
      (node.querySelector<HTMLElement>("[data-autofocus]") ?? node).focus({ preventScroll: true });
    }

    const onKey = (event: KeyboardEvent) => {
      if (openDialogs[openDialogs.length - 1] !== self) return;
      if (event.key === "Escape") {
        event.stopPropagation();
        close.current();
        return;
      }
      if (event.key !== "Tab") return;
      const stops = [...node.querySelectorAll<HTMLElement>(FOCUSABLE)];
      const first = stops[0] ?? node;
      const last = stops[stops.length - 1] ?? node;
      const active = document.activeElement;
      if (!node.contains(active) || active === (event.shiftKey ? first : last) || (event.shiftKey && active === node)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      openDialogs.splice(openDialogs.indexOf(self), 1);
      if (openDialogs.length === 0) {
        root.style.overflow = "";
        root.style.paddingRight = "";
      }
      if (opener?.isConnected) opener.focus({ preventScroll: true });
    };
  }, [opener]);

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      className={`scrim ${bare ? "scrim-dark" : ""}`}
      onMouseDown={(event) => {
        startedOutside.current = event.target === event.currentTarget;
      }}
      onClick={(event) => {
        // Portaled clicks still bubble through React: keep them off card links.
        event.stopPropagation();
        if (event.target === event.currentTarget && startedOutside.current) onClose();
        startedOutside.current = true;
      }}
    >
      <div
        ref={panel}
        tabIndex={-1}
        className={`w-full outline-none ${bare ? "" : "surface rise rounded-3xl p-5 sm:p-6"} ${className}`}
      >
        {header ? (
          <div className="flex items-start justify-between gap-3">
            <p className="min-w-0 text-lg font-bold break-words text-ink">{title}</p>
            <button
              type="button"
              aria-label="Close"
              onClick={onClose}
              className="press -mt-2 -mr-2 flex size-11 shrink-0 items-center justify-center rounded-xl text-muted hover:text-ink"
            >
              <X size={17} />
            </button>
          </div>
        ) : null}
        {children}
      </div>
    </div>,
    document.body,
  );
}

/* ------------------------------- ConfirmDialog ----------------------------- */

export function ConfirmDialog({
  open,
  title,
  note,
  confirmLabel = "Confirm",
  danger,
  busy,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  note?: string;
  confirmLabel?: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (!open) return null;
  return (
    <Dialog title={title} header={false} onClose={onCancel}>
      <p className="text-lg font-bold break-words text-ink">{title}</p>
      {note ? <p className="mt-2 text-sm text-ink-2">{note}</p> : null}
      <div className="mt-5 flex gap-3">
        <Button data-autofocus full onClick={onCancel}>
          Cancel
        </Button>
        <Button full variant={danger ? "danger" : "primary"} busy={busy} onClick={onConfirm}>
          {confirmLabel}
        </Button>
      </div>
    </Dialog>
  );
}

/* -------------------------------- Pagination ------------------------------- */

export function Pagination({ page, pages, onPage }: { page: number; pages: number; onPage: (page: number) => void }) {
  if (pages <= 1) return null;
  return (
    <nav className="mt-6 flex items-center justify-center gap-3" aria-label="Pagination">
      <Button variant="secondary" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page">
        <CaretLeft size={16} />
      </Button>
      <span className="tabular text-sm text-ink-2">
        Page {page} of {pages}
      </span>
      <Button variant="secondary" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page">
        <CaretRight size={16} />
      </Button>
    </nav>
  );
}
