"""Admin endpoints for AI Service (GMS / LLM connection check)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.llm.check import LlmCheckResponse, run_llm_check
from campus_common.auth import require_admin
from campus_common.models.auth import User

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/llm-check", response_model=LlmCheckResponse)
async def check_llm_connection(
    _admin: Annotated[User, Depends(require_admin)],
) -> LlmCheckResponse:
    """Run GMS / LLM connection checks (admin only, docs/spec/06-ai.md §0)."""
    result = await run_llm_check()
    return LlmCheckResponse(data=result)
