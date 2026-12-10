"""LLM client package for AI Service.

Keep ``app.llm.check`` out of eager package-level imports so
``python -m app.llm.check`` runs cleanly without ``runpy`` RuntimeWarning.
"""

from app.llm.client import (
    DEFAULT_EMBED_DIM,
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT_SEC,
    ChatMessage,
    ChatResult,
    EmbedResult,
    LiveLLMClient,
    LLMBudgetExceededError,
    LLMClient,
    LLMConfigError,
    LLMEmbeddingDimensionError,
    LLMMode,
    LLMUnavailableError,
    MockLLMClient,
    MockScenario,
    StreamChunk,
    estimate_tokens,
    get_llm_client,
    get_missing_live_config,
)

__all__ = [
    "DEFAULT_EMBED_DIM",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_TIMEOUT_SEC",
    "ChatMessage",
    "ChatResult",
    "EmbedResult",
    "LLMBudgetExceededError",
    "LLMClient",
    "LLMConfigError",
    "LLMEmbeddingDimensionError",
    "LLMMode",
    "LLMUnavailableError",
    "LiveLLMClient",
    "MockLLMClient",
    "MockScenario",
    "StreamChunk",
    "estimate_tokens",
    "get_llm_client",
    "get_missing_live_config",
]
