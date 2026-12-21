"""OpenAI-compatible LLM & Embedding client wrapper (mock + live, D27, D36, D61)."""

from __future__ import annotations

import asyncio
import functools
import hashlib
import logging
import math
import struct
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeVar, cast, runtime_checkable

import anyio
import httpx
import openai
from openai import AsyncOpenAI

from app.config import (
    DEFAULT_EMBED_DIM,
    DEFAULT_REASONING_EFFORT,
    DEFAULT_REASONING_HEADROOM_TOKENS,
    LLMMode,
    MockScenario,
    Settings,
    get_settings,
)
from app.errors import AIUnavailableError, BudgetExceededError

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SEC: float = 5.0
READ_TIMEOUT_SEC: float = 30.0
FIRST_TOKEN_TIMEOUT_SEC: float = 20.0
# Overall deadlines including retries (L5): must stay below Django AI_PROXY_TIMEOUT_SEC.
STREAM_FIRST_TOKEN_DEADLINE_SEC: float = 25.0  # create() retries + first content token
CALL_TOTAL_TIMEOUT_SEC: float = 40.0  # non-stream chat / embeddings, retries included
MAX_RETRIES: int = 2
STREAM_CLOSE_TIMEOUT_SEC: float = 5.0
PING_CHAT_MAX_TOKENS: int = 16
RETRY_BASE_DELAY_SEC: float = 0.25

MOCK_OK_CHUNK_DELAY_SEC: float = 0.01
MOCK_SLOW_FIRST_CHUNK_DELAY_SEC: float = 3.0
MOCK_SLOW_CHUNK_DELAY_SEC: float = 0.3
MOCK_CHUNK_SIZE: int = 6
# ``stream_error``: number of token chunks sent before the stream fails mid-answer.
MOCK_STREAM_ERROR_AFTER_CHUNKS: int = 3

PingMethod = Literal["mock", "models", "chat"]
_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class ChatResult:
    content: str
    tool_calls: list[dict[str, Any]]
    tokens_in: int
    tokens_out: int
    model: str
    reasoning_tokens: int = 0


@dataclass(frozen=True, slots=True)
class StreamChunk:
    text: str = ""
    done: bool = False
    tokens_in: int | None = None
    tokens_out: int | None = None
    model: str | None = None
    reasoning_tokens: int | None = None


@dataclass(frozen=True, slots=True)
class EmbedResult:
    vectors: list[list[float]]
    model: str
    dim: int
    tokens: int


class EmbeddingDimensionError(AIUnavailableError):
    """503 AI_UNAVAILABLE with reason=dimension_mismatch when vector dim != EMBED_DIM."""

    def __init__(
        self,
        *,
        actual_dimensions: int,
        expected_dimensions: int = DEFAULT_EMBED_DIM,
        supports_dimensions_param: bool = True,
    ) -> None:
        self.actual_dimensions = actual_dimensions
        self.expected_dimensions = expected_dimensions
        self.supports_dimensions_param = supports_dimensions_param
        if not supports_dimensions_param:
            message = (
                f"임베딩 차원이 {actual_dimensions}이며 dimensions={expected_dimensions} "
                f"파라미터를 지원하지 않습니다. {expected_dimensions}차원 모델로 교체하거나 "
                "마이그레이션을 검토해 주세요."
            )
        else:
            message = (
                f"임베딩 차원이 {actual_dimensions}(기대값 {expected_dimensions})로 일치하지 "
                f"않습니다. {expected_dimensions}차원 모델로 교체하거나 마이그레이션을 검토해 "
                "주세요."
            )
        super().__init__(
            message=message,
            reason="dimension_mismatch",
            extra_details={
                "actual_dimensions": actual_dimensions,
                "expected_dimensions": expected_dimensions,
            },
        )


@runtime_checkable
class LLMClient(Protocol):
    @property
    def mode(self) -> LLMMode: ...

    @property
    def model(self) -> str: ...

    @property
    def embed_model(self) -> str: ...

    @property
    def embed_dim(self) -> int: ...

    async def chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: Sequence[Mapping[str, Any]] | None = None,
        tool_choice: Any = None,
        response_format: Mapping[str, Any] | None = None,
        mock_reply: str | None = None,
        reasoning_effort: str | None = None,
    ) -> ChatResult: ...

    def stream_chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> AsyncIterator[StreamChunk]: ...

    async def embed(self, texts: Sequence[str], *, purpose: str = "content") -> EmbedResult: ...

    async def ping(self) -> int: ...

    def completion_headroom(self, reasoning_effort: str | None = None) -> int: ...

    async def aclose(self) -> None: ...


