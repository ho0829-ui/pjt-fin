"""TA chat pipeline (F-TA-3, 06-ai.md §1·§4).

Before the stream (plain HTTP errors): validation 400, auth 401/403, unknown or draft
experiment / someone else's conversation 404, per-minute limit 429 ``RATE_LIMITED``,
missing live LLM settings 503 ``AI_UNAVAILABLE``.

Then the response is always ``200 text/event-stream``:
- daily question limit or global budget used up → one ``error`` event
  (``AI_BUDGET_EXCEEDED`` + ``fallback_hint``), no ``meta``; the question is not counted;
- otherwise ``meta`` → ``token``… → ``sources`` → ``done``; an LLM failure after ``meta``
  ends with ``error`` ``AI_UNAVAILABLE`` (+ ``fallback_hint``) and refunds the question.

No DB connection is held while streaming: preparation (lookups, search, the user message)
runs on the request session and commits, the session is closed, and the end of the
answer (assistant message, cache entry) uses its own short session — committed before
``sources``/``done`` are sent, so a client that closes right after ``done`` keeps it.
The read transaction also ends before the question embedding (an outside HTTP call).

Cleanup (LLM stream and client close, budget settlement, refund, log) runs exactly once
when the response ends, whether or not the stream ever started (:class:`ChatStream`).
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

import anyio
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.guard import quota, semcache
from app.llm.client import (
    ChatMessage,
    LLMBudgetExceededError,
    LLMClient,
    LLMUnavailableError,
    estimate_tokens,
)
from app.prompts import ta as prompts
from app.rag.search import SearchHit, SearchQuery, search_chunks
from app.ta import repository as repo
from app.ta.schemas import TaChatRequest
from app.ta.sse import sse_event
from campus_common.config import Settings
from campus_common.db import get_session_factory
from campus_common.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

PROMPT_OVERHEAD_TOKENS = 1_500
CACHED_PIECE_CHARS = 24
FINISH_TIMEOUT_SEC = 10.0
SAVE_TIMEOUT_SEC = 10.0


def _validation_error(loc: Sequence[str], msg: str, kind: str) -> AppError:
    return AppError(
        ErrorCode.VALIDATION_FAILED,
        400,
        "입력값을 확인해 주세요.",
        details={"errors": [{"loc": list(loc), "msg": msg, "type": kind}]},
    )


def _not_found(message: str) -> AppError:
    return AppError(ErrorCode.NOT_FOUND, 404, message)


@dataclass(slots=True)
class ChatContext:
    user_id: int
    body: TaChatRequest
    experiment: repo.ExperimentInfo | None
    quiz: repo.QuizHint | None
    conversation_id: UUID
    first_question: bool
    history: list[prompts.HistoryItem]

    @property
    def fallback_hint(self) -> str | None:
        hints = self.quiz.hints if self.quiz else []
        level = self.body.hint_level
        return hints[level - 1] if len(hints) >= level else None


@dataclass(slots=True)
class ChatPlan:
    ctx: ChatContext
    settings: Settings
    redis: Redis
    client: LLMClient
    started: float
    day: Any
    reservation: quota.BudgetReservation
    cache_eligible: bool
    vector: list[float] | None
    embed_tokens: int
    cached: semcache.CachedAnswer | None
    sources: list[dict[str, str]]
    messages: list[ChatMessage] = field(default_factory=list)
    mock_reply: str | None = None
    chunk_count: int = 0

    @property
    def max_tokens(self) -> int:
        return prompts.MAX_TOKENS_BY_LEVEL[self.ctx.body.hint_level]


@dataclass(frozen=True, slots=True)
class Refusal:
    code: ErrorCode
    fallback_hint: str | None
    scope: str


async def load_context(session: AsyncSession, user_id: int, body: TaChatRequest) -> ChatContext:
    experiment: repo.ExperimentInfo | None = None
    if body.experiment_slug is not None:
        experiment = await repo.get_published_experiment(session, body.experiment_slug)
        if experiment is None:
            raise _not_found("실험을 찾을 수 없어요.")

    state = body.simulator_state
    if state is not None:
        if experiment is None:
            raise _validation_error(
                ("body", "simulator_state"),
                "simulator_state는 experiment_slug와 함께 보내야 합니다",
                "experiment_required",
            )
        if state["type"] != experiment.type_key:
            raise _validation_error(
                ("body", "simulator_state", "type"),
                f"simulator_state.type이 실험 타입({experiment.type_key})과 다릅니다",
                "type_mismatch",
            )

    history: list[prompts.HistoryItem] = []
    first_question = True
    conversation_id = body.conversation_id or uuid4()
    if body.conversation_id is not None:
        exists, conv_experiment_id = await repo.conversation_experiment(
            session, body.conversation_id, user_id
        )
        if not exists:
            raise _not_found("대화를 찾을 수 없어요.")
        if conv_experiment_id != (experiment.id if experiment else None):
            raise _validation_error(
                ("body", "conversation_id"),
                "이 대화는 다른 실험의 대화입니다",
                "conversation_mismatch",
            )
        history = await repo.load_history(session, body.conversation_id, user_id)
        first_question = False

    quiz = await repo.pick_quiz(session, experiment.id, body.message) if experiment else None
    # End the read transaction: the connection goes back to the pool before the Redis
    # guards and the question embedding (an outside HTTP call) — never "idle in
    # transaction" while waiting on them.
    await session.commit()
    return ChatContext(
        user_id=user_id,
        body=body,
        experiment=experiment,
        quiz=quiz,
        conversation_id=conversation_id,
        first_question=first_question,
        history=history,
    )


def _sources(hits: Sequence[SearchHit]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, str]] = []
    for hit in hits:
        key = (hit.experiment_slug, hit.heading)
        if key not in seen:
            seen.add(key)
            out.append({"experiment_slug": hit.experiment_slug, "heading": hit.heading})
    return out


def _messages_tokens(messages: Sequence[ChatMessage]) -> int:
    return estimate_tokens("\n".join(m["content"] for m in messages))


async def prepare(
    session: AsyncSession,
    redis: Redis,
    settings: Settings,
    client: LLMClient,
    ctx: ChatContext,
    started: float,
) -> ChatPlan | Refusal:
    """Guards → cache → search → prompt → user message. Commits; holds nothing open."""
    body = ctx.body
    day = quota.today()
    if not await quota.take_daily_question(redis, ctx.user_id, settings.ai_user_daily_limit, day):
        return Refusal(ErrorCode.AI_BUDGET_EXCEEDED, ctx.fallback_hint, "user")

    estimate = (
        estimate_tokens(body.message)
        + PROMPT_OVERHEAD_TOKENS
        + prompts.MAX_TOKENS_BY_LEVEL[body.hint_level]
    )
    reservation = await quota.reserve_budget(redis, settings, estimate, day)
    if reservation is None:
        await quota.refund_daily_question(redis, ctx.user_id, day)
        return Refusal(ErrorCode.AI_BUDGET_EXCEEDED, ctx.fallback_hint, "global")

    try:
        return await _prepare_answer(
            session, redis, settings, client, ctx, started, day, reservation
        )
    except BaseException:
        with anyio.CancelScope(shield=True):
            await quota.refund_daily_question(redis, ctx.user_id, day)
            await quota.settle_budget(redis, reservation, 0)
        raise


async def _prepare_answer(
    session: AsyncSession,
    redis: Redis,
    settings: Settings,
    client: LLMClient,
    ctx: ChatContext,
    started: float,
    day: Any,
    reservation: quota.BudgetReservation,
) -> ChatPlan:
    body = ctx.body
    experiment = ctx.experiment
    question = semcache.normalize_question(body.message)
    cache_eligible = semcache.is_cache_eligible(
        has_experiment=experiment is not None,
        first_question=ctx.first_question,
        simulator_state=body.simulator_state,
        default_config=experiment.config if experiment else None,
    )
    # A cacheable answer is shared with everyone: build its screen zone from what the
    # server knows (the default screen, or none), never from the client's extra keys.
    prompt_state = (
        semcache.default_screen(body.simulator_state, experiment.type_key, experiment.config)
        if cache_eligible and experiment is not None
        else body.simulator_state
    )

    vector: list[float] | None = None
    embed_tokens = 0
    if cache_eligible or client.mode == "live":
        try:
            embedded = await client.embed([question])
            vector, embed_tokens = embedded.vectors[0], embedded.tokens
        except AppError:
            logger.warning("ta question embedding failed; continuing without cache and vectors")
            cache_eligible = False

    cached: semcache.CachedAnswer | None = None
    if cache_eligible and vector is not None and experiment is not None:
        cached = await semcache.lookup(
            session,
            experiment_id=experiment.id,
            hint_level=body.hint_level,
            embed_model=client.embed_model,
            vector=vector,
        )

    plan = ChatPlan(
        ctx=ctx,
        settings=settings,
        redis=redis,
        client=client,
        started=started,
        day=day,
        reservation=reservation,
        cache_eligible=cache_eligible,
        vector=vector,
        embed_tokens=embed_tokens,
        cached=cached,
        sources=list(cached.sources) if cached else [],
    )

    if cached is None:
        hits = await search_chunks(
            session,
            SearchQuery(
                text=body.message,
                embed_model=client.embed_model,
                vector=vector if client.mode == "live" else None,
                building_id=experiment.building_id if experiment else None,
            ),
        )
        plan.chunk_count = len(hits)
        plan.sources = _sources(hits)
        plan.messages = prompts.build_messages(
            hint_level=body.hint_level,
            question=body.message,
            chunks=[
                prompts.PromptChunk(
                    experiment_slug=h.experiment_slug,
                    experiment_title=h.experiment_title,
                    heading=h.heading,
                    content=h.content,
                    is_current=experiment is not None and h.experiment_id == experiment.id,
                )
                for h in hits
            ],
            simulator_state=prompt_state,
            experiment_title=experiment.title if experiment else None,
            history=ctx.history,
        )
        if client.mode == "mock":
            plan.mock_reply = prompts.build_mock_reply(
                hint_level=body.hint_level,
                hints=ctx.quiz.hints if ctx.quiz else None,
                explanation=ctx.quiz.explanation if ctx.quiz else None,
                headings=[s["heading"] for s in plan.sources],
            )

    await repo.insert_message(
        session,
        user_id=ctx.user_id,
        experiment_id=experiment.id if experiment else None,
        conversation_id=ctx.conversation_id,
        role="user",
        content=body.message,
        hint_level=body.hint_level,
    )
    await session.commit()
    return plan


def _pieces(text: str, size: int = CACHED_PIECE_CHARS) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


async def refusal_stream(refusal: Refusal) -> AsyncIterator[str]:
    yield sse_event("error", {"code": refusal.code.value, "fallback_hint": refusal.fallback_hint})


@dataclass(slots=True)
class _Progress:
    result: str = "disconnected"
    started: bool = False
    parts: list[str] = field(default_factory=list)
    chars: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    llm_called: bool = False
    truncated: bool = False
    first_token_ms: int | None = None

    @property
    def answer(self) -> str:
        return "".join(self.parts)


def _elapsed_ms(started: float) -> int:
    return max(0, round((time.perf_counter() - started) * 1000))


class ChatStream:
    """SSE events for a prepared plan; the cleanup runs exactly once whatever happens.

    The cleanup runs from the event generator's ``finally`` once it has started, and from
    :meth:`aclose` otherwise: ``aclose()`` on an async generator that never started does
    not run its ``finally`` (e.g. the client disconnected before the response started,
    or the route failed before handing the stream over). :class:`SSEResponse` always
    calls :meth:`aclose`; the route calls it itself if it cannot return the response.
    """

    def __init__(self, plan: ChatPlan) -> None:
        self._plan = plan
        self._progress = _Progress()
        self._llm_stream: AsyncIterator[Any] | None = None
        self._finished = False
        self._events = self._run()

    def __aiter__(self) -> ChatStream:
        return self

    async def __anext__(self) -> str:
        return await self._events.__anext__()

    async def aclose(self) -> None:
        try:
            await self._events.aclose()
        finally:
            await self._finish_once()

    async def _finish_once(self) -> None:
        if self._finished:
            return
        self._finished = True
        with anyio.move_on_after(FINISH_TIMEOUT_SEC, shield=True):
            await _finish(self._plan, self._progress, self._llm_stream)

    async def _run(self) -> AsyncIterator[str]:
        plan, progress = self._plan, self._progress
        ctx = plan.ctx
        progress.started = True
        try:
            yield sse_event(
                "meta",
                {"conversation_id": str(ctx.conversation_id), "cache_hit": plan.cached is not None},
            )
            if plan.cached is not None:
                for piece in _pieces(plan.cached.answer):
                    if progress.first_token_ms is None:
                        progress.first_token_ms = _elapsed_ms(plan.started)
                    progress.parts.append(piece)
                    yield sse_event("token", {"text": piece})
            else:
                async with aclosing(self._stream_llm()) as texts:
                    async for text in texts:
                        yield sse_event("token", {"text": text})
            # Keep the answer before telling the client it is done: a client that closes
            # the stream right after ``done`` must still find it in the conversation.
            with anyio.move_on_after(SAVE_TIMEOUT_SEC, shield=True):
                await _save_answer(plan, progress)
            progress.result = "ok"
            yield sse_event("sources", plan.sources)
            yield sse_event(
                "done", {"tokens_in": progress.tokens_in, "tokens_out": progress.tokens_out}
            )
        except LLMBudgetExceededError:
            progress.result = ErrorCode.AI_BUDGET_EXCEEDED.value
            yield sse_event("error", {"code": progress.result, "fallback_hint": ctx.fallback_hint})
        except AppError as exc:
            progress.result = ErrorCode.AI_UNAVAILABLE.value
            logger.warning("ta chat llm failed code=%s", exc.code.value)
            yield sse_event("error", {"code": progress.result, "fallback_hint": ctx.fallback_hint})
        except Exception:
            progress.result = ErrorCode.INTERNAL_ERROR.value
            logger.exception("ta chat stream failed")
            yield sse_event("error", {"code": progress.result, "fallback_hint": ctx.fallback_hint})
        finally:
            await self._finish_once()

    async def _stream_llm(self) -> AsyncIterator[str]:
        plan, progress = self._plan, self._progress
        progress.llm_called = True
        self._llm_stream = plan.client.stream_chat(
            plan.messages,
            max_tokens=plan.max_tokens,
            temperature=prompts.TEMPERATURE,
            mock_reply=plan.mock_reply,
        )
        async for chunk in self._llm_stream:
            if chunk.done:
                progress.tokens_in = chunk.tokens_in or 0
                progress.tokens_out = chunk.tokens_out or 0
                continue
            text = chunk.text
            room = prompts.MAX_ANSWER_CHARS - progress.chars
            if len(text) > room:
                text, progress.truncated = text[:room], True
            if text:
                if progress.first_token_ms is None:
                    progress.first_token_ms = _elapsed_ms(plan.started)
                progress.parts.append(text)
                progress.chars += len(text)
                yield text
            if progress.truncated:
                break
        if not progress.answer.strip():
            # Nothing to show: treat like an unavailable model (the question is refunded).
            logger.warning("ta chat llm returned an empty answer")
            raise LLMUnavailableError()
        if progress.truncated or not progress.tokens_out:
            progress.tokens_in = progress.tokens_in or _messages_tokens(plan.messages)
            progress.tokens_out = estimate_tokens(progress.answer)


def answer_stream(plan: ChatPlan) -> ChatStream:
    return ChatStream(plan)


def _should_cache(plan: ChatPlan, progress: _Progress) -> bool:
    return (
        plan.cache_eligible
        and plan.cached is None
        and plan.vector is not None
        and plan.ctx.experiment is not None
        and bool(plan.sources)  # no grounding → never shared
        and not progress.truncated
        and bool(progress.answer)
    )


async def _save_answer(plan: ChatPlan, progress: _Progress) -> None:
    """Assistant message (and the cache entry) on a short session of its own."""
    ctx = plan.ctx
    try:
        async with get_session_factory()() as session:
            await repo.insert_message(
                session,
                user_id=ctx.user_id,
                experiment_id=ctx.experiment.id if ctx.experiment else None,
                conversation_id=ctx.conversation_id,
                role="assistant",
                content=progress.answer,
                hint_level=ctx.body.hint_level,
                tokens_in=progress.tokens_in,
                tokens_out=progress.tokens_out,
                cache_hit=plan.cached is not None,
                latency_ms=_elapsed_ms(plan.started),
            )
            if _should_cache(plan, progress) and ctx.experiment is not None:
                await semcache.store(
                    session,
                    experiment_id=ctx.experiment.id,
                    hint_level=ctx.body.hint_level,
                    question=semcache.normalize_question(ctx.body.message),
                    vector=plan.vector or [],
                    answer=progress.answer,
                    sources=plan.sources,
                    embed_model=plan.client.embed_model,
                )
            await session.commit()
    except Exception:
        logger.exception("ta chat answer save failed")


def _tokens_used(plan: ChatPlan, progress: _Progress) -> int:
    if progress.result == "ok" or progress.tokens_in or progress.tokens_out:
        return plan.embed_tokens + progress.tokens_in + progress.tokens_out
    if progress.llm_called and progress.parts:
        return (
            plan.embed_tokens + _messages_tokens(plan.messages) + estimate_tokens(progress.answer)
        )
    return plan.embed_tokens


def _refund_question(progress: _Progress) -> bool:
    """No answer given → refund. A disconnect after the stream started keeps the count."""
    if progress.result == "ok":
        return False
    return progress.result != "disconnected" or not progress.started


async def _finish(
    plan: ChatPlan, progress: _Progress, llm_stream: AsyncIterator[Any] | None
) -> None:
    ctx = plan.ctx
    try:
        if llm_stream is not None:
            aclose = getattr(llm_stream, "aclose", None)
            if aclose is not None:
                await aclose()
    except Exception:
        logger.warning("ta chat llm stream close failed", exc_info=True)
    try:
        await plan.client.aclose()
    except Exception:
        logger.warning("ta chat llm client close failed", exc_info=True)

    try:
        await quota.settle_budget(plan.redis, plan.reservation, _tokens_used(plan, progress))
        if _refund_question(progress):
            await quota.refund_daily_question(plan.redis, ctx.user_id, plan.day)
    except Exception:
        logger.warning("ta chat quota settle failed", exc_info=True)

    # Lengths, counts and timings only — never question/answer text, tokens or emails.
    logger.info(
        "ta chat result=%s mode=%s experiment=%s hint_level=%d message_chars=%d "
        "answer_chars=%d chunks=%d cache_hit=%s tokens_in=%d tokens_out=%d embed_tokens=%d "
        "latency_ms=%d first_token_ms=%s truncated=%s",
        progress.result,
        plan.client.mode,
        ctx.experiment.slug if ctx.experiment else "-",
        ctx.body.hint_level,
        len(ctx.body.message),
        len(progress.answer),
        plan.chunk_count,
        plan.cached is not None,
        progress.tokens_in,
        progress.tokens_out,
        plan.embed_tokens,
        _elapsed_ms(plan.started),
        progress.first_token_ms if progress.first_token_ms is not None else "-",
        progress.truncated,
    )


def log_refusal(ctx: ChatContext, refusal: Refusal, started: float) -> None:
    logger.info(
        "ta chat result=%s scope=%s experiment=%s hint_level=%d message_chars=%d "
        "cache_hit=False tokens_in=0 tokens_out=0 latency_ms=%d first_token_ms=-",
        refusal.code.value,
        refusal.scope,
        ctx.experiment.slug if ctx.experiment else "-",
        ctx.body.hint_level,
        len(ctx.body.message),
        _elapsed_ms(started),
    )
