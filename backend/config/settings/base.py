from __future__ import annotations

import os
from pathlib import Path

import dj_database_url
from corsheaders.defaults import default_headers
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT = BASE_DIR.parent

# Load repository root .env without overriding already-set environment variables.
load_dotenv(REPO_ROOT / ".env", override=False)


def _split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _normalize_database_url(url: str) -> str:
    if url.startswith("postgresql+asyncpg://"):
        return "postgres://" + url.removeprefix("postgresql+asyncpg://")
    if url.startswith("postgresql+psycopg://"):
        return "postgres://" + url.removeprefix("postgresql+psycopg://")
    return url


def _build_origins(domain: str, extra_origins: str) -> list[str]:
    seen: set[str] = set()
    origins: list[str] = []
    candidates = [domain, *_split_csv(extra_origins)]
    for raw in candidates:
        normalized = raw.strip().rstrip("/")
        if normalized and normalized not in seen:
            seen.add(normalized)
            origins.append(normalized)
    return origins


def _parse_worktree_slot() -> int:
    raw = os.environ.get("WORKTREE_SLOT", "0").strip()
    try:
        return int(raw)
    except ValueError:
        return 0


def _test_database_name(db_name: str) -> str:
    return f"campus_test_{db_name}"[:63]


WORKTREE_SLOT = _parse_worktree_slot()

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
ALLOWED_HOSTS: list[str] = _split_csv(os.environ.get("DJANGO_ALLOWED_HOSTS", ""))

DOMAIN = os.environ.get("DOMAIN", "http://localhost:5173").strip().rstrip("/")
CORS_ALLOWED_ORIGINS = _build_origins(DOMAIN, os.environ.get("CORS_ALLOWED_ORIGINS", ""))
CORS_ALLOW_CREDENTIALS = True
CORS_EXPOSE_HEADERS = ["X-Request-ID", "Retry-After", "X-RateLimit-Remaining"]
CORS_ALLOW_HEADERS = (*default_headers, "x-request-id")
CSRF_TRUSTED_ORIGINS = list(CORS_ALLOWED_ORIGINS)
CSRF_FAILURE_VIEW = "apps.common.views.csrf_failure_view"

APPEND_SLASH = False

PROJECT_APPS: tuple[str, ...] = (
    "common",
    "accounts",
    "campus",
    "labs",
    "quizzes",
    "recommendations",
    "assistant",
    "advisor",
    "goldenbell",
    "lounge",
    "conference",
    "library",
    "control_room",
)

INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "drf_spectacular",
    "corsheaders",
    "channels",
    *(f"apps.{app_name}" for app_name in PROJECT_APPS),
]

MIDDLEWARE = [
    "apps.common.middleware.TraceIdMiddleware",
    "apps.common.middleware.HealthShortCircuitMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

_raw_database_url = os.environ.get(
    "DATABASE_URL",
    "postgres://app:app@localhost:5432/campus_v2",
).strip()
DATABASES = {
    "default": dj_database_url.parse(
        _normalize_database_url(_raw_database_url),
        conn_max_age=60,
    )
}
_db_name = str(DATABASES["default"].get("NAME") or "campus_v2")
DATABASES["default"]["TEST"] = {"NAME": _test_database_name(_db_name)}

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0").strip()
REDIS_KEY_PREFIX = ""

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "cache",
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
        },
    }
}

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [REDIS_URL],
            "prefix": f"campus{WORKTREE_SLOT}",
        },
    }
}

CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TIMEZONE = "Asia/Seoul"
CELERY_ENABLE_UTC = True
CELERY_BEAT_SCHEDULE: dict[str, dict[str, object]] = {}
CELERY_BEAT_SCHEDULE_FILENAME = os.environ.get(
    "CELERY_BEAT_SCHEDULE_FILENAME",
    f"/tmp/celerybeat-schedule-{WORKTREE_SLOT}",
)
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 3600}
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ko-kr"
TIME_ZONE = "UTC"
SERVICE_TZ = os.environ.get("SERVICE_TZ", "Asia/Seoul").strip() or "Asia/Seoul"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

API_DOCS_ENABLED = os.environ.get("API_DOCS_ENABLED", "0") == "1"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.common.authentication.PlaceholderBearerAuthentication",
    ],  # F-AUTH에서 JWT 인증 클래스로 교체한다
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "apps.common.renderers.EnvelopeJSONRenderer",
    ],
    "EXCEPTION_HANDLER": "apps.common.exceptions.api_exception_handler",
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.DomainCursorPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "apps.common.schema.EnvelopeAutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "CS Campus API",
    "DESCRIPTION": "AI-based Interactive CS Experiment Campus API",
    "VERSION": "2.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "security_warning": {
            "()": "apps.common.logging.SecurityWarningFilter",
        },
    },
    "formatters": {
        "json": {
            "()": "apps.common.logging.JsonLogFormatter",
        },
        "json_no_traceback": {
            "()": "apps.common.logging.JsonLogFormatter",
            "include_exc_info": False,
        },
    },
    "handlers": {
        "stdout": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "json",
        },
        "stdout_no_traceback": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "json_no_traceback",
            "filters": ["security_warning"],
        },
    },
    "root": {
        "handlers": ["stdout"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "django": {
            "handlers": ["stdout"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "django.request": {
            "handlers": ["stdout"],
            "level": "WARNING",
            "propagate": False,
        },
        "django.security": {
            "handlers": ["stdout_no_traceback"],
            "level": "WARNING",
            "propagate": False,
        },
        "django.channels.server": {
            "handlers": ["stdout"],
            "level": "ERROR",
            "propagate": False,
        },
        "apps.common.access": {
            "handlers": ["stdout"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
    },
}
