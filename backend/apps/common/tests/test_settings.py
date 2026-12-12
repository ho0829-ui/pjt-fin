from __future__ import annotations

import importlib
import secrets
import sys

import pytest
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from apps.common.redis import delete_by_prefix, get_redis, rkey
from config.settings.base import _normalize_database_url, _parse_int_range, _test_database_name


def _reload_prod() -> object:
    sys.modules.pop("config.settings.prod", None)
    try:
        return importlib.import_module("config.settings.prod")
    finally:
        sys.modules.pop("config.settings.prod", None)


def _set_valid_prod_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DJANGO_SECRET_KEY", secrets.token_urlsafe(50))
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "2")
    monkeypatch.setenv("DATABASE_URL", "postgres://app:app@localhost:5432/campus_v2")
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "api.campus.example")
    monkeypatch.setenv("DOMAIN", "https://campus.example")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "")
    monkeypatch.setenv("AUTH_TEST_TOKEN_ENABLED", "0")
    # Pin AI proxy settings so a developer .env (e.g. LLM_MODE=live) cannot leak in.
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "")


def test_prod_settings_requires_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_valid_prod_env(monkeypatch)
    monkeypatch.setenv("DJANGO_SECRET_KEY", "")

    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        _reload_prod()


def test_prod_settings_requires_jwt_secret_min_32_bytes_and_trusted_proxy_hops_m5(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_valid_prod_env(monkeypatch)
    monkeypatch.setenv("JWT_SECRET", "")
    with pytest.raises(ImproperlyConfigured, match="JWT_SECRET"):
        _reload_prod()

    monkeypatch.setenv("JWT_SECRET", "a" * 31)
    with pytest.raises(ImproperlyConfigured, match="JWT_SECRET"):
        _reload_prod()

    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "0")
    with pytest.raises(ImproperlyConfigured, match="TRUSTED_PROXY_HOPS"):
        _reload_prod()


def test_prod_settings_requires_allowed_hosts_and_https_origins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_valid_prod_env(monkeypatch)
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "")

    with pytest.raises(ImproperlyConfigured, match="DJANGO_ALLOWED_HOSTS"):
        _reload_prod()

    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "api.campus.example")
    monkeypatch.setenv("DOMAIN", "http://campus.example")

    with pytest.raises(ImproperlyConfigured, match="DOMAIN"):
        _reload_prod()

    monkeypatch.setenv("DOMAIN", "https://campus.example")
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "http://insecure.campus.example")

    with pytest.raises(ImproperlyConfigured, match="CORS_ALLOWED_ORIGINS"):
        _reload_prod()


def test_prod_settings_hardening_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_valid_prod_env(monkeypatch)
    jwt_secret = secrets.token_hex(32)
    monkeypatch.setenv("JWT_SECRET", jwt_secret)

    mod = _reload_prod()
    assert mod.DEBUG is False  # type: ignore[attr-defined]
    assert mod.SECURE_HSTS_SECONDS >= 3600  # type: ignore[attr-defined]
    assert mod.SECURE_HSTS_INCLUDE_SUBDOMAINS is False  # type: ignore[attr-defined]
    assert mod.SECURE_HSTS_PRELOAD is False  # type: ignore[attr-defined]
    assert mod.SECURE_SSL_REDIRECT is True  # type: ignore[attr-defined]
    assert mod.CORS_ALLOWED_ORIGINS == ["https://campus.example"]  # type: ignore[attr-defined]
    assert mod.AUTH_COOKIE_SECURE is True  # type: ignore[attr-defined]
    assert mod.IS_PRODUCTION is True  # type: ignore[attr-defined]
    assert mod.SIMPLE_JWT["SIGNING_KEY"] == jwt_secret  # type: ignore[attr-defined]
    assert mod.TRUSTED_PROXY_HOPS == 2  # type: ignore[attr-defined]


def test_prod_settings_rejects_auth_test_token_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_valid_prod_env(monkeypatch)
    monkeypatch.setenv("AUTH_TEST_TOKEN_ENABLED", "1")

    with pytest.raises(ImproperlyConfigured, match="AUTH_TEST_TOKEN_ENABLED"):
        _reload_prod()


def test_normalize_database_url_converts_v1_schemes() -> None:
    assert (
        _normalize_database_url("postgresql+asyncpg://app:app@localhost:5432/campus_v2")
        == "postgres://app:app@localhost:5432/campus_v2"
    )
    assert (
        _normalize_database_url("postgresql+psycopg://app:app@localhost:5432/campus_v2")
        == "postgres://app:app@localhost:5432/campus_v2"
    )
    assert (
        _normalize_database_url("postgres://app:app@localhost:5432/campus_v2")
        == "postgres://app:app@localhost:5432/campus_v2"
    )


def test_database_test_name_prefix_and_truncation() -> None:
    assert _test_database_name("campus_wt_v2_base") == "campus_test_campus_wt_v2_base"
    long_name = _test_database_name("x" * 80)
    assert len(long_name) == 63
    assert long_name.startswith("campus_test_")


def test_drf_default_auth_and_append_slash_settings() -> None:
    assert settings.REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"] == [
        "apps.common.authentication.BearerAuthentication"
    ]
    assert settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"] == [
        "rest_framework.permissions.AllowAny"
    ]
    assert settings.REST_FRAMEWORK["DEFAULT_PARSER_CLASSES"] == [
        "rest_framework.parsers.JSONParser"
    ]
    assert settings.APPEND_SLASH is False
    assert settings.LOGGING["loggers"]["django.channels.server"]["level"] == "ERROR"


def test_redis_key_prefix_isolation_and_cleanup() -> None:
    assert settings.REDIS_KEY_PREFIX.startswith(f"test:{settings.WORKTREE_SLOT}:")
    key = rkey("probe", "isolation")
    assert key == f"{settings.REDIS_KEY_PREFIX}probe:isolation"

    client = get_redis()
    client.set(key, "1", ex=60)
    assert client.get(key) == "1"

    removed = delete_by_prefix(f"{settings.REDIS_KEY_PREFIX}probe:")
    assert removed == 1
    assert client.get(key) is None


def test_public_cache_ttl_sec_default_and_range_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert settings.PUBLIC_CACHE_TTL_SEC == 60
    assert _parse_int_range("PUBLIC_CACHE_TTL_SEC", "60", min_value=1, max_value=3600) == 60

    for invalid in ("0", "-1", "3601", "not-a-number"):
        monkeypatch.setenv("PUBLIC_CACHE_TTL_SEC", invalid)
        with pytest.raises(ImproperlyConfigured, match="PUBLIC_CACHE_TTL_SEC"):
            _parse_int_range("PUBLIC_CACHE_TTL_SEC", "60", min_value=1, max_value=3600)
