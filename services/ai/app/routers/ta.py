"""AI TA endpoints: ``POST /ta/chat`` (SSE) and ``GET /ta/conversations/{id}``."""

from __future__ import annotations

import time
from typing import Annotated
from uuid import UUID

import anyio
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import require_ai_login, require_ta_user
from app.guard import quota
from app.llm.client import LLMClient, LLMConfigError, LLMUnavailableError, get_llm_client
from app.ta import repository as repo
from app.ta import service
from app.ta.schemas import TaChatRequest, TaConversation, TaConversationResponse, TaMessageItem
from app.ta.sse import SSEResponse
from campus_common.config import get_settings
from campus_common.db import get_session
from campus_common.errors import AppError, ErrorCode
from campus_common.models.auth import User
from campus_common.rate_limit import RATE_LIMIT_REMAINING_HEADER
from campus_common.redis import get_redis

router = APIRouter(prefix="/ta", tags=["ta"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def _llm_client() -> LLMClient:
    try:
        return get_llm_client(get_settings())
    except LLMConfigError:
        # Missing live settings: tell the client AI is unavailable (names stay in the log).
        raise LLMUnavailableError() from None


@router.post(
    "/chat",
    response_class=Response,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def chat_with_ta(
    body: TaChatRequest,
    user: Annotated[User, Depends(require_ta_user)],
    session: SessionDep,
) -> Response:
    """Hybrid-RAG answer with 3-step hints, streamed as SSE (06-ai.md §1)."""
    started = time.perf_counter()
    settings = get_settings()
    user_id = user.id
    redis = get_redis()

    ctx = await service.load_context(session, user_id, body)
    rpm = await quota.enforce_rpm(redis, user_id, settings)
    headers = {RATE_LIMIT_REMAINING_HEADER: str(rpm.remaining)} if rpm is not None else {}
    client = _llm_client()

    try:
        plan = await service.prepare(session, redis, settings, client, ctx, started)
    except BaseException:
        # prepare() already gave back the question and the budget reservation.
        with anyio.CancelScope(shield=True):
            await client.aclose()
            await session.close()
        raise

    if isinstance(plan, service.Refusal):
        try:
            await session.close()
        finally:
            await client.aclose()
        service.log_refusal(ctx, plan, started)
        return SSEResponse(service.refusal_stream(plan), headers=headers)

    stream = service.answer_stream(plan)
    try:
        # Give the connection back before streaming (the session is reopened if needed).
        await session.close()
        return SSEResponse(stream, headers=headers)
    except BaseException:
        # No response will run the stream: settle, refund and close here.
        await stream.aclose()
        raise


@router.get("/conversations/{conversation_id}", response_model=TaConversationResponse)
async def get_ta_conversation(
    conversation_id: UUID,
    user: Annotated[User, Depends(require_ai_login)],
    session: SessionDep,
) -> TaConversationResponse:
    """The caller's own conversation; anyone else's (or unknown) is 404."""
    messages, slug = await repo.conversation_messages(session, conversation_id, user.id)
    if not messages:
        raise AppError(ErrorCode.NOT_FOUND, 404, "대화를 찾을 수 없어요.")
    return TaConversationResponse(
        data=TaConversation(
            conversation_id=conversation_id,
            experiment_slug=slug,
            messages=[
                TaMessageItem(
                    id=m.id,
                    role="assistant" if m.role == "assistant" else "user",
                    content=m.content,
                    hint_level=m.hint_level,
                    cache_hit=m.cache_hit if m.role == "assistant" else None,
                    created_at=m.created_at,
                )
                for m in messages
            ],
        )
    )
