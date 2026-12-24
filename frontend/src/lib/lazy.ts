/** Code-split imports that survive a new deploy. */

import { lazy, type ComponentType, type LazyExoticComponent } from "react";

const RELOAD_KEY = "trailhunt_chunk_reload";

/**
 * After a deploy the old chunk names are gone, so an open tab reloads to get
 * the new ones. Only once a minute, never offline: a real fault must surface.
 */
export function loadChunk<T>(load: () => Promise<T>, reload = () => window.location.reload()): Promise<T> {
  return load().catch((error: unknown) => {
    const last = Number(sessionStorage.getItem(RELOAD_KEY) ?? 0);
    if (navigator.onLine === false || Date.now() - last < 60_000) throw error;
    sessionStorage.setItem(RELOAD_KEY, String(Date.now()));
    reload();
    return new Promise<T>(() => {});
  });
}

/* eslint-disable @typescript-eslint/no-explicit-any */
export function lazyNamed<M, K extends keyof M>(
  load: () => Promise<M>,
  name: K,
): LazyExoticComponent<M[K] extends ComponentType<any> ? M[K] : never> {
  type C = M[K] extends ComponentType<any> ? M[K] : never;
  return lazy(() => loadChunk(load).then((module) => ({ default: module[name] as C })));
}
