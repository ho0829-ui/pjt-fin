from __future__ import annotations

import json
import logging
import secrets
import traceback
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.labs.collectors import youtube
from apps.labs.collectors.youtube import MAX_DAILY_SEARCH_CALLS

ALLOWED_VIDEO_FIELDS = frozenset(
    {
        "concept",
        "youtube_id",
        "title",
        "channel",
        "published_at",
        "fetched_at",
        "created_at",
        "updated_at",
    }
)


def _patch_youtube_transport(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> None:
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        youtube,
        "make_http_client",
        lambda: httpx.Client(transport=transport, timeout=10.0),
    )


def _write_content_concepts(content_dir: Path, count: int) -> None:
    os_dir = content_dir / "os"
    os_dir.mkdir(parents=True, exist_ok=True)
    lines = []
    for i in range(count):
        lines.append(f"- slug: concept-{i:03d}")
        lines.append(f"  name: 개념 {i:03d}")
        lines.append("  prerequisites: []")
    (os_dir / "_concepts.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_collect_videos_missing_api_key_exits_code_2_without_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    out_dir = tmp_path / "fixtures"
    content_dir = tmp_path / "content"
    _write_content_concepts(content_dir, 2)

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "collect_videos",
            out=str(out_dir),
            content_dir=str(content_dir),
        )

    assert exc_info.value.returncode == 2
    assert "YOUTUBE_API_KEY 없음" in str(exc_info.value)
    assert not (out_dir / "videos.json").exists()


def test_collect_videos_skips_existing_and_stores_metadata_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_key = secrets.token_urlsafe(20)
    monkeypatch.setenv("YOUTUBE_API_KEY", fake_key)

    out_dir = tmp_path / "fixtures"
    out_dir.mkdir(parents=True)
    content_dir = tmp_path / "content"
    _write_content_concepts(content_dir, 2)

    # Pre-populate concept-000 in videos.json so it should be skipped.
    (out_dir / "videos.json").write_text(
        json.dumps(
            [
                {
                    "model": "labs.video",
                    "fields": {
                        "concept": ["concept-000"],
                        "youtube_id": "existingVid1",
                        "title": "기존 영상",
                        "channel": "기존 채널",
                        "published_at": "2025-01-01T00:00:00Z",
                        "fetched_at": "2026-12-17T00:00:00Z",
                        "created_at": "2026-12-17T00:00:00Z",
                        "updated_at": "2026-12-17T00:00:00Z",
                    },
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    seen_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        qs = parse_qs(request.url.query.decode("utf-8"))
        assert request.headers["X-Goog-Api-Key"] == fake_key
        assert fake_key not in str(request.url)
        assert "key" not in qs
        assert qs["part"] == ["snippet"]
        assert qs["type"] == ["video"]
        assert qs["relevanceLanguage"] == ["ko"]
        assert qs["safeSearch"] == ["strict"]
        assert qs["videoEmbeddable"] == ["true"]
        seen_queries.append(qs["q"][0])
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": {"videoId": "newVideo123"},
                        "snippet": {
                            "title": "개념 001 &amp; 해설",
                            "channelTitle": "CS 연구소",
                            "publishedAt": "2026-01-15T12:30:00Z",
                            "description": "설명 원문은 저장하면 안 된다.",
                            "thumbnails": {"default": {"url": "https://i.ytimg.com/vi/x/def.jpg"}},
                        },
                    }
                ]
            },
        )

    _patch_youtube_transport(monkeypatch, handler)

    call_command(
        "collect_videos",
        out=str(out_dir),
        content_dir=str(content_dir),
        fetched_at="2026-12-18T00:00:00Z",
    )

    assert seen_queries == ["개념 001 강의"]

    saved = json.loads((out_dir / "videos.json").read_text(encoding="utf-8"))
    assert len(saved) == 2
    by_slug = {item["fields"]["concept"][0]: item["fields"] for item in saved}
    assert set(by_slug.keys()) == {"concept-000", "concept-001"}
    assert by_slug["concept-001"]["youtube_id"] == "newVideo123"
    assert by_slug["concept-001"]["title"] == "개념 001 & 해설"
    assert by_slug["concept-001"]["channel"] == "CS 연구소"
    assert by_slug["concept-001"]["created_at"] == "2026-12-18T00:00:00Z"
    assert by_slug["concept-001"]["updated_at"] == "2026-12-18T00:00:00Z"

    # Metadata-only check: no description or thumbnails persisted
    for item in saved:
        assert set(item["fields"].keys()) == ALLOWED_VIDEO_FIELDS


def test_collect_videos_stops_at_90_calls_quota_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_key = secrets.token_urlsafe(20)
    monkeypatch.setenv("YOUTUBE_API_KEY", fake_key)

    out_dir = tmp_path / "fixtures"
    content_dir = tmp_path / "content"
    _write_content_concepts(content_dir, 95)

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": {"videoId": f"vid{calls:04d}"},
                        "snippet": {
                            "title": f"강의 {calls}",
                            "channelTitle": "CS Channel",
                            "publishedAt": "2026-01-01T00:00:00Z",
                        },
                    }
                ]
            },
        )

    _patch_youtube_transport(monkeypatch, handler)

    call_command(
        "collect_videos",
        out=str(out_dir),
        content_dir=str(content_dir),
        fetched_at="2026-12-18T00:00:00Z",
    )

    assert calls == MAX_DAILY_SEARCH_CALLS == 90
    saved = json.loads((out_dir / "videos.json").read_text(encoding="utf-8"))
    assert len(saved) == 90


