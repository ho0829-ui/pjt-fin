from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _is_repo_root(directory: Path) -> bool:
    if (directory / ".git").exists():
        return True
    pyproject = directory / "pyproject.toml"
    if pyproject.is_file():
        try:
            return "[tool.uv.workspace]" in pyproject.read_text(encoding="utf-8")
        except OSError:
            return False
    return False


def _find_env_file(starts: tuple[Path, ...] | None = None) -> str | None:
    """Walk upward from cwd and package location, stopping at the repository root."""
    search_starts = (Path.cwd(), Path(__file__).resolve().parent) if starts is None else starts
    for start in search_starts:
        for candidate in (start, *start.parents):
            env_path = candidate / ".env"
            if env_path.is_file():
                return str(env_path)
            if _is_repo_root(candidate):
                break
    return None


class Settings(BaseSettings):
    """Application settings matching .env.example 1:1.

    Secret fields never carry hardcoded fallback values (defaults are None).
    """

    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Environment & timezone
    env: Literal["local", "test", "prod"] = "local"
    service_tz: str = "Asia/Seoul"

    # Worktree slot & ports
    worktree_slot: int = 0
    port_offset: int = 0
    web_port: int = 5173
    core_port: int = 8000
    ai_port: int = 8001
    rt_port: int = 8002
    worker_metrics_port: int = 8003
    mock_port: int = 4010
    api_mode: Literal["mock", "real"] = "mock"
    domain: str = "http://localhost:5173"

    # Database & Redis (no embedded credential default in code; loaded from .env)
    database_url: SecretStr | None = None
    redis_url: SecretStr = SecretStr("redis://localhost:6379/0")

    # Auth
    jwt_secret: SecretStr | None = None
    jwt_access_ttl_min: int = 15
    jwt_refresh_ttl_days: int = 14
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str = "http://localhost:5173/api/v1/auth/google/callback"
    # Client IP: number of trusted reverse proxies that append to X-Forwarded-For.
    # 0 = use the socket peer. Prod (CloudFront -> ALB) = 2.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=10)
    # POST /auth/guest requests per client IP per minute (0 = unlimited)
    guest_rate_limit_per_min: int = Field(default=60, ge=0)
    # Anonymous quiz grading / hints per client IP per minute (D37, 0 = unlimited)
    quiz_anon_rate_limit_per_min: int = Field(default=30, ge=0)
    # Realtime: concurrent WebSocket connections per client IP, per server (0 = unlimited).
    # A venue Wi-Fi shares one public IP; a single-machine k6 run needs 0.
    rt_max_connections_per_ip: int = Field(default=200, ge=0)
    # GET /library/search per client IP per minute (D44(12), 0 = unlimited)
    library_search_rate_limit_per_min: int = Field(default=30, ge=0)

    # Golden bell: answers are accepted until deadline + grace (D44(6), 0 = no grace)
    gb_answer_grace_ms: int = Field(default=500, ge=0, le=5000)

    # Control room: cache toggle works only in the demo environment (D44(14))
    control_room_demo: bool = False

    # Mail
    mail_backend: Literal["smtp", "ses"] = "smtp"
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    mail_from: str = "noreply@localhost"
    aws_region: str = "ap-northeast-2"

    # Internal service-to-service
    ai_service_url: str = "http://localhost:8001"
    internal_api_token: SecretStr | None = None

    # AI / LLM
    llm_mode: Literal["mock", "live"] = "mock"
    llm_mock_scenario: Literal["ok", "slow", "error", "budget_exceeded"] = "ok"
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None
    embed_model: str | None = None
    embed_dim: int = 1536
    ai_daily_budget_tokens: int | None = Field(default=None, ge=0)
    ai_user_rpm: int | None = None
    ai_user_daily_limit: int = 30
    # Advisor runs per user per service date (KST), D44(10)
    advisor_user_daily_runs: int = Field(default=20, ge=1)

    @field_validator(
        "database_url",
        "jwt_secret",
        "google_client_id",
        "google_client_secret",
        "internal_api_token",
        "llm_base_url",
        "llm_api_key",
        "llm_model",
        "embed_model",
        "ai_daily_budget_tokens",
        "ai_user_rpm",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
