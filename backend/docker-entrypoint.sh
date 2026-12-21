#!/bin/sh
# TrailHunt BE entrypoint: deps → migrate → static → serve.
#
# The venv lives on a named volume (be_venv -> /opt/venv) so dependency
# changes never need an image rebuild — this sync runs on every boot/restart.
set -e

uv sync --frozen --no-dev --no-install-project

python manage.py migrate --noinput
python manage.py collectstatic --noinput

if [ "$GUNICORN_RELOAD" = "true" ]; then
    # Dev: auto-reload on bind-mounted code changes.
    exec gunicorn core.wsgi:application --bind 0.0.0.0:8000 --reload \
        --workers 1 --threads 4 --timeout 60 --access-logfile - --error-logfile -
else
    exec gunicorn -c core/gunicorn.conf.py core.wsgi:application
fi
