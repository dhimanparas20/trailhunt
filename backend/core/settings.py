"""Django settings for TrailHunt.

Conventions (BACKEND.md 3): every value comes from environment variables with
documented defaults in ``backend/.env.sample``; required secrets refuse to
start outside DEBUG; secrets never appear in logs, errors or responses.

Database: Postgres via Compose (``DJANGO_USE_EXTERNAL_DB=true``); host-side
dev falls back to SQLite on the Linux filesystem (WSL rule: never on /mnt/d).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

from core.version import __version__

BASE_DIR = Path(__file__).resolve().parent.parent

# <repo>/backend/.env; real environment variables always win (override=False).
load_dotenv(BASE_DIR / ".env", override=False)


def env_str(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return default if value in (None, "") else value


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value in (None, ""):
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except (TypeError, ValueError):
        return default


def env_list(name: str, default: list | None = None) -> list:
    raw = os.getenv(name, "")
    if raw.strip():
        return [item.strip() for item in raw.split(",") if item.strip()]
    return list(default or [])


# --------------------------------------------------------------------------- #
# Core
# --------------------------------------------------------------------------- #
# PROD_ENV: explicit production switch (BACKEND.md "adapt to production").
# compose's entrypoint always runs migrate on boot (idempotent); PROD_ENV
# turns on hardening (secure cookies/HSTS), manifest statics, JSON logs and
# makes required secrets mandatory.
PROD_ENV = env_bool("PROD_ENV", False)

DEBUG = env_bool("DJANGO_DEBUG", not PROD_ENV)
if PROD_ENV and DEBUG:
    raise RuntimeError("DJANGO_DEBUG must be false when PROD_ENV=true")

SECRET_KEY = env_str("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-insecure-secret-key-change-me"
    else:
        raise RuntimeError("DJANGO_SECRET_KEY is required when DJANGO_DEBUG=false")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", ["localhost", "127.0.0.1"] if DEBUG else [])
if not ALLOWED_HOSTS and not DEBUG:
    raise RuntimeError("DJANGO_ALLOWED_HOSTS is required when DJANGO_DEBUG=false")

FRONTEND_URL = env_str("FRONTEND_URL", "http://localhost:3000").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third-party
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "django_filters",
    "drf_spectacular",
    "drf_api_logger",
    "jazzmin",
    "import_export",
    "django_extensions",
    # project
    "core",
    "users",
    "treks",
    "itinerary",
    "checklists",
    "qa",
    "expenses",
    "interactions",
    "connections",
    "notifications",
    "panel",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "panel.middleware.PanelMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    "drf_api_logger.middleware.api_logger_middleware.APILoggerMiddleware",
]

ROOT_URLCONF = "core.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "core" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]

WSGI_APPLICATION = "core.wsgi.application"

# --------------------------------------------------------------------------- #
# Database
# --------------------------------------------------------------------------- #
if env_bool("DJANGO_USE_EXTERNAL_DB", False):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env_str("POSTGRES_DB", "trailhunt"),
            "USER": env_str("POSTGRES_USER", "trailhunt"),
            "PASSWORD": env_str("POSTGRES_PASSWORD", ""),
            "HOST": env_str("POSTGRES_HOST", "postgres"),
            "PORT": env_str("POSTGRES_PORT", "5432"),
            "CONN_MAX_AGE": env_int("POSTGRES_CONN_MAX_AGE", 60),
            "CONN_HEALTH_CHECKS": True,
            "OPTIONS": {"connect_timeout": 10},
        }
    }
else:
    # WSL-safe: SQLite lives on the Linux filesystem, never on /mnt/d (9p
    # mounts raise "disk I/O error").
    _SQLITE_DIR = Path.home() / ".local" / "share" / "trailhunt"
    _SQLITE_DIR.mkdir(parents=True, exist_ok=True)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(_SQLITE_DIR / "db.sqlite3"),
        }
    }

# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
AUTH_USER_MODEL = "users.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --------------------------------------------------------------------------- #
# DRF / API
# --------------------------------------------------------------------------- #
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("users.tokens.RevocableJWTAuthentication",),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_PAGINATION_CLASS": "core.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_PARSER_CLASSES": (
        "core.parsers.JSONObjectParser",
        "rest_framework.parsers.FormParser",
        "rest_framework.parsers.MultiPartParser",
    ),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "core.filters.SafeOrderingFilter",
        "rest_framework.filters.SearchFilter",
    ),
    "DEFAULT_THROTTLE_CLASSES": (
        "core.throttling.RedisAnonRateThrottle",
        "core.throttling.RedisUserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "user": "300/min",  # one trip page asks for about ten things
        "register": "10/hour",
        "auth": "30/min",
        "write": "30/min",
        "join": "10/hour",
        "join_check": "60/hour",
        "connect": "30/hour",
        "chat": "60/min",
        "upload": "20/min",
        "code_send": "10/hour",
        "code_check": "30/hour",
        "visit": "120/min",
    },
    "EXCEPTION_HANDLER": "core.exceptions.api_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
}

from datetime import timedelta  # noqa: E402 (kept close to the block it configures)

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    # Clocks drift (WSL jumps back ~20 s): without this, a token issued just
    # before a jump is "from the future" and a fresh login is refused.
    "LEEWAY": timedelta(seconds=60),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "TOKEN_REFRESH_SERIALIZER": "users.tokens.RefreshSerializer",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "TrailHunt API",
    "DESCRIPTION": "Trekking portal API: treks, itineraries, checklists, Q&A and expense splits.",
    "VERSION": __version__,
    "SERVE_INCLUDE_SCHEMA": False,
    # Open during development; in production only for people signed in to /admin/.
    "SERVE_PERMISSIONS": [
        "rest_framework.permissions.IsAdminUser" if PROD_ENV else "rest_framework.permissions.AllowAny"
    ],
    "SERVE_AUTHENTICATION": ["rest_framework.authentication.SessionAuthentication"],
    "COMPONENT_SPLIT_REQUEST": True,
    # Same field name ("category"/"kind"/"status") on different models →
    # name the enums explicitly so /api/schema/ renders warning-free.
    "ENUM_NAME_OVERRIDES": {
        "TrekKindEnum": "treks.models.Trek.Kind",
        "TrekStatusEnum": "treks.models.Trek.Status",
        "JoinRequestStatusEnum": "treks.models.JoinRequest.Status",
        "TrekLinkKindEnum": "treks.models.TrekLink.Kind",
        "ProfileLinkKindEnum": "users.models.ProfileLink.Kind",
        "ItineraryFileKindEnum": "itinerary.models.ItineraryFile.Kind",
        "ExpenseCategoryEnum": "expenses.models.Expense.Category",
        "ChecklistCategoryEnum": "checklists.models.GeneralItem.Category",
        "PersonalItemCategoryEnum": "checklists.models.PersonalItem.Category",
    },
}

# drf-api-logger: admin-visible log of changes; bodies masked, kept 14 days (core.maintenance).
DRF_API_LOGGER_DATABASE = True
DRF_API_LOGGER_SIGNAL = False
DRF_API_LOGGER_EXCLUDE_KEYS = [
    "password",
    "password_confirm",
    # One-time codes (and join codes).
    "code",
    "current_password",
    "new_password",
    "token",
    "access",
    "refresh",
    "secret",
    "api_key",
    "authorization",
    "credential",
    "id_token",
    # Personal data: encrypted at rest in its own tables, so it must not land
    # here in plaintext (matches exact keys and ``*_<key>`` at any depth).
    "email",
    "phone",
    "emergency_contact",
    "date_of_birth",
    # A profile link's value can be a phone number or an email.
    "value",
    "blood_group",
    "allergies",
    "medications",
    "medical_notes",
    "height_cm",
    "weight_kg",
    "fitness_ratings",
    # Private messages, join secrets and push credentials.
    "body",
    "last_message",
    "message",
    "content",
    "private_key",
    "reason",
    "join_code",
    "join_url",
    "endpoint",
    "p256dh",
    "auth",
    "push_endpoint",
    # What people write to one person, and what they share to join a trip.
    "note",
    "host_reply",
    "personal",
    # Internet addresses blocked in the admin panel.
    "address",
    "full_name",
    "age",
]
DRF_API_LOGGER_SKIP_NAMESPACE = ["admin"]
# The join route has the code in its path; the others are only noise.
DRF_API_LOGGER_SKIP_URL_NAME = ["join-via-code", "ping", "uptime", "site-visit"]
# Changes only. Reads were most of the rows; failed ones are in the access log.
DRF_API_LOGGER_METHODS = ["POST", "PUT", "PATCH", "DELETE"]
DRF_API_LOGGER_MAX_REQUEST_BODY_SIZE = 32768
DRF_API_LOGGER_MAX_RESPONSE_BODY_SIZE = 16384
DRF_LOGGER_QUEUE_MAX_SIZE = 50
DRF_LOGGER_INTERVAL = 10

# --------------------------------------------------------------------------- #
# CORS / CSRF / security
# --------------------------------------------------------------------------- #
CORS_ALLOWED_ORIGINS = list(dict.fromkeys(env_list("CORS_ALLOWED_ORIGINS", [FRONTEND_URL])))
CORS_ALLOW_ALL_ORIGINS = env_bool("CORS_ALLOW_ALL_ORIGINS", False)
CORS_ALLOW_CREDENTIALS = True

CSRF_TRUSTED_ORIGINS = list(
    dict.fromkeys(env_list("DJANGO_CSRF_TRUSTED_ORIGINS", [FRONTEND_URL, "http://localhost:3000"]))
)

if PROD_ENV:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

X_FRAME_OPTIONS = "DENY"

# Trusted reverse-proxy hops for X-Forwarded-For (counted from the right).
# 0 = directly exposed app; spoofed client IPs must not reach the throttles.
TRUSTED_PROXY_COUNT = env_int("TRUSTED_PROXY_COUNT", 0)

# --------------------------------------------------------------------------- #
# Redis / Valkey (job queue + rate limiting; still no response caching)
# --------------------------------------------------------------------------- #
# Used by: core.throttling (fixed-window counters) and the Huey worker
# (tasks/ — web push delivery + notification sweeps). Compose injects
# redis://valkey:6379/0; production points this at the box's valkey.
REDIS_URL = env_str("REDIS_URL", "redis://localhost:6379/0")

# Email (core.mail). Gmail by default; without a user and password every email
# feature is off. EMAIL_BACKEND is for local work (console backend prints codes
# to the huey log).
EMAIL_HOST = env_str("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_HOST_USER = env_str("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env_str("EMAIL_HOST_PASSWORD")
EMAIL_TIMEOUT = 20
EMAIL_BACKEND = env_str("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_ENABLED = bool((EMAIL_HOST_USER and EMAIL_HOST_PASSWORD) or os.getenv("EMAIL_BACKEND"))
DEFAULT_FROM_EMAIL = env_str("DEFAULT_FROM_EMAIL", f"TrailHunt <{EMAIL_HOST_USER or 'no-reply@localhost'}>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
# Comma-separated; unhandled errors are mailed here (core.alerts).
ADMIN_ALERT_EMAIL = env_list("ADMIN_ALERT_EMAIL")
# Alert mails a day over all users. Gmail allows 500; the rest is for codes.
ALERT_EMAILS_PER_DAY = env_int("ALERT_EMAILS_PER_DAY", 350)
# Trip reminders go out when a trip starts within this many days.
TRIP_REMINDER_DAYS = max(env_int("TRIP_REMINDER_DAYS", 3), 1)

# /uptime: optional read-only token (Actions) to show test and outside-check
# results from GitHub. Empty = that part of the page is left out.
GITHUB_TOKEN = env_str("GITHUB_TOKEN")
GITHUB_REPO = env_str("GITHUB_REPO", "dhimanparas20/trailhunt")

# Visits, request timings and errors for the admin panel (panel app). Off in tests.
PANEL_COUNTERS = True

# Lock out password guessing (core.login_guard).
LOGIN_GUARD = True

# The only hosts pushes are sent to, subdomains included: Chrome and Edge,
# Firefox, Windows, Safari.
PUSH_SERVICE_HOSTS = ["googleapis.com", "google.com", "push.services.mozilla.com", "notify.windows.com", "push.apple.com"]

# Web push (notifications app). WEBPUSH_DISABLE is for the test suite only;
# VAPID keys are optional — the first send generates + caches a DB pair.
WEBPUSH_DISABLE = env_bool("WEBPUSH_DISABLE", False)
WEBPUSH_VAPID_PUBLIC_KEY = env_str("WEBPUSH_VAPID_PUBLIC_KEY")
WEBPUSH_VAPID_PRIVATE_KEY = env_str("WEBPUSH_VAPID_PRIVATE_KEY")
WEBPUSH_VAPID_SUBJECT = env_str("WEBPUSH_VAPID_SUBJECT", "mailto:admin@trailhunt.in")

# --------------------------------------------------------------------------- #
# Static / media
# --------------------------------------------------------------------------- #
# Env-overridable: the dev bind mount (/mnt/d, drvfs) rejects chmod, so
# compose points this at a container-local dir; the baked image keeps the
# default inside the repo.
STATIC_ROOT = Path(env_str("DJANGO_STATIC_ROOT", str(BASE_DIR / "staticfiles")))

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env_str("MEDIA_ROOT", str(BASE_DIR / "media")))

# --------------------------------------------------------------------------- #
# S3 / CloudFront (optional): DJANGO_USE_S3=true serves static + media from
# S3 (or CloudFront when AWS_S3_CUSTOM_DOMAIN is set). Keys live only in
# backend/.env (in60z §3.0.1 pattern).
# --------------------------------------------------------------------------- #
DJANGO_USE_S3 = env_bool("DJANGO_USE_S3", False)

# Nightly database backup (core.backups). It may share the media bucket, in a
# folder of its own that the CDN must not serve.
BACKUP_S3_BUCKET = env_str("BACKUP_S3_BUCKET")
BACKUP_S3_PREFIX = env_str("BACKUP_S3_PREFIX", "backups/trailhunt")
BACKUP_S3_REGION = env_str("BACKUP_S3_REGION", env_str("AWS_S3_REGION_NAME", "ap-south-1"))
BACKUP_AWS_ACCESS_KEY_ID = env_str("BACKUP_AWS_ACCESS_KEY_ID", env_str("AWS_ACCESS_KEY_ID"))
BACKUP_AWS_SECRET_ACCESS_KEY = env_str("BACKUP_AWS_SECRET_ACCESS_KEY", env_str("AWS_SECRET_ACCESS_KEY"))
BACKUP_KEEP = max(env_int("BACKUP_KEEP", 5), 1)

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedManifestStaticFilesStorage"
            if PROD_ENV
            else "django.contrib.staticfiles.storage.StaticFilesStorage"
        )
    },
}

if DJANGO_USE_S3:
    INSTALLED_APPS.append("storages")

    AWS_ACCESS_KEY_ID = env_str("AWS_ACCESS_KEY_ID")
    AWS_SECRET_ACCESS_KEY = env_str("AWS_SECRET_ACCESS_KEY")
    AWS_STORAGE_BUCKET_NAME = env_str("AWS_STORAGE_BUCKET_NAME")
    # Backups share this bucket unless given their own (see core/backups.py).
    BACKUP_S3_BUCKET = BACKUP_S3_BUCKET or AWS_STORAGE_BUCKET_NAME
    AWS_S3_REGION_NAME = env_str("AWS_S3_REGION_NAME", "ap-south-1")
    # Bucket prefix for this project, e.g. "trailhunt".
    AWS_LOCATION = env_str("AWS_LOCATION", "trailhunt")
    # CloudFront hostname WITHOUT scheme; empty = plain S3 URLs for now.
    AWS_S3_CUSTOM_DOMAIN = env_str("AWS_S3_CUSTOM_DOMAIN")
    # Private bucket + presigned URLs until CloudFront OAC is live; behind
    # CloudFront the CDN is the public edge, so querystring auth turns off.
    AWS_QUERYSTRING_AUTH = env_bool("AWS_QUERYSTRING_AUTH", not bool(AWS_S3_CUSTOM_DOMAIN))
    # Presign TTLs: short in production (30 min), long in dev (7 days).
    AWS_S3_PRESIGN_EXPIRE_SECONDS = env_int("AWS_S3_PRESIGN_EXPIRE_SECONDS", 1800)
    AWS_S3_PRESIGN_EXPIRE_SECONDS_DEBUG = env_int("AWS_S3_PRESIGN_EXPIRE_SECONDS_DEBUG", 604800)
    AWS_QUERYSTRING_EXPIRE = (
        AWS_S3_PRESIGN_EXPIRE_SECONDS_DEBUG if DEBUG else AWS_S3_PRESIGN_EXPIRE_SECONDS
    )
    AWS_S3_FILE_OVERWRITE = env_bool("AWS_S3_FILE_OVERWRITE", True)
    # Larger files go through a temporary file instead of memory.
    AWS_S3_MAX_MEMORY_SIZE = 5 * 1024 * 1024
    AWS_DEFAULT_ACL = None  # bucket-owner enforced; no object ACLs

    _s3_base = (
        f"https://{AWS_S3_CUSTOM_DOMAIN}"
        if AWS_S3_CUSTOM_DOMAIN
        else f"https://{AWS_STORAGE_BUCKET_NAME}.s3.{AWS_S3_REGION_NAME}.amazonaws.com"
    )
    STATIC_URL = f"{_s3_base}/{AWS_LOCATION}/static/"
    MEDIA_URL = f"{_s3_base}/{AWS_LOCATION}/media/"
    STORAGES["staticfiles"]["BACKEND"] = "storages.backends.s3.S3StaticStorage"
    STORAGES["default"]["BACKEND"] = "core.storage.MediaStorage"
    # Uploads keep the user's file name: overwriting would let two people's
    # "IMG_0001.jpg" replace each other. Only static files may overwrite.
    STORAGES["default"]["OPTIONS"] = {"file_overwrite": False}
else:
    STATIC_URL = "static/"

# --------------------------------------------------------------------------- #
# Encryption keys (core.crypto): required outside DEBUG, dev fallback inside.
# --------------------------------------------------------------------------- #
DATA_ENCRYPTION_KEY = env_str("DATA_ENCRYPTION_KEY")
EMAIL_HASH_KEY = env_str("EMAIL_HASH_KEY")
if PROD_ENV and not (DATA_ENCRYPTION_KEY and EMAIL_HASH_KEY):
    raise RuntimeError("DATA_ENCRYPTION_KEY and EMAIL_HASH_KEY are required when PROD_ENV=true")

# Google OAuth: accept one or several Web client IDs.
GOOGLE_CLIENT_IDS = env_list("GOOGLE_CLIENT_ID")

# --------------------------------------------------------------------------- #
# Admin (jazzmin, dark)
# --------------------------------------------------------------------------- #
JAZZMIN_SETTINGS = {
    "site_title": "TrailHunt",
    "site_header": "TrailHunt",
    "site_brand": "TrailHunt",
    "site_logo": None,
    "welcome_sign": "Trek management portal",
    "copyright": "TrailHunt",
    "show_sidebar": True,
    "show_ui_builder": False,
    # Super-admin dashboards (registered in core/urls.py).
    "custom_links": {
        "core": [
            {
                "name": "Platform analytics",
                "url": "/admin/analytics/",
                "icon": "fas fa-chart-line",
                "permissions": ["superuser"],
            },
            {
                "name": "Background jobs",
                "url": "/admin/tasks/",
                "icon": "fas fa-tasks",
                "permissions": ["superuser"],
            },
        ]
    },
}
JAZZMIN_UI_TWEAKS = {
    "default_theme_mode": "dark",
    "navbar_small_text": False,
    "footer_small_text": False,
    "body_small_text": False,
    "brand_small_text": False,
}

# --------------------------------------------------------------------------- #
# I18n / TZ
# --------------------------------------------------------------------------- #
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

# Spreadsheet programs run cells that start with "=".
IMPORT_EXPORT_ESCAPE_FORMULAE_ON_EXPORT = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --------------------------------------------------------------------------- #
# Logging
# --------------------------------------------------------------------------- #
LOG_FORMAT = env_str("LOG_FORMAT", "text" if DEBUG else "json")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "text": {"()": "core.logging.TextFormatter"},
        "json": {"()": "core.logging.JsonFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": LOG_FORMAT,
        },
    },
    "root": {"handlers": ["console"], "level": env_str("LOG_LEVEL", "INFO")},
    # The consumer adds its own handler to this logger; passing records on to
    # the root as well printed every line twice.
    "loggers": {"huey": {"level": "INFO", "propagate": False}},
}

# Silence successful /ping/ healthchecks in gunicorn's access log. The dev
# compose path starts gunicorn with CLI flags (it never loads
# core/gunicorn.conf.py), so attach the filter here — settings import in
# every worker — as well as in the conf file for the production path.
import logging as _logging  # noqa: E402

from core.logging_filters import SkipPingAccessFilter  # noqa: E402

_gunicorn_access_logger = _logging.getLogger("gunicorn.access")
if not any(isinstance(f, SkipPingAccessFilter) for f in _gunicorn_access_logger.filters):
    _gunicorn_access_logger.addFilter(SkipPingAccessFilter())
