#!/bin/sh
# Builds both production images and runs them the way the server does:
# PROD_ENV=true, real Postgres and Valkey, and container names of our own
# choosing, so nothing can depend on a compose service name.
# Usage: sh scripts/ci-smoke.sh
set -eu
cd "$(dirname "$0")/.."

NET=th-smoke
cleanup() {
    docker rm -f th-smoke-fe th-smoke-api th-smoke-worker th-smoke-db th-smoke-kv >/dev/null 2>&1 || true
    docker network rm $NET >/dev/null 2>&1 || true
}
fail() {
    echo "FAIL: $1" >&2
    for name in th-smoke-api th-smoke-worker th-smoke-fe; do
        echo "--- $name" >&2
        docker logs --tail 40 "$name" >&2 2>&1 || true
    done
    exit 1
}
# wait_for <seconds> <command...>
wait_for() {
    tries=$1
    shift
    until "$@" >/dev/null 2>&1; do
        tries=$((tries - 1))
        [ "$tries" -gt 0 ] || return 1
        sleep 1
    done
}
trap cleanup EXIT
cleanup

docker build -q -t th-smoke-be backend
docker build -q -t th-smoke-fe --build-arg VITE_API_BASE_URL=http://th-smoke-api:8000 frontend

docker network create $NET >/dev/null
docker run -d --name th-smoke-db --network $NET -e POSTGRES_DB=trailhunt -e POSTGRES_USER=trailhunt \
    -e POSTGRES_PASSWORD=smoke-only postgres:16-alpine >/dev/null
docker run -d --name th-smoke-kv --network $NET valkey/valkey:8-alpine >/dev/null
# -h forces TCP: the first boot of Postgres briefly answers on its socket only.
wait_for 60 docker exec th-smoke-db pg_isready -h 127.0.0.1 -U trailhunt || fail "Postgres did not start"

# Throwaway keys, new on every run.
random() { head -c 32 /dev/urandom | base64 | tr '+/' '-_'; }
ENVS="-e PROD_ENV=true -e DJANGO_SECRET_KEY=$(random) -e DATA_ENCRYPTION_KEY=$(random) \
 -e EMAIL_HASH_KEY=$(random) -e DJANGO_ALLOWED_HOSTS=th-smoke-api,127.0.0.1 \
 -e FRONTEND_URL=https://trailhunt.in -e DJANGO_USE_EXTERNAL_DB=true -e POSTGRES_HOST=th-smoke-db \
 -e POSTGRES_DB=trailhunt -e POSTGRES_USER=trailhunt -e POSTGRES_PASSWORD=smoke-only \
 -e REDIS_URL=redis://th-smoke-kv:6379/0"

# shellcheck disable=SC2086
docker run -d --name th-smoke-api --network $NET $ENVS -e DJANGO_SETTINGS_MODULE=core.settings th-smoke-be >/dev/null
ping="import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ping/', timeout=3)"
wait_for 90 docker exec th-smoke-api python -c "$ping" || fail "the backend did not answer /ping/"
# Media files on the server belong to these ids; another user could not write them.
[ "$(docker exec th-smoke-api sh -c 'id -u; id -g' | tr '\n' ' ')" = "100 101 " ] || fail "the app user's ids changed"
docker exec th-smoke-api sh -c 'touch /workspace/media/x /opt/venv/x' || fail "the app user cannot write its folders"
docker exec th-smoke-api python manage.py migrate --check || fail "migrations are not applied"

# The nightly backup's dump must restore into an empty database.
docker exec th-smoke-api python -c "import django; django.setup()
from pathlib import Path
from core.backups import _dump
_dump(Path('/tmp/db.dump'))" >/dev/null || fail "pg_dump failed"
docker exec th-smoke-api cat /tmp/db.dump | docker exec -i th-smoke-db sh -c \
    'createdb -U trailhunt restored && pg_restore -U trailhunt -d restored --no-owner --exit-on-error' ||
    fail "the backup does not restore"
docker exec th-smoke-db psql -U trailhunt -d restored -tAc "select count(*) from django_migrations" |
    grep -q '^[1-9]' || fail "the restored database is empty"

# shellcheck disable=SC2086
docker run -d --name th-smoke-worker --network $NET $ENVS th-smoke-be worker >/dev/null
wait_for 30 sh -c 'docker logs th-smoke-worker 2>&1 | grep -q "Huey consumer started"' || fail "the worker did not start"
docker exec th-smoke-worker python docker-worker-health.py || fail "the worker's healthcheck fails"
# A deploy stops the worker with SIGTERM; it must finish its jobs and exit by itself.
docker stop -t 35 th-smoke-worker >/dev/null
[ "$(docker inspect -f '{{.State.ExitCode}}' th-smoke-worker)" = 0 ] || fail "the worker does not stop cleanly"

docker run -d --name th-smoke-fe --network $NET th-smoke-fe >/dev/null
page() { docker exec th-smoke-fe wget -q -O - "http://127.0.0.1$1"; }
wait_for 30 page / || fail "the website did not start"
page / | grep -q '<div id="root">' || fail "/ is not the app"
page /uptime | grep -q '<div id="root">' || fail "deep links do not load the app"
page /sitemap.xml | grep -q '<urlset' || fail "/sitemap.xml does not reach the backend"

# A preview bot asking for a trip link is answered by the backend (404 for an
# unknown trip); a browser gets the app.
docker exec th-smoke-fe wget -S -q -O /dev/null -U WhatsApp/2.0 http://127.0.0.1/treks/none-1 2>&1 |
    grep -q ' 404 ' || fail "preview bots do not reach the backend"
docker exec th-smoke-fe wget -q -O - -U "Mozilla/5.0 (compatible; bingbot/2.0)" http://127.0.0.1/treks |
    grep -q '<h1>Treks and trips' || fail "crawlers do not get the plain trip list"
page /treks | grep -q '<div id="root">' || fail "the trip list does not load the app"
page / | grep -q '<h2>What is TrailHunt?</h2>' || fail "index.html lost its plain questions"
page / | grep -q 'rel="canonical"' && fail "index.html must not name one address for every page"
page /treks/none-1 | grep -q '<div id="root">' || fail "trip links do not load the app"

page /sw.js | grep -q '"/index.html"' || fail "the service worker has no list of files to cache"
page /manifest.webmanifest | grep -q '"start_url"' || fail "the app manifest is missing"
# nginx drops inherited headers in a location that adds its own: check each kind.
asset=$(page / | grep -o '/assets/[^"]*\.js' | head -n1)
for path in / /uptime /treks /treks/none-1 /sw.js /manifest.webmanifest /sitemap.xml "$asset"; do
    headers=$(docker exec th-smoke-fe wget -S -q -O /dev/null "http://127.0.0.1$path" 2>&1 || true)
    for name in Content-Security-Policy X-Content-Type-Options X-Frame-Options Referrer-Policy Permissions-Policy; do
        [ "$(echo "$headers" | grep -ci "^ *$name:")" = 1 ] || fail "$path must send $name once"
    done
    echo "$headers" | grep -q "frame-ancestors 'none'" || fail "$path may be framed"
done
page /assets/gone.js && fail "a missing asset must be a 404, not the app page"

echo "Production images OK"
