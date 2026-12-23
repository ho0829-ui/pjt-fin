"""FastAPI application for internal-only CS Campus AI Proxy (D47, D52, D61)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import anyio
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from redis.exceptions import RedisError

from app.auth import require_internal_token
from app.budget import (
    BudgetReservation,
    is_mock_budget_exceeded,
    reserve_budget,
    settle_budget,
)
from app.check import LlmCheckResult, run_llm_check
from app.config import Settings, get_settings
from app.errors import (
    AIUnavailableError,
    BudgetExceededError,
    ErrorCode,
    ProxyError,
    build_error_payload,
)
from app.llm import (
    LLMClient,
    StreamChunk,
    build_llm_client,
    close_shared_clients,
    estimate_messages_tokens,
    estimate_tokens,
)
from app.logging import (
    REQUEST_ID_HEADER,
    configure_logging,
    generate_trace_id,
    log_ai_call,
    trace_id_var,
)
from app.middleware import RequestContextMiddleware
from app.redis_store import close_async_redis, get_async_redis
from app.schemas import (
    ChatRequest,
    ChatResponse,
    EmbedModelInfoResponse,
    EmbedRequest,
    EmbedResponse,
    HealthResponse,
    StreamChatRequest,
)
from app.sse import CLEANUP_TIMEOUT_SEC, SSEResponse, sse_event

logger = logging.getLogger("app.main")


def _client_factory(settings: Settings) -> LLMClient:
    """Seam allowing tests to inject a FakeOpenAI-backed LiveLLMClient."""
    return build_llm_client(settings)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    cfg = get_settings()
    configure_logging(cfg.log_level)
    cfg.validate_startup()
    if cfg.env != "prod" and not cfg.internal_api_token:
        logger.warning(
            "INTERNAL_API_TOKEN is empty in dev mode; all /internal/* requests will return 403."
        )
    try:
        yield
    finally:
        await close_shared_clients()
        await close_async_redis()


def _format_validation_details(exc: RequestValidationError) -> dict[str, list[str]]:
    details: dict[str, list[str]] = {}
    for err in exc.errors():
        loc = [str(part) for part in err.get("loc", ()) if part != "body"]
        key = ".".join(loc) if loc else "non_field_errors"
        details.setdefault(key, []).append(str(err.get("msg", "invalid value")))
    return details


def _elapsed_ms(start: float) -> int:
    return max(0, round((time.perf_counter() - start) * 1000))


DISCONNECT_POLL_SEC = 0.1
# nginx-style "client closed request": nobody reads it, it only marks the access log.
CLIENT_CLOSED_REQUEST_STATUS = 499


async def _aclose_iter(stream_iter: AsyncIterator[Any] | None) -> None:
    aclose = getattr(stream_iter, "aclose", None)
    if callable(aclose):
        with contextlib.suppress(Exception):
            await aclose()


async def _first_chunk_or_disconnect(
    request: Request,
    stream_iter: AsyncIterator[StreamChunk],
) -> StreamChunk | None:
    """Wait for the first chunk while polling for a Django disconnect (L2).

    Returns None when the caller disconnected first; the pending upstream wait is then
    cancelled, which closes the upstream request right away.
    """
    first = asyncio.ensure_future(stream_iter.__anext__())
    try:
        while True:
            done, _ = await asyncio.wait({first}, timeout=DISCONNECT_POLL_SEC)
            if first in done:
                return first.result()
            if await request.is_disconnected():
                first.cancel()
                with contextlib.suppress(BaseException):
                    await first
                return None
    finally:
        if not first.done():
            first.cancel()
            with contextlib.suppress(BaseException):
                await first


def _pre_answer_settlement(exc: BaseException, est_in: int) -> int:
    """Tokens to keep when a call fails before any answer reached the caller (L3).

    A timeout means the upstream may already have processed the prompt, so the input estimate
    stays charged; rejected/failed calls (auth, 4xx, 5xx, connection) are refunded.
    """
    if isinstance(exc, ProxyError) and exc.details.get("reason") == "timeout":
        return est_in
    return 0


def _budget_kwargs(body: StreamChatRequest | ChatRequest | EmbedRequest) -> dict[str, bool]:
    """Extra ``reserve_budget`` arguments: only admin requests carry the exemption."""
    return {"exempt": True} if body.budget_exempt else {}


def create_app() -> FastAPI:
    app = FastAPI(
        title="CS Campus AI Proxy",
        version="2.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    # Outermost user middleware (inside Starlette's ServerErrorMiddleware): trace_id,
    # X-Request-ID and the unhandled-exception boundary that never re-raises (L1).
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(ProxyError)
    async def handle_proxy_error(_request: Request, exc: ProxyError) -> JSONResponse:
        trace_id = trace_id_var.get() or generate_trace_id()
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(
                code=exc.code,
                message=exc.message,
                details=exc.details,
                trace_id=trace_id,
            ),
            headers={REQUEST_ID_HEADER: trace_id},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        trace_id = trace_id_var.get() or generate_trace_id()
        return JSONResponse(
            status_code=400,
            content=build_error_payload(
                code=ErrorCode.VALIDATION_FAILED,
                message="입력값을 확인해 주세요.",
                details=_format_validation_details(exc),
                trace_id=trace_id,
            ),
            headers={REQUEST_ID_HEADER: trace_id},
        )

    # --- Routes -----------------------------------------------------------------------------

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        cfg = get_settings()
        return HealthResponse(
            status="ok",
            llm_mode=cfg.llm_mode,
            internal_token_configured=bool(cfg.internal_api_token),
        )

    @app.get(
        "/internal/embed",
        response_model=EmbedModelInfoResponse,
        dependencies=[Depends(require_internal_token)],
    )
    async def get_embed_model() -> EmbedModelInfoResponse:
        cfg = get_settings()
        if cfg.llm_mode == "mock":
            return EmbedModelInfoResponse(model="mock", dim=cfg.embed_dim, ai_mode="mock")
        if not cfg.embed_model:
            raise AIUnavailableError(
                "임베딩 모델 설정이 비어 있어요.",
                reason="config_missing",
            )
        return EmbedModelInfoResponse(model=cfg.embed_model, dim=cfg.embed_dim, ai_mode="live")

    @app.post(
        "/internal/embed",
        response_model=EmbedResponse,
        dependencies=[Depends(require_internal_token)],
    )
    async def embed_texts(body: EmbedRequest) -> EmbedResponse:
        cfg = get_settings()
        started = time.perf_counter()
        route = "/internal/embed"
        reservation: BudgetReservation | None = None
        redis = None

        if body.purpose == "query":
            if is_mock_budget_exceeded(cfg):
                log_ai_call(
                    logger,
                    route=route,
                    result="budget_exceeded",
                    latency_ms=_elapsed_ms(started),
                    ai_mode=cfg.llm_mode,
                    level=logging.WARNING,
                )
                raise BudgetExceededError()
            if cfg.llm_mode == "mock" and cfg.llm_mock_scenario == "error":
                log_ai_call(
                    logger,
                    route=route,
                    result="error",
                    latency_ms=_elapsed_ms(started),
                    ai_mode=cfg.llm_mode,
                    level=logging.WARNING,
                )
                raise AIUnavailableError(reason="upstream_error")

        client = _client_factory(cfg)
        est_tokens = sum(estimate_tokens(t) for t in body.texts)
        try:
            if body.purpose == "query":
                try:
                    redis = get_async_redis(cfg)
                    reservation = await reserve_budget(
                        redis, cfg, est_tokens, **_budget_kwargs(body)
                    )
                except RedisError as exc:
                    logger.warning("ai-proxy redis unavailable on embed (%s)", type(exc).__name__)
                    raise AIUnavailableError(reason="upstream_error") from None
                if reservation is None:
                    log_ai_call(
                        logger,
                        route=route,
                        result="budget_exceeded",
                        latency_ms=_elapsed_ms(started),
                        ai_mode=cfg.llm_mode,
                        level=logging.WARNING,
                    )
                    raise BudgetExceededError()

            result = await client.embed(body.texts, purpose=body.purpose)
            if redis is not None and reservation is not None:
                await settle_budget(redis, reservation, result.tokens)
            latency_ms = _elapsed_ms(started)
            log_ai_call(
                logger,
                route=route,
                result="ok",
                tokens_in=result.tokens,
                tokens_out=0,
                latency_ms=latency_ms,
                ai_mode=cfg.llm_mode,
            )
            return EmbedResponse(
                vectors=result.vectors,
                model=result.model,
                dim=result.dim,
                tokens=result.tokens,
            )
        except Exception as exc:
            if redis is not None and reservation is not None:
                await settle_budget(redis, reservation, _pre_answer_settlement(exc, est_tokens))
            log_ai_call(
                logger,
                route=route,
                result="error",
                latency_ms=_elapsed_ms(started),
                ai_mode=cfg.llm_mode,
                level=logging.WARNING,
            )
            raise
        finally:
            await client.aclose()

    @app.post(
        "/internal/chat",
        response_model=ChatResponse,
        dependencies=[Depends(require_internal_token)],
    )
    async def chat_once(body: ChatRequest) -> ChatResponse:
        cfg = get_settings()
        started = time.perf_counter()
        route = "/internal/chat"

        if is_mock_budget_exceeded(cfg):
            log_ai_call(
                logger,
                route=route,
                result="budget_exceeded",
                latency_ms=_elapsed_ms(started),
                ai_mode=cfg.llm_mode,
                level=logging.WARNING,
            )
            raise BudgetExceededError()
        if cfg.llm_mode == "mock" and cfg.llm_mock_scenario == "error":
            log_ai_call(
                logger,
                route=route,
                result="error",
                latency_ms=_elapsed_ms(started),
                ai_mode=cfg.llm_mode,
                level=logging.WARNING,
            )
            raise AIUnavailableError(reason="upstream_error")

        client = _client_factory(cfg)
        reservation: BudgetReservation | None = None
        redis = None
        est_in = estimate_messages_tokens(body.messages)
        try:
            # Reasoning headroom is reserved too (max_completion_tokens includes it); the
            # reservation is corrected to actual usage on completion.
            est_tokens = (
                est_in + body.max_tokens + client.completion_headroom(body.reasoning_effort)
            )
            try:
                redis = get_async_redis(cfg)
                reservation = await reserve_budget(redis, cfg, est_tokens, **_budget_kwargs(body))
            except RedisError as exc:
                logger.warning("ai-proxy redis unavailable on chat (%s)", type(exc).__name__)
                raise AIUnavailableError(reason="upstream_error") from None
            if reservation is None:
                log_ai_call(
                    logger,
                    route=route,
                    result="budget_exceeded",
                    latency_ms=_elapsed_ms(started),
                    ai_mode=cfg.llm_mode,
                    level=logging.WARNING,
                )
                raise BudgetExceededError()

            result = await client.chat(
                body.messages,
                max_tokens=body.max_tokens,
                temperature=body.temperature,
                tools=body.tools,
                tool_choice=body.tool_choice,
                response_format=body.response_format,
                reasoning_effort=body.reasoning_effort,
            )
            await settle_budget(redis, reservation, result.tokens_in + result.tokens_out)
            latency_ms = _elapsed_ms(started)
            log_ai_call(
                logger,
                route=route,
                result="ok",
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                latency_ms=latency_ms,
                ai_mode=cfg.llm_mode,
                reasoning_tokens=result.reasoning_tokens,
            )
            return ChatResponse(
                content=result.content,
                tool_calls=result.tool_calls,
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                model=result.model,
                latency_ms=latency_ms,
                reasoning_tokens=result.reasoning_tokens,
            )
        except Exception as exc:
            if redis is not None and reservation is not None:
                # Timeout: the upstream may have processed the prompt -> keep input estimate.
                await settle_budget(redis, reservation, _pre_answer_settlement(exc, est_in))
            log_ai_call(
                logger,
                route=route,
                result="error",
                latency_ms=_elapsed_ms(started),
                ai_mode=cfg.llm_mode,
                level=logging.WARNING,
            )
            raise
        finally:
            await client.aclose()

    @app.post(
        "/internal/chat/stream",
        dependencies=[Depends(require_internal_token)],
    )
    async def chat_stream(body: StreamChatRequest, request: Request) -> Response:
        cfg = get_settings()
        started = time.perf_counter()
        route = "/internal/chat/stream"
        msg_dicts = [{"role": m.role, "content": m.content} for m in body.messages]

        if is_mock_budget_exceeded(cfg):
            log_ai_call(
                logger,
                route=route,
                result="budget_exceeded",
                latency_ms=_elapsed_ms(started),
                ai_mode=cfg.llm_mode,
                level=logging.WARNING,
            )
            raise BudgetExceededError()
        if cfg.llm_mode == "mock" and cfg.llm_mock_scenario == "error":
            log_ai_call(
                logger,
                route=route,
                result="error",
                latency_ms=_elapsed_ms(started),
                ai_mode=cfg.llm_mode,
                level=logging.WARNING,
            )
            raise AIUnavailableError(reason="upstream_error")

        client = _client_factory(cfg)
        redis = None
        reservation: BudgetReservation | None = None
        stream_iter: AsyncIterator[StreamChunk] | None = None
        est_in = estimate_messages_tokens(msg_dicts)

        # Reserve + pull the first chunk BEFORE returning HTTP 200 SSE so any pre-first-token
        # upstream error or timeout becomes HTTP 503 AI_UNAVAILABLE (D61 §1.3). The wait races
        # Django disconnects so the upstream request is cancelled immediately (L2).
        try:
            try:
                redis = get_async_redis(cfg)
                reservation = await reserve_budget(
                    redis,
                    cfg,
                    est_in + body.max_tokens + client.completion_headroom(),
                    **_budget_kwargs(body),
                )
            except RedisError as exc:
                logger.warning("ai-proxy redis unavailable on stream (%s)", type(exc).__name__)
                raise AIUnavailableError(reason="upstream_error") from None
            if reservation is None:
                log_ai_call(
                    logger,
                    route=route,
                    result="budget_exceeded",
                    latency_ms=_elapsed_ms(started),
                    ai_mode=cfg.llm_mode,
                    level=logging.WARNING,
                )
                raise BudgetExceededError()

            stream_iter = client.stream_chat(
                msg_dicts,
                max_tokens=body.max_tokens,
                temperature=body.temperature,
                mock_reply=body.mock_reply,
            )
            first_chunk = await _first_chunk_or_disconnect(request, stream_iter)
            first_token_ms = _elapsed_ms(started)
        except BaseException as exc:
            with anyio.CancelScope(shield=True), anyio.move_on_after(CLEANUP_TIMEOUT_SEC):
                await _aclose_iter(stream_iter)
                if redis is not None and reservation is not None:
                    await settle_budget(redis, reservation, _pre_answer_settlement(exc, est_in))
                await client.aclose()
                log_ai_call(
                    logger,
                    route=route,
                    result="error" if isinstance(exc, Exception) else "disconnected",
                    latency_ms=_elapsed_ms(started),
                    ai_mode=cfg.llm_mode,
                    level=logging.WARNING,
                )
            if isinstance(exc, StopAsyncIteration):
                raise AIUnavailableError(
                    "AI 응답이 비어 있어요.",
                    reason="upstream_error",
                ) from None
            raise

        if first_chunk is None:
            # Django went away before the first token: the upstream request was cancelled and
            # the prompt was already sent, so settle the input estimate.
            with anyio.CancelScope(shield=True), anyio.move_on_after(CLEANUP_TIMEOUT_SEC):
                await _aclose_iter(stream_iter)
                await settle_budget(redis, reservation, est_in)
                await client.aclose()
                log_ai_call(
                    logger,
                    route=route,
                    result="disconnected",
                    tokens_in=est_in,
                    latency_ms=_elapsed_ms(started),
                    ai_mode=cfg.llm_mode,
                    level=logging.WARNING,
                )
            return Response(status_code=CLIENT_CLOSED_REQUEST_STATUS)

        initial_model = first_chunk.model or client.model

        async def event_generator() -> AsyncIterator[str]:
            nonlocal stream_iter
            emitted_parts: list[str] = []
            final_tokens_in = est_in
            final_tokens_out = 0
            final_model = initial_model
            final_reasoning_tokens = 0
            result_label = "disconnected"

            def partial_usage() -> int:
                # Input was consumed even when no content arrived (L3).
                partial_out = estimate_tokens("".join(emitted_parts)) if emitted_parts else 0
                return final_tokens_in + partial_out

            try:
                yield sse_event("meta", {"model": initial_model, "ai_mode": cfg.llm_mode})

                chunk: StreamChunk | None = first_chunk
                while chunk is not None:
                    if chunk.done:
                        final_tokens_in = (
                            chunk.tokens_in if chunk.tokens_in is not None else final_tokens_in
                        )
                        final_tokens_out = (
                            chunk.tokens_out
                            if chunk.tokens_out is not None
                            else estimate_tokens("".join(emitted_parts))
                        )
                        final_model = chunk.model or final_model
                        final_reasoning_tokens = chunk.reasoning_tokens or 0
                        await settle_budget(redis, reservation, final_tokens_in + final_tokens_out)
                        result_label = "ok"
                        yield sse_event(
                            "done",
                            {
                                "tokens_in": final_tokens_in,
                                "tokens_out": final_tokens_out,
                                "model": final_model,
                                "first_token_ms": first_token_ms,
                                "latency_ms": _elapsed_ms(started),
                                "reasoning_tokens": final_reasoning_tokens,
                            },
                        )
                        return

                    if chunk.text:
                        emitted_parts.append(chunk.text)
                        yield sse_event("token", {"text": chunk.text})

                    try:
                        chunk = await stream_iter.__anext__()  # type: ignore[union-attr]
                    except StopAsyncIteration:
                        chunk = None
                    except Exception as exc:
                        result_label = "error"
                        await settle_budget(redis, reservation, partial_usage())
                        message = (
                            exc.message
                            if isinstance(exc, ProxyError)
                            else "스트리밍 중 오류가 발생했어요."
                        )
                        yield sse_event(
                            "error",
                            {"code": ErrorCode.AI_UNAVAILABLE.value, "message": message},
                        )
                        return
            finally:
                # Client disconnects cancel this generator: the cleanup must run shielded or it
                # is cut at its first await (M1) — upstream close, settlement, client release
                # and the fixed-field log all happen exactly once here.
                with anyio.CancelScope(shield=True), anyio.move_on_after(CLEANUP_TIMEOUT_SEC):
                    await _aclose_iter(stream_iter)
                    stream_iter = None
                    if reservation is not None and not reservation.settled:
                        final_tokens_out = (
                            estimate_tokens("".join(emitted_parts)) if emitted_parts else 0
                        )
                        await settle_budget(redis, reservation, partial_usage())
                    await client.aclose()
                    log_ai_call(
                        logger,
                        route=route,
                        result=result_label,
                        tokens_in=final_tokens_in,
                        tokens_out=final_tokens_out,
                        latency_ms=_elapsed_ms(started),
                        first_token_ms=first_token_ms,
                        ai_mode=cfg.llm_mode,
                        reasoning_tokens=final_reasoning_tokens,
                        level=logging.INFO if result_label == "ok" else logging.WARNING,
                    )

        trace_id = trace_id_var.get() or generate_trace_id()
        return SSEResponse(event_generator(), headers={REQUEST_ID_HEADER: trace_id})

    @app.get(
        "/internal/llm-check",
        response_model=LlmCheckResult,
        dependencies=[Depends(require_internal_token)],
    )
    async def llm_check() -> LlmCheckResult:
        cfg = get_settings()
        started = time.perf_counter()
        result = await run_llm_check(cfg)
        log_ai_call(
            logger,
            route="/internal/llm-check",
            result="ok" if result.ok else "fail",
            latency_ms=_elapsed_ms(started),
            ai_mode=cfg.llm_mode,
        )
        return result

    return app


app = create_app()
