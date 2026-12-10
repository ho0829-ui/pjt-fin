from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from starlette.types import Lifespan

from campus_common.db import dispose_engine
from campus_common.errors import register_exception_handlers
from campus_common.logging import TraceIdMiddleware, configure_logging
from campus_common.redis import close_redis


def create_app(
    service_name: str,
    *,
    health_path: str,
    health_extra: Callable[[], dict[str, Any]] | None = None,
    lifespan: Lifespan[FastAPI] | None = None,
    title: str | None = None,
    version: str = "0.1.0",
) -> FastAPI:
    """Create a FastAPI service app with standard logging, trace_id, errors, and lifespan."""
    configure_logging(service_name)

    @asynccontextmanager
    async def _composed_lifespan(target_app: FastAPI) -> AsyncIterator[Any]:
        try:
            if lifespan is not None:
                async with lifespan(target_app) as state:
                    yield state
            else:
                yield
        finally:
            try:
                await dispose_engine()
            finally:
                await close_redis()

    app = FastAPI(
        title=title or f"CS Campus {service_name.capitalize()} Service",
        version=version,
        lifespan=_composed_lifespan,
    )
    app.add_middleware(TraceIdMiddleware, health_paths=(health_path,))
    register_exception_handlers(app)

    @app.get(health_path)
    async def health() -> dict[str, dict[str, Any]]:
        payload: dict[str, Any] = {
            "status": "ok",
            "service": service_name,
        }
        if health_extra is not None:
            payload.update(health_extra())
        return {"data": payload}

    return app
