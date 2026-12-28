/** What the admins tell everyone: notices, and parts of the site that are paused. */

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Info, Warning, X } from "@phosphor-icons/react";

import { api } from "../api/client";

interface Site {
  alerts: { id: number; level: "INFO" | "WARNING" | "URGENT"; title: string; body: string }[];
  paused: { signups: boolean; trips: boolean; joins: boolean; message: string };
}

const CLOSED_KEY = "trailhunt_closed_notices";
const TONES = { INFO: "text-info", WARNING: "text-warn", URGENT: "text-danger" };

function closedIds(): number[] {
  try {
    const kept = JSON.parse(sessionStorage.getItem(CLOSED_KEY) ?? "[]") as unknown;
    return Array.isArray(kept) ? (kept as number[]) : [];
  } catch {
    return [];
  }
}

export function pausedText({ signups, trips, joins, message }: Site["paused"]): string {
  const parts = [signups && "new accounts", trips && "new trips", joins && "joining trips"].filter(Boolean) as string[];
  if (!parts.length) return "";
  const list = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : parts[0];
  return `${list.charAt(0).toUpperCase()}${list.slice(1)} ${parts.length > 1 || !joins ? "are" : "is"} paused for now.${message ? ` ${message}` : ""}`;
}

export function SiteNotice() {
  const [closed, setClosed] = useState(closedIds);
  const { data } = useQuery({
    queryKey: ["site"],
    queryFn: () => api<Site>("/api/v1/site/", { auth: false }),
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
    retry: false,
  });
  if (!data) return null;
  const paused = pausedText(data.paused);
  const alerts = data.alerts.filter((alert) => !closed.includes(alert.id));
  if (!paused && !alerts.length) return null;
  const close = (id: number) => {
    const next = [...closed, id];
    setClosed(next);
    sessionStorage.setItem(CLOSED_KEY, JSON.stringify(next));
  };
  return (
    <div className="relative z-10 mx-auto flex w-full max-w-6xl flex-col gap-2 px-4 pt-4">
      {paused ? (
        <p role="status" className="glass flex items-start gap-2.5 rounded-2xl px-4 py-3 text-sm text-ink"><Warning size={18} weight="fill" className="mt-0.5 shrink-0 text-warn" /> {paused}</p>
      ) : null}
      {alerts.map((alert) => (
        <div key={alert.id} role={alert.level === "URGENT" ? "alert" : "status"} className="glass flex items-start gap-2.5 rounded-2xl py-2 pr-2 pl-4 text-sm">
          <span className={`mt-1.5 shrink-0 ${TONES[alert.level]}`}>{alert.level === "INFO" ? <Info size={18} weight="fill" /> : <Warning size={18} weight="fill" />}</span>
          <p className="min-w-0 flex-1 py-1 break-words text-ink-2"><b className="text-ink">{alert.title}</b> {alert.body}</p>
          <button type="button" aria-label={`Close notice: ${alert.title}`} onClick={() => close(alert.id)} className="press flex size-9 shrink-0 items-center justify-center rounded-xl text-muted hover:text-ink"><X size={15} /></button>
        </div>
      ))}
    </div>
  );
}