def estimate_tokens(text: str) -> int:
    """Rough token count heuristic: max(1, ceil(len(text) / 2)) (06-ai.md §0)."""
    return max(1, math.ceil(len(text) / 2))


def estimate_messages_tokens(messages: Sequence[Mapping[str, Any]]) -> int:
    parts: list[str] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str) and content:
            parts.append(content)
    return estimate_tokens("\n".join(parts))


def deterministic_unit_vector(text: str, dim: int = DEFAULT_EMBED_DIM) -> list[float]:
    """Build a deterministic L2-normalized vector of length ``dim`` without numpy."""
    seed = hashlib.blake2b(text.encode("utf-8"), digest_size=32).digest()
    raw: list[float] = []
    counter = 0
    while len(raw) < dim:
        block = hashlib.blake2b(
            seed + counter.to_bytes(4, "big"),
            digest_size=64,
        ).digest()
        values = struct.unpack(">32h", block)
        remaining = dim - len(raw)
        for v in values[:remaining]:
            raw.append(v / 32768.0)
        counter += 1

    norm = math.sqrt(sum(x * x for x in raw))
    if norm == 0.0:
        unit = [0.0] * dim
        if dim > 0:
            unit[0] = 1.0
        return unit
    return [x / norm for x in raw]


def build_mock_reply(messages: Sequence[Mapping[str, Any]]) -> str:
    """Build a deterministic short response derived from the last user message."""
    last_user = ""
    for msg in reversed(messages):
        if msg.get("role") == "user" and isinstance(msg.get("content"), str):
            last_user = msg["content"]
            break
    if not last_user and messages:
        raw = messages[-1].get("content")
        last_user = raw if isinstance(raw, str) else ""

    normalized = " ".join(last_user.split()).strip()
    if not normalized:
        return "[목업 응답] 질문을 입력해 주시면 실험 개념을 안내해 드릴게요."

    preview = normalized[:40] + ("…" if len(normalized) > 40 else "")
    digest = hashlib.blake2b(normalized.encode("utf-8"), digest_size=3).hexdigest()
    return f"[목업 응답 #{digest}] '{preview}'에 대한 핵심 개념을 확인해 보세요."


def _split_chunks(text: str, chunk_size: int = MOCK_CHUNK_SIZE) -> list[str]:
    if not text:
        return []
    return [text[i : i + chunk_size] for i in range(0, len(text), chunk_size)]


class MockLLMClient:
    """Deterministic mock LLM client supporting ``LLM_MOCK_SCENARIO`` states (D27, D36)."""

    def __init__(
        self,
        *,
        scenario: MockScenario = "ok",
        embed_dim: int = DEFAULT_EMBED_DIM,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        ok_chunk_delay_sec: float = MOCK_OK_CHUNK_DELAY_SEC,
        slow_first_chunk_delay_sec: float = MOCK_SLOW_FIRST_CHUNK_DELAY_SEC,
        slow_chunk_delay_sec: float = MOCK_SLOW_CHUNK_DELAY_SEC,
    ) -> None:
        self._scenario: MockScenario = scenario
        self._embed_dim = embed_dim
        self._sleep = sleep
        self._ok_chunk_delay_sec = ok_chunk_delay_sec
        self._slow_first_chunk_delay_sec = slow_first_chunk_delay_sec
        self._slow_chunk_delay_sec = slow_chunk_delay_sec
        self.last_ping_method: PingMethod | None = None

    @property
    def mode(self) -> LLMMode:
        return "mock"

    @property
    def model(self) -> str:
        return "mock"

    @property
    def embed_model(self) -> str:
        return "mock"

    @property
    def embed_dim(self) -> int:
        return self._embed_dim

    @property
    def scenario(self) -> MockScenario:
        return self._scenario

    def _raise_for_scenario(self) -> None:
        if self._scenario == "error":
            raise AIUnavailableError(reason="upstream_error")
        if self._scenario == "budget_exceeded":
            raise BudgetExceededError()

    async def chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: Sequence[Mapping[str, Any]] | None = None,
        tool_choice: Any = None,
        response_format: Mapping[str, Any] | None = None,
        mock_reply: str | None = None,
        reasoning_effort: str | None = None,
    ) -> ChatResult:
        del max_tokens, temperature, tools, tool_choice, response_format, reasoning_effort
        self._raise_for_scenario()
        if self._scenario == "slow":
            await self._sleep(self._slow_first_chunk_delay_sec)

        text = mock_reply if mock_reply is not None else build_mock_reply(messages)
        return ChatResult(
            content=text,
            tool_calls=[],
            tokens_in=estimate_messages_tokens(messages),
            tokens_out=estimate_tokens(text),
            model="mock",
        )

    async def stream_chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> AsyncIterator[StreamChunk]:
        del max_tokens, temperature
        self._raise_for_scenario()

        text = mock_reply if mock_reply is not None else build_mock_reply(messages)
        pieces = _split_chunks(text)

        if self._scenario == "slow":
            await self._sleep(self._slow_first_chunk_delay_sec)

        if self._scenario == "stream_error":
            # Embedding/search and the first tokens succeed, then the stream breaks (the
            # "answer cut off" path). With no tokens at all this fails before the first chunk.
            pieces = pieces[:MOCK_STREAM_ERROR_AFTER_CHUNKS]

        for idx, piece in enumerate(pieces):
            if idx > 0:
                delay = (
                    self._slow_chunk_delay_sec
                    if self._scenario == "slow"
                    else self._ok_chunk_delay_sec
                )
                if delay > 0:
                    await self._sleep(delay)
            yield StreamChunk(text=piece, done=False)

        if self._scenario == "stream_error":
            raise AIUnavailableError(
                "AI 답변이 도중에 끊겼어요. 잠시 후 다시 시도해 주세요.",
                reason="upstream_error",
            )

        yield StreamChunk(
            text="",
            done=True,
            tokens_in=estimate_messages_tokens(messages),
            tokens_out=estimate_tokens(text),
            model="mock",
        )

    async def embed(self, texts: Sequence[str], *, purpose: str = "content") -> EmbedResult:
        # Content embedding always succeeds so content pipeline dev is never blocked by UI mock
        # scenarios; query embedding respects mock error/budget_exceeded scenarios.
        if purpose == "query":
            self._raise_for_scenario()
        vectors = [deterministic_unit_vector(t, self._embed_dim) for t in texts]
        tokens = sum(estimate_tokens(t) for t in texts) if texts else 0
        return EmbedResult(vectors=vectors, model="mock", dim=self._embed_dim, tokens=tokens)

    def completion_headroom(self, reasoning_effort: str | None = None) -> int:
        del reasoning_effort
        return 0

    async def ping(self) -> int:
        if self._scenario == "error":
            raise AIUnavailableError(reason="upstream_error")
        self.last_ping_method = "mock"
        return 0

    async def aclose(self) -> None:
        return None


