"""Core → AI Service internal API client (F-LIB, D44(12)).

Calls go to ``AI_SERVICE_URL`` (the internal address — Service Connect in ECS, never the
public domain) with the ``X-Internal-Token`` header, like the Worker's client. The token
value is never logged or put in an error.

The caller (a user waiting on ``GET /library/search``) gets an answer fast: a short timeout
and no retry. A connection failure, a timeout, a 5xx, a refused token (403) or a malformed
reply all become :class:`AiUnavailableError`; the router turns that into 503
``AI_UNAVAILABLE``.

Uses ``httpx2`` — already a Core runtime dependency (Authlib's HTTP client), so the image
needs nothing new. One client per call: library search traffic is small, and a per-call
client never outlives the event loop that made it (tests, reloads).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx2

from campus_common.config import Settings, get_settings

logger = logging.getLogger(__name__)

SEARCH_PATH = "/ai/v1/internal/search"
CONNECT_TIMEOUT_SEC = 1.0
# The AI side bounds the query embedding at 2.5 s and falls back to trigram after that.
TOTAL_TIMEOUT_SEC = 5.0


class AiUnavailableError(Exception):
    """The AI Service could not answer. ``reason`` is short and safe to log."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class SearchHit:
    experiment_slug: str
    experiment_title: str
    building_slug: str
    heading: str
    content: str
    score: float


@dataclass(frozen=True, slots=True)
class SearchResult:
    mode: str
    embed_model: str
    hits: list[SearchHit]


class AiClient:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
        timeout_sec: float = TOTAL_TIMEOUT_SEC,
    ) -> None:
        self._settings = settings or get_settings()
        self._transport = transport
        self._timeout = httpx2.Timeout(timeout_sec, connect=min(CONNECT_TIMEOUT_SEC, timeout_sec))

    def _headers(self) -> dict[str, str]:
        token = self._settings.internal_api_token
        value = token.get_secret_value() if token is not None else ""
        if not value:
            raise AiUnavailableError("INTERNAL_API_TOKEN is not set")
        return {"X-Internal-Token": value}

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        headers = self._headers()
        try:
            async with httpx2.AsyncClient(
                base_url=self._settings.ai_service_url,
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                response = await client.post(path, json=payload, headers=headers)
        except httpx2.TimeoutException:
            raise AiUnavailableError("timeout") from None
        except httpx2.HTTPError as exc:
            raise AiUnavailableError(f"connection: {type(exc).__name__}") from None
        if response.status_code != 200:
            raise AiUnavailableError(f"status {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise AiUnavailableError("invalid json") from None
        if not isinstance(body, dict) or not isinstance(body.get("data"), dict):
            raise AiUnavailableError("unexpected body")
        return body["data"]

    async def search(self, text: str, *, building_slug: str | None, limit: int) -> SearchResult:
        payload: dict[str, Any] = {"text": text, "limit": limit}
        if building_slug is not None:
            payload["building_slug"] = building_slug
        data = await self._post(SEARCH_PATH, payload)
        try:
            return SearchResult(
                mode=str(data["mode"]),
                embed_model=str(data["embed_model"]),
                hits=[
                    SearchHit(
                        experiment_slug=str(hit["experiment_slug"]),
                        experiment_title=str(hit["experiment_title"]),
                        building_slug=str(hit["building_slug"]),
                        heading=str(hit["heading"]),
                        content=str(hit["content"]),
                        score=float(hit["score"]),
                    )
                    for hit in data["hits"]
                ],
            )
        except (KeyError, TypeError, ValueError):
            raise AiUnavailableError("unexpected body") from None


def get_ai_client() -> AiClient:
    """FastAPI dependency (tests override it with a client on a fake transport)."""
    return AiClient()
