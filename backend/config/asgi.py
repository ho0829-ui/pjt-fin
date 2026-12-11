import os
from importlib import import_module

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import AllowedHostsOriginValidator
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

django_asgi_app = get_asgi_application()

APP_MODULES = (
    "common",
    "accounts",
    "campus",
    "labs",
    "quizzes",
    "recommendations",
    "assistant",
    "advisor",
    "goldenbell",
    "lounge",
    "conference",
    "library",
    "control_room",
)


def _collect_websocket_urlpatterns() -> list:
    patterns = []
    for app_name in APP_MODULES:
        routing_module = import_module(f"apps.{app_name}.routing")
        patterns.extend(getattr(routing_module, "websocket_urlpatterns", []))
    return patterns


websocket_urlpatterns = _collect_websocket_urlpatterns()

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(URLRouter(websocket_urlpatterns)),
    }
)