_UNSUPPORTED_CODES: frozenset[str] = frozenset({"unsupported_parameter", "unsupported_value"})
_REASON_MESSAGES: dict[str, str] = {
    "auth": "AI 서버 인증에 실패했어요. 관리자에게 문의해 주세요.",
    "model_not_found": "AI 모델 설정을 확인해야 해요. 관리자에게 문의해 주세요.",
    "unsupported_parameter": "AI 서버가 요청 형식을 지원하지 않아요. 관리자에게 문의해 주세요.",
    "timeout": "AI 응답 시간이 초과되었어요. 잠시 후 다시 시도해 주세요.",
}


@dataclass(frozen=True, slots=True)
class UpstreamErrorInfo:
    """Error code fields parsed from an upstream body (never the upstream message text)."""

    status: int | None
    code: str | None
    param: str | None


def _upstream_error_info(exc: Exception) -> UpstreamErrorInfo:
    """Read ``code``/``param`` from standard OpenAI or GMS-wrapped error bodies.

    Standard: ``{"error": {"message", "type", "param", "code"}}``.
    GMS wraps it once more: ``{"message", "statusCode", "error": {"error": {...}}}``.
    The deepest ``error`` object wins.
    """
    if not isinstance(exc, openai.APIStatusError):
        return UpstreamErrorInfo(status=None, code=None, param=None)
    body: Any = None
    try:
        body = exc.response.json()
    except Exception:
        body = getattr(exc, "body", None)
    code: str | None = None
    param: str | None = None
    node: Any = body
    for _ in range(4):
        if not isinstance(node, Mapping):
            break
        if isinstance(node.get("code"), str) and node["code"]:
            code = node["code"]
        if isinstance(node.get("param"), str) and node["param"]:
            param = node["param"]
        node = node.get("error")
    return UpstreamErrorInfo(status=exc.status_code, code=code, param=param)


def classify_upstream_error(exc: BaseException) -> str:
    """Map an upstream failure to details.reason: auth/model_not_found/unsupported_parameter/
    timeout/upstream_error."""
    if isinstance(exc, (openai.APITimeoutError, TimeoutError, httpx.TimeoutException)):
        return "timeout"
    if isinstance(exc, openai.APIStatusError):
        if exc.status_code in (401, 403):
            return "auth"
        info = _upstream_error_info(exc)
        if info.code == "model_not_found":
            return "model_not_found"
        if info.code in _UNSUPPORTED_CODES:
            return "unsupported_parameter"
    return "upstream_error"


