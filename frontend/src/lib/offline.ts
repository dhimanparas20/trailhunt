/**
 * Offline copy of the trips I have opened: trip header, checklist, itinerary,
 * plus the ticks made without signal. It lives in localStorage, belongs to one
 * user id, and is wiped on logout. When a session merely expires, only the
 * unsent ticks stay, for the same person's next sign-in. Nothing is read or written unless the stored
 * owner matches the signed-in user. Never put auth or chat data in here.
 */

import { useSyncExternalStore } from "react";

import type { Me } from "../api/auth";
import type { ChecklistGroup, ChecklistItem, ChecklistResponse, GeneralItem } from "../api/content";
import { ApiError, type Page } from "../api/client";

export const OFFLINE_KEY = "trailhunt_offline";

export interface Tick {
  slug: string;
  /** "item": my packing list. "shared": an item the crew shares. */
  kind: "item" | "shared";
  id: number;
  value: boolean;
}

interface Store {
  owner: number;
  /** null once the session expired. */
  me: Me | null;
  trips: Record<string, Record<string, unknown>>;
  queue: Tick[];
}

/** The signed-in user id in this tab; null means signed out. */
let owner: number | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((listener) => listener());

function load(): Store | null {
  try {
    return JSON.parse(localStorage.getItem(OFFLINE_KEY) ?? "null") as Store | null;
  } catch {
    return null;
  }
}

/** The store, only when it is the signed-in user's. */
function mine(): Store | null {
  const store = load();
  return store && owner !== null && store.owner === owner ? store : null;
}

function save(store: Store) {
  try {
    localStorage.setItem(OFFLINE_KEY, JSON.stringify(store));
  } catch {
    /* storage full or blocked: the app still works online */
  }
  emit();
}

/** Only what is needed to show who is signed in: no contact or health details. */
function trimmed(me: Me): Me {
  const { display_name, avatar_url } = me.profile;
  return { id: me.id, email: "", first_name: me.first_name, last_name: "", profile: { display_name, avatar_url } as Me["profile"] };
}

export function openOffline(me: Me) {
  const previous = load();
  owner = me.id;
  const kept = previous?.owner === me.id ? previous : null;
  save({ owner: me.id, me: trimmed(me), trips: kept?.trips ?? {}, queue: kept?.queue ?? [] });
}

export function wipeOffline() {
  owner = null;
  try {
    localStorage.removeItem(OFFLINE_KEY);
  } catch {
    /* nothing stored */
  }
  emit();
}

/** The session ended by itself: drop the trips, keep what was never sent. */
export function expireOffline() {
  const store = load();
  if (!store?.queue.length) return wipeOffline();
  owner = null;
  save({ owner: store.owner, me: null, trips: {}, queue: store.queue });
}

/** Who was last signed in here, for starting up without signal. */
export function savedMe(): Me | null {
  return load()?.me ?? null;
}

export function savedTrips(): { slug: string; title: string }[] {
  return Object.entries(mine()?.trips ?? {}).flatMap(([slug, data]) => {
    const trek = data.trek as { title?: string } | undefined;
    return trek ? [{ slug, title: trek.title || slug }] : [];
  });
}

export function dropTrip(slug: string) {
  const store = mine();
  if (!store) return;
  delete store.trips[slug];
  store.queue = store.queue.filter((tick) => tick.slug !== slug);
  save(store);
}

function dropPart(slug: string, key: string) {
  const store = mine();
  if (!store || store.trips[slug]?.[key] === undefined) return;
  delete store.trips[slug][key];
  save(store);
}

function timeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new TypeError("Timed out")), ms);
    promise.then(resolve, reject).finally(() => clearTimeout(timer));
  });
}

/**
 * Network first, saved copy when the API cannot be reached. A 403 or 404 for the
 * trip itself means it is no longer mine, so all of it goes; for one part of it
 * (a deleted file) only that part does.
 */
