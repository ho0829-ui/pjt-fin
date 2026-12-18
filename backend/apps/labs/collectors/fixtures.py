from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ConceptRecord:
    slug: str
    name: str
    summary: str
    building_slug: str | None
    origin: str = "collected"


@dataclass(frozen=True)
class ConceptSourceRecord:
    concept_slug: str
    source_url: str
    license: str
    language: str
    fetched_at: str


@dataclass(frozen=True)
class VideoRecord:
    concept_slug: str
    youtube_id: str
    title: str
    channel: str
    published_at: str | None
    fetched_at: str


def format_utc_iso(dt: datetime) -> str:
    """Format a datetime as UTC ISO 8601 (`YYYY-MM-DDTHH:MM:SSZ`)."""
    utc_dt = dt.astimezone(UTC).replace(microsecond=0)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_iso(value: str) -> str:
    """Validate and normalize an ISO 8601 timestamp string to UTC `YYYY-MM-DDTHH:MM:SSZ`."""
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return format_utc_iso(dt)


def default_fetched_at() -> str:
    """Return today's UTC midnight ISO timestamp (deterministic within the same UTC day)."""
    now = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return format_utc_iso(now)


def earliest_source_timestamps(
    sources: Iterable[ConceptSourceRecord],
) -> dict[str, str]:
    """Compute each concept's earliest source `fetched_at` for `created_at`/`updated_at` (§7)."""
    earliest: dict[str, str] = {}
    for src in sources:
        prev = earliest.get(src.concept_slug)
        if prev is None or src.fetched_at < prev:
            earliest[src.concept_slug] = src.fetched_at
    return earliest


def serialize_concepts_fixture(
    concepts: Iterable[ConceptRecord],
    sources: Iterable[ConceptSourceRecord],
) -> list[dict[str, Any]]:
    """Build Django natural-key fixture records for `labs.concept` and `labs.conceptsource`."""
    source_list = sorted(sources, key=lambda s: (s.concept_slug, s.source_url))
    ts_by_slug = earliest_source_timestamps(source_list)

    records: list[dict[str, Any]] = []
    for concept in sorted(concepts, key=lambda c: c.slug):
        ts = ts_by_slug[concept.slug]
        records.append(
            {
                "model": "labs.concept",
                "fields": {
                    "slug": concept.slug,
                    "name": concept.name,
                    "summary": concept.summary,
                    "building": [concept.building_slug] if concept.building_slug else None,
                    "origin": concept.origin,
                    "created_at": ts,
                    "updated_at": ts,
                },
            }
        )

    for src in source_list:
        records.append(
            {
                "model": "labs.conceptsource",
                "fields": {
                    "concept": [src.concept_slug],
                    "source_url": src.source_url,
                    "license": src.license,
                    "language": src.language,
                    "fetched_at": src.fetched_at,
                    "created_at": src.fetched_at,
                    "updated_at": src.fetched_at,
                },
            }
        )
    return records


def serialize_links_fixture(
    edges: Iterable[tuple[str, str]],
    concept_timestamps: Mapping[str, str],
    *,
    fallback_timestamp: str,
) -> list[dict[str, Any]]:
    """Build Django natural-key fixture records for `labs.conceptprerequisite`."""
    records: list[dict[str, Any]] = []
    for concept_slug, prerequisite_slug in sorted(set(edges)):
        ts = concept_timestamps.get(concept_slug, fallback_timestamp)
        records.append(
            {
                "model": "labs.conceptprerequisite",
                "fields": {
                    "concept": [concept_slug],
                    "prerequisite": [prerequisite_slug],
                    "created_at": ts,
                    "updated_at": ts,
                },
            }
        )
    return records


def serialize_videos_fixture(videos: Iterable[VideoRecord]) -> list[dict[str, Any]]:
    """Build Django natural-key fixture records for `labs.video` (metadata only)."""
    records: list[dict[str, Any]] = []
    for video in sorted(videos, key=lambda v: (v.concept_slug, v.youtube_id)):
        records.append(
            {
                "model": "labs.video",
                "fields": {
                    "concept": [video.concept_slug],
                    "youtube_id": video.youtube_id,
                    "title": video.title,
                    "channel": video.channel,
                    "published_at": video.published_at,
                    "fetched_at": video.fetched_at,
                    "created_at": video.fetched_at,
                    "updated_at": video.fetched_at,
                },
            }
        )
    return records


def dump_fixture_json(records: list[dict[str, Any]]) -> str:
    return json.dumps(records, ensure_ascii=False, indent=2) + "\n"


def write_fixture(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_fixture_json(records), encoding="utf-8")
