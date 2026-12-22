from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.labs.collectors.content import load_content_concepts
from apps.labs.collectors.fixtures import parse_utc_iso, write_fixture
from apps.labs.collectors.youtube import (
    MAX_DAILY_SEARCH_CALLS,
    YouTubeError,
    build_video_targets,
    collect_videos,
    load_existing_videos,
)


class Command(BaseCommand):
    help = (
        "Collect YouTube lecture video metadata for CS concepts (D57) into videos.json. "
        "Run at most once per day: the 90-call quota guard applies per invocation."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--limit",
            type=int,
            default=0,
            help="Optional additional collected concepts (ordered by prerequisite link count).",
        )
        parser.add_argument(
            "--out",
            type=str,
            default=str(Path(settings.BASE_DIR) / "fixtures"),
            help="Fixture directory containing concepts.json / concept_links.json / videos.json.",
        )
        parser.add_argument(
            "--content-dir",
            type=str,
            default=str(Path(settings.REPO_ROOT) / "content"),
            help="Path to repository content/ directory.",
        )
        parser.add_argument(
            "--max-calls",
            type=int,
            default=MAX_DAILY_SEARCH_CALLS,
            help=(
                f"Max YouTube search.list calls per single run (default: "
                f"{MAX_DAILY_SEARCH_CALLS}; run once per day to stay within the 10k/day quota)."
            ),
        )
        parser.add_argument(
            "--fetched-at",
            type=str,
            default="",
            help="Optional fixed UTC ISO 8601 timestamp for deterministic output.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help=(
                "Report stats without writing videos.json. Searches are still sent, "
                "so this uses the daily quota like a normal run (100 units per search)."
            ),
        )

    def handle(self, *args: Any, **options: Any) -> None:
        api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
        if not api_key:
            raise CommandError("YOUTUBE_API_KEY 없음", returncode=2)

        limit = max(0, int(options["limit"]))
        max_calls = max(0, int(options["max_calls"]))
        out_dir = Path(options["out"])
        content_dir = Path(options["content_dir"])
        dry_run = bool(options["dry_run"])

        fetched_at: str | None = None
        if options["fetched_at"]:
            try:
                fetched_at = parse_utc_iso(options["fetched_at"])
            except ValueError as exc:
                raise CommandError(f"Invalid --fetched-at timestamp: {exc}") from exc

        videos_path = out_dir / "videos.json"
        try:
            content_concepts = load_content_concepts(content_dir)
            existing_videos = load_existing_videos(videos_path)
            targets = build_video_targets(
                content_concepts=content_concepts,
                concepts_path=out_dir / "concepts.json",
                links_path=out_dir / "concept_links.json",
                limit=limit,
            )
        except (OSError, ValueError) as exc:
            raise CommandError(f"Failed to prepare video targets: {exc}") from exc

        try:
            result = collect_videos(
                api_key=api_key,
                targets=targets,
                existing_videos=existing_videos,
                max_calls=max_calls,
                fetched_at=fetched_at,
            )
        except YouTubeError as exc:
            raise CommandError(str(exc)) from exc

        if not dry_run:
            write_fixture(videos_path, result.videos_fixture)

        stats = result.stats
        mode = "DRY-RUN" if dry_run else f"WROTE -> {videos_path}"
        self.stdout.write(
            f"[collect_videos] {mode} | total={len(result.videos)} "
            f"(existing={stats.total_existing}, new={stats.newly_collected}, "
            f"skipped={stats.skipped_existing}, no_result={stats.no_result}) | "
            f"calls={stats.api_calls} ({stats.quota_units_used} units)"
        )
        if stats.quota_limit_reached:
            self.stdout.write(
                f"  quota limit ({max_calls} calls) reached; "
                f"remaining ({len(stats.remaining_slugs)}): "
                f"{', '.join(stats.remaining_slugs[:20])}"
            )
