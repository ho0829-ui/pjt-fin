"""GMS / OpenAI-compatible LLM connection check and CLI (``python -m app.llm.check``).

Matches ``docs/spec/06-ai.md`` §0 and ``docs/openapi/ai.yaml`` ``LlmCheckResult``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.llm.client import (
    DEFAULT_EMBED_DIM,
    LLMClient,
    LLMEmbeddingDimensionError,
    LLMMode,
    StreamChunk,
    get_llm_client,
    get_missing_live_config,
)
from campus_common.config import Settings, get_settings
from campus_common.errors import AppError
from campus_common.time import utc_now

CHECK_ITEM_TIMEOUT_SEC: float = 20.0
SKIPPED_NO_CONFIG_DETAIL: str = "설정이 없어 건너뜀"
MOCK_CONFIG_DETAIL: str = "목업 모드(LLM_MODE=mock): GMS 설정은 점검하지 않음"
LIVE_CONFIG_OK_DETAIL: str = "LLM_BASE_URL, LLM_API_KEY, LLM_MODEL, EMBED_MODEL 설정 확인 완료"


class LlmCheckItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    detail: str
    latency_ms: int | None = Field(default=None, ge=0)


class LlmEmbeddingCheckItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    detail: str
    latency_ms: int | None = Field(default=None, ge=0)
    actual_dimensions: int | None = Field(default=None, ge=1)
    expected_dimensions: Literal[1536] = DEFAULT_EMBED_DIM


class LlmChecks(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config: LlmCheckItem
    connection: LlmCheckItem
    chat: LlmCheckItem
    streaming: LlmCheckItem
    embedding: LlmEmbeddingCheckItem


class LlmCheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    llm_mode: LLMMode
    checked_at: datetime
    checks: LlmChecks


class LlmCheckResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: LlmCheckResult


def _elapsed_ms(start: float) -> int:
    return max(0, round((time.perf_counter() - start) * 1000))


def _check_config(settings: Settings) -> LlmCheckItem:
    if settings.llm_mode == "mock":
        return LlmCheckItem(ok=True, detail=MOCK_CONFIG_DETAIL, latency_ms=0)

    missing = get_missing_live_config(settings)
    if missing:
        return LlmCheckItem(
            ok=False,
            detail=f"필수 환경 변수 누락: {', '.join(missing)}",
            latency_ms=0,
        )
    return LlmCheckItem(ok=True, detail=LIVE_CONFIG_OK_DETAIL, latency_ms=0)


async def _check_connection(client: LLMClient, timeout_sec: float) -> LlmCheckItem:
    start = time.perf_counter()
    try:
        latency_ms = await asyncio.wait_for(client.ping(), timeout=timeout_sec)
    except TimeoutError:
        return LlmCheckItem(
            ok=False,
            detail=f"연결 점검 시간 초과 ({timeout_sec:g}초)",
            latency_ms=_elapsed_ms(start),
        )
    except AppError as exc:
        return LlmCheckItem(ok=False, detail=exc.message, latency_ms=_elapsed_ms(start))
    except Exception as exc:
        return LlmCheckItem(
            ok=False,
            detail=f"연결 점검 실패 ({type(exc).__name__})",
            latency_ms=_elapsed_ms(start),
        )

    method = getattr(client, "last_ping_method", None)
    if method == "models":
        detail = "모델 목록 엔드포인트(/models) 응답 정상"
    elif method == "chat":
        detail = "최소 채팅 요청 응답 정상 (/models 미지원 폴백)"
    elif method == "mock":
        detail = "목업 클라이언트 연결 응답 정상"
    else:
        detail = "모델 엔드포인트 응답 정상"
    return LlmCheckItem(ok=True, detail=detail, latency_ms=max(0, int(latency_ms)))


async def _check_chat(client: LLMClient, timeout_sec: float) -> LlmCheckItem:
    start = time.perf_counter()
    try:
        result = await asyncio.wait_for(
            client.chat([{"role": "user", "content": "Reply with OK."}]),
            timeout=timeout_sec,
        )
    except TimeoutError:
        return LlmCheckItem(
            ok=False,
            detail=f"채팅 점검 시간 초과 ({timeout_sec:g}초)",
            latency_ms=_elapsed_ms(start),
        )
    except AppError as exc:
        return LlmCheckItem(ok=False, detail=exc.message, latency_ms=_elapsed_ms(start))
    except Exception as exc:
        return LlmCheckItem(
            ok=False,
            detail=f"채팅 점검 실패 ({type(exc).__name__})",
            latency_ms=_elapsed_ms(start),
        )

    elapsed = _elapsed_ms(start)
    if not result.text.strip():
        return LlmCheckItem(
            ok=False,
            detail="단건 채팅 응답이 비어 있습니다",
            latency_ms=elapsed,
        )
    return LlmCheckItem(ok=True, detail="단건 채팅 응답 성공", latency_ms=elapsed)


async def _check_streaming(client: LLMClient, timeout_sec: float) -> LlmCheckItem:
    start = time.perf_counter()
    ttft_ms: int | None = None
    stream: AsyncIterator[StreamChunk] | None = None
    try:
        async with asyncio.timeout(timeout_sec):
            stream = client.stream_chat(
                [{"role": "user", "content": "Reply with OK."}],
            )
            async for chunk in stream:
                if chunk.text:
                    ttft_ms = _elapsed_ms(start)
                    break
    except TimeoutError:
        return LlmCheckItem(
            ok=False,
            detail=f"스트리밍 점검 시간 초과 ({timeout_sec:g}초)",
            latency_ms=_elapsed_ms(start),
        )
    except AppError as exc:
        return LlmCheckItem(ok=False, detail=exc.message, latency_ms=_elapsed_ms(start))
    except Exception as exc:
        return LlmCheckItem(
            ok=False,
            detail=f"스트리밍 점검 실패 ({type(exc).__name__})",
            latency_ms=_elapsed_ms(start),
        )
    finally:
        if stream is not None:
            aclose = getattr(stream, "aclose", None)
            if callable(aclose):
                await aclose()

    if ttft_ms is None:
        return LlmCheckItem(
            ok=False,
            detail="스트리밍 응답에서 토큰을 수신하지 못했습니다",
            latency_ms=_elapsed_ms(start),
        )
    return LlmCheckItem(
        ok=True,
        detail=f"첫 토큰 수신 성공 (TTFT {ttft_ms}ms)",
        latency_ms=ttft_ms,
    )


async def _check_embedding(client: LLMClient, timeout_sec: float) -> LlmEmbeddingCheckItem:
    start = time.perf_counter()
    try:
        result = await asyncio.wait_for(
            client.embed(["GMS embedding connection check"]),
            timeout=timeout_sec,
        )
    except LLMEmbeddingDimensionError as exc:
        return LlmEmbeddingCheckItem(
            ok=False,
            detail=exc.message,
            latency_ms=_elapsed_ms(start),
            actual_dimensions=exc.actual_dimensions if exc.actual_dimensions >= 1 else None,
            expected_dimensions=DEFAULT_EMBED_DIM,
        )
    except TimeoutError:
        return LlmEmbeddingCheckItem(
            ok=False,
            detail=f"임베딩 점검 시간 초과 ({timeout_sec:g}초)",
            latency_ms=_elapsed_ms(start),
            actual_dimensions=None,
            expected_dimensions=DEFAULT_EMBED_DIM,
        )
    except AppError as exc:
        return LlmEmbeddingCheckItem(
            ok=False,
            detail=exc.message,
            latency_ms=_elapsed_ms(start),
            actual_dimensions=None,
            expected_dimensions=DEFAULT_EMBED_DIM,
        )
    except Exception as exc:
        return LlmEmbeddingCheckItem(
            ok=False,
            detail=f"임베딩 점검 실패 ({type(exc).__name__})",
            latency_ms=_elapsed_ms(start),
            actual_dimensions=None,
            expected_dimensions=DEFAULT_EMBED_DIM,
        )

    elapsed = _elapsed_ms(start)
    if not result.vectors:
        return LlmEmbeddingCheckItem(
            ok=False,
            detail="임베딩 응답 벡터가 비어 있습니다",
            latency_ms=elapsed,
            actual_dimensions=None,
            expected_dimensions=DEFAULT_EMBED_DIM,
        )

    actual_dim = len(result.vectors[0])
    if actual_dim != DEFAULT_EMBED_DIM:
        return LlmEmbeddingCheckItem(
            ok=False,
            detail=(
                f"임베딩 차원이 {actual_dim}(기대값 {DEFAULT_EMBED_DIM})로 일치하지 않습니다. "
                f"{DEFAULT_EMBED_DIM}차원 임베딩 모델로 교체하거나 halfvec 마이그레이션을 "
                "검토해 주세요."
            ),
            latency_ms=elapsed,
            actual_dimensions=actual_dim if actual_dim >= 1 else None,
            expected_dimensions=DEFAULT_EMBED_DIM,
        )

    return LlmEmbeddingCheckItem(
        ok=True,
        detail=f"임베딩 벡터 차원 {DEFAULT_EMBED_DIM} 확인 완료",
        latency_ms=elapsed,
        actual_dimensions=actual_dim,
        expected_dimensions=DEFAULT_EMBED_DIM,
    )


async def run_llm_check(
    settings: Settings | None = None,
    client: LLMClient | None = None,
    *,
    timeout_sec: float = CHECK_ITEM_TIMEOUT_SEC,
) -> LlmCheckResult:
    """Run all 5 GMS/LLM checks (config, connection, chat, streaming, embedding)."""
    cfg = settings if settings is not None else get_settings()
    checked_at = utc_now()
    config_item = _check_config(cfg)

    if cfg.llm_mode == "live" and not config_item.ok:
        skipped = LlmCheckItem(ok=False, detail=SKIPPED_NO_CONFIG_DETAIL, latency_ms=None)
        skipped_embed = LlmEmbeddingCheckItem(
            ok=False,
            detail=SKIPPED_NO_CONFIG_DETAIL,
            latency_ms=None,
            actual_dimensions=None,
            expected_dimensions=DEFAULT_EMBED_DIM,
        )
        return LlmCheckResult(
            ok=False,
            llm_mode=cfg.llm_mode,
            checked_at=checked_at,
            checks=LlmChecks(
                config=config_item,
                connection=skipped.model_copy(),
                chat=skipped.model_copy(),
                streaming=skipped.model_copy(),
                embedding=skipped_embed,
            ),
        )

    created_client = client is None
    active_client = get_llm_client(cfg) if client is None else client
    try:
        connection_item = await _check_connection(active_client, timeout_sec)
        chat_item = await _check_chat(active_client, timeout_sec)
        streaming_item = await _check_streaming(active_client, timeout_sec)
        embedding_item = await _check_embedding(active_client, timeout_sec)
    finally:
        if created_client:
            await active_client.aclose()

    checks = LlmChecks(
        config=config_item,
        connection=connection_item,
        chat=chat_item,
        streaming=streaming_item,
        embedding=embedding_item,
    )
    overall_ok = all(
        item.ok
        for item in (
            checks.config,
            checks.connection,
            checks.chat,
            checks.streaming,
            checks.embedding,
        )
    )
    return LlmCheckResult(
        ok=overall_ok,
        llm_mode=cfg.llm_mode,
        checked_at=checked_at,
        checks=checks,
    )


def format_check_table(result: LlmCheckResult) -> str:
    """Format an :class:`LlmCheckResult` as a human-readable CLI table."""
    overall_label = "PASS" if result.ok else "FAIL"
    checked_str = result.checked_at.isoformat().replace("+00:00", "Z")
    lines = [
        f"LLM 모드: {result.llm_mode} | 전체 결과: {overall_label} | 점검 시각: {checked_str}",
        "",
        f"{'항목':<12} {'상태':<6} {'지연(ms)':>8}  설명",
        f"{'-' * 12} {'-' * 6} {'-' * 8}  {'-' * 40}",
    ]
    rows: list[tuple[str, LlmCheckItem | LlmEmbeddingCheckItem]] = [
        ("config", result.checks.config),
        ("connection", result.checks.connection),
        ("chat", result.checks.chat),
        ("streaming", result.checks.streaming),
        ("embedding", result.checks.embedding),
    ]
    for name, item in rows:
        status = "PASS" if item.ok else "FAIL"
        latency = "-" if item.latency_ms is None else str(item.latency_ms)
        lines.append(f"{name:<12} {status:<6} {latency:>8}  {item.detail}")
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.llm.check",
        description="GMS / OpenAI 호환 LLM 연결 상태를 점검합니다.",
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
    result = asyncio.run(run_llm_check())
    if args.as_json:
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))
    else:
        print(format_check_table(result))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
