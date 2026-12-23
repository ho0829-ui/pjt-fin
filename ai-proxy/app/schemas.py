"""Pydantic request and response schemas for ai-proxy internal endpoints (D61)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
)

# ``budget_exempt`` in the requests below: Django sets it for admins only. Tokens are still counted,
# but the daily budget does not refuse the call.
ReasoningEffortField = Literal["none", "low", "medium", "high", "xhigh"]

EMBED_MAX_TEXTS = 64
EMBED_MAX_TEXT_CHARS = 4_000
EMBED_MAX_TOTAL_CHARS = 100_000

MAX_CHAT_MESSAGES = 64
MAX_TOKENS_CAP = 4096

EmbedText = Annotated[str, StringConstraints(min_length=1, max_length=EMBED_MAX_TEXT_CHARS)]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    llm_mode: Literal["mock", "live"]
    internal_token_configured: bool


class StreamChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=20_000)


class StreamChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[StreamChatMessage] = Field(min_length=1, max_length=MAX_CHAT_MESSAGES)
    max_tokens: int = Field(default=512, ge=1, le=MAX_TOKENS_CAP)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    mock_reply: str | None = Field(default=None, max_length=8_000)
    budget_exempt: StrictBool = False


class ChatRequest(BaseModel):
    """Single-shot or tool-calling chat request for advisor (OpenAI-compatible messages)."""

    model_config = ConfigDict(extra="forbid")

    messages: list[dict[str, Any]] = Field(min_length=1, max_length=MAX_CHAT_MESSAGES)
    max_tokens: int = Field(default=512, ge=1, le=MAX_TOKENS_CAP)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    tools: list[dict[str, Any]] | None = None
    tool_choice: Any = None
    response_format: dict[str, Any] | None = None
    # Optional per-call override of LLM_REASONING_EFFORT (advisor); ignored in mock mode.
    reasoning_effort: ReasoningEffortField | None = None
    budget_exempt: StrictBool = False

    @field_validator("messages")
    @classmethod
    def _validate_messages(cls, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for idx, msg in enumerate(messages):
            role = msg.get("role")
            if not isinstance(role, str) or role not in ("system", "user", "assistant", "tool"):
                raise ValueError(f"messages[{idx}].role must be system/user/assistant/tool")
        return messages


class ChatResponse(BaseModel):
    content: str
    tool_calls: list[dict[str, Any]]
    tokens_in: int
    tokens_out: int
    model: str
    latency_ms: int
    reasoning_tokens: int = 0


class EmbedModelInfoResponse(BaseModel):
    model: str
    dim: int
    ai_mode: Literal["mock", "live"]


class EmbedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texts: list[EmbedText] = Field(min_length=1, max_length=EMBED_MAX_TEXTS)
    purpose: Literal["content", "query"] = "content"
    budget_exempt: StrictBool = False

    @field_validator("texts")
    @classmethod
    def _validate_total_chars(cls, texts: list[str]) -> list[str]:
        total = sum(len(t) for t in texts)
        if total > EMBED_MAX_TOTAL_CHARS:
            raise ValueError(
                f"texts의 글자 수 합계는 {EMBED_MAX_TOTAL_CHARS}자 이하여야 합니다 (지금 {total}자)"
            )
        return texts


class EmbedResponse(BaseModel):
    vectors: list[list[float]]
    model: str
    dim: int
    tokens: int
