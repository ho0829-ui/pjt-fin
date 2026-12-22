from __future__ import annotations

import html
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from apps.labs.collectors.content import ContentConcept
from apps.labs.collectors.fixtures import (
    VideoRecord,
    default_fetched_at,
    parse_utc_iso,
    serialize_videos_fixture,
)

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
# Send the key as a header, not `?key=`: httpx logs request URLs at INFO, and only the logger
# level set in apps.assistant keeps those lines out of the output.
API_KEY_HEADER = "X-Goog-Api-Key"
HTTP_TIMEOUT_SEC = 10.0
MAX_DAILY_SEARCH_CALLS = 90
QUOTA_UNITS_PER_SEARCH = 100


class YouTubeError(RuntimeError):
    """Raised when a YouTube Data API v3 request fails (never embeds API keys)."""


@dataclass(frozen=True)
class VideoTarget:
    slug: str
    name: str
    required: bool = True


@dataclass
class VideoCollectionStats:
    total_existing: int = 0
    newly_collected: int = 0
    skipped_existing: int = 0
    no_result: int = 0
    api_calls: int = 0
    quota_units_used: int = 0
    quota_limit_reached: bool = False
    remaining_slugs: list[str] = field(default_factory=list)


@dataclass
class VideoCollectionResult:
    videos: list[VideoRecord]
    videos_fixture: list[dict[str, Any]]
    stats: VideoCollectionStats


def make_http_client() -> httpx.Client:
    """Create the httpx client for YouTube Data API v3 calls (monkeypatched in tests)."""
    return httpx.Client(timeout=HTTP_TIMEOUT_SEC)


def load_existing_videos(path: Path) -> list[VideoRecord]:
    """Load existing `labs.video` records from videos.json if it exists."""
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Expected JSON list in {path}")
    records: list[VideoRecord] = []
    for entry in raw:
        if not isinstance(entry, dict) or entry.get("model") != "labs.video":
            continue
        fields = entry.get("fields") or {}
        concept_nk = fields.get("concept")
        if not isinstance(concept_nk, list) or not concept_nk:
            continue
        records.append(
            VideoRecord(
                concept_slug=str(concept_nk[0]),
                youtube_id=str(fields["youtube_id"]),
                title=str(fields["title"]),
                channel=str(fields["channel"]),
                published_at=fields.get("published_at"),
                fetched_at=str(fields["fetched_at"]),
            )
        )
    return records


def select_optional_targets(
    *,
    concepts_path: Path,
    links_path: Path,
    limit: int,
    exclude_slugs: set[str],
) -> list[VideoTarget]:
    """Select up to `limit` collected concepts ordered by prerequisite link count descending."""
    if limit <= 0 or not concepts_path.exists():
        return []

    concepts_raw = json.loads(concepts_path.read_text(encoding="utf-8"))
    name_by_slug: dict[str, str] = {}
    for item in concepts_raw:
        if item.get("model") == "labs.concept":
            fields = item.get("fields") or {}
            slug = str(fields.get("slug", "")).strip()
            name = str(fields.get("name", "")).strip()
            if slug and name and slug not in exclude_slugs:
                name_by_slug[slug] = name

    link_counts: Counter[str] = Counter()
    if links_path.exists():
        links_raw = json.loads(links_path.read_text(encoding="utf-8"))
        for item in links_raw:
            if item.get("model") == "labs.conceptprerequisite":
                fields = item.get("fields") or {}
                c_nk = fields.get("concept")
                p_nk = fields.get("prerequisite")
                if isinstance(c_nk, list) and c_nk:
                    link_counts[str(c_nk[0])] += 1
                if isinstance(p_nk, list) and p_nk:
                    link_counts[str(p_nk[0])] += 1

    ranked_slugs = sorted(
        name_by_slug.keys(),
        key=lambda s: (-link_counts.get(s, 0), s),
    )
    return [
        VideoTarget(slug=slug, name=name_by_slug[slug], required=False)
        for slug in ranked_slugs[:limit]
    ]


