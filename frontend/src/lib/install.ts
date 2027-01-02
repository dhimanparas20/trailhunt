/**
 * Installing TrailHunt as an app, on phones only.
 *
 * Chrome on Android offers its one-tap install (`beforeinstallprompt`) after a tap
 * and 30 seconds on the site, over https only, and never once it is installed. The
 * popup waits for that, so its button always installs. iOS has no such event at
 * all: people add it from the Share menu.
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
let onReady: (() => void) | null = null;

/** Call before the app renders, so the browser's offer is never missed. */
export function listenForInstall(): void {
  window.addEventListener("beforeinstallprompt", (event) => {
    // Computers keep the browser's own install button.
    if (detectPhone() !== "android") return;
    event.preventDefault();
    waiting = event as InstallEvent;
    onReady?.();
  });
}

/** Opens the browser's own install box. Call it from a tap. */
export async function installNow(): Promise<void> {
  const event = waiting;
  waiting = null; // works once
  try {
    await event?.prompt();
    await event?.userChoice;
  } catch {
    /* the browser took its offer back; it makes a new one on a later visit */
  }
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

/** Somebody typing or answering another dialog is not interrupted. */
function busy(): boolean {
  return Boolean(document.activeElement?.matches("input, textarea, select") || document.querySelector('[role="dialog"]'));
}

/**
 * Calls back once, when there is something to offer on this phone. On Android
 * that is when one tap can really install. Returns a function that stops it.
 */
export function onInstallOffer(show: (phone: Phone) => void): () => void {
  const phone = detectPhone();
  if (!phone || isStandalone()) return () => {};
  let timer: number | undefined;
  const offer = () => {
    window.clearTimeout(timer);
    if (snoozed()) return;
    if (busy()) timer = window.setTimeout(offer, 2000);
    else show(phone);
  };
  if (phone !== "android" || waiting) offer();
  else onReady = offer;
  return () => {
    window.clearTimeout(timer);
    onReady = null;
  };
}

/** Opens this same page in Chrome from inside another Android app. */
export function chromeLink(): string {
  const { host, pathname, search, protocol } = window.location;
  return `intent://${host}${pathname}${search}#Intent;scheme=${protocol.replace(":", "")};package=com.android.chrome;end`;
}
