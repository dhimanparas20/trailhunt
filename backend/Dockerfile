# MST Treks backend image (Django + gunicorn, uv-managed deps).
# The venv lives at /opt/venv so the dev bind-mount of ./backend over
# /workspace never shadows it (BACKEND.md 32).

FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

# Before any package that adds its own users: the app keeps the same user id across
# builds, so files already on the media volume stay writable.
RUN addgroup --system app && adduser --system --ingroup app --shell /bin/sh app

# pg_dump for the nightly backup, the same major version as the server (16) so
# that any Postgres 16 can restore the file. From the official Postgres repo.
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-common \
    && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
    && apt-get install -y --no-install-recommends postgresql-client-16 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace

# Dependencies first (cached layer).
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

ENV PATH="/opt/venv/bin:$PATH"
# IPython profile dir (persistent shell history survives via the bind mount).
ENV IPYTHONDIR="/workspace/.ipython"
# The `app` system user has no home dir (gunicorn's reloader would try
# /nonexistent); give it a writable HOME.
ENV HOME="/tmp"

# Application code.
COPY . .
# Windows checkouts may carry CRLF; normalize the entrypoint.
RUN sed -i 's/\r$//' docker-entrypoint.sh && chmod +x docker-entrypoint.sh \
    && mkdir -p media staticfiles
# Shown on /uptime. Re-runs whenever the code above changes.
RUN date -u +%Y-%m-%dT%H:%M:%SZ > /etc/trailhunt-built-at

RUN chown -R app:app /workspace /opt/venv
USER app

EXPOSE 8000

ENTRYPOINT ["/workspace/docker-entrypoint.sh"]
