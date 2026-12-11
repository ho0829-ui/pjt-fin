"""Business logic for the `library` domain (S21, F-LIB, D44(12)(13)).

- Search: Core → AI ``POST /ai/v1/internal/search`` (same module as the TA). One result =
  one ``##`` section (RAG chunk) of a published experiment. ``mode`` comes from the AI
  (``keyword`` in mock mode / embedding failure / budget used up — not an error). AI
  unreachable → 503 ``AI_UNAVAILABLE``.
- Docs: a document is a published experiment read as text (no document table). Draft or
  unknown slug → 404.
"""

import logging
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_client import AiClient, AiUnavailableError
from app.repositories import library as repo
from app.schemas.library import (
    ConceptSummary,
    LibraryDoc,
    LibraryDocSummary,
    LibraryIndex,
    LibraryIndexBuilding,
    LibrarySearch,
    LibrarySearchResult,
    LibrarySource,
)
from campus_common import AppError, ErrorCode

logger = logging.getLogger(__name__)

QUERY_MAX_CHARS = 100
SNIPPET_MAX_CHARS = 200
AI_UNAVAILABLE_MESSAGE = "지금 검색을 할 수 없어요. 잠시 후 다시 시도해 주세요."

_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_LINE_MARKER_RE = re.compile(r"^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+]\s+|\d{1,3}[.)]\s+)")
# Link destination: may hold one level of balanced parentheses, as CommonMark allows
# (``https://en.wikipedia.org/wiki/Scheduling_(computing)``).
_DESTINATION = r"\((?:[^()]|\([^()]*\))*\)"
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]" + _DESTINATION)
_LINK_RE = re.compile(r"\[([^\]]+)\]" + _DESTINATION)
_EMPHASIS_RE = re.compile(r"(\*\*|__|`)")


def normalize_query(raw: str) -> str:
    """Spaces collapsed to one and trimmed (the contract's ``q`` / ``query``)."""
    return " ".join(raw.split())


def make_snippet(content: str, limit: int = SNIPPET_MAX_CHARS) -> str:
    """Start of a section for a result card: markdown markers dropped, line breaks → spaces,
    at most ``limit`` characters (cut ones end with ``…``)."""
    lines: list[str] = []
    for line in content.splitlines():
        if _FENCE_RE.match(line):
            continue
        lines.append(_LINE_MARKER_RE.sub("", line, count=1))
    text = " ".join(lines)
    text = _IMAGE_RE.sub(r"\1", text)
    text = _LINK_RE.sub(r"\1", text)
    text = _EMPHASIS_RE.sub("", text)
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


async def search(
    ai: AiClient, query: str, *, building_slug: str | None, limit: int
) -> LibrarySearch:
    try:
        result = await ai.search(query, building_slug=building_slug, limit=limit)
    except AiUnavailableError as exc:
        logger.warning("library search: AI service unavailable (%s)", exc.reason)
        raise AppError(ErrorCode.AI_UNAVAILABLE, 503, AI_UNAVAILABLE_MESSAGE) from None
    mode = "hybrid" if result.mode == "hybrid" else "keyword"
    return LibrarySearch(
        query=query,
        mode=mode,
        results=[
            LibrarySearchResult(
                doc_slug=hit.experiment_slug,
                title=hit.experiment_title,
                building_slug=hit.building_slug,
                heading=hit.heading,
                snippet=make_snippet(hit.content),
                score=max(0.0, hit.score),
            )
            for hit in result.hits[:limit]
        ],
    )


async def get_index(session: AsyncSession) -> LibraryIndex:
    buildings: dict[str, LibraryIndexBuilding] = {}
    for row in await repo.list_published_docs(session):
        building = buildings.get(row.building_slug)
        if building is None:
            building = buildings[row.building_slug] = LibraryIndexBuilding(
                slug=row.building_slug, name=row.building_name, color=row.building_color, docs=[]
            )
        building.docs.append(
            LibraryDocSummary(
                slug=row.slug,
                title=row.title,
                type_key=row.type_key,  # type: ignore[arg-type]  # FK → experiment_types.key
                difficulty=row.difficulty,
                is_flagship=row.is_flagship,
            )
        )
    return LibraryIndex(buildings=list(buildings.values()))


def _sources(raw: Any) -> list[LibrarySource]:
    """``experiments.sources`` as written by the content sync; malformed items are skipped."""
    out: list[LibrarySource] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        title, url, license_ = item.get("title"), item.get("url"), item.get("license")
        if isinstance(title, str) and isinstance(url, str):
            out.append(
                LibrarySource(
                    title=title, url=url, license=license_ if isinstance(license_, str) else None
                )
            )
    return out


async def get_doc(session: AsyncSession, slug: str) -> LibraryDoc:
    found = await repo.get_published_doc(session, slug)
    if found is None:
        raise AppError(ErrorCode.NOT_FOUND, 404, "문서를 찾을 수 없어요.")
    experiment, building = found
    concepts = await repo.list_doc_concepts(session, experiment.id)
    return LibraryDoc(
        slug=experiment.slug,
        title=experiment.title,
        building_slug=building.slug,
        building_name=building.name,
        type_key=experiment.type_key,  # type: ignore[arg-type]  # FK → experiment_types.key
        difficulty=experiment.difficulty,
        content=experiment.content,
        sources=_sources(experiment.sources),
        concepts=[ConceptSummary(id=c.id, slug=c.slug, name=c.name) for c in concepts],
        updated_at=experiment.updated_at,
    )
