from __future__ import annotations

import json
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.assistant.content_sync import SyncUsageError, sync_content


class Command(BaseCommand):
    help = "Validate and sync content/ markdown & YAML files into PostgreSQL."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate and compute changes without modifying the database.",
        )
        parser.add_argument(
            "--only",
            type=str,
            default=None,
            help="Only sync experiments/concepts for the given building slug.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Rewrite experiments even when content_hash has not changed.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="Emit machine-readable JSON output.",
        )
        parser.add_argument(
            "--content-dir",
            type=str,
            default=None,
            help="Override CONTENT_ROOT directory path.",
        )
        parser.add_argument(
            "--schemas-dir",
            type=str,
            default=None,
            help="Override EXPERIMENT_TYPE_SCHEMAS_DIR directory path.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        del args
        dry_run: bool = bool(options["dry_run"])
        only: str | None = options["only"]
        force: bool = bool(options["force"])
        as_json: bool = bool(options["as_json"])
        content_dir: str | None = options["content_dir"]
        schemas_dir: str | None = options["schemas_dir"]

        try:
            report = sync_content(
                content_dir=content_dir,
                schemas_dir=schemas_dir,
                only=only,
                force=force,
                dry_run=dry_run,
            )
        except SyncUsageError as exc:
            if as_json:
                self.stdout.write(
                    json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)
                )
            else:
                self.stderr.write(f"ERROR: {exc}")
            raise CommandError(str(exc), returncode=2) from None

        if as_json:
            self.stdout.write(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        else:
            mode = "DRY-RUN" if report.dry_run else "SYNC"
            self.stdout.write(
                f"[{mode}] status={report.status} total_changes={report.total_changes} "
                f"buildings=+{report.buildings_created}/~{report.buildings_updated} "
                f"types=+{report.types_created}/~{report.types_updated} "
                f"concepts=+{report.concepts_created}/~{report.concepts_updated}/"
                f"-{report.concepts_deleted} "
                f"experiments=+{report.experiments_created}/~{report.experiments_updated}/"
                f"skip:{report.experiments_skipped}/draft:{report.experiments_demoted} "
                f"questions=+{report.questions_created}/~{report.questions_updated}/"
                f"-{report.questions_deleted} "
                f"warnings={len(report.warnings)} errors={len(report.errors)}"
            )
            for warning in report.warnings:
                self.stderr.write(f"WARN  {warning.format()}")
            for error in report.errors:
                self.stderr.write(f"ERROR {error.format()}")

        if report.status != "ok":
            raise CommandError(
                f"Content sync failed with status={report.status} ({len(report.errors)} error(s)).",
                returncode=1,
            )
