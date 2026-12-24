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

# --- Runtime stage -------------------------------------------------------
FROM nginx:1.27-alpine

# SPA fallback (client-side routing) + long-cache hashed assets.
RUN rm /etc/nginx/conf.d/default.conf
COPY <<'EOF' /etc/nginx/conf.d/trailhunt.conf
server {
    listen 80;
    server_name _;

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

    location /assets/ {
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}
EOF
ARG VITE_API_BASE_URL=https://api.trailhunt.in
RUN sed -i "s|__API_URL__|${VITE_API_BASE_URL%/}|" /etc/nginx/conf.d/trailhunt.conf && nginx -t

COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=15s --timeout=3s --retries=10 \
  CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
