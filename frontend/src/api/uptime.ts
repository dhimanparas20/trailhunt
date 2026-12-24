/** Public status of the site: GET /api/v1/uptime/. */

import { api } from "./client";

export type PartState = "up" | "down" | "skipped";
export type RunOutcome = "ok" | "failed" | "running" | "other";
export interface Run {
  t: string;
  outcome: RunOutcome;
}

export interface Uptime {
  ok: boolean;
  checked_at: string | null;
  parts: { key: string; name: string; state: PartState; days: { date: string; up: number; bad: number }[] }[];
  checks: ({ t: string; ms: number } & Record<string, PartState | string | number>)[];
  problems: { t: string; part: string; to: PartState }[];
  version: string;
  built_at: string | null;
  releases: { version: string; t: string }[];
  /** Null unless the server has a GitHub token. */
  delivery: { tests: Run[]; outside: { ok: number; failed: number } } | null;
}

export function getUptime() {
  return api<Uptime>("/api/v1/uptime/", { auth: false });
}
