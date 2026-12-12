"""GMS / OpenAI-compatible 5-item connection check and CLI (``python -m app.check``)."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.config import LLMMode, Settings, get_settings
from app.errors import ProxyError
from app.llm import (
    EmbeddingDimensionError,
    LLMClient,
    StreamChunk,
    build_llm_client,
    close_shared_clients,
)

CHECK_ITEM_TIMEOUT_SEC: float = 20.0
# Whole llm-check (4 upstream items) bound: below Django AI_PROXY_TIMEOUT_SEC (L5).
CHECK_TOTAL_TIMEOUT_SEC: float = 45.0
# GMS chat models are reasoning models: a tiny cap (e.g. 16) can be spent entirely on hidden
# reasoning (finish_reason=length, empty content), so chat/streaming checks use 256.
CHECK_CHAT_MAX_TOKENS: int = 256
CHECK_PROMPT: str = "Reply with OK."
SKIPPED_NO_CONFIG_DETAIL: str = "설정이 없어 건너뜀 (skipped)"
MOCK_CONFIG_DETAIL: str = "목업 모드(LLM_MODE=mock): GMS 설정 점검 생략 (skipped)"

CheckName = Literal["config", "connection", "chat", "streaming", "embedding"]


class CheckItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CheckName
    ok: bool
    latency_ms: int | None = Field(default=None, ge=0)
    detail: str
    skipped: bool = False
    expected_dimensions: int | None = Field(default=None, ge=1)
    actual_dimensions: int | None = Field(default=None, ge=1)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    # details.reason code on failure (auth, model_not_found, unsupported_parameter, timeout,
    # upstream_error, config_missing, dimension_mismatch); never upstream message text.
    reason: str | None = None


class LlmCheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    ai_mode: LLMMode
    checked_at: datetime
    checks: list[CheckItem]


def _elapsed_ms(start: float) -> int:
    return max(0, round((time.perf_counter() - start) * 1000))


def _reason_of(exc: ProxyError) -> str | None:
    reason = exc.details.get("reason")
    return reason if isinstance(reason, str) else None


def _failure_detail(exc: ProxyError) -> str:
    """Our own message + reason code only (no upstream message, URL or model name)."""
    reason = _reason_of(exc)
    return f"{exc.message} (reason={reason})" if reason else exc.message


def _reasoning_suffix(reasoning_tokens: int | None) -> str:
    return f", reasoning_tokens={reasoning_tokens}" if reasoning_tokens else ""


def _check_config(cfg: Settings) -> CheckItem:
    if cfg.llm_mode == "mock":
        return CheckItem(
            name="config",
            ok=True,
            latency_ms=0,
            detail=MOCK_CONFIG_DETAIL,
            skipped=True,
        )

    missing = cfg.missing_live_config()
    if missing:
        status_parts = [
            f"{name}={'없음' if name in missing else '있음'}"
            for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "EMBED_MODEL")
        ]
        return CheckItem(
            name="config",
            ok=False,
            latency_ms=0,
            detail=f"필수 설정 누락 ({', '.join(status_parts)})",
        )
    return CheckItem(
        name="config",
        ok=True,
        latency_ms=0,
        detail="LLM_BASE_URL=있음, LLM_API_KEY=있음, LLM_MODEL=있음, EMBED_MODEL=있음",
    )


async def _check_connection(client: LLMClient, timeout_sec: float) -> CheckItem:
    start = time.perf_counter()
    try:
        latency_ms = await asyncio.wait_for(client.ping(), timeout=timeout_sec)
    except TimeoutError:
        return CheckItem(
            name="connection",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=f"연결 점검 시간 초과 ({timeout_sec:g}초)",
        )
    except ProxyError as exc:
        return CheckItem(
            name="connection",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=_failure_detail(exc),
            reason=_reason_of(exc),
        )
    except Exception as exc:
        return CheckItem(
            name="connection",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=f"연결 점검 실패 ({type(exc).__name__})",
        )

    method = getattr(client, "last_ping_method", None)
    if method == "models":
        detail = "모델 목록 엔드포인트(/models) 응답 정상"
    elif method == "chat":
        detail = "모델 목록 미지원 → 최소 채팅으로 확인"
    elif method == "mock":
        detail = "목업 클라이언트 연결 응답 정상 (mock)"
    else:
        detail = "모델 엔드포인트 응답 정상"
    return CheckItem(name="connection", ok=True, latency_ms=max(0, int(latency_ms)), detail=detail)


async def _check_chat(client: LLMClient, timeout_sec: float) -> CheckItem:
    start = time.perf_counter()
    try:
        result = await asyncio.wait_for(
            client.chat(
                [{"role": "user", "content": CHECK_PROMPT}],
                max_tokens=CHECK_CHAT_MAX_TOKENS,
            ),
            timeout=timeout_sec,
        )
    except TimeoutError:
        return CheckItem(
            name="chat",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=f"채팅 점검 시간 초과 ({timeout_sec:g}초)",
        )
    except ProxyError as exc:
        return CheckItem(
            name="chat",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=_failure_detail(exc),
            reason=_reason_of(exc),
        )
    except Exception as exc:
        return CheckItem(
            name="chat",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=f"채팅 점검 실패 ({type(exc).__name__})",
        )

    elapsed = _elapsed_ms(start)
    reasoning_tokens = result.reasoning_tokens or None
    if not result.content.strip():
        return CheckItem(
            name="chat",
            ok=False,
            latency_ms=elapsed,
            detail=(
                f"단건 채팅 응답 content가 비어 있습니다 (max_tokens={CHECK_CHAT_MAX_TOKENS}"
                f"{_reasoning_suffix(reasoning_tokens)})"
            ),
            reasoning_tokens=reasoning_tokens,
        )
    suffix = " (mock)" if client.mode == "mock" else ""
    return CheckItem(
        name="chat",
        ok=True,
        latency_ms=elapsed,
        detail=f"단건 채팅 응답 성공{_reasoning_suffix(reasoning_tokens)}{suffix}",
        reasoning_tokens=reasoning_tokens,
    )


async def _check_streaming(client: LLMClient, timeout_sec: float) -> CheckItem:
    start = time.perf_counter()
    ttft_ms: int | None = None
    total_ms: int | None = None
    content_deltas = 0
    reasoning_tokens: int | None = None
    stream: AsyncIterator[StreamChunk] | None = None
    try:
        async with asyncio.timeout(timeout_sec):
            stream = client.stream_chat(
                [{"role": "user", "content": CHECK_PROMPT}],
                max_tokens=CHECK_CHAT_MAX_TOKENS,
            )
            # Consume to the end so reasoning_tokens from the final usage chunk is reported.
            async for chunk in stream:
                if chunk.text:
                    content_deltas += 1
                    if ttft_ms is None:
                        ttft_ms = _elapsed_ms(start)
                if chunk.done:
                    total_ms = _elapsed_ms(start)
                    reasoning_tokens = chunk.reasoning_tokens or None
    except TimeoutError:
        return CheckItem(
            name="streaming",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=f"스트리밍 점검 시간 초과 ({timeout_sec:g}초)",
        )
    except ProxyError as exc:
        return CheckItem(
            name="streaming",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=_failure_detail(exc),
            reason=_reason_of(exc),
        )
    except Exception as exc:
        return CheckItem(
            name="streaming",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=f"스트리밍 점검 실패 ({type(exc).__name__})",
        )
    finally:
        if stream is not None:
            aclose = getattr(stream, "aclose", None)
            if callable(aclose):
                await aclose()

    if ttft_ms is None or content_deltas < 1:
        return CheckItem(
            name="streaming",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=(
                "스트리밍 응답에서 내용 토큰을 수신하지 못했습니다 "
                f"(max_tokens={CHECK_CHAT_MAX_TOKENS}{_reasoning_suffix(reasoning_tokens)})"
            ),
            reasoning_tokens=reasoning_tokens,
        )
    suffix = " (mock)" if client.mode == "mock" else ""
    total = f", 전체 {total_ms}ms" if total_ms is not None else ""
    return CheckItem(
        name="streaming",
        ok=True,
        latency_ms=ttft_ms,
        detail=(
            f"첫 토큰 수신 성공 (TTFT {ttft_ms}ms{total}, delta {content_deltas}개"
            f"{_reasoning_suffix(reasoning_tokens)}){suffix}"
        ),
        reasoning_tokens=reasoning_tokens,
    )


async def _check_embedding(
    client: LLMClient,
    expected_dim: int,
    timeout_sec: float,
) -> CheckItem:
    start = time.perf_counter()
    try:
        result = await asyncio.wait_for(
            client.embed(["GMS embedding connection check"], purpose="content"),
            timeout=timeout_sec,
        )
    except EmbeddingDimensionError as exc:
        return CheckItem(
            name="embedding",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=exc.message,
            expected_dimensions=expected_dim,
            actual_dimensions=exc.actual_dimensions if exc.actual_dimensions >= 1 else None,
            reason="dimension_mismatch",
        )
    except TimeoutError:
        return CheckItem(
            name="embedding",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=f"임베딩 점검 시간 초과 ({timeout_sec:g}초)",
            expected_dimensions=expected_dim,
        )
    except ProxyError as exc:
        return CheckItem(
            name="embedding",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=_failure_detail(exc),
            reason=_reason_of(exc),
            expected_dimensions=expected_dim,
        )
    except Exception as exc:
        return CheckItem(
            name="embedding",
            ok=False,
            latency_ms=_elapsed_ms(start),
            detail=f"임베딩 점검 실패 ({type(exc).__name__})",
            expected_dimensions=expected_dim,
        )

    elapsed = _elapsed_ms(start)
    if not result.vectors:
        return CheckItem(
            name="embedding",
            ok=False,
            latency_ms=elapsed,
            detail="임베딩 응답 벡터가 비어 있습니다",
            expected_dimensions=expected_dim,
        )

    actual_dim = len(result.vectors[0])
    if actual_dim != expected_dim:
        return CheckItem(
            name="embedding",
            ok=False,
            latency_ms=elapsed,
            detail=f"임베딩 차원 불일치 (기대 {expected_dim}, 실제 {actual_dim})",
            expected_dimensions=expected_dim,
            actual_dimensions=actual_dim if actual_dim >= 1 else None,
        )

    suffix = " (mock)" if client.mode == "mock" else ""
    return CheckItem(
        name="embedding",
        ok=True,
        latency_ms=elapsed,
        detail=f"임베딩 벡터 차원 {expected_dim} 확인 완료{suffix}",
        expected_dimensions=expected_dim,
        actual_dimensions=actual_dim,
    )


async def run_llm_check(
    settings: Settings | None = None,
    client: LLMClient | None = None,
    *,
    timeout_sec: float = CHECK_ITEM_TIMEOUT_SEC,
    total_timeout_sec: float = CHECK_TOTAL_TIMEOUT_SEC,
) -> LlmCheckResult:
    """Run all 5 GMS/LLM checks without ever printing secret values or base URLs."""
    cfg = settings if settings is not None else get_settings()
    checked_at = datetime.now(UTC)
    config_item = _check_config(cfg)

    if cfg.llm_mode == "live" and not config_item.ok:
        return LlmCheckResult(
            ok=False,
            ai_mode=cfg.llm_mode,
            checked_at=checked_at,
            checks=[
                config_item,
                CheckItem(
                    name="connection",
                    ok=False,
                    latency_ms=None,
                    detail=SKIPPED_NO_CONFIG_DETAIL,
                    skipped=True,
                ),
                CheckItem(
                    name="chat",
                    ok=False,
                    latency_ms=None,
                    detail=SKIPPED_NO_CONFIG_DETAIL,
                    skipped=True,
                ),
                CheckItem(
                    name="streaming",
                    ok=False,
                    latency_ms=None,
                    detail=SKIPPED_NO_CONFIG_DETAIL,
                    skipped=True,
                ),
                CheckItem(
                    name="embedding",
                    ok=False,
                    latency_ms=None,
                    detail=SKIPPED_NO_CONFIG_DETAIL,
                    skipped=True,
                    expected_dimensions=cfg.embed_dim,
                ),
            ],
        )

    created_client = client is None
    active_client = build_llm_client(cfg) if client is None else client
    loop = asyncio.get_running_loop()
    deadline = loop.time() + total_timeout_sec

    def item_timeout() -> float:
        # Each item gets at most timeout_sec and never past the overall deadline.
        return max(0.0, min(timeout_sec, deadline - loop.time()))

    try:
        connection_item = await _check_connection(active_client, item_timeout())
        chat_item = await _check_chat(active_client, item_timeout())
        streaming_item = await _check_streaming(active_client, item_timeout())
        embedding_item = await _check_embedding(active_client, cfg.embed_dim, item_timeout())
    finally:
        if created_client:
            await active_client.aclose()

    checks = [config_item, connection_item, chat_item, streaming_item, embedding_item]
    return LlmCheckResult(
        ok=all(item.ok for item in checks),
        ai_mode=cfg.llm_mode,
        checked_at=checked_at,
        checks=checks,
    )


def format_check_table(result: LlmCheckResult) -> str:
    overall = "PASS" if result.ok else "FAIL"
    checked = result.checked_at.isoformat().replace("+00:00", "Z")
    lines = [
        f"AI 모드: {result.ai_mode} | 전체 결과: {overall} | 점검 시각: {checked}",
        "",
        f"{'항목':<12} {'상태':<6} {'지연(ms)':>8}  설명",
        f"{'-' * 12} {'-' * 6} {'-' * 8}  {'-' * 44}",
    ]
    for item in result.checks:
        status = "PASS" if item.ok else "FAIL"
        lat = "-" if item.latency_ms is None else str(item.latency_ms)
        lines.append(f"{item.name:<12} {status:<6} {lat:>8}  {item.detail}")
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.check",
        description="GMS / OpenAI 호환 LLM 연결 5항목을 점검합니다(비밀값·URL 미출력).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="점검 결과를 JSON 형식으로 출력합니다.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    async def _run() -> LlmCheckResult:
        try:
            return await run_llm_check()
        finally:
            await close_shared_clients()

    result = asyncio.run(_run())
    if args.as_json:
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))
    else:
        print(format_check_table(result))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
