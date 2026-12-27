/**
 * Browser notification helpers: permission, service-worker push
 * subscription, and state inspection — all browser-local.
 */

import * as api from "../api/notifications";

const SW_PATH = "/sw.js";

/** Base64 URL → Uint8Array (applicationServerKey for pushManager.subscribe). */
function urlBase64ToBytes(raw: string): Uint8Array<ArrayBuffer> {
  const padding = "=".repeat((4 - (raw.length % 4)) % 4);
  const base64 = (raw + padding).replace(/-/g, "+").replace(/_/g, "/");
  const binary = atob(base64);
  const buffer = new ArrayBuffer(binary.length);
  const bytes = new Uint8Array(buffer);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

export async function ensureServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (!("serviceWorker" in navigator)) return null;
  try {
    return await navigator.serviceWorker.register(SW_PATH, { scope: "/" });
  } catch {
    return null;
  }
}

export type PushState = {
  supported: boolean;
  permission: NotificationPermission | "unsupported";
  subscribed: boolean;
  /** iPhone/iPad Safari without a Home Screen install — push only works
      from the installed app, so we guide the user there instead. */
  iosNeedsInstall: boolean;
};

/** iOS / iPadOS detection (covers iPadOS 13+ masquerading as desktop Mac). */
export function isIos(): boolean {
  const ua = navigator.userAgent;
  return (
    /iPad|iPhone|iPod/.test(ua) ||
    (navigator.maxTouchPoints > 1 && /Macintosh/.test(ua))
  );
}

/** True when running as an installed Home Screen app, not a browser tab. */
export function isStandalone(): boolean {
  return (
    window.matchMedia?.("(display-mode: standalone)").matches === true ||
    (window.navigator as Navigator & { standalone?: boolean }).standalone === true
  );
}

/** The browser's own push subscription, if any. */
export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) return null;
  const registration = await navigator.serviceWorker.getRegistration();
  return registration ? registration.pushManager.getSubscription() : null;
}

function register(subscription: PushSubscription) {
  const json = subscription.toJSON();
  return api.registerSubscription({
    endpoint: json.endpoint,
    keys: json.keys as { p256dh: string; auth: string },
  });
}

/** After signing in: signing out took this browser off the account, so add it back. */
export async function resumePush(): Promise<void> {
  const subscription = await currentSubscription().catch(() => null);
  if (subscription && Notification.permission === "granted") await register(subscription).catch(() => null);
}

export async function getPushState(): Promise<PushState> {
  // iOS Safari tabs cannot do web push at all (iOS 16.4+ can, but only
  // after the site is added to the Home Screen and launched from there).
  if (isIos() && !isStandalone()) {
    return { supported: false, permission: "unsupported", subscribed: false, iosNeedsInstall: true };
  }
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) {
    return { supported: false, permission: "unsupported", subscribed: false, iosNeedsInstall: false };
  }
  const existing = await currentSubscription();
  return {
    supported: true,
    permission: Notification.permission,
    subscribed: Boolean(existing),
    iosNeedsInstall: false,
  };
}

/** Ask permission + subscribe + register with the backend. Throws on denial. */
export async function enablePush(): Promise<void> {
  const registration = await ensureServiceWorker();
  if (!registration) throw new Error("This browser does not support notifications.");
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error("Notification permission was denied.");
  const { public_key: publicKey } = await api.getPublicKey();
  if (!publicKey) throw new Error("The server has no push key configured yet.");
  const existing = await registration.pushManager.getSubscription();
  const subscription =
    existing ??
    (await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToBytes(publicKey),
    }));
  await register(subscription);
}

/** Unsubscribe from the push service + the backend. */
export async function disablePush(): Promise<void> {
  const existing = await currentSubscription();
  if (existing) {
    await existing.unsubscribe().catch(() => null);
    await api.unregisterSubscription(existing.endpoint).catch(() => null);
  }
}

/** Local sanity check: show a test notification through the service worker. */
export async function showTestNotification(): Promise<boolean> {
  const registration = await navigator.serviceWorker.getRegistration();
  if (!registration || Notification.permission !== "granted") return false;
  await registration.showNotification("TrailHunt notifications are on 🎉", {
    body: "This is how crew updates will look on this device.",
    tag: "test",
    icon: "/favicon.svg",
    data: { url: "/dashboard" },
  });
  return true;
}
