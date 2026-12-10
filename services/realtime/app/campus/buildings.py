"""``building_slug`` allowlist: every slug in DB ``buildings``, read at start and every 60s.

- A failed refresh keeps the previous list.
- Until the first successful load every slug resolves to None (counted as outside).
- A well-formed slug missing from the list also resolves to None instead of closing the
  connection: right after a content sync the list may lag by up to one refresh.
"""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from campus_common.models.campus import Building

logger = logging.getLogger(__name__)

SLUG_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")

SlugLoader = Callable[[], Awaitable[Iterable[str]]]


def is_valid_slug(value: object) -> bool:
    return isinstance(value, str) and SLUG_PATTERN.fullmatch(value) is not None


class BuildingSlugs:
    def __init__(self, loader: SlugLoader | None, *, load_timeout_sec: float) -> None:
        self.loader = loader
        self._load_timeout_sec = load_timeout_sec
        self._failing = False
        self.slugs: frozenset[str] | None = None

    def resolve(self, slug: str | None) -> str | None:
        if slug is None or self.slugs is None:
            return None
        return slug if slug in self.slugs else None

    async def refresh(self) -> bool:
        if self.loader is None:
            return False
        try:
            async with asyncio.timeout(self._load_timeout_sec):
                loaded = frozenset(slug for slug in await self.loader() if is_valid_slug(slug))
        except Exception as exc:
            if not self._failing:  # log on state change only, not every minute
                logger.warning(
                    "building list refresh failed (%s); keeping %s",
                    type(exc).__name__,
                    "previous list" if self.slugs is not None else "all slugs as outside",
                )
            self._failing = True
            return False
        if self._failing or self.slugs != loaded:
            logger.info("building list loaded: %d slugs", len(loaded))
        self._failing = False
        self.slugs = loaded
        return True

    async def run(self, interval_sec: float) -> None:
        """Refresh every ``interval_sec`` (the first load happens at startup)."""
        while True:
            await asyncio.sleep(interval_sec)
            await self.refresh()


class DbSlugLoader:
    """``SELECT slug FROM buildings`` on its own small pool (one query a minute)."""

    def __init__(self, database_url: str) -> None:
        self._engine: AsyncEngine = create_async_engine(
            database_url, pool_size=1, max_overflow=1, pool_pre_ping=True
        )

    async def __call__(self) -> list[str]:
        async with self._engine.connect() as conn:
            result = await conn.execute(select(Building.slug))
            return [row[0] for row in result]

    async def close(self) -> None:
        await self._engine.dispose()
