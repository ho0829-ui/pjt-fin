"""Content sync entry point: validate everything, then apply in one transaction."""

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.content import paths
from app.content.apply import TABLE_ORDER, ChangedExperiment, Counts, apply_bundle
from app.content.spec import Issue
from app.content.validate import load_content
from campus_common.db import get_session_factory

logger = logging.getLogger("app.content")

STATUS_OK = "ok"
STATUS_INVALID = "invalid"  # validation failed before any DB access
STATUS_CONFLICT = "conflict"  # DB state forbids the change (rolled back)


class SyncUsageError(Exception):
    """Bad arguments such as an unknown --only building (CLI exit code 2)."""


@dataclass
class SyncReport:
    root: str
    dry_run: bool
    only: str | None
    force: bool
    status: str = STATUS_OK
    committed: bool = False
    counts: dict[str, Counts] = field(default_factory=lambda: {t: Counts() for t in TABLE_ORDER})
    changed_experiments: list[ChangedExperiment] = field(default_factory=list)
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK

    @property
    def total_changes(self) -> int:
        return sum(c.changed for c in self.counts.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "ok": self.ok,
            "dry_run": self.dry_run,
            "committed": self.committed,
            "only": self.only,
            "force": self.force,
            "root": self.root,
            "total_changes": self.total_changes,
            "counts": {table: self.counts[table].to_dict() for table in TABLE_ORDER},
            "changed_experiments": [c.to_dict() for c in self.changed_experiments],
            "errors": [i.to_dict() for i in self.errors],
            "warnings": [i.to_dict() for i in self.warnings],
        }


async def run_sync(
    root: Path | None = None,
    schema_dir: Path | None = None,
    *,
    dry_run: bool = False,
    only: str | None = None,
    force: bool = False,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> SyncReport:
    """Validate `root` and apply it to the DB.

    Any validation error → nothing is written (status=invalid). DB-dependent conflicts
    (e.g. removing a quiz that has attempts) roll the whole transaction back
    (status=conflict). `dry_run` runs the same transaction and always rolls back.
    """
    content_root = paths.resolve_dir(root, "콘텐츠 루트") if root else paths.find_content_root()
    schemas = paths.resolve_dir(
        schema_dir if schema_dir else paths.default_schema_dir(content_root), "실험 타입 스키마"
    )
    report = SyncReport(root=str(content_root), dry_run=dry_run, only=only, force=force)

    bundle, issues = load_content(content_root, schemas, only=only)
    report.errors.extend(issues.errors)
    report.warnings.extend(issues.warnings)
    if issues.errors:
        report.status = STATUS_INVALID
        _log(report)
        return report
    if only is not None and only not in bundle.buildings:
        raise SyncUsageError(f"--only: {paths.BUILDINGS_FILE}에 없는 건물입니다: {only}")

    factory = session_factory or get_session_factory()
    async with factory() as session:
        try:
            result = await apply_bundle(session, bundle, force=force)
            if result.conflicts or dry_run:
                await session.rollback()
            else:
                await session.commit()
                report.committed = True
        except BaseException:
            await session.rollback()
            raise

    report.counts = result.counts
    report.changed_experiments = result.changed_experiments
    report.warnings.extend(result.warnings)
    if result.conflicts:
        report.errors.extend(result.conflicts)
        report.status = STATUS_CONFLICT
    _log(report)
    return report


def _log(report: SyncReport) -> None:
    # Paths, slugs and counts only — never bodies or answers.
    logger.info(
        "content sync status=%s dry_run=%s committed=%s only=%s changes=%d "
        "changed_experiments=%s errors=%d warnings=%d",
        report.status,
        report.dry_run,
        report.committed,
        report.only or "-",
        report.total_changes,
        ",".join(f"{c.slug}:{c.change}" for c in report.changed_experiments) or "-",
        len(report.errors),
        len(report.warnings),
    )
