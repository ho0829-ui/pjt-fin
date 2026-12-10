"""Request/response models for ``/ta/*`` and ``/me/usage`` (docs/openapi/ai.yaml)."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StringConstraints, field_validator

from app.llm.client import LLMMode

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
MESSAGE_MAX_CHARS = 2_000
SIMULATOR_STATE_MAX_BYTES = 4_096
EXPERIMENT_TYPE_KEYS = frozenset(
    {"cpu_scheduler", "url_journey", "db_index", "hash_table", "cache_toggle", "panel"}
)


def state_size_bytes(state: dict[str, Any]) -> int:
    return len(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


class TaChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experiment_slug: Annotated[str, StringConstraints(pattern=SLUG_PATTERN)] | None = None
    conversation_id: UUID | None = None
    message: Annotated[str, StringConstraints(min_length=1, max_length=MESSAGE_MAX_CHARS)]
    hint_level: Annotated[StrictInt, Field(ge=1, le=3)]
    simulator_state: dict[str, Any] | None = None

    @field_validator("message")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("질문을 입력해 주세요")
        if "\x00" in value:
            # Postgres text cannot hold NUL; it also reaches history and search from here.
            raise ValueError("질문에 허용되지 않는 문자(NUL)가 있어요")
        return value

    @field_validator("simulator_state")
    @classmethod
    def _state(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        kind = value.get("type")
        if not isinstance(kind, str) or kind not in EXPERIMENT_TYPE_KEYS:
            raise ValueError("simulator_state.type은 실험 타입 키여야 합니다")
        if "config" in value and not isinstance(value["config"], dict):
            raise ValueError("simulator_state.config는 객체여야 합니다")
        for key in ("t", "step"):
            if key in value:
                number = value[key]
                if isinstance(number, bool) or not isinstance(number, int) or number < 0:
                    raise ValueError(f"simulator_state.{key}는 0 이상의 정수여야 합니다")
        size = state_size_bytes(value)
        if size > SIMULATOR_STATE_MAX_BYTES:
            raise ValueError(
                f"simulator_state는 {SIMULATOR_STATE_MAX_BYTES}바이트 이하여야 합니다 "
                f"(지금 {size}바이트)"
            )
        return value


class TaMessageItem(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    hint_level: int | None
    cache_hit: bool | None
    created_at: datetime


class TaConversation(BaseModel):
    conversation_id: UUID
    experiment_slug: str | None
    messages: list[TaMessageItem]


class TaConversationResponse(BaseModel):
    data: TaConversation


class MyAiUsage(BaseModel):
    service_date: date
    used_today: int
    daily_limit: int
    remaining: int
    ai_mode: LLMMode
    budget_exceeded: bool


class MyAiUsageResponse(BaseModel):
    data: MyAiUsage
