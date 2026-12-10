from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from campus_common import Settings, dispose_engine, get_engine, get_settings, service_date, utc_now
from campus_common.config import _find_env_file


def test_settings_loads_defaults_without_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "ENV",
        "SERVICE_TZ",
        "EMBED_DIM",
        "LLM_MODE",
        "AI_USER_DAILY_LIMIT",
        "REDIS_URL",
        "GB_ANSWER_GRACE_MS",
        "ADVISOR_USER_DAILY_RUNS",
        "LIBRARY_SEARCH_RATE_LIMIT_PER_MIN",
        "CONTROL_ROOM_DEMO",
    ):
        monkeypatch.delenv(key, raising=False)

    for key in (
        "DATABASE_URL",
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
    assert settings.database_url is None
    assert settings.redis_url.get_secret_value() == "redis://localhost:6379/0"
    assert settings.jwt_secret is None
    assert settings.google_client_secret is None
    assert settings.internal_api_token is None
    assert settings.llm_api_key is None
    assert settings.ai_daily_budget_tokens is None
    assert settings.ai_user_rpm is None
    assert settings.ai_user_daily_limit == 30
    assert settings.gb_answer_grace_ms == 500
    assert settings.advisor_user_daily_runs == 20
    assert settings.library_search_rate_limit_per_min == 30
    assert settings.control_room_demo is False


def test_settings_secret_is_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    db_pass = "super-secret-db-pass-example"
    redis_pass = "super-secret-redis-pass-example"
    db_url = f"postgresql+asyncpg://produser:{db_pass}@db.internal:5432/campus"
    redis_url = f"redis://:{redis_pass}@redis.internal:6379/0"

    monkeypatch.setenv("JWT_SECRET", "example-only-not-real")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("REDIS_URL", redis_url)

    settings = Settings(_env_file=None)
    rendered = repr(settings)
    assert settings.jwt_secret is not None
    assert settings.database_url is not None
    assert "example-only-not-real" not in rendered
    assert db_pass not in rendered
    assert redis_pass not in rendered
    assert db_pass not in str(settings)
    assert redis_pass not in str(settings)
    assert settings.jwt_secret.get_secret_value() == "example-only-not-real"
    assert settings.database_url.get_secret_value() == db_url
    assert settings.redis_url.get_secret_value() == redis_url


def test_env_example_matches_settings_fields_1_to_1() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    env_example = repo_root / ".env.example"
    assert env_example.is_file(), f".env.example not found at {env_example}"

    env_keys: set[str] = set()
    for raw_line in env_example.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, _ = line.partition("=")
        env_keys.add(key.strip().lower())

    settings_fields = set(Settings.model_fields.keys())
    assert env_keys == settings_fields


async def test_get_engine_rejects_url_change_until_disposed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url_a = "postgresql+asyncpg://user:pass-a@localhost:5432/campus_a"
    url_b = "postgresql+asyncpg://user:pass-b@localhost:5432/campus_b"

    await dispose_engine()
    try:
        monkeypatch.setenv("DATABASE_URL", url_a)
        get_settings.cache_clear()
        engine_a = get_engine()
        assert get_engine() is engine_a

        monkeypatch.setenv("DATABASE_URL", url_b)
        get_settings.cache_clear()
        with pytest.raises(RuntimeError, match="dispose_engine") as exc_info:
            get_engine()
        assert "pass-a" not in str(exc_info.value)
        assert "pass-b" not in str(exc_info.value)

        await dispose_engine()
        engine_b = get_engine()
        assert engine_b is not engine_a
    finally:
        await dispose_engine()
        get_settings.cache_clear()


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
