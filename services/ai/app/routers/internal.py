"""Internal endpoints (Worker → AI Service), protected by ``X-Internal-Token`` (D30).

- ``GET  /internal/embed``: current embedding model id and dimension (no LLM call). The
  Worker compares it with ``rag_chunks.embed_model`` to find stale chunks before it
  embeds anything (06-ai.md §1).
- ``POST /internal/embed``: embed up to ``EMBED_MAX_TEXTS`` texts. Mock mode returns
  deterministic 1536-dim vectors with ``model: "mock"`` (06-ai.md §0, D36).

Embedding is not counted against or blocked by the daily AI budget (``ai:budget:{date}``)
— that budget protects user questions (D16); content volume bounds embedding cost.
Token counts go to the response and the log. Texts are never logged.
"""

from __future__ import annotations

import logging
import time
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.llm.client import LLMMode, get_llm_client
from campus_common.auth import require_internal_token

logger = logging.getLogger(__name__)

EMBED_MAX_TEXTS = 64
EMBED_MAX_TEXT_CHARS = 4_000
EMBED_MAX_TOTAL_CHARS = 100_000

router = APIRouter(
    prefix="/internal",
    tags=["internal"],
    dependencies=[Depends(require_internal_token)],
)

EmbedText = Annotated[str, StringConstraints(min_length=1, max_length=EMBED_MAX_TEXT_CHARS)]


class EmbedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texts: list[EmbedText] = Field(min_length=1, max_length=EMBED_MAX_TEXTS)

    @field_validator("texts")
    @classmethod
    def _total_chars(cls, texts: list[str]) -> list[str]:
        total = sum(len(t) for t in texts)
        if total > EMBED_MAX_TOTAL_CHARS:
            raise ValueError(
                f"texts의 글자 수 합계는 {EMBED_MAX_TOTAL_CHARS}자 이하여야 합니다 (지금 {total}자)"
            )
        return texts


class EmbedData(BaseModel):
    model: str
    dim: int
    embeddings: list[list[float]]
    tokens: int


class EmbedResponse(BaseModel):
    data: EmbedData


class EmbedModelInfo(BaseModel):
    model: str
    dim: int
    ai_mode: LLMMode


class EmbedModelInfoResponse(BaseModel):
    data: EmbedModelInfo


@router.get("/embed", response_model=EmbedModelInfoResponse)
async def get_embed_model() -> EmbedModelInfoResponse:
    """Current embedding model (06-ai.md §1: re-embed when ``embed_model`` differs)."""
    client = get_llm_client()
    try:
        info = EmbedModelInfo(model=client.embed_model, dim=client.embed_dim, ai_mode=client.mode)
    finally:
        await client.aclose()
    return EmbedModelInfoResponse(data=info)


@router.post("/embed", response_model=EmbedResponse)
async def embed_texts(body: EmbedRequest) -> EmbedResponse:
    """Embed texts for the content pipeline (Worker reconcile, F-TA-2)."""
    client = get_llm_client()
    started = time.perf_counter()
    try:
        result = await client.embed(body.texts)
    finally:
        await client.aclose()
    latency_ms = round((time.perf_counter() - started) * 1000)
    # Counts only — chunk texts are content data and never logged.
    logger.info(
        "internal embed texts=%d chars=%d tokens=%d model=%s mode=%s latency_ms=%d",
        len(body.texts),
        sum(len(t) for t in body.texts),
        result.tokens,
        client.embed_model,
        client.mode,
        latency_ms,
    )
    return EmbedResponse(
        data=EmbedData(
            model=client.embed_model,
            dim=client.embed_dim,
            embeddings=result.vectors,
            tokens=result.tokens,
        )
    )
