import logging
import os
from importlib import import_module
from typing import Any

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import OriginValidator
from django.conf import settings
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

django_asgi_app = get_asgi_application()

from apps.common.middleware import WebSocketAccessLogMiddleware  # noqa: E402

logger = logging.getLogger(__name__)


def _collect_websocket_urlpatterns() -> list:
    patterns = []
    for app_name in settings.PROJECT_APPS:
        routing_module = import_module(f"apps.{app_name}.routing")
        patterns.extend(getattr(routing_module, "websocket_urlpatterns", []))
    return patterns


class SettingsOriginValidator:
    """Validate WebSocket Origin against current settings.CORS_ALLOWED_ORIGINS."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> Any:
        validator = OriginValidator(self.inner, settings.CORS_ALLOWED_ORIGINS)
        return await validator(scope, receive, send)


class UnmatchedWebSocketCloseMiddleware:
    """Reject unmatched WebSocket routes before accept (HTTP 403) without ERROR tracebacks."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> Any:
        try:
            return await self.inner(scope, receive, send)
        except ValueError as exc:
            if not str(exc).startswith("No route found for path"):
                raise
            logger.debug("unmatched websocket path=%s", scope.get("path", ""))
            await send({"type": "websocket.close"})


websocket_urlpatterns = _collect_websocket_urlpatterns()

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": WebSocketAccessLogMiddleware(
            SettingsOriginValidator(
                UnmatchedWebSocketCloseMiddleware(URLRouter(websocket_urlpatterns))
            )
        ),
    }
)
