from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from campus_common import Settings, service_date, utc_now
from campus_common.config import _find_env_file


def test_settings_loads_defaults_without_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("ENV", "SERVICE_TZ", "EMBED_DIM", "LLM_MODE"):
        monkeypatch.delenv(key, raising=False)

    for key in (
        "JWT_SECRET",
        "GOOGLE_CLIENT_SECRET",
        "INTERNAL_API_TOKEN",
        "LLM_API_KEY",
        "AI_DAILY_BUDGET_TOKENS",
        "AI_USER_RPM",
        "AI_USER_DAILY_LIMIT",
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
    assert settings.ai_user_daily_limit is None


def test_settings_secret_is_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "example-only-not-real")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+asyncpg://produser:db-secret-sentinel@db.internal:5432/campus",
    )
    monkeypatch.setenv("REDIS_URL", "redis://:redis-secret-sentinel@redis.internal:6379/0")
    settings = Settings(_env_file=None)
    assert settings.jwt_secret is not None
    assert settings.database_url is not None
    rendered = repr(settings)
    assert "example-only-not-real" not in rendered
    assert "db-secret-sentinel" not in rendered
    assert "redis-secret-sentinel" not in rendered
    assert settings.jwt_secret.get_secret_value() == "example-only-not-real"
    assert "db-secret-sentinel" in settings.database_url.get_secret_value()
    assert "redis-secret-sentinel" in settings.redis_url.get_secret_value()


def test_settings_matches_env_example_keys() -> None:
    env_example = Path(__file__).resolve().parents[3] / ".env.example"
    env_keys = {
        line.strip().split("=", 1)[0].lower()
        for line in env_example.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#") and "=" in line
    }
    assert env_keys == set(Settings.model_fields.keys())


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


def test_find_env_file_stops_at_repo_root(tmp_path: Path) -> None:
    # A .env outside the repository must never be picked up.
    (tmp_path / ".env").write_text("ENV=prod\n", encoding="utf-8")

    git_repo = tmp_path / "git-repo"
    (git_repo / ".git").mkdir(parents=True)
    nested_git = git_repo / "services" / "core"
    nested_git.mkdir(parents=True)
    assert _find_env_file((nested_git,)) is None

    # A .env inside the repository root is discovered from nested service dirs.
    repo_env = git_repo / ".env"
    repo_env.write_text("ENV=local\n", encoding="utf-8")
    assert _find_env_file((nested_git,)) == str(repo_env)

    # A pyproject.toml with [tool.uv.workspace] also marks the repository boundary.
    ws_repo = tmp_path / "ws-repo"
    ws_repo.mkdir()
    (ws_repo / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["packages/common"]\n',
        encoding="utf-8",
    )
    nested_ws = ws_repo / "packages" / "common"
    nested_ws.mkdir(parents=True)
    assert _find_env_file((nested_ws,)) is None
