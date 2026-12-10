"""OpenAI-compatible LLM client wrapper (live & mock) for AI Service.

All LLM and embedding calls in ``services/ai`` MUST go through :func:`get_llm_client`
so the backend can switch between ``LLM_MODE=mock`` and ``LLM_MODE=live`` via
environment variables without code changes (``docs/spec/06-ai.md`` §0, D27).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import struct
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypedDict, cast, runtime_checkable

import openai
from openai import AsyncOpenAI
from pydantic import SecretStr

from campus_common.config import Settings, get_settings
from campus_common.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

# Code-level operational defaults (no extra environment variables per F-BASE §1)
DEFAULT_TIMEOUT_SEC: float = 30.0
DEFAULT_MAX_RETRIES: int = 1
DEFAULT_EMBED_DIM: int = 1536

MOCK_OK_CHUNK_DELAY_SEC: float = 0.01
MOCK_SLOW_FIRST_CHUNK_DELAY_SEC: float = 3.0
MOCK_SLOW_CHUNK_DELAY_SEC: float = 0.3
MOCK_CHUNK_SIZE: int = 6

LLMMode = Literal["mock", "live"]
MockScenario = Literal["ok", "slow", "error", "budget_exceeded"]
PingMethod = Literal["mock", "models", "chat"]

REQUIRED_LIVE_CONFIG_FIELDS: tuple[tuple[str, str], ...] = (
    ("LLM_BASE_URL", "llm_base_url"),
    ("LLM_API_KEY", "llm_api_key"),
    ("LLM_MODEL", "llm_model"),
    ("EMBED_MODEL", "embed_model"),
)


class ChatMessage(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class ChatResult:
    text: str
    tokens_in: int
    tokens_out: int
    model: str


@dataclass(frozen=True, slots=True)
class StreamChunk:
    """Single item yielded by :meth:`LLMClient.stream_chat`.

    Intermediate chunks carry non-empty ``text`` with ``done=False``.
    The final chunk carries ``done=True`` with ``tokens_in``, ``tokens_out``, and ``model``.
    """

    text: str = ""
    done: bool = False
    tokens_in: int | None = None
    tokens_out: int | None = None
    model: str | None = None


@dataclass(frozen=True, slots=True)
class EmbedResult:
    vectors: list[list[float]]
    model: str
    tokens: int


class LLMUnavailableError(AppError):
    """503 AI_UNAVAILABLE: upstream connection error, timeout, 5xx, or error mock scenario."""

    def __init__(
        self,
        message: str = "지금 AI 응답을 불러올 수 없어요. 잠시 후 다시 시도해 주세요.",
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            code=ErrorCode.AI_UNAVAILABLE,
            status=503,
            message=message,
            details=details,
        )


class LLMEmbeddingDimensionError(LLMUnavailableError):
    """Raised when an embedding endpoint returns vectors whose dimension != expected."""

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
                f"파라미터를 지원하지 않습니다. {expected_dimensions}차원 임베딩 모델로 교체하거나 "
                "halfvec 마이그레이션을 검토해 주세요."
            )
        else:
            message = (
                f"임베딩 차원이 {actual_dimensions}(기대값 {expected_dimensions})로 일치하지 "
                f"않습니다. {expected_dimensions}차원 임베딩 모델로 교체하거나 "
                "halfvec 마이그레이션을 검토해 주세요."
            )
        super().__init__(
            message=message,
            details={
                "actual_dimensions": actual_dimensions,
                "expected_dimensions": expected_dimensions,
            },
        )


class LLMBudgetExceededError(AppError):
    """429 AI_BUDGET_EXCEEDED: daily AI budget exceeded (emitted by mock scenario here)."""

    def __init__(
        self,
        message: str = "오늘 AI 사용 한도에 도달했어요. 실험의 정적 힌트를 이용해 주세요.",
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            code=ErrorCode.AI_BUDGET_EXCEEDED,
            status=429,
            message=message,
            details=details,
        )


class LLMConfigError(AppError):
    """500 INTERNAL_ERROR: required live-mode LLM settings are missing.

    The public HTTP message/details stay generic so internal environment variable names
    are never leaked to end users; missing variable names are kept on ``self.missing``
    and logged server-side (values are never logged).
    """

    def __init__(self, missing: Sequence[str]) -> None:
        self.missing: tuple[str, ...] = tuple(missing)
        logger.error(
            "Live LLM configuration is incomplete; missing environment variables: %s",
            ", ".join(self.missing) if self.missing else "(unknown)",
        )
        super().__init__(
            code=ErrorCode.INTERNAL_ERROR,
            status=500,
            message="AI 설정이 올바르지 않아요.",
            details={},
        )

    def __repr__(self) -> str:
        return f"LLMConfigError(missing={self.missing!r})"


@runtime_checkable
class LLMClient(Protocol):
    """Common async interface implemented by MockLLMClient and LiveLLMClient."""

    @property
    def mode(self) -> LLMMode: ...

    @property
    def embed_model(self) -> str:
        """Stable embedding model id stored in ``rag_chunks.embed_model`` (mock: ``mock``)."""
        ...

    @property
    def embed_dim(self) -> int: ...

    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> ChatResult: ...

    def stream_chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> AsyncIterator[StreamChunk]:
        """Stream a reply. ``mock_reply`` is the text the mock client streams instead of its
        generic reply (the TA assembles it from static hints, 06-ai.md §0); live ignores it."""
        ...

    async def embed(self, texts: Sequence[str]) -> EmbedResult: ...

    async def ping(self) -> int: ...

    async def aclose(self) -> None: ...


def estimate_tokens(text: str) -> int:
    """Rough token count heuristic: ``max(1, ceil(len(text) / 2))`` (06-ai.md §0)."""
    return max(1, math.ceil(len(text) / 2))


def _estimate_messages_tokens(messages: Sequence[ChatMessage]) -> int:
    combined = "\n".join(msg.get("content", "") for msg in messages)
    return estimate_tokens(combined)


def get_missing_live_config(settings: Settings) -> list[str]:
    """Return names of required live-mode env vars that are missing or blank."""
    missing: list[str] = []
    for env_name, attr_name in REQUIRED_LIVE_CONFIG_FIELDS:
        value = getattr(settings, attr_name, None)
        if isinstance(value, SecretStr):
            if not value.get_secret_value().strip():
                missing.append(env_name)
        elif not isinstance(value, str) or not value.strip():
            missing.append(env_name)
    return missing


def _deterministic_unit_vector(text: str, dim: int = DEFAULT_EMBED_DIM) -> list[float]:
    """Build a deterministic L2-normalized vector of length ``dim`` without numpy."""
    seed = hashlib.blake2b(text.encode("utf-8"), digest_size=32).digest()
    raw: list[float] = []
    counter = 0
    while len(raw) < dim:
        block = hashlib.blake2b(
            seed + counter.to_bytes(4, "big"),
            digest_size=64,
        ).digest()
        # 64 bytes -> 32 signed 16-bit integers mapped to [-1.0, 1.0]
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


def _build_mock_reply(messages: Sequence[ChatMessage]) -> str:
    """Build a deterministic short response derived from the last user message."""
    last_user = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            last_user = msg.get("content", "")
            break
    if not last_user and messages:
        last_user = messages[-1].get("content", "")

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
    """Deterministic mock LLM client supporting ``LLM_MOCK_SCENARIO`` states."""

    def __init__(
        self,
        *,
        scenario: MockScenario = "ok",
        embed_dim: int = DEFAULT_EMBED_DIM,
        model: str = "mock",
        embed_model: str = "mock",
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        ok_chunk_delay_sec: float = MOCK_OK_CHUNK_DELAY_SEC,
        slow_first_chunk_delay_sec: float = MOCK_SLOW_FIRST_CHUNK_DELAY_SEC,
        slow_chunk_delay_sec: float = MOCK_SLOW_CHUNK_DELAY_SEC,
    ) -> None:
        self._scenario: MockScenario = scenario
        self._embed_dim = embed_dim
        self._model = model
        self._embed_model = embed_model
        self._sleep = sleep
        self._ok_chunk_delay_sec = ok_chunk_delay_sec
        self._slow_first_chunk_delay_sec = slow_first_chunk_delay_sec
        self._slow_chunk_delay_sec = slow_chunk_delay_sec
        self.last_ping_method: PingMethod | None = None

    @property
    def mode(self) -> LLMMode:
        return "mock"

    @property
    def embed_model(self) -> str:
        return self._embed_model

    @property
    def embed_dim(self) -> int:
        return self._embed_dim

    @property
    def scenario(self) -> MockScenario:
        return self._scenario

    def _raise_for_chat_scenario(self) -> None:
        if self._scenario == "error":
            raise LLMUnavailableError()
        if self._scenario == "budget_exceeded":
            raise LLMBudgetExceededError()

    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> ChatResult:
        del max_tokens, temperature
        self._raise_for_chat_scenario()
        if self._scenario == "slow":
            await self._sleep(self._slow_first_chunk_delay_sec)

        text = mock_reply if mock_reply is not None else _build_mock_reply(messages)
        return ChatResult(
            text=text,
            tokens_in=_estimate_messages_tokens(messages),
            tokens_out=estimate_tokens(text),
            model=self._model,
        )

    async def stream_chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> AsyncIterator[StreamChunk]:
        del max_tokens, temperature
        self._raise_for_chat_scenario()

        text = mock_reply if mock_reply is not None else _build_mock_reply(messages)
        pieces = _split_chunks(text)

        if self._scenario == "slow":
            await self._sleep(self._slow_first_chunk_delay_sec)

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

        yield StreamChunk(
            text="",
            done=True,
            tokens_in=_estimate_messages_tokens(messages),
            tokens_out=estimate_tokens(text),
            model=self._model,
        )

    async def embed(self, texts: Sequence[str]) -> EmbedResult:
        # Always succeeds regardless of scenario so content pipeline dev is never blocked.
        vectors = [_deterministic_unit_vector(t, self._embed_dim) for t in texts]
        tokens = sum(estimate_tokens(t) for t in texts) if texts else 0
        return EmbedResult(vectors=vectors, model=self._embed_model, tokens=tokens)

    async def ping(self) -> int:
        if self._scenario == "error":
            raise LLMUnavailableError()
        self.last_ping_method = "mock"
        return 0

    async def aclose(self) -> None:
        return None

    def __repr__(self) -> str:
        return (
            f"MockLLMClient(scenario={self._scenario!r}, model={self._model!r}, "
            f"embed_model={self._embed_model!r}, embed_dim={self._embed_dim})"
        )


class LiveLLMClient:
    """OpenAI-compatible live LLM client targeting GMS or OpenAI endpoints."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: SecretStr,
        model: str,
        embed_model: str,
        embed_dim: int = DEFAULT_EMBED_DIM,
        timeout_sec: float = DEFAULT_TIMEOUT_SEC,
        max_retries: int = DEFAULT_MAX_RETRIES,
        http_client: Any = None,
    ) -> None:
        self._base_url = base_url
        self._model = model
        self._embed_model = embed_model
        self._embed_dim = embed_dim
        self._supports_embed_dimensions: bool = True
        self._supports_stream_options: bool = True
        self.last_ping_method: PingMethod | None = None

        self._client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key.get_secret_value(),
            timeout=timeout_sec,
            max_retries=max_retries,
            http_client=http_client,
        )

    @property
    def mode(self) -> LLMMode:
        return "live"

    @property
    def embed_model(self) -> str:
        # The configured EMBED_MODEL, not the provider's echoed name, so the value stored
        # in rag_chunks.embed_model stays comparable across calls (06-ai.md §1).
        return self._embed_model

    @property
    def embed_dim(self) -> int:
        return self._embed_dim

    def _translate_error(self, exc: Exception, *, operation: str) -> LLMUnavailableError:
        if isinstance(exc, openai.APITimeoutError):
            logger.warning("LLM %s timed out", operation)
            return LLMUnavailableError("LLM 요청 시간이 초과되었어요. 잠시 후 다시 시도해 주세요.")
        if isinstance(exc, openai.APIConnectionError):
            logger.warning("LLM %s connection failed: %s", operation, type(exc).__name__)
            return LLMUnavailableError("LLM 서버에 연결할 수 없어요. 잠시 후 다시 시도해 주세요.")
        if isinstance(exc, openai.APIStatusError):
            logger.warning("LLM %s failed with HTTP status %s", operation, exc.status_code)
            return LLMUnavailableError(
                f"LLM 서버 오류(HTTP {exc.status_code})가 발생했어요. 잠시 후 다시 시도해 주세요."
            )
        logger.warning("LLM %s failed with %s", operation, type(exc).__name__)
        return LLMUnavailableError()

    def _build_chat_kwargs(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None,
        temperature: float | None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
        }
        if max_tokens is not None:
            kwargs["max_completion_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        return kwargs

    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> ChatResult:
        del mock_reply  # mock-only
        kwargs = self._build_chat_kwargs(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        try:
            response = await self._client.chat.completions.create(**kwargs)
        except openai.OpenAIError as exc:
            raise self._translate_error(exc, operation="chat") from None

        text = ""
        if response.choices:
            content = response.choices[0].message.content
            if isinstance(content, str):
                text = content

        usage = response.usage
        tokens_in = (
            usage.prompt_tokens
            if usage is not None and usage.prompt_tokens is not None
            else _estimate_messages_tokens(messages)
        )
        tokens_out = (
            usage.completion_tokens
            if usage is not None and usage.completion_tokens is not None
            else estimate_tokens(text)
        )
        return ChatResult(
            text=text,
            tokens_in=int(tokens_in),
            tokens_out=int(tokens_out),
            model=response.model or self._model,
        )

    async def stream_chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> AsyncIterator[StreamChunk]:
        del mock_reply  # mock-only
        kwargs = self._build_chat_kwargs(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        kwargs["stream"] = True

        stream: Any
        if self._supports_stream_options:
            try:
                stream = await self._client.chat.completions.create(
                    **kwargs,
                    stream_options={"include_usage": True},
                )
            except (openai.BadRequestError, openai.UnprocessableEntityError) as exc:
                logger.info(
                    "LLM endpoint returned %s with stream_options; retrying once without it",
                    exc.status_code,
                )
                try:
                    stream = await self._client.chat.completions.create(**kwargs)
                except openai.OpenAIError as retry_exc:
                    raise self._translate_error(retry_exc, operation="stream_chat") from None
                self._supports_stream_options = False
            except openai.OpenAIError as exc:
                raise self._translate_error(exc, operation="stream_chat") from None
        else:
            try:
                stream = await self._client.chat.completions.create(**kwargs)
            except openai.OpenAIError as exc:
                raise self._translate_error(exc, operation="stream_chat") from None

        output_parts: list[str] = []
        usage_in: int | None = None
        usage_out: int | None = None
        response_model: str = self._model

        try:
            async for chunk in stream:
                if getattr(chunk, "model", None):
                    response_model = cast(str, chunk.model)

                choices = getattr(chunk, "choices", None) or []
                if choices:
                    delta = getattr(choices[0], "delta", None)
                    piece = getattr(delta, "content", None) if delta is not None else None
                    if isinstance(piece, str) and piece:
                        output_parts.append(piece)
                        yield StreamChunk(text=piece, done=False)

                usage = getattr(chunk, "usage", None)
                if usage is not None:
                    if getattr(usage, "prompt_tokens", None) is not None:
                        usage_in = int(usage.prompt_tokens)
                    if getattr(usage, "completion_tokens", None) is not None:
                        usage_out = int(usage.completion_tokens)
        except openai.OpenAIError as exc:
            raise self._translate_error(exc, operation="stream_chat") from None
        finally:
            await stream.close()

        full_text = "".join(output_parts)
        yield StreamChunk(
            text="",
            done=True,
            tokens_in=(usage_in if usage_in is not None else _estimate_messages_tokens(messages)),
            tokens_out=usage_out if usage_out is not None else estimate_tokens(full_text),
            model=response_model,
        )

    async def embed(self, texts: Sequence[str]) -> EmbedResult:
        text_list = list(texts)
        if not text_list:
            return EmbedResult(vectors=[], model=self._embed_model, tokens=0)

        if self._supports_embed_dimensions:
            try:
                response = await self._client.embeddings.create(
                    model=self._embed_model,
                    input=text_list,
                    dimensions=self._embed_dim,
                )
            except (openai.BadRequestError, openai.UnprocessableEntityError) as exc:
                logger.info(
                    "Embedding endpoint returned %s with dimensions=%d; retrying once without it",
                    exc.status_code,
                    self._embed_dim,
                )
                try:
                    response = await self._client.embeddings.create(
                        model=self._embed_model,
                        input=text_list,
                    )
                except openai.OpenAIError as retry_exc:
                    raise self._translate_error(retry_exc, operation="embed") from None
                self._supports_embed_dimensions = False
            except openai.OpenAIError as exc:
                raise self._translate_error(exc, operation="embed") from None
        else:
            try:
                response = await self._client.embeddings.create(
                    model=self._embed_model,
                    input=text_list,
                )
            except openai.OpenAIError as exc:
                raise self._translate_error(exc, operation="embed") from None

        ordered = sorted(response.data, key=lambda item: item.index)
        vectors = [list(item.embedding) for item in ordered]

        if len(vectors) != len(text_list):
            raise LLMUnavailableError("임베딩 응답 개수가 요청과 일치하지 않습니다.")

        for vec in vectors:
            if len(vec) != self._embed_dim:
                raise LLMEmbeddingDimensionError(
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
            model=response.model or self._embed_model,
            tokens=tokens,
        )

    async def ping(self) -> int:
        start = time.perf_counter()
        try:
            await self._client.models.list()
            self.last_ping_method = "models"
            return max(0, round((time.perf_counter() - start) * 1000))
        except openai.APIStatusError as exc:
            if exc.status_code not in (404, 405):
                raise self._translate_error(exc, operation="ping") from None
            logger.info(
                "LLM models endpoint returned HTTP %s; falling back to minimal chat ping",
                exc.status_code,
            )
        except openai.OpenAIError as exc:
            raise self._translate_error(exc, operation="ping") from None

        try:
            await self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "user", "content": "Reply with OK."}],
            )
            self.last_ping_method = "chat"
            return max(0, round((time.perf_counter() - start) * 1000))
        except openai.OpenAIError as exc:
            raise self._translate_error(exc, operation="ping") from None

    async def aclose(self) -> None:
        await self._client.close()

    def __repr__(self) -> str:
        return (
            f"LiveLLMClient(base_url={self._base_url!r}, model={self._model!r}, "
            f"embed_model={self._embed_model!r}, embed_dim={self._embed_dim})"
        )


def get_llm_client(settings: Settings | None = None) -> LLMClient:
    """Create a fresh :class:`LLMClient` according to ``LLM_MODE``."""
    cfg = settings if settings is not None else get_settings()
    if cfg.llm_mode == "mock":
        return MockLLMClient(
            scenario=cfg.llm_mock_scenario,
            embed_dim=cfg.embed_dim,
            model="mock",
            embed_model="mock",
        )

    missing = get_missing_live_config(cfg)
    if missing:
        raise LLMConfigError(missing)

    assert cfg.llm_base_url is not None
    assert cfg.llm_api_key is not None
    assert cfg.llm_model is not None
    assert cfg.embed_model is not None

    return LiveLLMClient(
        base_url=cfg.llm_base_url,
        api_key=cfg.llm_api_key,
        model=cfg.llm_model,
        embed_model=cfg.embed_model,
        embed_dim=cfg.embed_dim,
    )
