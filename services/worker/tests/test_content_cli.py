"""`python -m app.content sync` exit codes and output.

`main()` calls `asyncio.run`, so it runs in a worker thread (pytest-asyncio owns this loop)
and uses the global engine — pointed at the temp DB by the `db_url` fixture.
"""

import asyncio
import json
from pathlib import Path

import pytest
from tests.conftest import SCHEMA_DIR
from tests.content_helpers import edit_front_matter, table_counts

from app.content.__main__ import EXIT_ERROR, EXIT_INVALID, EXIT_OK, main
from campus_common.db import dispose_engine


def _args(root: Path, *extra: str) -> list[str]:
    return ["sync", "--root", str(root), "--schemas", str(SCHEMA_DIR), *extra]


async def _main(argv: list[str]) -> int:
    # The cached engine is bound to this loop; main() builds (and disposes) its own.
    await dispose_engine()
    return await asyncio.to_thread(main, argv)


async def test_cli_dry_run_apply_and_noop(
    db_url: str, content_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert await _main(_args(content_root, "--dry-run", "--json")) == EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "ok" and report["dry_run"] and not report["committed"]
    assert report["counts"]["experiments"]["created"] == 3
    assert (await table_counts())["experiments"] == 0

    assert await _main(_args(content_root)) == EXIT_OK
    out = capsys.readouterr().out
    assert "result: OK" in out and "committed" in out
    assert (await table_counts())["experiments"] == 3

    assert await _main(_args(content_root)) == EXIT_OK
    assert "OK — 0 change(s) committed" in capsys.readouterr().out


async def test_cli_validation_error_exit_1(
    db_url: str, content_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    edit_front_matter(content_root / "os/cpu-scheduling.md", lambda d: d.update(difficulty=9))
    assert await _main(_args(content_root)) == EXIT_INVALID
    out = capsys.readouterr().out
    assert "content/os/cpu-scheduling.md: difficulty: 범위(1~3)를 벗어났습니다" in out
    assert "DB not touched" in out
    assert (await table_counts())["buildings"] == 0


def test_cli_usage_errors_exit_2(
    tmp_path: Path, content_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(_args(tmp_path / "missing")) == EXIT_ERROR
    assert "콘텐츠 루트" in capsys.readouterr().err
    assert main(_args(content_root, "--only", "nowhere", "--dry-run")) == EXIT_ERROR
    assert "--only" in capsys.readouterr().err


@pytest.mark.parametrize("case", ["concepts-not-a-list", "nul-body"])
def test_cli_dry_run_reports_bad_input_with_exit_1(
    content_root: Path, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    # Validation fails before any DB access, so no DB is needed (and none is touched).
    path = content_root / "os/cpu-scheduling.md"
    if case == "concepts-not-a-list":
        edit_front_matter(path, lambda d: d.update(concepts="not-a-list"))
    else:
        path.write_text(path.read_text(encoding="utf-8") + "\x00\n", encoding="utf-8")
    assert main(_args(content_root, "--dry-run", "--json")) == EXIT_INVALID
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "invalid"
    assert {e["path"] for e in report["errors"]} == {"content/os/cpu-scheduling.md"}
