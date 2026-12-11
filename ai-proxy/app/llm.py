"""OpenAI-compatible LLM & Embedding client wrapper (mock + live, D27, D36, D61)."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import struct
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeVar, cast, runtime_checkable

import httpx
import openai
from openai import AsyncOpenAI

from app.config import DEFAULT_EMBED_DIM, LLMMode, MockScenario, Settings, get_settings
from app.errors import AIUnavailableError, BudgetExceededError

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SEC: float = 5.0
READ_TIMEOUT_SEC: float = 30.0
FIRST_TOKEN_TIMEOUT_SEC: float = 20.0
MAX_RETRIES: int = 2
RETRY_BASE_DELAY_SEC: float = 0.25

MOCK_OK_CHUNK_DELAY_SEC: float = 0.01
MOCK_SLOW_FIRST_CHUNK_DELAY_SEC: float = 3.0
MOCK_SLOW_CHUNK_DELAY_SEC: float = 0.3
MOCK_CHUNK_SIZE: int = 6

PingMethod = Literal["mock", "models", "chat"]
_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class ChatResult:
    content: str
    tool_calls: list[dict[str, Any]]
    tokens_in: int
    tokens_out: int
    model: str


@dataclass(frozen=True, slots=True)
class StreamChunk:
    text: str = ""
    done: bool = False
    tokens_in: int | None = None
    tokens_out: int | None = None
    model: str | None = None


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
    ) -> ChatResult:
        del max_tokens, temperature, tools, tool_choice, response_format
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

    async def ping(self) -> int:
        if self._scenario == "error":
            raise AIUnavailableError(reason="upstream_error")
        self.last_ping_method = "mock"
        return 0

    async def aclose(self) -> None:
        return None


def _is_retryable_upstream_error(exc: Exception) -> bool:
    if isinstance(exc, (openai.APIConnectionError, openai.APITimeoutError)):
        return True
    return isinstance(exc, openai.APIStatusError) and exc.status_code >= 500


def _translate_openai_error(exc: Exception, *, operation: str) -> AIUnavailableError:
    if isinstance(exc, (openai.APITimeoutError, TimeoutError)):
        logger.warning("LLM %s timed out", operation)
        return AIUnavailableError(
            "AI 응답 시간이 초과되었어요. 잠시 후 다시 시도해 주세요.",
            reason="timeout",
        )
    if isinstance(exc, openai.APIConnectionError):
        logger.warning("LLM %s connection failed (%s)", operation, type(exc).__name__)
        return AIUnavailableError(
            "AI 서버에 연결할 수 없어요. 잠시 후 다시 시도해 주세요.",
            reason="upstream_error",
        )
    if isinstance(exc, openai.APIStatusError):
        logger.warning("LLM %s failed with HTTP status %s", operation, exc.status_code)
        return AIUnavailableError(
            "AI 서버 오류가 발생했어요. 잠시 후 다시 시도해 주세요.",
            reason="upstream_error",
        )
    logger.warning("LLM %s failed (%s)", operation, type(exc).__name__)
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
        connect_timeout_sec: float = CONNECT_TIMEOUT_SEC,
        read_timeout_sec: float = READ_TIMEOUT_SEC,
        first_token_timeout_sec: float = FIRST_TOKEN_TIMEOUT_SEC,
        max_retries: int = MAX_RETRIES,
        retry_base_delay_sec: float = RETRY_BASE_DELAY_SEC,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        http_client: Any = None,
    ) -> None:
        self._model = model
        self._embed_model = embed_model
        self._embed_dim = embed_dim
        self._first_token_timeout_sec = first_token_timeout_sec
        self._max_retries = max(0, int(max_retries))
        self._retry_base_delay_sec = retry_base_delay_sec
        self._sleep = sleep
        self._supports_embed_dimensions: bool = True
        self._supports_stream_options: bool = True
        self.last_ping_method: PingMethod | None = None

        timeout = httpx.Timeout(
            timeout=read_timeout_sec,
            connect=connect_timeout_sec,
        )
        self._client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout,
            max_retries=0,  # retries are managed explicitly before first byte
            http_client=http_client,
        )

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

    async def _call_with_retry(
        self,
        operation: str,
        fn: Callable[[], Awaitable[_T]],
    ) -> _T:
        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                return await fn()
            except openai.OpenAIError as exc:
                last_exc = exc
                if attempt < self._max_retries and _is_retryable_upstream_error(exc):
                    delay = self._retry_base_delay_sec * (2**attempt)
                    if delay > 0:
                        await self._sleep(delay)
                    continue
                raise _translate_openai_error(exc, operation=operation) from None
        assert last_exc is not None
        raise _translate_openai_error(last_exc, operation=operation) from None

    def _build_chat_kwargs(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        max_tokens: int | None,
        temperature: float | None,
        tools: Sequence[Mapping[str, Any]] | None = None,
        tool_choice: Any = None,
        response_format: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": [dict(m) for m in messages],
        }
        if max_tokens is not None:
            kwargs["max_completion_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        if tools:
            kwargs["tools"] = [dict(t) for t in tools]
        if tool_choice is not None:
            kwargs["tool_choice"] = tool_choice
        if response_format is not None:
            kwargs["response_format"] = dict(response_format)
        return kwargs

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
    ) -> ChatResult:
        del mock_reply
        kwargs = self._build_chat_kwargs(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
            tools=tools,
            tool_choice=tool_choice,
            response_format=response_format,
        )
        response = await self._call_with_retry(
            "chat",
            lambda: self._client.chat.completions.create(**kwargs),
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
        )

    async def _open_chat_stream_compat(self, kwargs: dict[str, Any]) -> Any:
        """Open upstream stream with pre-first-byte retries and stream_options 400/422 fallback."""
        if not self._supports_stream_options:
            return await self._call_with_retry(
                "stream_chat",
                lambda: self._client.chat.completions.create(**kwargs),
            )

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                return await self._client.chat.completions.create(
                    **kwargs,
                    stream_options={"include_usage": True},
                )
            except (openai.BadRequestError, openai.UnprocessableEntityError) as exc:
                logger.info(
                    "LLM endpoint returned %s with stream_options; retrying once without it",
                    exc.status_code,
                )
                self._supports_stream_options = False
                return await self._call_with_retry(
                    "stream_chat",
                    lambda: self._client.chat.completions.create(**kwargs),
                )
            except openai.OpenAIError as exc:
                last_exc = exc
                if attempt < self._max_retries and _is_retryable_upstream_error(exc):
                    delay = self._retry_base_delay_sec * (2**attempt)
                    if delay > 0:
                        await self._sleep(delay)
                    continue
                raise _translate_openai_error(exc, operation="stream_chat") from None
        assert last_exc is not None
        raise _translate_openai_error(last_exc, operation="stream_chat") from None

    async def stream_chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        mock_reply: str | None = None,
    ) -> AsyncIterator[StreamChunk]:
        del mock_reply
        kwargs = self._build_chat_kwargs(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        kwargs["stream"] = True

        stream = await self._open_chat_stream_compat(kwargs)

        output_parts: list[str] = []
        usage_in: int | None = None
        usage_out: int | None = None
        response_model: str = self._model
        got_first_token = False

        try:
            stream_iter = stream.__aiter__()
            while True:
                try:
                    if not got_first_token:
                        chunk = await asyncio.wait_for(
                            stream_iter.__anext__(),
                            timeout=self._first_token_timeout_sec,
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
        finally:
            await stream.close()

        full_text = "".join(output_parts)
        yield StreamChunk(
            text="",
            done=True,
            tokens_in=(usage_in if usage_in is not None else estimate_messages_tokens(messages)),
            tokens_out=(usage_out if usage_out is not None else estimate_tokens(full_text)),
            model=response_model,
        )

    async def _create_embeddings_compat(self, text_list: list[str]) -> Any:
        if not self._supports_embed_dimensions:
            return await self._call_with_retry(
                "embed",
                lambda: self._client.embeddings.create(
                    model=self._embed_model,
                    input=text_list,
                ),
            )

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                return await self._client.embeddings.create(
                    model=self._embed_model,
                    input=text_list,
                    dimensions=self._embed_dim,
                )
            except (openai.BadRequestError, openai.UnprocessableEntityError) as exc:
                logger.info(
                    "Embedding endpoint returned %s with dimensions=%d; retrying without it",
                    exc.status_code,
                    self._embed_dim,
                )
                self._supports_embed_dimensions = False
                return await self._call_with_retry(
                    "embed",
                    lambda: self._client.embeddings.create(
                        model=self._embed_model,
                        input=text_list,
                    ),
                )
            except openai.OpenAIError as exc:
                last_exc = exc
                if attempt < self._max_retries and _is_retryable_upstream_error(exc):
                    delay = self._retry_base_delay_sec * (2**attempt)
                    if delay > 0:
                        await self._sleep(delay)
                    continue
                raise _translate_openai_error(exc, operation="embed") from None
        assert last_exc is not None
        raise _translate_openai_error(last_exc, operation="embed") from None

    async def embed(self, texts: Sequence[str], *, purpose: str = "content") -> EmbedResult:
        del purpose
        text_list = list(texts)
        if not text_list:
            return EmbedResult(vectors=[], model=self._embed_model, dim=self._embed_dim, tokens=0)

        response = await self._create_embeddings_compat(text_list)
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
        start = time.perf_counter()
        try:
            await self._client.models.list()
            self.last_ping_method = "models"
            return max(0, round((time.perf_counter() - start) * 1000))
        except openai.APIStatusError as exc:
            if exc.status_code not in (404, 405):
                raise _translate_openai_error(exc, operation="ping") from None
            logger.info(
                "LLM models endpoint returned HTTP %s; falling back to minimal chat ping",
                exc.status_code,
            )
        except openai.OpenAIError as exc:
            raise _translate_openai_error(exc, operation="ping") from None

        try:
            await self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "user", "content": "Reply with OK."}],
                max_completion_tokens=8,
            )
            self.last_ping_method = "chat"
            return max(0, round((time.perf_counter() - start) * 1000))
        except openai.OpenAIError as exc:
            raise _translate_openai_error(exc, operation="ping") from None

    async def aclose(self) -> None:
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
        model=cfg.llm_model,
        embed_model=cfg.embed_model,
        embed_dim=cfg.embed_dim,
    )
