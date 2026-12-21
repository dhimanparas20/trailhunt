/**
 * Theme helpers: system / light / dark + personal accent & background hues.
 * Applied via data-theme and CSS custom properties on <html>; everything is
 * persisted in localStorage (never sent to the server).
 */

const KEY = "trailhunt-theme";
const ACCENT_KEY = "trailhunt-accent";
const BG_KEY = "trailhunt-bg";

export type ThemeChoice = "system" | "light" | "dark";

/** Preset hues for the quick-pick chips under each ring. */
export const ACCENT_PRESET_HUES: { key: string; label: string; hue: number }[] = [
  { key: "teal", label: "Teal", hue: 172 },
  { key: "indigo", label: "Indigo", hue: 234 },
  { key: "violet", label: "Violet", hue: 262 },
  { key: "rose", label: "Rose", hue: 349 },
  { key: "orange", label: "Orange", hue: 27 },
  { key: "emerald", label: "Emerald", hue: 152 },
  { key: "sky", label: "Sky", hue: 199 },
  { key: "amber", label: "Amber", hue: 43 },
  { key: "pink", label: "Pink", hue: 326 },
  { key: "lime", label: "Lime", hue: 84 },
];

export const BG_PRESET_HUES: { key: string; label: string; hue: number }[] = [
  { key: "neutral", label: "Neutral", hue: 220 },
  { key: "alpine", label: "Alpine", hue: 172 },
  { key: "ocean", label: "Ocean", hue: 210 },
  { key: "forest", label: "Forest", hue: 140 },
  { key: "dusk", label: "Dusk", hue: 280 },
  { key: "ember", label: "Ember", hue: 20 },
];

export function getStoredTheme(): ThemeChoice {
  try {
    const value = localStorage.getItem(KEY);
    if (value === "light" || value === "dark") return value;
  } catch {
    /* storage blocked */
  }
  return "system";
}

function isDark(): boolean {
  const choice = getStoredTheme();
  return (
    choice === "dark" ||
    (choice === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches)
  );
}

function storedHue(key: string): number | null {
  try {
    const raw = localStorage.getItem(key);
    if (raw === null) return null; // Number(null) is 0 — guard the absent case
    const value = Number(raw);
    return Number.isFinite(value) && value >= 0 && value <= 360 ? value : null;
  } catch {
    return null;
  }
}

export function getStoredAccentHue(): number | null {
  return storedHue(ACCENT_KEY);
}

export function getStoredBgHue(): number | null {
  return storedHue(BG_KEY);
}

/**
 * Paint accent + background hues onto :root as inline custom properties.
 * Light/dark aware: called on boot, on theme switch and on every pick.
 */
export function applyPersonalization() {
  const root = document.documentElement;
  const dark = isDark();
  const accentHue = getStoredAccentHue();
  const bgHue = getStoredBgHue();

  if (accentHue === null) {
    root.style.removeProperty("--color-accent");
    root.style.removeProperty("--color-accent-strong");
  } else {
    root.style.setProperty("--color-accent", `hsl(${accentHue} 72% ${dark ? 55 : 32}%)`);
    root.style.setProperty("--color-accent-strong", `hsl(${accentHue} 75% ${dark ? 42 : 26}%)`);
  }

  if (bgHue === null) {
    root.style.removeProperty("--color-bg");
    root.style.removeProperty("--color-panel");
    root.style.removeProperty("--aurora-1");
    root.style.removeProperty("--aurora-2");
  } else {
    root.style.setProperty("--color-bg", `hsl(${bgHue} ${dark ? 28 : 35}% ${dark ? 5 : 96.5}%)`);
    root.style.setProperty("--color-panel", `hsl(${bgHue} ${dark ? 22 : 30}% ${dark ? 8 : 99}%)`);
    root.style.setProperty("--aurora-1", `hsl(${bgHue} 70% 45% / ${dark ? 0.16 : 0.1})`);
    root.style.setProperty("--aurora-2", `hsl(${(bgHue + 40) % 360} 70% 55% / ${dark ? 0.1 : 0.07})`);
  }
}

export function setAccentHue(hue: number | null) {
  try {
    if (hue === null) localStorage.removeItem(ACCENT_KEY);
    else localStorage.setItem(ACCENT_KEY, String(Math.round(hue)));
  } catch {
    /* storage blocked */
  }
  applyPersonalization();
}

export function setBgHue(hue: number | null) {
  try {
    if (hue === null) localStorage.removeItem(BG_KEY);
    else localStorage.setItem(BG_KEY, String(Math.round(hue)));
  } catch {
    /* storage blocked */
  }
  applyPersonalization();
}

export function applyTheme(choice: ThemeChoice) {
  try {
    localStorage.setItem(KEY, choice);
  } catch {
    /* storage blocked */
  }
  const dark =
    choice === "dark" ||
    (choice === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  // Hue picks are theme-aware — repaint them for the new lightness.
  applyPersonalization();
}
