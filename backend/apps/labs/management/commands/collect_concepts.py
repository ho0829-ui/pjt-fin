from __future__ import annotations

from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.labs.collectors.concepts import (
    DEFAULT_MIN_CONCEPTS,
    DEFAULT_TARGET_CONCEPTS,
    InsufficientConceptsError,
    collect_concepts,
)
from apps.labs.collectors.content import load_content_concepts, load_overrides, load_seeds
from apps.labs.collectors.fixtures import parse_utc_iso, write_fixture
from apps.labs.collectors.mediawiki import MediaWikiClient, MediaWikiError

_DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def _resolve_path(raw: str) -> Path:
    path = Path(raw)
    if path.exists():
        return path
    # Support shorthand relative to backend/apps/ (e.g. `labs/data/concept_seeds.yaml`).
    alt = Path(settings.BASE_DIR) / "apps" / raw
    if alt.exists():
        return alt
    return path


class Command(BaseCommand):
    help = (
        "Collect CS concepts (500+) from Wikipedia (CC BY-SA 4.0) and write fixture JSON files. "
        "When re-collecting across dates, pass --fetched-at to fix timestamps deterministically."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--target",
            type=int,
            default=DEFAULT_TARGET_CONCEPTS,
            help=f"Target number of collected concepts (default: {DEFAULT_TARGET_CONCEPTS}).",
        )
        parser.add_argument(
            "--min",
            dest="min_concepts",
            type=int,
            default=DEFAULT_MIN_CONCEPTS,
            help=f"Minimum collected concepts required (default: {DEFAULT_MIN_CONCEPTS}).",
        )
        parser.add_argument(
            "--seeds",
            type=str,
            default=str(_DATA_DIR / "concept_seeds.yaml"),
            help="Path to concept_seeds.yaml.",
        )
        parser.add_argument(
            "--overrides",
            type=str,
            default=str(_DATA_DIR / "concept_overrides.yaml"),
            help="Path to concept_overrides.yaml.",
        )
        parser.add_argument(
            "--content-dir",
            type=str,
            default=str(Path(settings.REPO_ROOT) / "content"),
            help="Path to repository content/ directory.",
        )
        parser.add_argument(
            "--out",
            type=str,
            default=str(Path(settings.BASE_DIR) / "fixtures"),
            help="Output directory for concepts.json and concept_links.json.",
        )
        parser.add_argument(
            "--fetched-at",
            type=str,
            default="",
            help=(
                "Fixed UTC ISO 8601 timestamp (default: execution-date UTC midnight). "
                "Fix this value when re-collecting to avoid churning fixture timestamps."
            ),
        )
        parser.add_argument(
            "--delay",
            type=float,
            default=0.05,
            help="Polite delay in seconds between serial Wikipedia requests (default: 0.05).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Collect and print statistics without writing fixture files.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        seeds_path = _resolve_path(options["seeds"])
        overrides_path = _resolve_path(options["overrides"])
        content_dir = Path(options["content_dir"])
        out_dir = Path(options["out"])
        target = int(options["target"])
        min_concepts = int(options["min_concepts"])
        dry_run = bool(options["dry_run"])
        delay = max(0.0, float(options["delay"]))

        fetched_at: str | None = None
        if options["fetched_at"]:
            try:
                fetched_at = parse_utc_iso(options["fetched_at"])
            except ValueError as exc:
                raise CommandError(f"Invalid --fetched-at timestamp: {exc}") from exc

        try:
            seeds = load_seeds(seeds_path)
            overrides = load_overrides(overrides_path)
            content_concepts = load_content_concepts(content_dir)
        except (OSError, ValueError) as exc:
            raise CommandError(f"Failed to load seed/override/content YAML: {exc}") from exc

        try:
            with MediaWikiClient(request_delay=delay) as mw:
                result = collect_concepts(
                    mw,
                    seeds=seeds,
                    overrides=overrides,
                    content_concepts=content_concepts,
                    target=target,
                    min_concepts=min_concepts,
                    fetched_at=fetched_at,
                )
        except (InsufficientConceptsError, MediaWikiError) as exc:
            raise CommandError(str(exc)) from exc

        if not dry_run:
            write_fixture(out_dir / "concepts.json", result.concepts_fixture)
            write_fixture(out_dir / "concept_links.json", result.links_fixture)

        stats = result.stats
        mode = "DRY-RUN" if dry_run else f"WROTE -> {out_dir}"
        self.stdout.write(
            f"[collect_concepts] {mode} | total={stats.total_collected} "
            f"(ko={stats.ko_count}, en={stats.en_count}) | "
            f"prereqs={stats.prerequisite_edges} "
            f"(mutual_removed={stats.removed_mutual_edges}, "
            f"cycles_removed={stats.removed_cycle_edges}) | "
            f"skipped_content={stats.skipped_content_concepts} | "
            f"requests={stats.api_requests}"
        )
        self.stdout.write(f"  by_building: {stats.by_building}")
        self.stdout.write(f"  excluded: {stats.excluded_by_reason}")
        if result.content_adjacent_slugs:
            self.stdout.write(
                f"  content_adjacent ({len(result.content_adjacent_slugs)}): "
                f"{', '.join(result.content_adjacent_slugs[:30])}"
            )
