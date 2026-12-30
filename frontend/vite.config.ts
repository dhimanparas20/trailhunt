import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig, loadEnv, type Plugin } from "vite";

import { FAQ } from "./src/lib/faq";

/** Public files the installed app needs without signal. */
const SHELL_FILES = ["manifest.webmanifest", "favicon.svg", "contours.svg", "icons/icon-192.png"];

/** Large extras that need a signal anyway, and the admin panel: saved on first use, not on install. */
const ON_DEMAND = /node_modules\/(leaflet|react-leaflet|@react-leaflet|qrcode)\/|\/src\/admin\//;

/** Writes the list of built files into dist/sw.js, so it can cache them. */
function precacheList(): Plugin {
  let outDir = "";
  let base = "/";
  return {
    name: "precache-list",
    apply: "build",
    configResolved(config) {
      outDir = resolve(config.root, config.build.outDir);
      base = config.base;
    },
    writeBundle(_options, bundle) {
      const skipped = new Set<string>();
      for (const chunk of Object.values(bundle)) {
        if (chunk.type !== "chunk" || chunk.isEntry || !chunk.moduleIds.some((id) => ON_DEMAND.test(id))) continue;
        skipped.add(chunk.fileName);
        for (const css of chunk.viteMetadata?.importedCss ?? []) skipped.add(css);
      }
      const files = [
        "/index.html",
        ...SHELL_FILES.map((file) => `/${file}`),
        ...Object.keys(bundle)
          .filter((file) => file !== "index.html" && !file.endsWith(".map") && !skipped.has(file))
          .sort()
          .map((file) => `${base}${file}`),
      ];
      const path = resolve(outDir, "sw.js");
      const source = readFileSync(path, "utf-8");
      const hash = createHash("sha256")
        .update(files.join())
        .update(source)
        .update(readFileSync(resolve(outDir, "index.html")))
        .digest("hex")
        .slice(0, 12);
      const marker = 'const BUILD = { version: "dev", files: [] };';
      if (!source.includes(marker)) this.error("public/sw.js lost its BUILD line");
      writeFileSync(path, source.replace(marker, `const BUILD = ${JSON.stringify({ version: hash, files })};`));
    },
  };
}

/** Puts the common questions into index.html, for readers that do not run JavaScript. */
function plainFaq(): Plugin {
  return {
    name: "plain-faq",
    transformIndexHtml: (html) =>
      html.replace("<!--faq-->", FAQ.map(({ question, answer }) => `<h2>${question}</h2><p>${answer}</p>`).join("\n      ")),
  };
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  return {
    base: env.VITE_PUBLIC_BASE_URL || "/",
    plugins: [react(), tailwindcss(), plainFaq(), precacheList()],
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
