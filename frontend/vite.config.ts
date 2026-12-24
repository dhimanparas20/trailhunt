import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig, loadEnv } from "vite";

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  return {
    base: env.VITE_PUBLIC_BASE_URL || "/",
    plugins: [react(), tailwindcss()],
    define: { __BUILT_AT__: JSON.stringify(new Date().toISOString()) },
    server: {
      host: "0.0.0.0",
      port: 3000,
      strictPort: true,
      // Proxy uploaded media (avatars, covers, review photos) to the BE —
      // the target uses the Docker service name (inside the container,
      // localhost points to the FE container itself, not the BE).
      proxy: {
        "/media": {
          target: process.env.MEDIA_PROXY_TARGET || env.VITE_API_BASE_URL || "http://be:8000",
          changeOrigin: true,
        },
      },
    },
  };
});
