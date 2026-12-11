import os

from django.core.exceptions import ImproperlyConfigured

from config.settings.base import *  # noqa: F403
from config.settings.base import _build_origins, _parse_choice, _split_csv

DEBUG = False
IS_PRODUCTION = True
AUTH_COOKIE_SECURE = True

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set in production.")

JWT_SECRET = os.environ.get("JWT_SECRET", "").strip()
if len(JWT_SECRET.encode("utf-8")) < 32:
    raise ImproperlyConfigured("JWT_SECRET must be set to at least 32 bytes in production.")

if os.environ.get("AUTH_TEST_TOKEN_ENABLED", "0") == "1":
    raise ImproperlyConfigured("AUTH_TEST_TOKEN_ENABLED cannot be enabled in production.")
AUTH_TEST_TOKEN_ENABLED = False

LLM_MODE = _parse_choice("LLM_MODE", "mock", ("mock", "live"))
INTERNAL_API_TOKEN = os.environ.get("INTERNAL_API_TOKEN", "").strip()
if LLM_MODE == "live" and not INTERNAL_API_TOKEN:
    raise ImproperlyConfigured("INTERNAL_API_TOKEN must be set when LLM_MODE=live in production.")

SIMPLE_JWT = {  # noqa: F405
    **SIMPLE_JWT,  # noqa: F405
    "SIGNING_KEY": JWT_SECRET,
}

TRUSTED_PROXY_HOPS = int(os.environ.get("TRUSTED_PROXY_HOPS", "0"))
if TRUSTED_PROXY_HOPS < 1:
    raise ImproperlyConfigured("TRUSTED_PROXY_HOPS must be >= 1 in production.")

if not os.environ.get("DATABASE_URL", "").strip():
    raise ImproperlyConfigured("DATABASE_URL must be set in production.")

ALLOWED_HOSTS = _split_csv(os.environ.get("DJANGO_ALLOWED_HOSTS", ""))
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must be set in production.")

DOMAIN = os.environ.get("DOMAIN", "").strip().rstrip("/")
if not DOMAIN.startswith("https://"):
    raise ImproperlyConfigured("DOMAIN must be an https origin in production.")

GOOGLE_REDIRECT_URI = (
    os.environ.get("GOOGLE_REDIRECT_URI", "").strip() or f"{DOMAIN}/auth/google/done"
)

CORS_ALLOWED_ORIGINS = _build_origins(DOMAIN, os.environ.get("CORS_ALLOWED_ORIGINS", ""))
for _origin in CORS_ALLOWED_ORIGINS:
    if not _origin.startswith("https://"):
        raise ImproperlyConfigured("All CORS_ALLOWED_ORIGINS entries must use https in production.")
CSRF_TRUSTED_ORIGINS = list(CORS_ALLOWED_ORIGINS)

API_DOCS_ENABLED = os.environ.get("API_DOCS_ENABLED", "0") == "1"

SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "3600"))
# Subdomains / preload stay off until final domain topology is fixed in F-INFRA.
SECURE_HSTS_INCLUDE_SUBDOMAINS = os.environ.get("SECURE_HSTS_INCLUDE_SUBDOMAINS", "0") == "1"
SECURE_HSTS_PRELOAD = os.environ.get("SECURE_HSTS_PRELOAD", "0") == "1"
SECURE_SSL_REDIRECT = os.environ.get("SECURE_SSL_REDIRECT", "1") == "1"
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health$"]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Silence W005/W021 only while those HSTS sub-options are intentionally off (F-INFRA enables them).
SILENCED_SYSTEM_CHECKS: list[str] = []
if not SECURE_HSTS_INCLUDE_SUBDOMAINS:
    SILENCED_SYSTEM_CHECKS.append("security.W005")
if not SECURE_HSTS_PRELOAD:
    SILENCED_SYSTEM_CHECKS.append("security.W021")
