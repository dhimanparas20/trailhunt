/** The offline indicator, the saved-trips screen and the sync of queued ticks. */

import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useLocation } from "react-router-dom";
import { CloudSlash } from "@phosphor-icons/react";

import { API_BASE } from "../api/client";
import * as content from "../api/content";
import { useAuth } from "../auth/AuthContext";
import { flushTicks, savedTrips, usePendingCount, type Tick } from "../lib/offline";
import { setReachable, subscribeNetwork, useOnline } from "../lib/network";
import { useToast } from "./Toast";
import { EmptyState } from "./ui";

const sendTick = (tick: Tick) =>
  tick.kind === "item"
    ? content.toggleChecklistItem(tick.slug, tick.id, tick.value)
    : content.updateGeneralItem(tick.slug, tick.id, { done: tick.value });

const changes = (count: number) => `${count} ${count === 1 ? "change" : "changes"}`;

/** Sends queued ticks as soon as there is a signal, and keeps checking for one. */
export function OfflineSync() {
  const { user, offlineSession } = useAuth();
  const online = useOnline();
  const pending = usePendingCount();
  const queryClient = useQueryClient();
  const toast = useToast();
  const ready = Boolean(user) && !offlineSession;

  useEffect(() => {
    if (!ready || !pending) return;
    const sync = async () => {
      if (navigator.onLine === false) return;
      const { sent, refused } = await flushTicks(sendTick);
      if (refused) toast.error(`${changes(refused)} made offline could not be saved.`);
      if (sent || refused) {
        void queryClient.invalidateQueries({ queryKey: ["my-checklist"] });
        void queryClient.invalidateQueries({ queryKey: ["all-shared-items"] });
      }
    };
    void sync();
    const timer = window.setInterval(() => void sync(), 20_000);
    const unsubscribe = subscribeNetwork(() => void sync());
    return () => {
      window.clearInterval(timer);
      unsubscribe();
    };
  }, [ready, pending, online, queryClient, toast]);

  // A weak signal leaves the browser "online": ask the API until it answers.
  useEffect(() => {
    if (online) return;
    const timer = window.setInterval(() => {
      if (navigator.onLine === false) return;
      fetch(`${API_BASE}/ping/`, { cache: "no-store" }).then(
        () => setReachable(true),
        () => {},
      );
    }, 15_000);
    return () => window.clearInterval(timer);
  }, [online]);

  return null;
}

function TripLinks() {
  const trips = savedTrips();
  if (!trips.length) return null;
  return (
    <ul className="flex flex-wrap justify-center gap-2">
      {trips.map((trip) => (
        <li key={trip.slug}>
          <Link
            to={`/trek/${trip.slug}/checklist`}
            className="press inline-flex min-h-11 items-center rounded-full border border-line bg-glass-2 px-4 text-sm font-semibold text-ink"
          >
            {trip.title}
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function OfflineBanner() {
  const { offlineSession } = useAuth();
  const online = useOnline();
  const pending = usePendingCount();
  const { pathname } = useLocation();
  if (online && !pending) return null;
  return (
    <div className="mx-auto w-full max-w-6xl px-3 pt-2 sm:px-4">
      <div role="status" className="flex flex-col gap-2 rounded-2xl border border-warn/40 bg-warn/10 px-4 py-3 text-[13px] text-ink">
        <p className="flex items-start gap-2 font-semibold">
          <CloudSlash size={17} className="mt-0.5 shrink-0 text-warn" />
          <span>
            {online ? `Syncing ${changes(pending)}…` : "You're offline. Saved checklists and itineraries still work."}
            {!online && pending ? ` ${changes(pending)} waiting to sync.` : ""}
          </span>
        </p>
        {/* An offline start already lists them on the page itself. */}
        {!online && !offlineSession && !pathname.startsWith("/trek/") ? <TripLinks /> : null}
      </div>
    </div>
  );
}

/** Shown instead of pages that cannot work without signal. */
export function NeedsConnection() {
  return (
    <div className="flex flex-col gap-4">
      <EmptyState
        icon={<CloudSlash size={28} />}
        title="This page needs a connection"
        note="Trips you have opened before keep their checklist and itinerary on this device."
      />
      <TripLinks />
    </div>
  );
}
