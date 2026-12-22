from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from celery.schedules import crontab
from corsheaders.defaults import default_headers
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT = BASE_DIR.parent

# Load repository root .env without overriding already-set environment variables.
load_dotenv(REPO_ROOT / ".env", override=False)


def _parse_int_range(
    name: str,
    default: str,
    *,
    min_value: int,
    max_value: int,
    blank_as_default: bool = False,
) -> int:
    raw = os.environ.get(name, default).strip()
    if not raw and blank_as_default:
        raw = default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} must be an integer.") from exc
    if not (min_value <= value <= max_value):
        raise ImproperlyConfigured(f"{name} must be between {min_value} and {max_value}.")
    return value


def _parse_optional_positive_int(name: str) -> int | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} must be an integer.") from exc
    if value < 0:
        raise ImproperlyConfigured(f"{name} must be >= 0.")
    return None if value == 0 else value


def _parse_choice(name: str, default: str, choices: tuple[str, ...]) -> str:
    raw = os.environ.get(name, "").strip().lower() or default
    if raw not in choices:
        raise ImproperlyConfigured(f"{name} must be one of {', '.join(choices)}.")
    return raw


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
REDIS_KEY_PREFIX = os.environ.get("REDIS_KEY_PREFIX", "")

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "dj",  # 공용 응답 캐시 `cache:{scope}:*`와 이름 공간 분리 (D62)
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
CELERY_BEAT_SCHEDULE: dict[str, dict[str, object]] = {
    "goldenbell-refinalize-stale": {
        "task": "goldenbell.refinalize_stale",
        "schedule": 60.0,
    },
    "lounge-flush-view-counts": {
        "task": "lounge.flush_view_counts",
        "schedule": 30.0,
    },
    "advisor-daily-maintenance": {
        "task": "advisor.daily_maintenance",
        "schedule": crontab(hour=0, minute=0),
    },
    "recommendations-recompute-similarities": {
        "task": "recommendations.recompute_similarities",
        "schedule": crontab(minute=0),
    },
}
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

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

JWT_SECRET = os.environ.get("JWT_SECRET", "").strip()
JWT_ACCESS_TTL_MIN = int(os.environ.get("JWT_ACCESS_TTL_MIN", "15"))
JWT_REFRESH_TTL_DAYS = int(os.environ.get("JWT_REFRESH_TTL_DAYS", "14"))
EMAIL_VERIFY_TTL_HOURS = int(os.environ.get("EMAIL_VERIFY_TTL_HOURS", "24"))
PASSWORD_RESET_TIMEOUT = int(os.environ.get("PASSWORD_RESET_TIMEOUT", "3600"))
AUTH_COOKIE_SECURE = False
IS_PRODUCTION = False

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=JWT_ACCESS_TTL_MIN),
    "ALGORITHM": "HS256",
    "SIGNING_KEY": JWT_SECRET or SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "sub",
    "TOKEN_TYPE_CLAIM": "type",
    "JTI_CLAIM": "jti",
    "LEEWAY": timedelta(seconds=10),
}

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
GOOGLE_REDIRECT_URI = (
    os.environ.get("GOOGLE_REDIRECT_URI", "").strip() or f"{DOMAIN}/auth/google/done"
)

TRUSTED_PROXY_HOPS = int(os.environ.get("TRUSTED_PROXY_HOPS", "0"))
GUEST_RATE_LIMIT_PER_MIN = int(os.environ.get("GUEST_RATE_LIMIT_PER_MIN", "60"))
QUIZ_ANON_RATE_LIMIT_PER_MIN = int(os.environ.get("QUIZ_ANON_RATE_LIMIT_PER_MIN", "30"))
LIBRARY_SEARCH_RATE_LIMIT_PER_MIN = int(os.environ.get("LIBRARY_SEARCH_RATE_LIMIT_PER_MIN", "30"))
COMMUNITY_WRITE_RATE_LIMIT_PER_MIN = int(os.environ.get("COMMUNITY_WRITE_RATE_LIMIT_PER_MIN", "10"))
RT_MAX_CONNECTIONS_PER_IP = _parse_int_range(
    "RT_MAX_CONNECTIONS_PER_IP", "200", min_value=0, max_value=100000
)
RT_DRAIN_TIMEOUT_SEC = _parse_int_range("RT_DRAIN_TIMEOUT_SEC", "10", min_value=0, max_value=60)
RT_SEND_BUFFER_LIMIT_BYTES = _parse_int_range(
    "RT_SEND_BUFFER_LIMIT_BYTES", "65536", min_value=4096, max_value=4194304
)
CAMPUS_BUILDINGS_YAML = os.environ.get("CAMPUS_BUILDINGS_YAML", "").strip() or str(
    REPO_ROOT / "content" / "_buildings.yaml"
)
CONTENT_ROOT = os.environ.get("CONTENT_ROOT", "").strip() or str(REPO_ROOT / "content")
EXPERIMENT_TYPE_SCHEMAS_DIR = os.environ.get("EXPERIMENT_TYPE_SCHEMAS_DIR", "").strip() or str(
    REPO_ROOT / "docs" / "openapi" / "schemas" / "experiment-types"
)
GB_ANSWER_GRACE_MS = _parse_int_range("GB_ANSWER_GRACE_MS", "500", min_value=0, max_value=5000)
GB_TICKET_TTL_SEC = _parse_int_range("GB_TICKET_TTL_SEC", "30", min_value=5, max_value=300)
PUBLIC_CACHE_TTL_SEC = _parse_int_range("PUBLIC_CACHE_TTL_SEC", "60", min_value=1, max_value=3600)
GOLDEN_BELL_QUESTION_SOURCE = os.environ.get(
    "GOLDEN_BELL_QUESTION_SOURCE",
    "apps.goldenbell.question_source.DjangoQuizzesQuestionSource",
).strip()