def _raise_connect_error(request: httpx.Request) -> httpx.Response:
    # Worst case: the raw error text quotes both the URL and the headers.
    raise httpx.ConnectError(f"failed connecting to {request.url} {request.headers}")


@pytest.mark.parametrize(
    ("handler", "expected"),
    [
        pytest.param(_raise_connect_error, "ConnectError", id="transport-error"),
        pytest.param(lambda _: httpx.Response(403, text="quota"), "HTTP 403", id="http-403"),
        pytest.param(lambda _: httpx.Response(200, text="<html>"), "invalid JSON", id="not-json"),
    ],
)
def test_collect_videos_error_never_leaks_api_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    handler: Callable[[httpx.Request], httpx.Response],
    expected: str,
) -> None:
    fake_key = secrets.token_urlsafe(24)
    monkeypatch.setenv("YOUTUBE_API_KEY", fake_key)
    caplog.set_level(logging.DEBUG, logger="httpx")  # apps.assistant raises it to WARNING

    out_dir = tmp_path / "fixtures"
    content_dir = tmp_path / "content"
    _write_content_concepts(content_dir, 1)

    _patch_youtube_transport(monkeypatch, handler)

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "collect_videos",
            out=str(out_dir),
            content_dir=str(content_dir),
        )

    assert expected in str(exc_info.value)
    assert fake_key not in "".join(traceback.format_exception(exc_info.value))
    assert fake_key not in caplog.text


def test_collect_videos_non_ascii_api_key_fails_without_leaking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_key = f"{secrets.token_urlsafe(24)}키"
    monkeypatch.setenv("YOUTUBE_API_KEY", fake_key)
    content_dir = tmp_path / "content"
    _write_content_concepts(content_dir, 1)
    _patch_youtube_transport(monkeypatch, lambda _: httpx.Response(200, json={"items": []}))

    with pytest.raises(CommandError) as exc_info:
        call_command(
            "collect_videos",
            out=str(tmp_path / "fixtures"),
            content_dir=str(content_dir),
        )

    assert "UnicodeEncodeError" in str(exc_info.value)
    assert fake_key not in "".join(traceback.format_exception(exc_info.value))


def test_collect_videos_logs_and_output_never_contain_api_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_key = secrets.token_urlsafe(24)
    monkeypatch.setenv("YOUTUBE_API_KEY", fake_key)
    caplog.set_level(logging.DEBUG, logger="httpx")  # apps.assistant raises it to WARNING

    content_dir = tmp_path / "content"
    _write_content_concepts(content_dir, 1)
    _patch_youtube_transport(monkeypatch, lambda _: httpx.Response(200, json={"items": []}))

    call_command(
        "collect_videos",
        dry_run=True,
        out=str(tmp_path / "fixtures"),
        content_dir=str(content_dir),
    )

    # httpx does log the request URL, so the check below is not vacuous.
    assert youtube.YOUTUBE_SEARCH_URL in caplog.text
    assert fake_key not in caplog.text
    captured = capsys.readouterr()
    assert "calls=1" in captured.out
    assert fake_key not in captured.out + captured.err


def test_collect_videos_limit_prioritizes_most_linked_collected_concepts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_key = secrets.token_urlsafe(20)
    monkeypatch.setenv("YOUTUBE_API_KEY", fake_key)

    out_dir = tmp_path / "fixtures"
    out_dir.mkdir(parents=True)
    content_dir = tmp_path / "content"
    _write_content_concepts(content_dir, 1)

    (out_dir / "concepts.json").write_text(
        json.dumps(
            [
                {
                    "model": "labs.concept",
                    "fields": {"slug": "low-links", "name": "낮은연결"},
                },
                {
                    "model": "labs.concept",
                    "fields": {"slug": "high-links", "name": "높은연결"},
                },
                {
                    "model": "labs.concept",
                    "fields": {"slug": "mid-links", "name": "중간연결"},
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (out_dir / "concept_links.json").write_text(
        json.dumps(
            [
                {
                    "model": "labs.conceptprerequisite",
                    "fields": {"concept": ["mid-links"], "prerequisite": ["high-links"]},
                },
                {
                    "model": "labs.conceptprerequisite",
                    "fields": {"concept": ["low-links"], "prerequisite": ["high-links"]},
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    queried: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        qs = parse_qs(request.url.query.decode("utf-8"))
        queried.append(qs["q"][0])
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": {"videoId": f"vid_{len(queried)}"},
                        "snippet": {
                            "title": f"영상 {len(queried)}",
                            "channelTitle": "CS",
                            "publishedAt": "2026-01-01T00:00:00Z",
                        },
                    }
                ]
            },
        )

    _patch_youtube_transport(monkeypatch, handler)

    call_command(
        "collect_videos",
        limit=1,
        out=str(out_dir),
        content_dir=str(content_dir),
        fetched_at="2026-12-18T00:00:00Z",
    )

    # Required content concept first, then `high-links` (2 links) over mid/low (1 link each)
    assert queried == ["개념 000 강의", "높은연결 강의"]
