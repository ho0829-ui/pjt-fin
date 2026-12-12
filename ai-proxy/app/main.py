"""FastAPI application for internal-only CS Campus AI Proxy (D47, D52, D61)."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from app.auth import require_internal_token
from app.budget import (
    BudgetReservation,
    is_mock_budget_exceeded,
    refund_budget,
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
    estimate_messages_tokens,
    estimate_tokens,
)
from app.logging import (
    REQUEST_ID_HEADER,
    configure_logging,
    generate_trace_id,
    log_ai_call,
    sanitize_request_id,
    trace_id_var,
)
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
from app.sse import SSEResponse, sse_event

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


def create_app() -> FastAPI:
    app = FastAPI(
        title="CS Campus AI Proxy",
        version="2.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def trace_id_middleware(request: Request, call_next: Any) -> Any:
        incoming = sanitize_request_id(request.headers.get(REQUEST_ID_HEADER))
        trace_id = incoming or generate_trace_id()
        token = trace_id_var.set(trace_id)
        try:
            response = await call_next(request)
            response.headers[REQUEST_ID_HEADER] = trace_id
            return response
        finally:
            trace_id_var.reset(token)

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

    @app.exception_handler(Exception)
    async def handle_unhandled_error(_request: Request, exc: Exception) -> JSONResponse:
        trace_id = trace_id_var.get() or generate_trace_id()
        logger.error("Unhandled ai-proxy exception (%s)", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content=build_error_payload(
                code=ErrorCode.INTERNAL_ERROR,
                message="서버 내부 오류가 발생했어요.",
                details={},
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
        try:
            if body.purpose == "query":
                est_tokens = sum(estimate_tokens(t) for t in body.texts)
                try:
                    redis = get_async_redis(cfg)
                    reservation = await reserve_budget(redis, cfg, est_tokens)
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
        except Exception:
            if redis is not None and reservation is not None:
                await refund_budget(redis, reservation)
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
        try:
            # Reasoning headroom is reserved too (max_completion_tokens includes it); the
            # reservation is corrected to actual usage on completion.
            est_tokens = (
                estimate_messages_tokens(body.messages)
                + body.max_tokens
                + client.completion_headroom(body.reasoning_effort)
            )
            try:
                redis = get_async_redis(cfg)
                reservation = await reserve_budget(redis, cfg, est_tokens)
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
        except Exception:
            if redis is not None and reservation is not None:
                await refund_budget(redis, reservation)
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
    async def chat_stream(body: StreamChatRequest) -> SSEResponse:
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

        # Perform reservation + pull the first chunk BEFORE returning HTTP 200 SSE so any
        # pre-first-token upstream error or timeout becomes HTTP 503 AI_UNAVAILABLE (D61 §1.3).
        try:
            est_in = estimate_messages_tokens(msg_dicts)
            try:
                redis = get_async_redis(cfg)
                reservation = await reserve_budget(
                    redis,
                    cfg,
                    est_in + body.max_tokens + client.completion_headroom(),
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
            first_chunk = await stream_iter.__anext__()
            first_token_ms = _elapsed_ms(started)
        except StopAsyncIteration:
            if redis is not None and reservation is not None:
                await refund_budget(redis, reservation)
            await client.aclose()
            log_ai_call(
                logger,
                route=route,
                result="error",
                latency_ms=_elapsed_ms(started),
                ai_mode=cfg.llm_mode,
                level=logging.WARNING,
            )
            raise AIUnavailableError(
                "AI 응답이 비어 있어요.",
                reason="upstream_error",
            ) from None
        except Exception:
            if stream_iter is not None:
                aclose = getattr(stream_iter, "aclose", None)
                if callable(aclose):
                    await aclose()
            if redis is not None and reservation is not None:
                await refund_budget(redis, reservation)
            await client.aclose()
            log_ai_call(
                logger,
                route=route,
                result="error",
                latency_ms=_elapsed_ms(started),
                ai_mode=cfg.llm_mode,
                level=logging.WARNING,
            )
            raise

        initial_model = first_chunk.model or client.model

        async def event_generator() -> AsyncIterator[str]:
            nonlocal stream_iter
            emitted_parts: list[str] = []
            final_tokens_in = estimate_messages_tokens(msg_dicts)
            final_tokens_out = 0
            final_model = initial_model
            final_reasoning_tokens = 0
            result_label = "disconnected"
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
                    except ProxyError as exc:
                        result_label = "error"
                        partial_out = (
                            estimate_tokens("".join(emitted_parts)) if emitted_parts else 0
                        )
                        await settle_budget(
                            redis,
                            reservation,
                            (final_tokens_in + partial_out) if emitted_parts else 0,
                        )
                        yield sse_event(
                            "error",
                            {"code": ErrorCode.AI_UNAVAILABLE.value, "message": exc.message},
                        )
                        return
                    except Exception:
                        result_label = "error"
                        partial_out = (
                            estimate_tokens("".join(emitted_parts)) if emitted_parts else 0
                        )
                        await settle_budget(
                            redis,
                            reservation,
                            (final_tokens_in + partial_out) if emitted_parts else 0,
                        )
                        yield sse_event(
                            "error",
                            {
                                "code": ErrorCode.AI_UNAVAILABLE.value,
                                "message": "스트리밍 중 오류가 발생했어요.",
                            },
                        )
                        return
            finally:
                if stream_iter is not None:
                    aclose = getattr(stream_iter, "aclose", None)
                    if callable(aclose):
                        await aclose()
                    stream_iter = None
                # If client disconnected mid-stream before done/error, settle actual partial usage.
                if reservation is not None and not reservation.settled and redis is not None:
                    partial_out = estimate_tokens("".join(emitted_parts)) if emitted_parts else 0
                    actual = (final_tokens_in + partial_out) if emitted_parts else 0
                    final_tokens_out = partial_out
                    await settle_budget(redis, reservation, actual)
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
