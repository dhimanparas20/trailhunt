import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig, loadEnv } from "vite";

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  return {
    base: env.VITE_PUBLIC_BASE_URL || "/",
    plugins: [react(), tailwindcss()],
    server: {
      host: "0.0.0.0",
      port: 3000,
      strictPort: true,
      // Proxy uploaded media (avatars, covers, review photos) to the BE —
      // Django returns relative /media/... URLs and the browser needs to
      // reach the BE origin, not the FE dev server.
      proxy: {
        "/media": {
          target: env.VITE_API_BASE_URL || "http://localhost:8001",
          changeOrigin: true,
        },
      },
    },
  };
});
