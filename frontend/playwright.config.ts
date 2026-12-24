import { defineConfig } from "@playwright/test";

/**
 * TrailHunt E2E — runs against the local dev stack (WSL docker compose).
 * Chromium comes from Alpine's apk package (playwright's bundled browsers
 * don't ship musl builds), hence the executablePath override.
 */
export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 45000,
  retries: 0,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:3000",
    headless: true,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    launchOptions: {
      // The fe container uses Alpine's Chromium; CI sets this empty to use
      // Playwright's own download.
      executablePath: (process.env.CHROMIUM_PATH ?? "/usr/bin/chromium-browser") || undefined,
      args: ["--no-sandbox", "--disable-dev-shm-usage"],
    },
  },
});
