"""Environment-only configuration for ai-proxy (no DB, no backend imports)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

LLMMode = Literal["mock", "live"]
MockScenario = Literal["ok", "slow", "error", "stream_error", "budget_exceeded"]
MOCK_SCENARIOS: tuple[str, ...] = ("ok", "slow", "error", "stream_error", "budget_exceeded")
EnvName = Literal["local", "dev", "test", "prod"]
ReasoningEffort = Literal["none", "low", "medium", "high", "xhigh"]

_AI_PROXY_DIR = Path(__file__).resolve().parent.parent
_REPO_ROOT = _AI_PROXY_DIR.parent

# Load repository root .env without overriding already-set process env vars. Skipped when
# ENV=test so a developer's live GMS settings can never leak into the test session (N5).
if os.environ.get("ENV", "").strip().lower() != "test":
    load_dotenv(_REPO_ROOT / ".env", override=False)

DEFAULT_EMBED_DIM = 1536
MIN_EMBED_DIM = 1
MAX_EMBED_DIM = 4096

# GMS chat models are reasoning models: "none" keeps first-token latency under the 2s target.
REASONING_EFFORT_VALUES: tuple[str, ...] = ("none", "low", "medium", "high", "xhigh")
DEFAULT_REASONING_EFFORT = "none"
DEFAULT_REASONING_HEADROOM_TOKENS = 1024
MAX_REASONING_HEADROOM_TOKENS = 8192


def _parse_optional_positive_int(name: str, raw: str | None) -> int | None:
    if raw is None or not raw.strip():
        return None
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer.") from exc
    if value < 0:
        raise ValueError(f"{name} must be >= 0.")
    return None if value == 0 else value


def _parse_int_range(name: str, default: str, *, min_value: int, max_value: int) -> int:
    raw = os.environ.get(name, default).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer.") from exc
    if not (min_value <= value <= max_value):
        raise ValueError(f"{name} must be between {min_value} and {max_value}.")
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    env: EnvName
    log_level: str
    service_tz: str
    redis_url: str
    redis_key_prefix: str
    internal_api_token: str
    llm_mode: LLMMode
    llm_mock_scenario: MockScenario
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    embed_model: str
    embed_dim: int
    ai_daily_budget_tokens: int | None
    # "" = do not send reasoning_effort upstream; otherwise one of REASONING_EFFORT_VALUES.
    llm_reasoning_effort: str = DEFAULT_REASONING_EFFORT
    llm_reasoning_headroom_tokens: int = DEFAULT_REASONING_HEADROOM_TOKENS

    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.service_tz)

    def missing_live_config(self) -> list[str]:
        missing: list[str] = []
        if not self.llm_base_url:
            missing.append("LLM_BASE_URL")
        if not self.llm_api_key:
            missing.append("LLM_API_KEY")
        if not self.llm_model:
            missing.append("LLM_MODEL")
        if not self.embed_model:
            missing.append("EMBED_MODEL")
        return missing

    def validate_startup(self) -> None:
        """Enforce fail-closed startup invariants in prod."""
        if self.env == "prod":
            if not self.internal_api_token:
                raise RuntimeError("INTERNAL_API_TOKEN must be set when ENV=prod.")
            if self.llm_mode == "live" and (
                self.ai_daily_budget_tokens is None or self.ai_daily_budget_tokens <= 0
            ):
                raise RuntimeError(
                    "AI_DAILY_BUDGET_TOKENS must be a positive integer when ENV=prod and "
                    "LLM_MODE=live."
                )

    def __repr__(self) -> str:
        # Never expose secrets or base URLs in repr/logs.
        return (
            f"Settings(env={self.env!r}, llm_mode={self.llm_mode!r}, "
            f"llm_mock_scenario={self.llm_mock_scenario!r}, embed_dim={self.embed_dim}, "
            f"internal_token_configured={bool(self.internal_api_token)}, "
            f"ai_daily_budget_tokens={self.ai_daily_budget_tokens!r}, "
            f"llm_reasoning_effort={self.llm_reasoning_effort!r}, "
            f"llm_reasoning_headroom_tokens={self.llm_reasoning_headroom_tokens})"
        )


def load_settings() -> Settings:
    raw_env = os.environ.get("ENV", "dev").strip().lower() or "dev"
    if raw_env not in ("local", "dev", "test", "prod"):
        raise ValueError(f"ENV must be one of local, dev, test, prod (got {raw_env!r}).")

    raw_mode = os.environ.get("LLM_MODE", "mock").strip().lower() or "mock"
    if raw_mode not in ("mock", "live"):
        raise ValueError(f"LLM_MODE must be 'mock' or 'live' (got {raw_mode!r}).")

    raw_scenario = os.environ.get("LLM_MOCK_SCENARIO", "ok").strip().lower() or "ok"
    if raw_scenario not in MOCK_SCENARIOS:
        raise ValueError(
            "LLM_MOCK_SCENARIO must be one of ok, slow, error, stream_error, budget_exceeded "
            f"(got {raw_scenario!r})."
        )

    embed_dim = _parse_int_range(
        "EMBED_DIM",
        str(DEFAULT_EMBED_DIM),
        min_value=MIN_EMBED_DIM,
        max_value=MAX_EMBED_DIM,
    )
    raw_effort = os.environ.get("LLM_REASONING_EFFORT", DEFAULT_REASONING_EFFORT).strip().lower()
    if raw_effort and raw_effort not in REASONING_EFFORT_VALUES:
        raise ValueError(
            "LLM_REASONING_EFFORT must be empty or one of none, low, medium, high, xhigh "
            f"(got {raw_effort!r})."
        )
    headroom = _parse_int_range(
        "LLM_REASONING_HEADROOM_TOKENS",
        str(DEFAULT_REASONING_HEADROOM_TOKENS),
        min_value=0,
        max_value=MAX_REASONING_HEADROOM_TOKENS,
    )
    budget = _parse_optional_positive_int(
        "AI_DAILY_BUDGET_TOKENS",
        os.environ.get("AI_DAILY_BUDGET_TOKENS"),
    )

    return Settings(
        env=raw_env,  # type: ignore[arg-type]
        log_level=(os.environ.get("LOG_LEVEL", "INFO").strip().upper() or "INFO"),
        service_tz=(os.environ.get("SERVICE_TZ", "Asia/Seoul").strip() or "Asia/Seoul"),
        redis_url=(
            os.environ.get("REDIS_URL", "redis://localhost:6379/0").strip()
            or "redis://localhost:6379/0"
        ),
        redis_key_prefix=os.environ.get("REDIS_KEY_PREFIX", ""),
        internal_api_token=os.environ.get("INTERNAL_API_TOKEN", "").strip(),
        llm_mode=raw_mode,  # type: ignore[arg-type]
        llm_mock_scenario=raw_scenario,  # type: ignore[arg-type]
        llm_base_url=os.environ.get("LLM_BASE_URL", "").strip(),
        llm_api_key=os.environ.get("LLM_API_KEY", "").strip(),
        llm_model=os.environ.get("LLM_MODEL", "").strip(),
        embed_model=os.environ.get("EMBED_MODEL", "").strip(),
        embed_dim=embed_dim,
        ai_daily_budget_tokens=budget,
        llm_reasoning_effort=raw_effort,
        llm_reasoning_headroom_tokens=headroom,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
