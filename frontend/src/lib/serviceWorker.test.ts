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

  it("does nothing on the dev server", () => {
    expect(worker([])(`${ORIGIN}/`, { mode: "navigate" })).toBe(false);
  });
});
