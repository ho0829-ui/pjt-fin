"""Helpers shared by the content sync tests."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import func, select, text
from tests.conftest import SCHEMA_DIR

from app.content.apply import TABLE_ORDER
from app.content.loader import split_front_matter
from app.content.spec import Issue
from app.content.sync import SyncReport, run_sync
from campus_common.db import get_session_factory
from campus_common.models import Base


def read_front_matter(path: Path) -> tuple[dict[str, Any], str]:
    front, body = split_front_matter(path.read_text(encoding="utf-8"))
    return yaml.safe_load(front), body


def write_front_matter(path: Path, data: dict[str, Any], body: str) -> None:
    dumped = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    path.write_text(f"---\n{dumped}---\n{body}", encoding="utf-8")


def edit_front_matter(path: Path, mutate: Callable[[dict[str, Any]], None]) -> None:
    data, body = read_front_matter(path)
    mutate(data)
    write_front_matter(path, data, body)


def edit_yaml(path: Path, mutate: Callable[[Any], Any]) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    result = mutate(data)
    path.write_text(
        yaml.safe_dump(data if result is None else result, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


async def sync(root: Path, **kwargs: Any) -> SyncReport:
    kwargs.setdefault("schema_dir", SCHEMA_DIR)
    return await run_sync(root, **kwargs)


async def table_counts() -> dict[str, int]:
    async with get_session_factory()() as session:
        counts: dict[str, int] = {}
        for table in TABLE_ORDER:
            stmt = select(func.count()).select_from(Base.metadata.tables[table])
            counts[table] = int((await session.execute(stmt)).scalar_one())
        return counts


async def snapshot() -> dict[str, list[tuple[Any, ...]]]:
    """Every content row (including updated_at) of the 8 synced tables."""
    async with get_session_factory()() as session:
        result: dict[str, list[tuple[Any, ...]]] = {}
        for table in TABLE_ORDER:
            rows = await session.execute(text(f"SELECT * FROM {table} ORDER BY 1, 2"))
            result[table] = [tuple(row) for row in rows]
        return result


async def fetch(sql: str, **params: Any) -> list[Any]:
    async with get_session_factory()() as session:
        return list((await session.execute(text(sql), params)).all())


async def execute(sql: str, **params: Any) -> None:
    async with get_session_factory()() as session:
        await session.execute(text(sql), params)
        await session.commit()


def issue_keys(issues: list[Issue]) -> set[tuple[str, str]]:
    return {(i.path, i.field) for i in issues}


def has_issue(issues: list[Issue], path: str, field: str, needle: str = "") -> bool:
    return any(i.path == path and i.field == field and needle in i.message for i in issues)
