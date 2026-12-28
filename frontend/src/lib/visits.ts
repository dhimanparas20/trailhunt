/**
 * Counts page views and searches for the admin panel. No cookies and no id is
 * stored here; the server makes an anonymous one that changes every day.
 */

import { useEffect } from "react";
import { useLocation } from "react-router-dom";

import { api } from "../api/client";

/** Browsers that signed in to the panel are the team's own and don't count. */
const SKIP_KEY = "trailhunt_no_count";

export function dontCountMe() {
  localStorage.setItem(SKIP_KEY, "1");
}

const skipped = () => localStorage.getItem(SKIP_KEY) === "1";

function send(body: Record<string, unknown>) {
  if (skipped()) return;
  // Counting must never disturb the page.
  void api("/api/v1/site/visit/", { method: "POST", body, keepalive: true }).catch(() => {});
}

let first = true;
let last = "";

/** How long this page load took, once it is finished. */
function loadTime(): number {
  const entry = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
  return entry ? Math.round(entry.domContentLoadedEventEnd) : 0;
}

export function countVisit(path: string, search: string) {
  if (path.startsWith("/admin") || path === last) return;
  last = path;
  const campaign = new URLSearchParams(search);
  send({
    path,
    ...(first
      ? { first: true, referrer: document.referrer.slice(0, 500), campaign: (campaign.get("utm_source") ?? campaign.get("ref") ?? "").slice(0, 100), load_ms: loadTime() }
      : {}),
  });
  first = false;
}

/** One view per address the visitor settles on; redirects pass through too fast. */
export function VisitCounter() {
  const { pathname, search } = useLocation();
  useEffect(() => {
    const timer = window.setTimeout(() => countVisit(pathname, search), 400);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);
  return null;
}

export function countSearch(term: string, results: number) {
  send({ kind: "search", term: term.slice(0, 200), results });
}
