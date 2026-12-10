"""Seed data, users, tokens and SSE parsing for the F-TA-3 tests."""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.client import (
    ChatMessage,
    EmbedResult,
    MockLLMClient,
    StreamChunk,
    _deterministic_unit_vector,
)
from app.routers import ta as ta_router
from campus_common.db import get_session_factory
from campus_common.models.ai import RagChunk
from campus_common.models.auth import User
from campus_common.models.campus import Building, Experiment, ExperimentType
from campus_common.models.quizzes import Question

# Generated per run: no secret-looking literal in the repo (gitleaks).
TEST_JWT_SECRET = secrets.token_urlsafe(32)
CHAT = "/ai/v1/ta/chat"
USAGE = "/ai/v1/me/usage"

CPU_CONFIG: dict[str, Any] = {
    "algorithm": "FCFS",
    "quantum": 2,
    "context_switch": 0,
    "processes": [
        {"id": "P1", "arrival": 0, "burst": 14},
        {"id": "P2", "arrival": 1, "burst": 3},
    ],
}
Q1_HINTS = [
    "비선점 SJF는 P1을 언제 멈출 수 있을까요?",
    "비선점 스케줄러는 실행 중인 작업을 빼앗지 않아요.",
    "정답은 RR. SJF 9.75, RR 4.0.",
]
Q1_EXPLANATION = "P1이 먼저 도착해 비선점 SJF는 끝까지 실행한다."
Q2_HINTS = [
    "길이가 같은 작업 네 개라면 어떨까요?",
    "퀀텀이 짧으면 모두가 조금씩 번갈아 실행돼요.",
    "정답은 X. 같은 길이 작업에 짧은 퀀텀은 모두를 늦게 끝낸다.",
]

# (experiment slug, heading, content)
CHUNKS: list[tuple[str, str, str]] = [
    (
        "cpu-scheduling",
        "개념 소개",
        "CPU 스케줄링은 준비 큐의 프로세스 중 다음에 CPU를 쓸 프로세스를 고르는 일이다.",
    ),
    (
        "cpu-scheduling",
        "관찰 포인트",
        "RR과 SJF의 평균 대기 시간을 비교한다. 비선점 SJF는 실행 중인 작업을 멈추지 않는다.",
    ),
    (
        "round-robin",
        "퀀텀과 문맥 교환",
        "RR에서 퀀텀이 짧으면 문맥 교환이 잦아져 RR이 SJF보다 느려질 수 있다.",
    ),
    (
        "tcp-handshake",
        "3-way 핸드셰이크",
        "TCP 연결은 SYN, SYN-ACK, ACK 세 단계로 시작한다. RR과 SJF처럼 순서가 중요하다.",
    ),
    (
        "old-draft",
        "낡은 초안",
        "RR과 SJF의 평균 대기 시간을 비교하는 예전 초안이다.",
    ),
]


@dataclass
class Seeded:
    buildings: dict[str, int]
    experiments: dict[str, int]
    chunks: dict[tuple[str, str], int]


@dataclass
class TaEnv:
    client: httpx.AsyncClient
    day: date
    seeded: Seeded
    guest_tokens: list[str] = field(default_factory=list)


def chunk_vector(slug: str, heading: str, content: str) -> list[float]:
    return _deterministic_unit_vector(f"{slug} — {heading}\n\n{content}")


async def seed_content(session: AsyncSession) -> Seeded:
    await session.execute(
        insert(ExperimentType),
        [
            {"key": "cpu_scheduler", "name": "CPU 스케줄링", "config_schema": {}},
            {"key": "url_journey", "name": "URL 여행", "config_schema": {}},
        ],
    )
    buildings: dict[str, int] = {}
    for order, (slug, name) in enumerate([("os", "운영체제"), ("network", "네트워크")]):
        buildings[slug] = (
            await session.execute(
                insert(Building)
                .values(
                    slug=slug,
                    kind="lab",
                    name=name,
                    status="open",
                    map_slot=f"slot-{slug}",
                    color="#336699",
                    sort_order=order,
                )
                .returning(Building.id)
            )
        ).scalar_one()

    experiments: dict[str, int] = {}
    specs = [
        ("cpu-scheduling", "os", "cpu_scheduler", "CPU 스케줄링 실험실", "published", CPU_CONFIG),
        ("round-robin", "os", "cpu_scheduler", "라운드 로빈 실험", "published", CPU_CONFIG),
        ("tcp-handshake", "network", "url_journey", "TCP 핸드셰이크", "published", {}),
        ("old-draft", "os", "cpu_scheduler", "내려간 실험", "draft", CPU_CONFIG),
    ]
    for slug, building, type_key, title, status, config in specs:
        experiments[slug] = (
            await session.execute(
                insert(Experiment)
                .values(
                    slug=slug,
                    building_id=buildings[building],
                    type_key=type_key,
                    title=title,
                    config=config,
                    difficulty=2,
                    content_path=f"content/{building}/{slug}.md",
                    content_hash=hashlib.sha256(slug.encode()).hexdigest(),
                    status=status,
                )
                .returning(Experiment.id)
            )
        ).scalar_one()

    await session.execute(
        insert(Question),
        [
            {
                "experiment_id": experiments["cpu-scheduling"],
                "key": "q1",
                "kind": "predict",
                "body": "RR(퀀텀 2)과 SJF(비선점) 중 평균 대기 시간이 더 짧은 것은?",
                "choices": ["RR", "SJF", "같다"],
                "answer": "RR",
                "hints": Q1_HINTS,
                "explanation": Q1_EXPLANATION,
                "source": "content",
                "verified": True,
            },
            {
                "experiment_id": experiments["cpu-scheduling"],
                "key": "q2",
                "kind": "ox",
                "body": "퀀텀을 줄이면 평균 대기 시간이 항상 줄어든다.",
                "choices": None,
                "answer": False,
                "hints": Q2_HINTS,
                "explanation": "같은 길이 작업에는 짧은 퀀텀이 불리하다.",
                "source": "content",
                "verified": True,
            },
        ],
    )

    chunks: dict[tuple[str, str], int] = {}
    for slug, heading, content in CHUNKS:
        chunks[(slug, heading)] = await insert_chunk(
            session,
            experiment_id=experiments[slug],
            heading=heading,
            content=content,
            vector=chunk_vector(slug, heading, content),
        )
    return Seeded(buildings=buildings, experiments=experiments, chunks=chunks)


