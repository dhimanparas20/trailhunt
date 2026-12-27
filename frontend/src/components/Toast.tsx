/**
 * Toast system: types with icon + progress bar, auto-dismiss, aria-live.
 * (THEME.md 8.9: toasts instead of alert(); max a handful on screen.)
 */

import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import {
  CheckCircle,
  Info,
  Warning,
  X,
  XCircle,
} from "@phosphor-icons/react";

type ToastKind = "success" | "error" | "warning" | "info";

interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
}

interface ToastState {
  push: (kind: ToastKind, message: string) => void;
  success: (message: string) => void;
  error: (message: string) => void;
}

const ToastContext = createContext<ToastState | null>(null);

const KIND_STYLES: Record<ToastKind, string> = {
  success: "text-on border-on/35",
  error: "text-danger border-danger/35",
  warning: "text-warn border-warn/35",
  info: "text-info border-info/35",
};

const KIND_ICONS: Record<ToastKind, ReactNode> = {
  success: <CheckCircle size={18} weight="fill" />,
  error: <XCircle size={18} weight="fill" />,
  warning: <Warning size={18} weight="fill" />,
  info: <Info size={18} weight="fill" />,
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const counter = useRef(0);

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const push = useCallback(
    (kind: ToastKind, message: string) => {
      counter.current += 1;
      const id = counter.current;
      setToasts((current) => [...current.slice(-3), { id, kind, message }]);
      window.setTimeout(() => dismiss(id), 4200);
    },
    [dismiss],
  );

  // Stable, so showing a toast does not re-run effects that depend on it.
  const state = useMemo<ToastState>(
    () => ({
      push,
      success: (message) => push("success", message),
      error: (message) => push("error", message),
    }),
    [push],
  );

  return (
    <ToastContext.Provider value={state}>
      {children}
      <div
        aria-live="polite"
        className="fixed left-1/2 top-[max(14px,env(safe-area-inset-top))] z-70 flex w-[min(420px,calc(100vw-16px))] -translate-x-1/2 flex-col gap-2"
      >
        {toasts.map((toast) => (
          <div
            key={toast.id}
            className={`glass rise flex items-center gap-3 rounded-2xl border px-4 py-3 neu-raised-lg ${KIND_STYLES[toast.kind]}`}
          >
            {KIND_ICONS[toast.kind]}
            <p className="flex-1 text-sm text-ink">{toast.message}</p>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => dismiss(toast.id)}
              className="press rounded-lg p-1 text-muted hover:text-ink"
            >
              <X size={14} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastState {
  const context = useContext(ToastContext);
  if (!context) throw new Error("useToast must be used inside <ToastProvider>");
  return context;
}
