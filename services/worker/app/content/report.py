"""Human-readable rendering of a SyncReport (the CLI's default output)."""

from app.content.apply import TABLE_ORDER
from app.content.sync import STATUS_CONFLICT, STATUS_INVALID, SyncReport

_COLUMNS = ("created", "updated", "unchanged", "deleted", "retired", "kept")


def render_text(report: SyncReport) -> str:
    mode = "dry-run" if report.dry_run else "apply"
    lines = [
        f"content sync [{mode}] root={report.root} only={report.only or '-'} "
        f"force={'yes' if report.force else 'no'}",
    ]
    if report.status != STATUS_INVALID:
        lines.append(f"{'table':<22}" + "".join(f"{c:>10}" for c in _COLUMNS))
        for table in TABLE_ORDER:
            counts = report.counts[table].to_dict()
            lines.append(f"{table:<22}" + "".join(f"{counts[c]:>10}" for c in _COLUMNS))
        changed = len(report.changed_experiments)
        lines.append(f"changed experiments (F-TA-2 embedding list): {changed}")
        for item in report.changed_experiments:
            lines.append(f"  {item.change:<8} {item.building}/{item.slug} (id {item.id})")
    lines.append(f"warnings: {len(report.warnings)}")
    lines.extend(f"  {issue}" for issue in report.warnings)
    lines.append(f"errors: {len(report.errors)}")
    lines.extend(f"  {issue}" for issue in report.errors)

    if report.status == STATUS_INVALID:
        outcome = "FAILED — validation errors, DB not touched"
    elif report.status == STATUS_CONFLICT:
        outcome = "FAILED — conflicts with DB records, rolled back (DB unchanged)"
    elif report.dry_run:
        outcome = f"OK — {report.total_changes} change(s) would be applied (dry-run, rolled back)"
    else:
        outcome = f"OK — {report.total_changes} change(s) committed"
    lines.append(f"result: {outcome}")
    return "\n".join(lines)
