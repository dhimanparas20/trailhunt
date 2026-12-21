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
