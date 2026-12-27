/* TrailHunt service worker: opens the app without signal, and web push.
   It only ever stores the app's own files and fonts, never API responses, so
   nothing personal (auth, chats, trips) is held here.
   The push payload contract (from backend notifications/services.py):
   { title, body, url, tag } */

// Filled in by the build (vite.config.ts). Empty on the dev server: no caching.
const BUILD = { version: "dev", files: [] };

const SHELL = `th-shell-${BUILD.version}`;
const FONTS = "th-fonts";
// Built files carry a hash of their content: a saved one is never out of date.
const HASHED = /^\/assets\//;
const PRECACHE = new Set(BUILD.files.map((file) => new URL(file, self.location.origin).href));
const INDEX = new URL("/index.html", self.location.origin).href;

self.addEventListener("install", (event) => {
  event.waitUntil(precache().then(() => self.skipWaiting()));
});

async function precache() {
  if (!PRECACHE.size) return;
  const cache = await caches.open(SHELL);
  const older = (await caches.keys()).filter((name) => name.startsWith("th-shell-") && name !== SHELL);
  await Promise.all(
    [...PRECACHE].map(async (url) => {
      try {
        // A release changes a few files; the rest are copied, not downloaded.
        for (const name of HASHED.test(new URL(url).pathname) ? older : []) {
          const saved = await caches.match(url, { cacheName: name, ignoreVary: true });
          if (saved) return await cache.put(url, saved);
        }
        const response = await fetch(url, { cache: "reload" });
        if (!response.ok) throw new Error(`${response.status} for ${url}`);
        await cache.put(url, response);
      } catch (error) {
        // A missing own file fails the install, so the old version stays.
        if (new URL(url).origin === self.location.origin) throw error;
      }
    }),
  );
}

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((name) => name.startsWith("th-shell-") && name !== SHELL).map((name) => caches.delete(name))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET" || !PRECACHE.size) return;
  const url = new URL(request.url);
  if (url.hostname === "fonts.googleapis.com" || url.hostname === "fonts.gstatic.com") {
    event.respondWith(fromCacheFirst(request, FONTS));
  } else if (request.mode === "navigate") {
    if (url.origin === self.location.origin && !/^\/(api|admin|media|static|sitemap\.xml)/.test(url.pathname)) {
      event.respondWith(page(request));
    }
  } else if (PRECACHE.has(url.href) || (url.origin === self.location.origin && HASHED.test(url.pathname))) {
    // Large extras such as the map are saved the first time they are used.
    event.respondWith(fromCacheFirst(request, SHELL));
  }
});

/** Latest page when the network answers quickly, the saved shell otherwise. */
async function page(request) {
  const saved = await caches.match(INDEX, { cacheName: SHELL });
  const controller = new AbortController();
  const timer = saved ? setTimeout(() => controller.abort(), 3000) : undefined;
  try {
    const response = await fetch(request, { signal: controller.signal });
    return response.status >= 500 && saved ? saved : response;
  } catch (error) {
    if (saved) return saved;
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

async function fromCacheFirst(request, name) {
  const cache = await caches.open(name);
  // Vary is ignored: these files are the same for every origin and encoding.
  const saved = await cache.match(request.url, { ignoreVary: true });
  if (saved) return saved;
  const response = await fetch(request);
  if (response.ok || response.type === "opaque") cache.put(request.url, response.clone());
  return response;
}

self.addEventListener("push", (event) => {
  let payload = { title: "TrailHunt", body: "Something new on your trip.", url: "/dashboard", tag: "trailhunt" };
  try {
    if (event.data) payload = { ...payload, ...event.data.json() };
  } catch (error) {
    if (event.data) payload.body = event.data.text().slice(0, 180);
  }
  event.waitUntil(
    self.registration.showNotification(payload.title, {
      body: payload.body,
      tag: payload.tag, // same-event notifications replace, not stack
      icon: "/icons/icon-192.png",
      badge: "/favicon.svg",
      data: { url: payload.url },
      vibrate: [80, 40, 80],
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/dashboard";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clientList) => {
      for (const client of clientList) {
        if (client.url.includes(self.location.origin) && "focus" in client) {
          client.navigate(url).catch(() => null);
          return client.focus();
        }
      }
      return self.clients.openWindow(url);
    }),
  );
});
