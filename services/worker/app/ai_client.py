"""Worker → AI Service internal API client (`/internal/embed` F-TA-2, `/internal/advisor/run`
F-ADV).

Calls go to `AI_SERVICE_URL` (internal address, never the public domain) with the
`X-Internal-Token` header (services/worker/CLAUDE.md, D30). Transient failures (connection
errors, timeouts, 429/502/503/504) are retried with exponential backoff + jitter, honouring
`Retry-After`; anything else fails immediately. The token value is never logged or put in
an error message.

With `stop` (the Worker's SIGTERM event), a retry wait and an in-flight request both end
as soon as it is set (`AiServiceStopped`), so shutdown does not wait for a 60 s read
timeout or a 30 s `Retry-After`.
"""

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Self, TypeVar

import httpx

from campus_common.config import Settings, get_settings

logger = logging.getLogger("app.ai_client")

EMBED_PATH = "/ai/v1/internal/embed"
ADVISOR_RUN_PATH = "/ai/v1/internal/advisor/run"
ADVISOR_STATUSES = frozenset({"completed", "skipped", "failed"})
# Must stay within the AI-side limits (64 texts / 4,000 chars each / 100,000 total).
EMBED_BATCH_SIZE = 32
EMBED_BATCH_MAX_CHARS = 60_000
CONNECT_TIMEOUT_SEC = 5.0
READ_TIMEOUT_SEC = 60.0
MAX_RETRIES = 3  # 4 attempts in total
BACKOFF_BASE_SEC = 1.0
BACKOFF_JITTER_SEC = 0.5
RETRY_AFTER_CAP_SEC = 30.0
RETRYABLE_STATUS = frozenset({429, 502, 503, 504})


class AiServiceError(Exception):
    """AI Service call failed. `message` is safe to log (no token, no texts)."""

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


class AiServiceConfigError(AiServiceError):
    """The Worker cannot call the AI Service at all (e.g. INTERNAL_API_TOKEN unset)."""


class AiServiceStopped(AiServiceError):
    """The `stop` event was set: the request or retry wait was abandoned (not an AI fault)."""

    def __init__(self) -> None:
        super().__init__("중지 요청으로 AI 요청을 멈췄습니다")


_T = TypeVar("_T")


@dataclass(frozen=True)
class EmbedModelInfo:
    model: str
    dim: int
    ai_mode: str


@dataclass(frozen=True)
class AdvisorRun:
    """`AdvisorRunResult` (ai.yaml): every 200 is final — `failed` is a permanent failure."""

    status: str  # completed | skipped | failed
    reason: str | None
    agent_run_id: int | None
    assignment_ids: list[int]
    reviews_updated: int


@dataclass(frozen=True)
class EmbedBatch:
    model: str
    dim: int
    vectors: list[list[float]]
    tokens: int
    requests: int


def batches(
    texts: Sequence[str],
    *,
    size: int = EMBED_BATCH_SIZE,
    max_chars: int = EMBED_BATCH_MAX_CHARS,
) -> list[list[str]]:
    out: list[list[str]] = []
    current: list[str] = []
    chars = 0
    for text in texts:
        if current and (len(current) >= size or chars + len(text) > max_chars):
            out.append(current)
            current, chars = [], 0
        current.append(text)
        chars += len(text)
    if current:
        out.append(current)
    return out


def _retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return min(max(float(raw), 0.0), RETRY_AFTER_CAP_SEC)
    except ValueError:
        return None


def _error_code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    error = body.get("error") if isinstance(body, dict) else None
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, str) else None


class AiClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        max_retries: int = MAX_RETRIES,
        backoff_base_sec: float = BACKOFF_BASE_SEC,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        stop: asyncio.Event | None = None,
        read_timeout_sec: float = READ_TIMEOUT_SEC,
    ) -> None:
        if not token:
            raise AiServiceConfigError("INTERNAL_API_TOKEN이 설정되지 않았습니다")
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"X-Internal-Token": token},
            timeout=httpx.Timeout(read_timeout_sec, connect=CONNECT_TIMEOUT_SEC),
            transport=transport,
        )
        self._max_retries = max_retries
        self._backoff_base_sec = backoff_base_sec
        self._sleep = sleep
        self._stop = stop

    @classmethod
    def from_settings(cls, settings: Settings | None = None, **kwargs: Any) -> Self:
        cfg = settings or get_settings()
        token = cfg.internal_api_token.get_secret_value() if cfg.internal_api_token else ""
        return cls(cfg.ai_service_url, token, **kwargs)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def _until_stopped(self, aw: Awaitable[_T]) -> _T:
        """Await `aw`, but cancel it and raise AiServiceStopped once `stop` is set."""
        if self._stop is None:
            return await aw
        work = asyncio.ensure_future(aw)
        if self._stop.is_set():
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)
            raise AiServiceStopped()
        stopper = asyncio.ensure_future(self._stop.wait())
        try:
            await asyncio.wait({work, stopper}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (work, stopper):
                task.cancel()
            await asyncio.gather(work, stopper, return_exceptions=True)
        if work.done() and not work.cancelled():
            return work.result()  # finished first (or together with stop): keep the result
        raise AiServiceStopped()

    async def _request(
        self, method: str, json: Any = None, *, path: str = EMBED_PATH
    ) -> dict[str, Any]:
        attempt = 0
        while True:
            delay: float | None = None
            try:
                response = await self._until_stopped(self._http.request(method, path, json=json))
            except httpx.TransportError as exc:
                failure = AiServiceError(f"AI 서비스 연결 실패 ({type(exc).__name__})")
            else:
                if response.status_code == 200:
                    try:
                        body = response.json()
                    except ValueError:  # e.g. a proxy's HTML error page with HTTP 200
                        raise AiServiceError(
                            "AI 서비스 응답이 JSON이 아닙니다", status=200
                        ) from None
                    data = body.get("data") if isinstance(body, dict) else None
                    if not isinstance(data, dict):
                        raise AiServiceError("AI 서비스 응답 형식이 올바르지 않습니다", status=200)
                    return data
                code = _error_code(response)
                failure = AiServiceError(
                    f"AI 서비스 오류 HTTP {response.status_code} {code or '-'}",
                    status=response.status_code,
                    code=code,
                )
                if response.status_code not in RETRYABLE_STATUS:
                    raise failure
                delay = _retry_after(response)
            if attempt >= self._max_retries:
                raise failure
            if delay is None:
                delay = self._backoff_base_sec * (2**attempt) + random.uniform(
                    0, BACKOFF_JITTER_SEC * self._backoff_base_sec
                )
            attempt += 1
            logger.warning(
                "AI %s %s failed (%s) — retry %d/%d in %.1fs",
                method,
                path,
                failure,
                attempt,
                self._max_retries,
                delay,
            )
            await self._until_stopped(self._sleep(delay))

    async def embed_model(self) -> EmbedModelInfo:
        data = await self._request("GET")
        model, dim, mode = data.get("model"), data.get("dim"), data.get("ai_mode")
        if not isinstance(model, str) or not model or not isinstance(dim, int):
            raise AiServiceError("AI 서비스 모델 정보 형식이 올바르지 않습니다", status=200)
        return EmbedModelInfo(model=model, dim=dim, ai_mode=str(mode))

    async def embed(self, texts: Sequence[str]) -> EmbedBatch:
        """Embed `texts` in order, split into AI-sized batches. All batches use one model."""
        vectors: list[list[float]] = []
        tokens = 0
        requests = 0
        model: str | None = None
        dim = 0
        for batch in batches(texts):
            data = await self._request("POST", {"texts": batch})
            requests += 1
            got = data.get("embeddings")
            if (
                not isinstance(got, list)
                or len(got) != len(batch)
                or not isinstance(data.get("model"), str)
                or not isinstance(data.get("dim"), int)
                or any(not isinstance(v, list) or len(v) != data["dim"] for v in got)
            ):
                raise AiServiceError("AI 서비스 임베딩 응답 형식이 올바르지 않습니다", status=200)
            if model is not None and (data["model"] != model or data["dim"] != dim):
                raise AiServiceError("임베딩 도중 모델이 바뀌었습니다", status=200)
            model, dim = data["model"], data["dim"]
            vectors.extend(got)
            tokens += int(data.get("tokens") or 0)
        return EmbedBatch(
            model=model or "", dim=dim, vectors=vectors, tokens=tokens, requests=requests
        )

    async def advisor_run(
        self, *, user_id: int, trigger: str, attempt_id: int | None = None
    ) -> AdvisorRun:
        """`POST /ai/v1/internal/advisor/run`. A non-200 raises AiServiceError (`status`)."""
        body: dict[str, Any] = {"user_id": user_id, "trigger": trigger}
        if attempt_id is not None:
            body["attempt_id"] = attempt_id
        data = await self._request("POST", body, path=ADVISOR_RUN_PATH)
        status = data.get("status")
        run_id = data.get("agent_run_id")
        ids = data.get("assignment_ids")
        reviews = data.get("reviews_updated")
        reason = data.get("reason")
        if (
            status not in ADVISOR_STATUSES
            or (run_id is not None and not isinstance(run_id, int))
            or not isinstance(ids, list)
            or any(not isinstance(i, int) for i in ids)
            or not isinstance(reviews, int)
            or (reason is not None and not isinstance(reason, str))
        ):
            raise AiServiceError("AI 서비스 지도교수 응답 형식이 올바르지 않습니다", status=200)
        return AdvisorRun(
            status=str(status),
            reason=reason,
            agent_run_id=run_id,
            assignment_ids=list(ids),
            reviews_updated=reviews,
        )
