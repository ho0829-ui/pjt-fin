from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from campus_common.config import get_settings

_engine: AsyncEngine | None = None
_engine_url: str | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _resolve_database_url(database_url: str | None = None) -> str:
    if database_url:
        return database_url
    configured = get_settings().database_url
    url = configured.get_secret_value() if configured is not None else ""
    if not url:
        raise RuntimeError("DATABASE_URL is not configured")
    return url


def create_engine(database_url: str | None = None) -> AsyncEngine:
    """Create a new SQLAlchemy async engine for the given or configured DATABASE_URL."""
    return create_async_engine(_resolve_database_url(database_url), pool_pre_ping=True)


def get_engine() -> AsyncEngine:
    """Return the cached async engine, creating it lazily on first use."""
    global _engine, _engine_url, _session_factory
    url = _resolve_database_url()
    if _engine is None or _engine_url != url:
        if _engine is not None:
            _engine.sync_engine.dispose(close=False)
        _engine = create_engine(url)
        _engine_url = url
        _session_factory = async_sessionmaker(
            _engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the cached async session factory."""
    get_engine()
    assert _session_factory is not None
    return _session_factory


async def dispose_engine() -> None:
    """Dispose the cached async engine (for graceful shutdown or tests)."""
    global _engine, _engine_url, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _engine_url = None
    _session_factory = None


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async SQLAlchemy session."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        yield session
