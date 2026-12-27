import { describe, expect, it, vi } from "vitest";

import source from "../../public/sw.js?raw";

const ORIGIN = "https://app.test";

/** Loads the worker as the build would ship it and returns its fetch handler. */
function worker(files: string[]) {
  const handlers: Record<string, (event: unknown) => void> = {};
  const self = { location: new URL(ORIGIN), addEventListener: (name: string, run: (event: unknown) => void) => (handlers[name] = run) };
  const built = source.replace('const BUILD = { version: "dev", files: [] };', `const BUILD = ${JSON.stringify({ version: "t", files })};`);
  const caches = { open: () => new Promise(() => {}), match: () => new Promise(() => {}) };
  new Function("self", "caches", "fetch", built)(self, caches, () => new Promise(() => {}));
  return (url: string, extra: Partial<{ method: string; mode: string }> = {}) => {
    const respondWith = vi.fn();
    handlers.fetch({ request: { url, method: "GET", mode: "cors", ...extra }, respondWith });
    return respondWith.mock.calls.length > 0;
  };
}

describe("service worker", () => {
  const handles = worker(["/index.html", "/assets/app.js"]);

  it("serves the app's own files and pages", () => {
    expect(handles(`${ORIGIN}/assets/app.js`)).toBe(true);
    expect(handles(`${ORIGIN}/trek/kk/checklist`, { mode: "navigate" })).toBe(true);
  });

  it.each([
    "https://api.test/api/token/refresh/",
    "https://api.test/api/v1/users/me/",
    "https://api.test/api/v1/connections/chat/3/",
    "https://api.test/api/v1/treks/kk/",
    `${ORIGIN}/api/v1/users/me/`,
    `${ORIGIN}/media/avatar.jpg`,
  ])("leaves %s to the network", (url) => {
    expect(handles(url)).toBe(false);
  });

  it("leaves writes and server pages alone", () => {
    expect(handles(`${ORIGIN}/assets/app.js`, { method: "POST" })).toBe(false);
    expect(handles(`${ORIGIN}/admin/`, { mode: "navigate" })).toBe(false);
    expect(handles(`${ORIGIN}/sitemap.xml`, { mode: "navigate" })).toBe(false);
  });

  it("keeps a large extra once it was used", () => {
    expect(handles(`${ORIGIN}/assets/leaflet-1.js`)).toBe(true);
    expect(handles("https://elsewhere.test/assets/leaflet-1.js")).toBe(false);
  });

  it("copies unchanged files from the last version and downloads the rest", async () => {
    const stores = new Map([["th-shell-old", new Map([[`${ORIGIN}/assets/same.js`, "saved"], [`${ORIGIN}/index.html`, "stale"]])]]);
    const caches = {
      keys: async () => [...stores.keys()],
      open: async (name: string) => {
        const store = stores.get(name) ?? new Map<string, string>();
        stores.set(name, store);
        return { put: async (url: string, body: string) => void store.set(url, body) };
      },
      match: async (url: string, { cacheName }: { cacheName: string }) => stores.get(cacheName)?.get(url),
    };
    const fetch = vi.fn(async (_url: string) => ({ ok: true }));
    const handlers: Record<string, (event: unknown) => void> = {};
    const self = {
      location: new URL(ORIGIN),
      addEventListener: (name: string, run: (event: unknown) => void) => (handlers[name] = run),
      skipWaiting: vi.fn(),
    };
    const files = ["/index.html", "/assets/same.js", "/assets/new.js"];
    const built = source.replace('const BUILD = { version: "dev", files: [] };', `const BUILD = ${JSON.stringify({ version: "new", files })};`);
    new Function("self", "caches", "fetch", built)(self, caches, fetch);

    let done: Promise<unknown> = Promise.resolve();
    handlers.install({ waitUntil: (work: Promise<unknown>) => (done = work) });
    await done;

    expect(fetch.mock.calls.map(([url]) => url).sort()).toEqual([`${ORIGIN}/assets/new.js`, `${ORIGIN}/index.html`]);
    expect(stores.get("th-shell-new")!.get(`${ORIGIN}/assets/same.js`)).toBe("saved");
    expect(stores.get("th-shell-new")!.size).toBe(3);
  });

  it("does nothing on the dev server", () => {
    expect(worker([])(`${ORIGIN}/`, { mode: "navigate" })).toBe(false);
  });
});