export async function offlineFirst<T>(
  slug: string,
  key: string,
  fetcher: () => Promise<T>,
  overlay: (data: T) => T = (data) => data,
): Promise<T> {
  const askedBy = owner;
  const cached = mine()?.trips[slug]?.[key] as T | undefined;
  try {
    const fresh = await (cached === undefined ? fetcher() : timeout(fetcher(), 8000));
    const store = mine();
    // The account may have changed while the request was in flight.
    if (store && askedBy === owner) {
      (store.trips[slug] ??= {})[key] = fresh;
      save(store);
    }
    return overlay(fresh);
  } catch (error) {
    if (error instanceof ApiError && (error.status === 403 || error.status === 404)) {
      if (key === "trek") dropTrip(slug);
      else dropPart(slug, key);
    }
    const rejected = error instanceof ApiError && error.status < 500 && error.status !== 429;
    if (rejected || cached === undefined || askedBy !== owner || !mine()) throw error;
    return overlay(cached);
  }
}

/* --------------------------------- ticks ---------------------------------- */

const same = (a: Tick, b: Tick) => a.slug === b.slug && a.kind === b.kind && a.id === b.id;

export function pendingTicks(): Tick[] {
  return mine()?.queue ?? [];
}

/** One entry per item: the last value wins. */
export function queueTick(tick: Tick) {
  const store = mine();
  if (!store) return;
  store.queue = [...store.queue.filter((entry) => !same(entry, tick)), tick];
  save(store);
}

export function forgetTick(tick: Tick) {
  const store = mine();
  if (!store || !store.queue.some((entry) => same(entry, tick))) return;
  store.queue = store.queue.filter((entry) => !same(entry, tick));
  save(store);
}

const queued = (slug: string, kind: Tick["kind"]) =>
  new Map(pendingTicks().filter((tick) => tick.slug === slug && tick.kind === kind).map((tick) => [tick.id, tick.value]));

/** My checklist with unsynced ticks applied, counts included. */
export function applyChecklist(slug: string, data: ChecklistResponse): ChecklistResponse {
  const items = queued(slug, "item");
  const shared = queued(slug, "shared");
  if (!items.size && !shared.size) return data;
  let change = 0;
  const tick = (item: ChecklistItem) => {
    const value = items.get(item.id);
    if (value === undefined || value === item.checked) return item;
    change += value ? 1 : -1;
    return { ...item, checked: value };
  };
  const next = (data.items as (ChecklistItem | ChecklistGroup)[]).map((entry) => {
    if (!("items" in entry)) return tick(entry);
    const before = change;
    const groupItems = entry.items.map(tick);
    return { ...entry, items: groupItems, packed: entry.packed + change - before };
  }) as ChecklistResponse["items"];
  return {
    ...data,
    items: next,
    progress: { ...data.progress, packed: data.progress.packed + change },
    general_items: data.general_items.map((item) => ({ ...item, done: shared.get(item.id) ?? item.done })),
  };
}

export function applyShared(slug: string, page: Page<GeneralItem>): Page<GeneralItem> {
  const shared = queued(slug, "shared");
  if (!shared.size) return page;
  return { ...page, items: page.items.map((item) => ({ ...item, done: shared.get(item.id) ?? item.done })) };
}

let flushing: Promise<{ sent: number; refused: number }> | null = null;

/** Send queued ticks in order. Stops at the first network or server error. */
export function flushTicks(send: (tick: Tick) => Promise<unknown>) {
  flushing ??= (async () => {
    let sent = 0;
    let refused = 0;
    for (const tick of pendingTicks()) {
      try {
        await send(tick);
        sent += 1;
      } catch (error) {
        const status = error instanceof ApiError ? error.status : 0;
        if (status < 400 || status >= 500 || status === 401 || status === 408 || status === 429) break;
        refused += 1;
      }
      // Keep it if the item was ticked again while this one was on its way.
      const latest = pendingTicks().find((entry) => same(entry, tick));
      if (latest?.value === tick.value) forgetTick(tick);
    }
    return { sent, refused };
  })().finally(() => {
    flushing = null;
  });
  return flushing;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

export function usePendingCount(): number {
  return useSyncExternalStore(subscribe, () => pendingTicks().length);
}
