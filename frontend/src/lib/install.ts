/**
 * Installing TrailHunt as an app, on phones only.
 *
 * Chrome on Android hands out its one-tap install (`beforeinstallprompt`) only
 * after a tap and 30 seconds on the site, so the prompt also knows the manual
 * way. iOS has no such event at all: people add it from the Share menu.
 */

import { isIos, isStandalone } from "./notifications";

export interface InstallEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

/** "-app": inside Instagram, Facebook and the like, whose browsers cannot install anything. */
export type Phone = "android" | "android-app" | "ios" | "ios-app";

const IN_APP = /Instagram|FBAN|FBAV|FB_IAB|LinkedInApp|Snapchat|musical_ly|BytedanceWebview|\bLine\//i;

export function detectPhone(): Phone | null {
  const ua = navigator.userAgent;
  if (/Android/i.test(ua)) return IN_APP.test(ua) || /; wv\)/.test(ua) ? "android-app" : "android";
  if (isIos()) return IN_APP.test(ua) ? "ios-app" : "ios";
  return null;
}

let waiting: InstallEvent | null = null;

/** Call before the app renders: the browser sends the event once, and early. */
export function listenForInstall(): void {
  window.addEventListener("beforeinstallprompt", (event) => {
    // Computers keep the browser's own install button.
    if (detectPhone() !== "android") return;
    event.preventDefault();
    waiting = event as InstallEvent;
  });
}

/** The browser's own install dialog; "unavailable" when it has not offered one. */
export async function installNow(): Promise<"accepted" | "dismissed" | "unavailable"> {
  const event = waiting;
  if (!event) return "unavailable";
  waiting = null; // works once
  try {
    await event.prompt();
    return (await event.userChoice).outcome;
  } catch {
    return "unavailable";
  }
}

/** Android can tell whether our app is already on the phone (see related_applications in the manifest). */
async function alreadyInstalled(): Promise<boolean> {
  const ask = (navigator as Navigator & { getInstalledRelatedApps?: () => Promise<unknown[]> }).getInstalledRelatedApps;
  if (!ask) return false;
  return ask.call(navigator).then((apps) => apps.length > 0, () => false);
}

const SNOOZE_KEY = "trailhunt-install-snooze";
const WEEK = 7 * 24 * 60 * 60 * 1000;

/**
 * Android asks again on the next visit. iOS never tells us that the app is
 * installed, so there it waits a week instead of nagging people who have it.
 */
export function snoozeInstall(phone: Phone): void {
  try {
    if (phone.startsWith("ios")) localStorage.setItem(SNOOZE_KEY, String(Date.now() + WEEK));
    else sessionStorage.setItem(SNOOZE_KEY, "1");
  } catch {
    /* storage blocked: hidden until the page is loaded again */
  }
}

function snoozed(): boolean {
  try {
    return sessionStorage.getItem(SNOOZE_KEY) === "1" || Number(localStorage.getItem(SNOOZE_KEY)) > Date.now();
  } catch {
    return false;
  }
}

/** Which prompt to show now, or null. */
export async function installOffer(): Promise<Phone | null> {
  const phone = detectPhone();
  if (!phone || isStandalone() || snoozed()) return null;
  return phone === "android" && (await alreadyInstalled()) ? null : phone;
}

/** Opens this same page in Chrome from inside another Android app. */
export function chromeLink(): string {
  const { host, pathname, search, protocol } = window.location;
  return `intent://${host}${pathname}${search}#Intent;scheme=${protocol.replace(":", "")};package=com.android.chrome;end`;
}