AUTH_TEST_TOKEN_ENABLED = os.environ.get("AUTH_TEST_TOKEN_ENABLED", "0") == "1"
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "").strip()

# AI Proxy & Django AI guards (D47, D52, D61)
AI_PROXY_URL = (
    os.environ.get("AI_PROXY_URL", "http://localhost:8001").strip().rstrip("/")
    or "http://localhost:8001"
)
INTERNAL_API_TOKEN = os.environ.get("INTERNAL_API_TOKEN", "").strip()
LLM_MODE = _parse_choice("LLM_MODE", "mock", ("mock", "live"))
LLM_MOCK_SCENARIO = _parse_choice(
    "LLM_MOCK_SCENARIO", "ok", ("ok", "slow", "error", "stream_error", "budget_exceeded")
)
AI_USER_RPM = _parse_int_range(
    "AI_USER_RPM", "10", min_value=0, max_value=600, blank_as_default=True
)
AI_USER_DAILY_LIMIT = _parse_int_range(
    "AI_USER_DAILY_LIMIT", "30", min_value=0, max_value=10000, blank_as_default=True
)
ADVISOR_USER_DAILY_RUNS = _parse_int_range(
    "ADVISOR_USER_DAILY_RUNS", "20", min_value=0, max_value=10000, blank_as_default=True
)
AI_DAILY_BUDGET_TOKENS = _parse_optional_positive_int("AI_DAILY_BUDGET_TOKENS")
# Django -> ai-proxy read timeout. Keep it above ai-proxy's own worst case (non-stream chat 40 s,
# llm-check 45 s, stream first token 25 s; 06-ai §4) so ai-proxy always answers first (L5).
AI_PROXY_TIMEOUT_SEC = _parse_int_range(
    "AI_PROXY_TIMEOUT_SEC", "50", min_value=1, max_value=120, blank_as_default=True
)
EMBED_DIM = _parse_int_range(
    "EMBED_DIM", "1536", min_value=1, max_value=2000, blank_as_default=True
)

_MAIL_BACKENDS = {
    "smtp": "django.core.mail.backends.smtp.EmailBackend",
    "console": "django.core.mail.backends.console.EmailBackend",
    "locmem": "django.core.mail.backends.locmem.EmailBackend",
}
MAIL_BACKEND = os.environ.get("MAIL_BACKEND", "smtp").strip().lower()
EMAIL_BACKEND = _MAIL_BACKENDS.get(MAIL_BACKEND, _MAIL_BACKENDS["smtp"])
EMAIL_HOST = os.environ.get("SMTP_HOST", "localhost").strip()
EMAIL_PORT = int(os.environ.get("SMTP_PORT", "1025"))
EMAIL_HOST_USER = os.environ.get("SMTP_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("SMTP_USE_TLS", "0") == "1"
DEFAULT_FROM_EMAIL = os.environ.get("MAIL_FROM", "noreply@localhost").strip()
EMAIL_TIMEOUT = 10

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

# Control room (F-CTRL, D64): cache toggle only in demo environments; Redis request /
# cache-hit counters (apps.common.metrics) on by default.
CONTROL_ROOM_DEMO = os.environ.get("CONTROL_ROOM_DEMO", "0") == "1"
REQUEST_METRICS_ENABLED = os.environ.get("REQUEST_METRICS_ENABLED", "1") == "1"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.common.authentication.BearerAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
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
    "ENUM_NAME_OVERRIDES": {
        "GbRoleEnum": [("player", "player"), ("host", "host")],
        "LlmModeEnum": [("mock", "mock"), ("live", "live")],
    },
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
