# TrailHunt FE production image: vite build → nginx static serving.
#
# Build context: ./frontend (compose sets it; this file lives there too).
# The BE dev flow is untouched — this image is for the AWS server deploy.

# --- Build stage ---------------------------------------------------------
FROM node:22-alpine AS build

WORKDIR /app

# Dependencies first (cached layer). package-lock.json is committed.
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

# App code + production env baked at build time (Vite inlines VITE_*).
ARG VITE_API_BASE_URL=https://api.trailhunt.in
ARG VITE_GOOGLE_CLIENT_ID=""
ARG VITE_PUBLIC_BASE_URL=/
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL \
    VITE_GOOGLE_CLIENT_ID=$VITE_GOOGLE_CLIENT_ID \
    VITE_PUBLIC_BASE_URL=$VITE_PUBLIC_BASE_URL

COPY . .
RUN npm run build

# Where photos and videos are served from (CloudFront in production). Set it to
# the API address when the backend serves /media/ itself.
ARG MEDIA_ORIGIN=https://dc825p4sid2wq.cloudfront.net
# The security headers, as an nginx file. Inline scripts are allowed by hash, so
# the policy follows index.html on its own. A new outside host (script, map,
# API) must be added here, or browsers block it.
RUN MEDIA_ORIGIN="$MEDIA_ORIGIN" node <<'EOF'
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const origin = (value) => (/^https?:/.test(value || "") ? new URL(value).origin : "");
const api = origin(process.env.VITE_API_BASE_URL);
const media = origin(process.env.MEDIA_ORIGIN);
const cdn = origin(process.env.VITE_PUBLIC_BASE_URL);
const html = fs.readFileSync("dist/index.html", "utf8");
const hashes = [...html.matchAll(/<script(?![^>]*\ssrc=)[^>]*>([\s\S]*?)<\/script>/g)].map(
  ([, code]) => `'sha256-${createHash("sha256").update(code).digest("base64")}'`,
);
const policy = {
  "default-src": ["'self'", cdn],
  "script-src": ["'self'", cdn, ...hashes, "https://accounts.google.com/gsi/client"],
  "style-src": ["'self'", cdn, "'unsafe-inline'", "https://fonts.googleapis.com", "https://accounts.google.com/gsi/style"],
  "font-src": ["'self'", cdn, "https://fonts.gstatic.com"],
  // Any https image: hosts may embed photos in itinerary text.
  "img-src": ["'self'", cdn, "data:", "blob:", "https:", api, media],
  "media-src": ["'self'", "blob:", api, media],
  // The service worker fetches the fonts, so they count as connections too.
  "connect-src": ["'self'", cdn, api, media, "https://nominatim.openstreetmap.org", "https://accounts.google.com/gsi/", "https://fonts.googleapis.com", "https://fonts.gstatic.com"],
  "frame-src": ["https://accounts.google.com/gsi/"],
  "worker-src": ["'self'"],
  "manifest-src": ["'self'"],
  "object-src": ["'none'"],
  "base-uri": ["'self'"],
  "form-action": ["'self'"],
  "frame-ancestors": ["'none'"],
};
const csp = Object.entries(policy).map(([name, values]) => `${name} ${[...new Set(values.filter(Boolean))].join(" ")}`).join("; ");
const headers = {
  "Content-Security-Policy": csp,
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  // Only what the app never uses; push, clipboard and sharing stay on.
  "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), bluetooth=(), midi=()",
};
fs.writeFileSync("th-security.conf", Object.entries(headers).map(([name, value]) => `proxy_hide_header ${name};\nadd_header ${name} "${value}" always;\n`).join(""));
EOF

# --- Runtime stage -------------------------------------------------------
FROM nginx:1.31-alpine

# SPA fallback (client-side routing) + long-cache hashed assets.
RUN rm /etc/nginx/conf.d/default.conf
COPY <<'EOF' /etc/nginx/conf.d/trailhunt.conf
# Visitors that do not run the app: link previews, Bing and AI assistants.
# Google runs it, so it gets the app like everyone else.
map $http_user_agent $th_preview_bot {
    default 0;
    "~*(whatsapp|facebookexternalhit|twitterbot|telegrambot|linkedinbot|slackbot|discordbot)" 1;
    "~*(bingbot|bingpreview|duckduckbot|duckassistbot|gptbot|oai-searchbot|chatgpt-user|claudebot|claude-user|claude-searchbot|perplexitybot|perplexity-user|mistralai-user)" 1;
}
server {
    listen 80;
    server_name _;

    server_tokens off;

    # nginx drops inherited add_header lines in a location that has its own, so
    # every location includes this file itself.
    include /etc/nginx/th-security.conf;

    root /usr/share/nginx/html;
    index index.html;

    gzip on;
    gzip_types text/css application/javascript application/json image/svg+xml;

    # Built from the database, so the API renders it. Goes through the public
    # API address: the backend container has another name on each server.
    location = /sitemap.xml {
        resolver 127.0.0.11 valid=30s ipv6=off;
        set $api __API_URL__;
        proxy_ssl_server_name on;
        proxy_pass $api;
    }

    # A trip link or the trip list: those visitors get plain HTML from the API,
    # everyone else gets the app.
    location ~ "^/treks/?$" {
        error_page 418 = @list;
        if ($th_preview_bot) { return 418; }
        try_files /index.html =404;
        add_header Cache-Control "no-cache";
        add_header Vary "User-Agent";
        include /etc/nginx/th-security.conf;
    }

    location @list {
        resolver 127.0.0.11 valid=30s ipv6=off;
        set $api __API_URL__;
        rewrite ^ /share/trips/ break;
        proxy_ssl_server_name on;
        proxy_pass $api;
    }

    location ~ "^/treks/(?<trip>[-a-zA-Z0-9_]+)/?$" {
        error_page 418 = @preview;
        if ($th_preview_bot) { return 418; }
        try_files $uri /index.html;
        add_header Cache-Control "no-cache";
        add_header Vary "User-Agent";
        include /etc/nginx/th-security.conf;
    }

    location @preview {
        resolver 127.0.0.11 valid=30s ipv6=off;
        set $api __API_URL__;
        rewrite ^ /share/trips/$trip/ break;
        proxy_ssl_server_name on;
        proxy_pass $api;
    }

    location /assets/ {
        # A file from an older deploy is a 404, never the app page.
        try_files $uri =404;
        expires 30d;
        add_header Cache-Control "public, immutable";
        include /etc/nginx/th-security.conf;
    }

    # Checked on every visit, so a new deploy reaches installed apps.
    location = /sw.js {
        add_header Cache-Control "no-cache";
        include /etc/nginx/th-security.conf;
    }

    location = /manifest.webmanifest {
        types { }
        default_type application/manifest+json;
        add_header Cache-Control "no-cache";
        include /etc/nginx/th-security.conf;
    }

    location / {
        try_files $uri $uri/ /index.html;
        add_header Cache-Control "no-cache";
        include /etc/nginx/th-security.conf;
    }
}
EOF
COPY --from=build /app/th-security.conf /etc/nginx/th-security.conf
ARG VITE_API_BASE_URL=https://api.trailhunt.in
RUN sed -i "s|__API_URL__|${VITE_API_BASE_URL%/}|" /etc/nginx/conf.d/trailhunt.conf && nginx -t

COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=3s --retries=10 \
  CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
