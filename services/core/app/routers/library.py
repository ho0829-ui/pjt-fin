"""Core API router for the `library` domain (S21, F-LIB): search + documents. All public."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_client import AiClient, get_ai_client
from app.schemas.library import LibraryDocResponse, LibraryIndexResponse, LibrarySearchResponse
from app.services import library as service
from campus_common import AppError, ErrorCode, get_session, ip_rate_limit

router = APIRouter(tags=["library"])

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
# Raw `q` may carry extra spaces; the 1~100 rule applies after they are collapsed.
QUERY_RAW_MAX_CHARS = 300

Session = Annotated[AsyncSession, Depends(get_session)]
Slug = Annotated[str, Path(pattern=SLUG_PATTERN, max_length=100)]


def _query_error(msg: str, kind: str) -> AppError:
    return AppError(
        ErrorCode.VALIDATION_FAILED,
        400,
        "입력값을 확인해 주세요.",
        details={"errors": [{"loc": ["query", "q"], "msg": msg, "type": kind}]},
    )


@router.get(
    "/library/search",
    response_model=LibrarySearchResponse,
    dependencies=[
        Depends(ip_rate_limit("library_search", lambda s: s.library_search_rate_limit_per_min))
    ],
)
async def search_library(
    ai: Annotated[AiClient, Depends(get_ai_client)],
    q: Annotated[str, Query(max_length=QUERY_RAW_MAX_CHARS)],
    building_slug: Annotated[str | None, Query(pattern=SLUG_PATTERN, max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
) -> LibrarySearchResponse:
    """도서관 하이브리드 검색 (공개, IP당 분당 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`회)."""
    query = service.normalize_query(q)
    if not query:
        raise _query_error("검색어를 입력해 주세요", "empty")
    if len(query) > service.QUERY_MAX_CHARS:
        raise _query_error(f"검색어는 {service.QUERY_MAX_CHARS}자 이하여야 합니다", "too_long")
    data = await service.search(ai, query, building_slug=building_slug, limit=limit)
    return LibrarySearchResponse(data=data)


@router.get("/library/docs", response_model=LibraryIndexResponse)
async def list_library_docs(session: Session) -> LibraryIndexResponse:
    """문서 색인: 건물별 published 실험 (공개)."""
    return LibraryIndexResponse(data=await service.get_index(session))


@router.get("/library/docs/{slug}", response_model=LibraryDocResponse)
async def get_library_doc(slug: Slug, session: Session) -> LibraryDocResponse:
    """문서 = published 실험의 읽기 화면 (공개). draft·없는 slug는 404."""
    return LibraryDocResponse(data=await service.get_doc(session, slug))