def _is_retryable_upstream_error(exc: Exception, *, retry_read_timeout: bool = True) -> bool:
    """Connection errors, 5xx and (optionally) timeouts are retried before the first byte.

    A read timeout on a non-stream chat is not retried: GMS may already be generating (and
    billing) that completion, so a retry would be processed twice but settled once (L3).
    Connect/pool timeouts never reached the upstream and stay retryable.
    """
    if isinstance(exc, openai.APITimeoutError):
        if retry_read_timeout:
            return True
        return isinstance(exc.__cause__, (httpx.ConnectTimeout, httpx.PoolTimeout))
    if isinstance(exc, openai.APIConnectionError):
        return True
    return isinstance(exc, openai.APIStatusError) and exc.status_code >= 500


def _is_param_rejection(exc: Exception, param: str) -> bool:
    """400/422 that names ``param`` as unsupported (standard or GMS-wrapped body)."""
    if not isinstance(exc, (openai.BadRequestError, openai.UnprocessableEntityError)):
        return False
    info = _upstream_error_info(exc)
    return info.param == param and (info.code is None or info.code in _UNSUPPORTED_CODES)


def _is_reasoning_effort_rejection(exc: Exception) -> bool:
    return _is_param_rejection(exc, "reasoning_effort")


def _is_stream_options_rejection(exc: Exception) -> bool:
    # Only a 400 that points at stream_options disables it process-wide (M2): content filter,
    # context length or malformed-message 400s must not turn off usage reporting forever.
    return _is_param_rejection(exc, "stream_options")


def _translate_openai_error(exc: BaseException, *, operation: str) -> AIUnavailableError:
    reason = classify_upstream_error(exc)
    status = exc.status_code if isinstance(exc, openai.APIStatusError) else None
    # Log only the operation, HTTP status and reason code: never upstream message/URL/model.
    logger.warning(
        "LLM %s failed (status=%s, reason=%s, error=%s)",
        operation,
        status if status is not None else "-",
        reason,
        type(exc).__name__,
    )
    if reason in _REASON_MESSAGES:
        return AIUnavailableError(_REASON_MESSAGES[reason], reason=reason)
    if isinstance(exc, openai.APIConnectionError):
        return AIUnavailableError(
            "AI 서버에 연결할 수 없어요. 잠시 후 다시 시도해 주세요.",
            reason="upstream_error",
        )
    if isinstance(exc, openai.APIStatusError):
        return AIUnavailableError(
            "AI 서버 오류가 발생했어요. 잠시 후 다시 시도해 주세요.",
            reason="upstream_error",
        )
    return AIUnavailableError(reason="upstream_error")


def _extract_tool_calls(message: Any) -> list[dict[str, Any]]:
    raw_calls = getattr(message, "tool_calls", None) or []
    out: list[dict[str, Any]] = []
    for call in raw_calls:
        fn = getattr(call, "function", None)
        out.append(
            {
                "id": str(getattr(call, "id", "")),
                "type": str(getattr(call, "type", "function")),
                "function": {
                    "name": str(getattr(fn, "name", "")) if fn is not None else "",
                    "arguments": str(getattr(fn, "arguments", "")) if fn is not None else "",
                },
            }
        )
    return out


def _extract_reasoning_tokens(usage: Any) -> int | None:
    details = getattr(usage, "completion_tokens_details", None) if usage is not None else None
    value = getattr(details, "reasoning_tokens", None) if details is not None else None
    return int(value) if isinstance(value, int) else None


@dataclass
class UpstreamCompat:
    """Process-wide upstream capability flags (one 400 per process, then the param is omitted)."""

    reasoning_effort_supported: bool = True
    stream_options_supported: bool = True
    # True once an upstream call carrying reasoning_effort succeeded: until then a rejection
    # fallback (which drops "none" and therefore needs headroom) is still possible (N1).
    reasoning_effort_confirmed: bool = False

    def disable_reasoning_effort(self) -> None:
        if self.reasoning_effort_supported:
            self.reasoning_effort_supported = False
            logger.warning(
                "LLM endpoint rejected reasoning_effort; retrying without it and omitting it "
                "for the rest of this process"
            )

    def disable_stream_options(self, status_code: int) -> None:
        if self.stream_options_supported:
            self.stream_options_supported = False
            logger.info(
                "LLM endpoint returned %s with stream_options; retrying without it",
                status_code,
            )

    def reset(self) -> None:
        self.reasoning_effort_supported = True
        self.stream_options_supported = True
        self.reasoning_effort_confirmed = False


_PROCESS_COMPAT = UpstreamCompat()


def get_process_compat() -> UpstreamCompat:
    return _PROCESS_COMPAT


def reset_upstream_compat() -> None:
    """Test helper: forget learned upstream capabilities."""
    _PROCESS_COMPAT.reset()


