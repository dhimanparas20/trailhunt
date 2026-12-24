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
docker run -d --name th-smoke-api --network $NET $ENVS th-smoke-be >/dev/null
ping="import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ping/', timeout=3)"
wait_for 90 docker exec th-smoke-api python -c "$ping" || fail "the backend did not answer /ping/"
docker exec th-smoke-api python manage.py migrate --check || fail "migrations are not applied"

# shellcheck disable=SC2086
docker run -d --name th-smoke-worker --network $NET $ENVS th-smoke-be worker >/dev/null
wait_for 30 sh -c 'docker logs th-smoke-worker 2>&1 | grep -q "Huey consumer started"' || fail "the worker did not start"

docker run -d --name th-smoke-fe --network $NET th-smoke-fe >/dev/null
page() { docker exec th-smoke-fe wget -q -O - "http://127.0.0.1$1"; }
wait_for 30 page / || fail "the website did not start"
page / | grep -q '<div id="root">' || fail "/ is not the app"
page /uptime | grep -q '<div id="root">' || fail "deep links do not load the app"
page /sitemap.xml | grep -q '<urlset' || fail "/sitemap.xml does not reach the backend"

echo "Production images OK"
