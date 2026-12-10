from collections.abc import Callable
from typing import Any

from fastapi import FastAPI

from campus_common.errors import register_exception_handlers
from campus_common.logging import TraceIdMiddleware, configure_logging


def create_app(
    service_name: str,
    *,
    health_path: str,
    health_extra: Callable[[], dict[str, Any]] | None = None,
    title: str | None = None,
    version: str = "0.1.0",
) -> FastAPI:
    """Create a FastAPI service app with standard logging, trace_id, errors, and health check."""
    configure_logging(service_name)

    app = FastAPI(
        title=title or f"CS Campus {service_name.capitalize()} Service",
        version=version,
    )
    app.add_middleware(TraceIdMiddleware)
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
