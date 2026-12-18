import logging

from django.apps import AppConfig

# httpx logs every request URL at INFO ("HTTP Request: POST http://ai-proxy/...") — internal
# noise on each AI call. Warnings and errors still come through (N7).
QUIET_HTTP_LOGGERS = ("httpx", "httpcore")


class AssistantConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.assistant"
    label = "assistant"

    def ready(self) -> None:
        for name in QUIET_HTTP_LOGGERS:
            logger = logging.getLogger(name)
            if logger.level < logging.WARNING:
                logger.setLevel(logging.WARNING)
