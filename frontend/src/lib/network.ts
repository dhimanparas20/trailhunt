/** Is the API reachable? `navigator.onLine` alone misses a weak signal. */

import { useSyncExternalStore } from "react";

let reachable = true;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((listener) => listener());

export function setReachable(next: boolean) {
  if (next === reachable) return;
  reachable = next;
  emit();
}

export function isOnline(): boolean {
  return reachable && navigator.onLine !== false;
}

export function subscribeNetwork(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

if (typeof window !== "undefined") {
  window.addEventListener("online", () => {
    reachable = true;
    emit();
  });
  window.addEventListener("offline", emit);
}

export function useOnline(): boolean {
  return useSyncExternalStore(subscribeNetwork, isOnline);
}
