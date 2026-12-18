from __future__ import annotations

import logging
from typing import Any

from django.apps import AppConfig
from django.conf import settings
from django.core.checks import CheckMessage, Error, register

# httpx logs every request URL at INFO ("HTTP Request: POST http://ai-proxy/...") — internal
# noise on each AI call. Warnings and errors still come through (N7).
QUIET_HTTP_LOGGERS = ("httpx", "httpcore")


@register()
def check_embed_dim_matches_schema(
    app_configs: Any = None,
    **kwargs: Any,
) -> list[CheckMessage]:
    """Ensure settings.EMBED_DIM matches RagChunk/SemanticCache vector column dimensions (L4)."""
    del app_configs, kwargs
    from apps.assistant.models import EMBEDDING_DIMENSIONS

    configured = getattr(settings, "EMBED_DIM", EMBEDDING_DIMENSIONS)
    if configured != EMBEDDING_DIMENSIONS:
        return [
            Error(
                f"EMBED_DIM({configured}) does not match DB vector column dimension "
                f"({EMBEDDING_DIMENSIONS}).",
                hint=(
                    f"Set EMBED_DIM={EMBEDDING_DIMENSIONS} (or configure model dimensions="
                    f"{EMBEDDING_DIMENSIONS}), or create a new migration to alter "
                    "RagChunk/SemanticCache vector columns (docs/spec/06-ai.md §0)."
                ),
                id="assistant.E001",
            )
        ]
    return []


class AssistantConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.assistant"
    label = "assistant"

    def ready(self) -> None:
        for name in QUIET_HTTP_LOGGERS:
            logger = logging.getLogger(name)
            if logger.level < logging.WARNING:
                logger.setLevel(logging.WARNING)
