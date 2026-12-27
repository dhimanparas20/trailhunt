#!/bin/sh
# TrailHunt BE entrypoint: deps → migrate → static → serve (or huey worker).
#
# The venv lives on a named volume (be_venv -> /opt/venv) so dependency
# changes never need an image rebuild — this sync runs on every boot/restart.
# `worker` as $1 runs the Huey consumer instead of gunicorn (compose `huey`).
set -e

uv sync --frozen --no-dev --no-install-project

if [ "$1" = "worker" ]; then
    # -w 3: a long job (the nightly backup) must not hold up sign-in codes;
    # -c 30: health-check interval; -f: flush stale Huey locks after a crash;
    # -g TERM -t 30: `docker stop` lets running jobs finish (30 s at most).
    exec huey_consumer tasks.tasks.huey -k thread -w "${HUEY_WORKERS:-3}" -c 30 -f -g TERM -t 30
fi

python manage.py migrate --noinput
python manage.py collectstatic --noinput

if [ "$GUNICORN_RELOAD" = "true" ]; then
    # Dev: auto-reload on bind-mounted code changes. Browsers talk to gunicorn
    # directly here, and their idle connections each hold a thread for seconds.
    exec gunicorn core.wsgi:application --bind 0.0.0.0:8000 --reload \
        --workers 1 --threads 16 --timeout 60 --access-logfile - --error-logfile -
else
    exec gunicorn -c core/gunicorn.conf.py core.wsgi:application
fi
