"""CLI: `python -m app.content sync [--root DIR] [--schemas DIR] [--dry-run] [--only B]
[--force] [--json]`.

Exit codes: 0 success (including no changes), 1 validation errors or DB conflicts (DB
unchanged), 2 usage or runtime errors (missing root, unknown building, DB unreachable).
"""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app.content.paths import ContentRootError
from app.content.report import render_text
from app.content.sync import SyncReport, SyncUsageError, run_sync
from campus_common.db import dispose_engine

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_ERROR = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.content", description="content/ → DB 콘텐츠 동기화"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sync = sub.add_parser("sync", help="파싱·검증 후 DB에 반영")
    sync.add_argument("--root", type=Path, help="콘텐츠 루트 (기본: 위로 올라가며 content/ 탐색)")
    sync.add_argument(
        "--schemas",
        type=Path,
        help="실험 타입 JSON Schema 디렉터리 "
        "(기본: <root>/../docs/openapi/schemas/experiment-types)",
    )
    sync.add_argument("--dry-run", action="store_true", help="반영해 본 뒤 롤백 (DB 변경 없음)")
    sync.add_argument("--only", metavar="BUILDING", help="이 건물의 실험만 반영·draft 처리")
    sync.add_argument("--force", action="store_true", help="content_hash가 같아도 다시 반영")
    sync.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    return parser


async def _run(args: argparse.Namespace) -> SyncReport:
    try:
        return await run_sync(
            args.root,
            args.schemas,
            dry_run=args.dry_run,
            only=args.only,
            force=args.force,
        )
    finally:
        await dispose_engine()


def _describe_db_error(exc: Exception) -> str:
    # Class names only: driver messages can carry SQL parameters (content, answers).
    if isinstance(exc, DBAPIError) and exc.orig is not None:
        return f"{type(exc).__name__} ({type(exc.orig).__name__})"
    return type(exc).__name__


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    try:
        report = asyncio.run(_run(args))
    except (ContentRootError, SyncUsageError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except SQLAlchemyError as exc:
        print(f"error: DB 오류 {_describe_db_error(exc)}", file=sys.stderr)
        return EXIT_ERROR
    except (OSError, RuntimeError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_ERROR

    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(render_text(report))
    return EXIT_OK if report.ok else EXIT_INVALID


if __name__ == "__main__":
    raise SystemExit(main())