async def insert_chunk(
    session: AsyncSession,
    *,
    experiment_id: int,
    heading: str,
    content: str,
    vector: list[float],
    embed_model: str = "mock",
) -> int:
    return (
        await session.execute(
            insert(RagChunk)
            .values(
                experiment_id=experiment_id,
                heading=heading,
                content=content,
                embedding=vector,
                embed_model=embed_model,
                content_hash=hashlib.sha256(
                    f"{heading}{content}{embed_model}".encode()
                ).hexdigest(),
            )
            .returning(RagChunk.id)
        )
    ).scalar_one()


def access_token(user_id: int, *, ttl: timedelta = timedelta(minutes=15)) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + ttl, "type": "access"},
        TEST_JWT_SECRET,
        algorithm="HS256",
    )


async def create_user(*, verified: bool = True, nickname: str = "연구원") -> tuple[int, str]:
    async with get_session_factory()() as session:
        user_id = (
            await session.execute(
                insert(User)
                .values(
                    email=None,
                    nickname=nickname,
                    email_verified_at=datetime.now(UTC) if verified else None,
                )
                .returning(User.id)
            )
        ).scalar_one()
        await session.commit()
    return user_id, access_token(user_id)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def parse_sse(body: str) -> list[tuple[str, Any]]:
    events: list[tuple[str, Any]] = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        name = None
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event: "):
                name = line[len("event: ") :]
            elif line.startswith("data: "):
                data_lines.append(line[len("data: ") :])
        assert name is not None, block
        events.append((name, json.loads("\n".join(data_lines))))
    return events


def answer_text(events: list[tuple[str, Any]]) -> str:
    return "".join(data["text"] for name, data in events if name == "token")


async def fetch_all(sql: str, **params: Any) -> list[Any]:
    async with get_session_factory()() as session:
        return list((await session.execute(text(sql), params)).all())


async def execute_sql(sql: str, **params: Any) -> None:
    async with get_session_factory()() as session:
        await session.execute(text(sql), params)
        await session.commit()


async def scalar(stmt: Any) -> Any:
    async with get_session_factory()() as session:
        return (await session.execute(stmt)).scalar()


# --- LLM client stubs ---------------------------------------------------------------------


class StubClient(MockLLMClient):
    """Mock client with knobs: records prompts, scripted answer pieces, embed hooks, close."""

    def __init__(
        self,
        *,
        pieces: Sequence[str] | None = None,
        reported_tokens_in: int = 0,
        embed_error: BaseException | None = None,
        on_embed: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        super().__init__(ok_chunk_delay_sec=0)
        self.pieces = None if pieces is None else list(pieces)
        self.reported_tokens_in = reported_tokens_in
        self.embed_error = embed_error
        self.on_embed = on_embed
        self.calls: list[list[ChatMessage]] = []
        self.embeds = 0
        self.closed = False
        self.stream_closed = False

    def stream_chat(  # type: ignore[override]
        self, messages: Sequence[ChatMessage], **kwargs: Any
    ) -> AsyncIterator[StreamChunk]:
        self.calls.append(list(messages))
        if self.pieces is None:
            return super().stream_chat(messages, **kwargs)
        return self._scripted()

    async def _scripted(self) -> AsyncIterator[StreamChunk]:
        try:
            for piece in self.pieces or []:
                yield StreamChunk(text=piece)
            yield StreamChunk(text="", done=True, tokens_in=self.reported_tokens_in, tokens_out=0)
        finally:
            self.stream_closed = True

    async def embed(self, texts: Sequence[str]) -> EmbedResult:
        self.embeds += 1
        if self.on_embed is not None:
            await self.on_embed()
        if self.embed_error is not None:
            raise self.embed_error
        return await super().embed(texts)

    async def aclose(self) -> None:
        self.closed = True


def use_client(monkeypatch: pytest.MonkeyPatch, client: MockLLMClient) -> None:
    monkeypatch.setattr(ta_router, "get_llm_client", lambda settings=None: client)


def asgi_http_scope(method: str, path: str, token: str) -> dict[str, Any]:
    """A raw ASGI scope (spec 2.3: the app must watch ``http.disconnect`` itself)."""
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [
            (b"host", b"ai.test"),
            (b"content-type", b"application/json"),
            (b"authorization", f"Bearer {token}".encode()),
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("ai.test", 80),
    }
