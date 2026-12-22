/**
 * UI kit: Button, Input, GlassCard, Badge, Stat, Avatar, Skeleton, EmptyState,
 * Spinner, ConfirmDialog, Pagination — one place, glass styling.
 */

import { useEffect, useRef, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from "react";
import { CaretLeft, CaretRight, Star as StarIcon } from "@phosphor-icons/react";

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
  /* Theme-aware primary (frosted white on dark / dark ink on light) via .btn-primary. */
  primary: "btn-primary font-semibold btn-primary-glow hover:brightness-[1.03] active:neu-pressed",
  secondary:
    "border-line bg-glass-2 text-ink neu-raised hover:bg-glass-3 hover:border-line-strong active:neu-pressed",
  danger:
    "border-danger/40 bg-danger/10 text-danger neu-raised hover:bg-danger/20 active:neu-pressed",
  ghost: "border-transparent bg-transparent text-ink-2 hover:text-ink hover:bg-glass-2",
};

export function Button({ variant = "secondary", busy, full, className = "", children, disabled, ...rest }: ButtonProps) {
  return (
    <button
      {...rest}
      disabled={disabled || busy}
      className={`press inline-flex min-h-11 items-center justify-center gap-2 rounded-xl px-5 text-[15px] ${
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
      {label ? <span className="mb-1.5 block text-[12.5px] font-semibold text-ink-2">{label}</span> : null}
      <span className="relative block">
        {icon ? <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-muted">{icon}</span> : null}
        <input
          {...rest}
          className={`w-full rounded-xl border border-transparent bg-glass-3/40 neu-inset px-4 py-3 text-[15px] text-ink placeholder:text-muted focus:border-accent/40 focus:outline-none focus:ring-3 focus:ring-accent/20 ${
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
      {label ? <span className="mb-1.5 block text-[12.5px] font-semibold text-ink-2">{label}</span> : null}
      <textarea
        {...rest}
        className={`w-full rounded-xl border border-transparent bg-glass-3/40 neu-inset px-4 py-3 text-[15px] text-ink placeholder:text-muted focus:border-accent/40 focus:outline-none focus:ring-3 focus:ring-accent/20 ${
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
      {label ? <span className="mb-1.5 block text-[12.5px] font-semibold text-ink-2">{label}</span> : null}
      <select
        {...rest}
        className="w-full appearance-none rounded-xl border border-transparent bg-glass-3/40 neu-inset px-4 py-3 text-[15px] text-ink focus:border-accent/40 focus:outline-none focus:ring-3 focus:ring-accent/20"
      >
        {children}
      </select>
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
      className={`glass neu-raised rounded-2xl border border-line ${padded ? "p-5" : ""} ${className}`}
    >
      {children}
    </div>
  );
}

export function SectionTitle({ icon, children }: { icon?: ReactNode; children: ReactNode }) {
  return (
    <h2 className="mb-4 flex items-center gap-2.5 text-xl font-bold tracking-tight text-ink">
      {icon ? <span className="text-accent">{icon}</span> : null}
      {children}
    </h2>
  );
}

/* ---------------------------------- Badge --------------------------------- */

type BadgeTone = "accent" | "on" | "danger" | "warn" | "info" | "muted";

const BADGE_TONES: Record<BadgeTone, string> = {
  accent: "bg-accent/15 text-accent border-accent/30",
  on: "bg-on/15 text-on border-on/30",
  danger: "bg-danger/15 text-danger border-danger/30",
  warn: "bg-warn/15 text-warn border-warn/30",
  info: "bg-info/15 text-info border-info/30",
  muted: "bg-glass-2 text-muted border-line",
};

export function Badge({ tone = "muted", children }: { tone?: BadgeTone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold ${BADGE_TONES[tone]}`}>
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
  const [broken, setBroken] = useState(false);
  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");

  if (url && !broken) {
    return (
      <img
        src={url}
        alt={name}
        width={size}
        height={size}
        onError={() => setBroken(true)}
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
  return <div className={`th-shimmer rounded-xl bg-glass-3 ${className}`} />;
}

export function EmptyState({ icon, title, note }: { icon?: ReactNode; title: string; note?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-line px-6 py-12 text-center">
      {icon ? <span className="text-muted">{icon}</span> : null}
      <p className="font-semibold text-ink-2">{title}</p>
      {note ? <p className="max-w-sm text-sm text-muted">{note}</p> : null}
    </div>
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
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (open) cancelRef.current?.focus();
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onCancel]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={onCancel}
      className="fixed inset-0 z-40 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
    >
      <GlassCard className="rise neu-raised-lg w-full max-w-sm" onClick={(event) => event.stopPropagation()}>
        <p className="text-lg font-bold text-ink">{title}</p>
        {note ? <p className="mt-2 text-sm text-ink-2">{note}</p> : null}
        <div className="mt-5 flex gap-3">
          <Button ref={cancelRef} full onClick={onCancel}>
            Cancel
          </Button>
          <Button full variant={danger ? "danger" : "primary"} busy={busy} onClick={(event) => { event.stopPropagation(); onConfirm(); }}>
            {confirmLabel}
          </Button>
        </div>
      </GlassCard>
    </div>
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