def build_video_targets(
    *,
    content_concepts: list[ContentConcept],
    concepts_path: Path,
    links_path: Path,
    limit: int = 0,
) -> list[VideoTarget]:
    """Build ordered target list: all content concepts first, then optional collected concepts."""
    required = [
        VideoTarget(slug=c.slug, name=c.name, required=True)
        for c in sorted(content_concepts, key=lambda item: item.slug)
    ]
    exclude = {t.slug for t in required}
    optional = select_optional_targets(
        concepts_path=concepts_path,
        links_path=links_path,
        limit=limit,
        exclude_slugs=exclude,
    )
    return required + optional


def search_first_video(
    client: httpx.Client,
    *,
    api_key: str,
    concept_name: str,
) -> dict[str, str | None] | None:
    """Call YouTube Data API v3 `search.list` and return metadata-only dict for the first video."""
    params = {
        "part": "snippet",
        "type": "video",
        "q": f"{concept_name} 강의",
        "relevanceLanguage": "ko",
        "maxResults": "5",
        "safeSearch": "strict",
        "videoEmbeddable": "true",
    }
    try:
        resp = client.get(YOUTUBE_SEARCH_URL, params=params, headers={API_KEY_HEADER: api_key})
    except (httpx.HTTPError, UnicodeEncodeError) as exc:
        # Never propagate raw exception text: an invalid header error quotes the key itself.
        raise YouTubeError(f"YouTube API transport error ({type(exc).__name__})") from None

    if resp.status_code >= 400:
        raise YouTubeError(f"YouTube API returned HTTP {resp.status_code}")

    try:
        data = resp.json()
    except ValueError:
        raise YouTubeError("YouTube API returned invalid JSON") from None

    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return None

    for item in items:
        if not isinstance(item, dict):
            continue
        id_obj = item.get("id") or {}
        snippet = item.get("snippet") or {}
        video_id = str(id_obj.get("videoId", "")).strip()
        title = html.unescape(str(snippet.get("title", "")).strip())
        channel = html.unescape(str(snippet.get("channelTitle", "")).strip())
        if not video_id or not title:
            continue

        raw_pub = snippet.get("publishedAt")
        published_at: str | None = None
        if isinstance(raw_pub, str) and raw_pub.strip():
            try:
                published_at = parse_utc_iso(raw_pub)
            except ValueError:
                published_at = None

        return {
            "youtube_id": video_id[:32],
            "title": title[:300],
            "channel": channel[:200],
            "published_at": published_at,
        }

    return None


def collect_videos(
    *,
    api_key: str,
    targets: list[VideoTarget],
    existing_videos: list[VideoRecord],
    max_calls: int = MAX_DAILY_SEARCH_CALLS,
    fetched_at: str | None = None,
    client: httpx.Client | None = None,
) -> VideoCollectionResult:
    """Collect YouTube metadata for targets while skipping existing concepts.

    Note: `max_calls` (default 90 = 9,000 quota units) is enforced per invocation,
    not persisted across invocations. Run `collect_videos` at most once per day.
    """
    timestamp = fetched_at or default_fetched_at()
    existing_by_concept = {v.concept_slug for v in existing_videos}
    merged: list[VideoRecord] = list(existing_videos)
    stats = VideoCollectionStats(total_existing=len(existing_videos))

    owned_client: httpx.Client | None = None
    http_client = client
    if http_client is None:
        owned_client = make_http_client()
        http_client = owned_client

    try:
        for idx, target in enumerate(targets):
            if target.slug in existing_by_concept:
                stats.skipped_existing += 1
                continue

            if stats.api_calls >= max_calls:
                stats.quota_limit_reached = True
                stats.remaining_slugs = [
                    t.slug for t in targets[idx:] if t.slug not in existing_by_concept
                ]
                break

            stats.api_calls += 1
            stats.quota_units_used = stats.api_calls * QUOTA_UNITS_PER_SEARCH

            hit = search_first_video(http_client, api_key=api_key, concept_name=target.name)
            if hit is None:
                stats.no_result += 1
                continue

            record = VideoRecord(
                concept_slug=target.slug,
                youtube_id=str(hit["youtube_id"]),
                title=str(hit["title"]),
                channel=str(hit["channel"]),
                published_at=hit["published_at"],
                fetched_at=timestamp,
            )
            merged.append(record)
            existing_by_concept.add(target.slug)
            stats.newly_collected += 1
    finally:
        if owned_client is not None:
            owned_client.close()

    fixture = serialize_videos_fixture(merged)
    return VideoCollectionResult(
        videos=merged,
        videos_fixture=fixture,
        stats=stats,
    )
