from datetime import UTC, date, datetime

import pytest

from campus_common import Settings, service_date, utc_now


def test_settings_loads_defaults_without_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "JWT_SECRET",
        "GOOGLE_CLIENT_SECRET",
        "INTERNAL_API_TOKEN",
        "LLM_API_KEY",
        "AI_DAILY_BUDGET_TOKENS",
        "AI_USER_RPM",
    ):
        monkeypatch.setenv(key, "")

    settings = Settings(_env_file=None)
    assert settings.env == "local"
    assert settings.service_tz == "Asia/Seoul"
    assert settings.embed_dim == 1536
    assert settings.llm_mode == "mock"
    assert settings.jwt_secret is None
    assert settings.google_client_secret is None
    assert settings.internal_api_token is None
    assert settings.llm_api_key is None
    assert settings.ai_daily_budget_tokens is None
    assert settings.ai_user_rpm is None


def test_settings_secret_is_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "example-only-not-real")
    settings = Settings(_env_file=None)
    assert settings.jwt_secret is not None
    assert "example-only-not-real" not in repr(settings)
    assert settings.jwt_secret.get_secret_value() == "example-only-not-real"


def test_service_date_uses_kst_boundary() -> None:
    # 2026-12-10 14:59:59 UTC == 2026-12-10 23:59:59 KST
    before_midnight_kst = datetime(2026, 12, 10, 14, 59, 59, tzinfo=UTC)
    assert service_date(before_midnight_kst, tz_name="Asia/Seoul") == date(2026, 12, 10)

    # 2026-12-10 15:00:00 UTC == 2026-12-11 00:00:00 KST
    at_midnight_kst = datetime(2026, 12, 10, 15, 0, 0, tzinfo=UTC)
    assert service_date(at_midnight_kst, tz_name="Asia/Seoul") == date(2026, 12, 11)


def test_service_date_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        service_date(datetime(2026, 12, 10, 15, 0, 0))


def test_utc_now_is_utc_aware() -> None:
    now = utc_now()
    assert now.tzinfo is UTC
