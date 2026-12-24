import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  define: { __BUILT_AT__: JSON.stringify("2026-01-01T00:00:00Z") },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    env: { VITE_API_BASE_URL: "http://api.test" },
    setupFiles: ["src/test/setup.ts"],
  },
});