# --- Shared upstream HTTP client (N3) --------------------------------------------------------
# One AsyncOpenAI (httpx connection pool) per event loop + upstream config, so requests reuse
# TLS connections instead of handshaking per request. Per-request LiveLLMClient objects borrow
# it and never close it; the app lifespan closes it on shutdown.
_SHARED_OPENAI: dict[tuple[int, str, str, float, float], AsyncOpenAI] = {}


def _shared_openai_client(
    *, base_url: str, api_key: str, connect_timeout_sec: float, read_timeout_sec: float
) -> AsyncOpenAI:
    loop_id = id(asyncio.get_running_loop())
    key = (loop_id, base_url, api_key, connect_timeout_sec, read_timeout_sec)
    client = _SHARED_OPENAI.get(key)
    if client is None or client.is_closed():
        client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=httpx.Timeout(timeout=read_timeout_sec, connect=connect_timeout_sec),
            max_retries=0,
        )
        _SHARED_OPENAI[key] = client
    return client


async def close_shared_clients() -> None:
    """Close shared upstream clients created on the current event loop (app shutdown)."""
    try:
        loop_id = id(asyncio.get_running_loop())
    except RuntimeError:
        return
    for key in [k for k in _SHARED_OPENAI if k[0] == loop_id]:
        client = _SHARED_OPENAI.pop(key)
        await client.close()


def shared_client_count() -> int:
    return len(_SHARED_OPENAI)


