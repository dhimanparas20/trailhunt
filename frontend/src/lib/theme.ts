/**
 * Theme helpers: system / light / dark, persisted in localStorage,
 * applied via data-theme on <html> (see index.html for the pre-paint script).
 */

const KEY = "trailhunt-theme";

export type ThemeChoice = "system" | "light" | "dark";

export function getStoredTheme(): ThemeChoice {
  try {
    const value = localStorage.getItem(KEY);
    if (value === "light" || value === "dark") return value;
  } catch {
    /* storage blocked */
  }
  return "system";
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
}

/**
 * Accent color: a small palette users can pick in Profile → Appearance.
 * Stored per browser (localStorage) — never sent to the server.
 */

const ACCENT_KEY = "trailhunt-accent";

export interface AccentChoice {
  key: string;
  label: string;
  color: string;
  strong: string;
}

export const ACCENTS: AccentChoice[] = [
  { key: "teal", label: "Teal", color: "#2dd4bf", strong: "#0d9488" },
  { key: "indigo", label: "Indigo", color: "#818cf8", strong: "#4f46e5" },
  { key: "violet", label: "Violet", color: "#a78bfa", strong: "#7c3aed" },
  { key: "rose", label: "Rose", color: "#fb7185", strong: "#e11d48" },
  { key: "orange", label: "Orange", color: "#fb923c", strong: "#ea580c" },
  { key: "emerald", label: "Emerald", color: "#34d399", strong: "#059669" },
  { key: "sky", label: "Sky", color: "#38bdf8", strong: "#0284c7" },
  { key: "amber", label: "Amber", color: "#fbbf24", strong: "#d97706" },
  { key: "pink", label: "Pink", color: "#f472b6", strong: "#db2777" },
  { key: "lime", label: "Lime", color: "#a3e635", strong: "#65a30d" },
];

export function getStoredAccentKey(): string | null {
  try {
    return localStorage.getItem(ACCENT_KEY);
  } catch {
    return null;
  }
}

export function applyAccent(key: string | null) {
  const root = document.documentElement;
  try {
    if (key) localStorage.setItem(ACCENT_KEY, key);
    else localStorage.removeItem(ACCENT_KEY);
  } catch {
    /* storage blocked */
  }
  const accent = key ? ACCENTS.find((entry) => entry.key === key) : null;
  if (accent) {
    root.style.setProperty("--color-accent", accent.color);
    root.style.setProperty("--color-accent-strong", accent.strong);
  } else {
    root.style.removeProperty("--color-accent");
    root.style.removeProperty("--color-accent-strong");
  }
}
