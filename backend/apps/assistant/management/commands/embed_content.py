from __future__ import annotations

import json
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.assistant.content_sync import SLUG_RE
from apps.assistant.embed import reconcile_rag_chunks
from apps.common.exceptions import ApiError


class Command(BaseCommand):
    help = "Reconcile RAG chunks and generate embeddings via internal ai-proxy."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Plan chunk changes without calling ai-proxy /internal/embed or writing DB.",
        )
        parser.add_argument(
            "--only",
            type=str,
            default=None,
            help="Only reconcile chunks for the given building slug.",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            dest="all_rebuild",
            help="Re-embed all chunks in scope regardless of content_hash/embed_model.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="Emit machine-readable JSON output.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        del args
        dry_run: bool = bool(options["dry_run"])
        only: str | None = options["only"]
        all_rebuild: bool = bool(options["all_rebuild"])
        as_json: bool = bool(options["as_json"])

        if only is not None and not SLUG_RE.fullmatch(only):
            raise CommandError(f"유효하지 않은 건물 slug예요: {only}", returncode=2)

        try:
            report = reconcile_rag_chunks(
                only=only,
                all_rebuild=all_rebuild,
                dry_run=dry_run,
            )
        except ApiError as exc:
            if as_json:
                self.stdout.write(
                    json.dumps(
                        {"status": "error", "code": exc.code.value, "message": exc.message},
                        ensure_ascii=False,
                    )
                )
            else:
                self.stderr.write(f"ERROR [{exc.code.value}]: {exc.message}")
            raise CommandError(exc.message, returncode=1) from None

        if as_json:
            self.stdout.write(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
            return

        if report.skipped_locked:
            self.stdout.write("[EMBED] skipped: another embed_content run holds the advisory lock")
            return

        mode = "DRY-RUN" if report.dry_run else "EMBED"
        self.stdout.write(
            f"[{mode}] model={report.embed_model} dim={report.embed_dim} "
            f"experiments={report.experiments_checked} concepts={report.concepts_checked} "
            f"kept={report.chunks_kept} created={report.chunks_created} "
            f"deleted={report.chunks_deleted} batches={report.batches} tokens={report.tokens}"
        )
