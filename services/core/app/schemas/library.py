"""Pydantic schemas for the `library` domain (docs/openapi/core.yaml `Library*`).

Defined here, not imported from the `experiments` domain (B), so the two can change apart.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

ExperimentTypeKey = Literal[
    "cpu_scheduler", "url_journey", "db_index", "hash_table", "cache_toggle", "panel"
]
LibrarySearchMode = Literal["hybrid", "keyword"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LibrarySearchResult(_Strict):
    doc_slug: str
    title: str
    building_slug: str
    heading: str
    snippet: str
    score: float


class LibrarySearch(_Strict):
    query: str
    mode: LibrarySearchMode
    results: list[LibrarySearchResult]


class LibrarySearchResponse(_Strict):
    data: LibrarySearch


class LibrarySource(_Strict):
    title: str
    url: str
    license: str | None


class LibraryDocSummary(_Strict):
    slug: str
    title: str
    type_key: ExperimentTypeKey
    difficulty: int
    is_flagship: bool


class LibraryIndexBuilding(_Strict):
    slug: str
    name: str
    color: str
    docs: list[LibraryDocSummary]


class LibraryIndex(_Strict):
    buildings: list[LibraryIndexBuilding]


class LibraryIndexResponse(_Strict):
    data: LibraryIndex


class ConceptSummary(_Strict):
    id: int
    slug: str
    name: str


class LibraryDoc(_Strict):
    slug: str
    title: str
    building_slug: str
    building_name: str
    type_key: ExperimentTypeKey
    difficulty: int
    content: str
    sources: list[LibrarySource]
    concepts: list[ConceptSummary]
    updated_at: datetime


class LibraryDocResponse(_Strict):
    data: LibraryDoc