class LiveLLMClient:
    """OpenAI-compatible live LLM client targeting GMS with explicit retry & timeouts."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        embed_model: str,
        embed_dim: int = DEFAULT_EMBED_DIM,
        reasoning_effort: str = DEFAULT_REASONING_EFFORT,
        reasoning_headroom_tokens: int = DEFAULT_REASONING_HEADROOM_TOKENS,
        connect_timeout_sec: float = CONNECT_TIMEOUT_SEC,
        read_timeout_sec: float = READ_TIMEOUT_SEC,
        first_token_timeout_sec: float = FIRST_TOKEN_TIMEOUT_SEC,
        max_retries: int = MAX_RETRIES,
        retry_base_delay_sec: float = RETRY_BASE_DELAY_SEC,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        http_client: Any = None,
        compat: UpstreamCompat | None = None,
        openai_client: AsyncOpenAI | None = None,
        first_token_deadline_sec: float = STREAM_FIRST_TOKEN_DEADLINE_SEC,
        call_total_timeout_sec: float = CALL_TOTAL_TIMEOUT_SEC,
    ) -> None:
        self._model = model
        self._embed_model = embed_model
        self._embed_dim = embed_dim
        self._reasoning_effort = reasoning_effort
        self._reasoning_headroom_tokens = max(0, int(reasoning_headroom_tokens))
        self._first_token_timeout_sec = first_token_timeout_sec
        self._max_retries = max(0, int(max_retries))
        self._retry_base_delay_sec = retry_base_delay_sec
        self._sleep = sleep
        self._compat = compat if compat is not None else get_process_compat()
        self._supports_embed_dimensions: bool = True
        self.last_ping_method: PingMethod | None = None

        self._first_token_deadline_sec = first_token_deadline_sec
        self._call_total_timeout_sec = call_total_timeout_sec
        if openai_client is not None:
            # Borrowed shared client: aclose() leaves it open (N3).
            self._client = openai_client
            self._owns_client = False
        else:
            self._client = AsyncOpenAI(
                base_url=base_url,
                api_key=api_key,
                timeout=httpx.Timeout(timeout=read_timeout_sec, connect=connect_timeout_sec),
                max_retries=0,  # retries are managed explicitly before first byte
                http_client=http_client,
            )
            self._owns_client = True

    @property
    def mode(self) -> LLMMode:
        return "live"

    @property
    def model(self) -> str:
        return self._model

    @property
    def embed_model(self) -> str:
        return self._embed_model

    @property
    def embed_dim(self) -> int:
        return self._embed_dim

    def effective_reasoning_effort(self, override: str | None = None) -> str:
        """reasoning_effort actually sent upstream ("" = parameter omitted)."""
        if not self._compat.reasoning_effort_supported:
            return ""
        return override if override is not None else self._reasoning_effort

    def _headroom_for(self, effort: str) -> int:
        # Only an explicit "none" disables reasoning; omitted/other efforts may spend tokens on
        # hidden reasoning, so the completion cap gets extra headroom.
        return 0 if effort == "none" else self._reasoning_headroom_tokens

    def completion_headroom(self, reasoning_effort: str | None = None) -> int:
        """Headroom used for budget reservation.

        Until an upstream call with reasoning_effort has succeeded in this process, a
        rejection fallback may resend the request without "none" (and with headroom), so the
        reservation already covers that (N1).
        """
        effort = self.effective_reasoning_effort(reasoning_effort)
        if effort and not self._compat.reasoning_effort_confirmed:
            return self._reasoning_headroom_tokens
        return self._headroom_for(effort)

    async def _call_with_retry_raw(
        self,
        fn: Callable[[], Awaitable[_T]],
        *,
        retry_read_timeout: bool = True,
    ) -> _T:
        """Retry connection errors/timeouts/5xx before the first byte; re-raise the original."""
        attempt = 0
        while True:
            try:
                return await fn()
            except openai.OpenAIError as exc:
                if attempt < self._max_retries and _is_retryable_upstream_error(
                    exc, retry_read_timeout=retry_read_timeout
                ):
                    delay = self._retry_base_delay_sec * (2**attempt)
                    attempt += 1
                    if delay > 0:
                        await self._sleep(delay)
                    continue
                raise

    async def _call_with_retry(
        self,
        operation: str,
        fn: Callable[[], Awaitable[_T]],
    ) -> _T:
        try:
            return await self._call_with_retry_raw(fn)
        except openai.OpenAIError as exc:
            raise _translate_openai_error(exc, operation=operation) from None

    def _build_chat_kwargs(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        max_tokens: int | None,
        temperature: float | None,
        tools: Sequence[Mapping[str, Any]] | None = None,
        tool_choice: Any = None,
        response_format: Mapping[str, Any] | None = None,
        reasoning_effort: str | None = None,
        stream: bool = False,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": [dict(m) for m in messages],
        }
        effort = self.effective_reasoning_effort(reasoning_effort)
        if effort:
            kwargs["reasoning_effort"] = effort
        if max_tokens is not None:
            kwargs["max_completion_tokens"] = max_tokens + self._headroom_for(effort)
        if temperature is not None:
            kwargs["temperature"] = temperature
        if tools:
            kwargs["tools"] = [dict(t) for t in tools]
        if tool_choice is not None:
            kwargs["tool_choice"] = tool_choice
        if response_format is not None:
            kwargs["response_format"] = dict(response_format)
        if stream:
            kwargs["stream"] = True
            if self._compat.stream_options_supported:
                kwargs["stream_options"] = {"include_usage": True}
        return kwargs

    async def _create_chat_completion(
        self,
        operation: str,
        build_kwargs: Callable[[], dict[str, Any]],
    ) -> Any:
        """Create a chat completion with pre-first-byte retries and compat fallbacks.

        - 400 rejecting ``reasoning_effort`` (param=reasoning_effort): log once per process,
          retry without it and omit it afterwards.
        - 400 rejecting ``stream_options`` (param=stream_options): same, for usage reporting.
        - Any other 400/422 is an error (no fallback, no process-wide flag change).
        Non-stream read timeouts are not retried (the upstream may already be generating).
        """
        while True:
            kwargs = build_kwargs()
            try:
                response = await self._call_with_retry_raw(
                    functools.partial(self._client.chat.completions.create, **kwargs),
                    retry_read_timeout=bool(kwargs.get("stream")),
                )
            except (openai.BadRequestError, openai.UnprocessableEntityError) as exc:
                if "reasoning_effort" in kwargs and _is_reasoning_effort_rejection(exc):
                    self._compat.disable_reasoning_effort()
                    continue
                if "stream_options" in kwargs and _is_stream_options_rejection(exc):
                    self._compat.disable_stream_options(exc.status_code)
                    continue
                raise _translate_openai_error(exc, operation=operation) from None
            except openai.OpenAIError as exc:
                raise _translate_openai_error(exc, operation=operation) from None
            if "reasoning_effort" in kwargs:
                self._compat.reasoning_effort_confirmed = True
            return response

    async def _with_total_timeout(self, operation: str, coro: Awaitable[_T]) -> _T:
        """Bound a whole upstream call (retries included) by CALL_TOTAL_TIMEOUT_SEC (L5)."""
        try:
            async with asyncio.timeout(self._call_total_timeout_sec):
                return await coro
        except TimeoutError:
            raise _translate_openai_error(
                TimeoutError("total timeout"), operation=operation
            ) from None

    async def chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: Sequence[Mapping[str, Any]] | None = None,
        tool_choice: Any = None,
        response_format: Mapping[str, Any] | None = None,
        mock_reply: str | None = None,
        reasoning_effort: str | None = None,
    ) -> ChatResult:
        del mock_reply
        response = await self._with_total_timeout(
            "chat",
            self._create_chat_completion(
                "chat",
                lambda: self._build_chat_kwargs(
                    messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    tools=tools,
                    tool_choice=tool_choice,
                    response_format=response_format,
                    reasoning_effort=reasoning_effort,
                ),
            ),
        )

        content = ""
        tool_calls: list[dict[str, Any]] = []
        if response.choices:
            msg = response.choices[0].message
            if isinstance(getattr(msg, "content", None), str):
                content = msg.content
            tool_calls = _extract_tool_calls(msg)

        usage = response.usage
        tokens_in = (
            int(usage.prompt_tokens)
            if usage is not None and usage.prompt_tokens is not None
            else estimate_messages_tokens(messages)
        )
        tokens_out = (
            int(usage.completion_tokens)
            if usage is not None and usage.completion_tokens is not None
            else estimate_tokens(content)
        )
        return ChatResult(
            content=content,
            tool_calls=tool_calls,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            model=response.model or self._model,
            reasoning_tokens=_extract_reasoning_tokens(usage) or 0,
        )

    async def stream_chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> AsyncIterator[StreamChunk]:
        del mock_reply
        loop = asyncio.get_running_loop()
        # One deadline for everything before the first content token (create() retries +
        # first chunk wait), so Django's read timeout never fires first (L5).
        deadline = loop.time() + self._first_token_deadline_sec
        try:
            async with asyncio.timeout_at(deadline):
                stream = await self._create_chat_completion(
                    "stream_chat",
                    lambda: self._build_chat_kwargs(
                        messages,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        stream=True,
                    ),
                )
        except TimeoutError:
            raise _translate_openai_error(
                TimeoutError("first token deadline"), operation="stream_chat"
            ) from None

        output_parts: list[str] = []
        usage_in: int | None = None
        usage_out: int | None = None
        usage_reasoning: int | None = None
        response_model: str = self._model
        got_first_token = False

        try:
            stream_iter = stream.__aiter__()
            while True:
                try:
                    if not got_first_token:
                        chunk = await asyncio.wait_for(
                            stream_iter.__anext__(),
                            timeout=max(
                                0.0,
                                min(self._first_token_timeout_sec, deadline - loop.time()),
                            ),
                        )
                    else:
                        chunk = await stream_iter.__anext__()
                except StopAsyncIteration:
                    break
                except TimeoutError:
                    raise _translate_openai_error(
                        TimeoutError("first token timeout"),
                        operation="stream_chat",
                    ) from None
                except (openai.OpenAIError, httpx.HTTPError, OSError) as exc:
                    raise _translate_openai_error(exc, operation="stream_chat") from None

                if getattr(chunk, "model", None):
                    response_model = cast(str, chunk.model)

                choices = getattr(chunk, "choices", None) or []
                if choices:
                    delta = getattr(choices[0], "delta", None)
                    piece = getattr(delta, "content", None) if delta is not None else None
                    if isinstance(piece, str) and piece:
                        got_first_token = True
                        output_parts.append(piece)
                        yield StreamChunk(text=piece, done=False, model=response_model)

                usage = getattr(chunk, "usage", None)
                if usage is not None:
                    if getattr(usage, "prompt_tokens", None) is not None:
                        usage_in = int(usage.prompt_tokens)
                    if getattr(usage, "completion_tokens", None) is not None:
                        usage_out = int(usage.completion_tokens)
                    reasoning = _extract_reasoning_tokens(usage)
                    if reasoning is not None:
                        usage_reasoning = reasoning
        finally:
            # Shielded: on a client disconnect this generator is cancelled, and an unshielded
            # close could be cut at its first await, leaving the upstream response open (M1).
            with anyio.CancelScope(shield=True), anyio.move_on_after(STREAM_CLOSE_TIMEOUT_SEC):
                await stream.close()

        full_text = "".join(output_parts)
        yield StreamChunk(
            text="",
            done=True,
            tokens_in=(usage_in if usage_in is not None else estimate_messages_tokens(messages)),
            tokens_out=(usage_out if usage_out is not None else estimate_tokens(full_text)),
            model=response_model,
            reasoning_tokens=usage_reasoning if usage_reasoning is not None else 0,
        )

    async def _create_embeddings_compat(self, text_list: list[str]) -> Any:
        """Always send ``dimensions=EMBED_DIM`` first (text-embedding-3 family, D33).

        Only a 400/422 answer to the ``dimensions`` request makes this client retry without it;
        the resulting vector length is then validated against ``EMBED_DIM``.
        """
        if self._supports_embed_dimensions:
            try:
                return await self._call_with_retry_raw(
                    functools.partial(
                        self._client.embeddings.create,
                        model=self._embed_model,
                        input=text_list,
                        dimensions=self._embed_dim,
                    )
                )
            except (openai.BadRequestError, openai.UnprocessableEntityError) as exc:
                logger.info(
                    "Embedding endpoint returned %s with dimensions=%d; retrying without it",
                    exc.status_code,
                    self._embed_dim,
                )
                self._supports_embed_dimensions = False
            except openai.OpenAIError as exc:
                raise _translate_openai_error(exc, operation="embed") from None

        return await self._call_with_retry(
            "embed",
            functools.partial(
                self._client.embeddings.create,
                model=self._embed_model,
                input=text_list,
            ),
        )

    async def embed(self, texts: Sequence[str], *, purpose: str = "content") -> EmbedResult:
        del purpose
        text_list = list(texts)
        if not text_list:
            return EmbedResult(vectors=[], model=self._embed_model, dim=self._embed_dim, tokens=0)

        response = await self._with_total_timeout(
            "embed", self._create_embeddings_compat(text_list)
        )
        ordered = sorted(response.data, key=lambda item: item.index)
        vectors = [list(item.embedding) for item in ordered]

        if len(vectors) != len(text_list):
            raise AIUnavailableError(
                "임베딩 응답 개수가 요청과 일치하지 않습니다.",
                reason="upstream_error",
            )

        for vec in vectors:
            if len(vec) != self._embed_dim:
                raise EmbeddingDimensionError(
                    actual_dimensions=len(vec),
                    expected_dimensions=self._embed_dim,
                    supports_dimensions_param=self._supports_embed_dimensions,
                )

        usage = response.usage
        if usage is not None and usage.total_tokens is not None:
            tokens = int(usage.total_tokens)
        elif usage is not None and usage.prompt_tokens is not None:
            tokens = int(usage.prompt_tokens)
        else:
            tokens = sum(estimate_tokens(t) for t in text_list)

        return EmbedResult(
            vectors=vectors,
            model=self._embed_model,
            dim=self._embed_dim,
            tokens=tokens,
        )

    async def ping(self) -> int:
        """GET /models; on a non-auth failure (404/405/5xx/GMS-wrapped) fall back to minimal chat.

        GMS does not implement /models (500 with a GMS-wrapped body), so the fallback is the
        normal path there. 401/403 fail immediately with reason=auth.
        """
        start = time.perf_counter()
        try:
            await self._client.models.list()
            self.last_ping_method = "models"
            return max(0, round((time.perf_counter() - start) * 1000))
        except openai.APIStatusError as exc:
            if exc.status_code in (401, 403):
                raise _translate_openai_error(exc, operation="ping") from None
            logger.info(
                "LLM models endpoint returned HTTP %s; falling back to minimal chat ping",
                exc.status_code,
            )
        except openai.OpenAIError as exc:
            raise _translate_openai_error(exc, operation="ping") from None

        await self._create_chat_completion(
            "ping",
            lambda: self._build_chat_kwargs(
                [{"role": "user", "content": "Reply with OK."}],
                max_tokens=PING_CHAT_MAX_TOKENS,
                temperature=None,
            ),
        )
        self.last_ping_method = "chat"
        return max(0, round((time.perf_counter() - start) * 1000))

    async def aclose(self) -> None:
        # A borrowed shared client stays open for the next request (N3); response streams are
        # closed by stream_chat itself.
        if self._owns_client:
            await self._client.close()

    def __repr__(self) -> str:
        # Never expose LLM_BASE_URL or LLM_API_KEY in repr.
        return (
            f"LiveLLMClient(model={self._model!r}, embed_model={self._embed_model!r}, "
            f"embed_dim={self._embed_dim})"
        )


def build_llm_client(settings: Settings | None = None) -> LLMClient:
    """Create a fresh LLMClient according to LLM_MODE (raises 503 config_missing if live unset)."""
    cfg = settings if settings is not None else get_settings()
    if cfg.llm_mode == "mock":
        return MockLLMClient(
            scenario=cfg.llm_mock_scenario,
            embed_dim=cfg.embed_dim,
        )

    missing = cfg.missing_live_config()
    if missing:
        logger.warning("Live LLM config incomplete (missing=%d)", len(missing))
        raise AIUnavailableError(
            "AI 라이브 설정이 완료되지 않았어요.",
            reason="config_missing",
        )

    return LiveLLMClient(
        base_url=cfg.llm_base_url,
        api_key=cfg.llm_api_key,
        openai_client=_shared_openai_client(
            base_url=cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            connect_timeout_sec=CONNECT_TIMEOUT_SEC,
            read_timeout_sec=READ_TIMEOUT_SEC,
        ),
        model=cfg.llm_model,
        embed_model=cfg.embed_model,
        embed_dim=cfg.embed_dim,
        reasoning_effort=cfg.llm_reasoning_effort,
        reasoning_headroom_tokens=cfg.llm_reasoning_headroom_tokens,
    )
