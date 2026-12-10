"""In-process stand-in for the AI Service embed API (counts calls, can fail or stall)."""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable, Sequence

from app.ai_client import EmbedBatch, EmbedModelInfo


def one_hot(text: str, dim: int = 1536) -> list[float]:
    vector = [0.0] * dim
    vector[int(hashlib.sha256(text.encode()).hexdigest(), 16) % dim] = 1.0
    return vector


class FakeEmbedder:
    def __init__(self, model: str = "mock", dim: int = 1536) -> None:
        self.model = model
        self.dim = dim
        self.info_calls = 0
        self.calls: list[list[str]] = []
        self.fail: Exception | None = None
        self.fail_after: int | None = None  # succeed this many embed calls, then fail
        self.before_return: Callable[[], Awaitable[None]] | None = None
        self.delay = 0.0

    @property
    def texts(self) -> int:
        return sum(len(c) for c in self.calls)

    async def embed_model(self) -> EmbedModelInfo:
        self.info_calls += 1
        if self.fail is not None and self.fail_after is None:
            raise self.fail
        return EmbedModelInfo(model=self.model, dim=self.dim, ai_mode="mock")

    async def embed(self, texts: Sequence[str]) -> EmbedBatch:
        if self.fail is not None and (
            self.fail_after is None or len(self.calls) >= self.fail_after
        ):
            raise self.fail
        if self.delay:
            await asyncio.sleep(self.delay)
        self.calls.append(list(texts))
        if self.before_return is not None:
            await self.before_return()
        return EmbedBatch(
            model=self.model,
            dim=self.dim,
            vectors=[one_hot(t, self.dim) for t in texts],
            tokens=sum(len(t) for t in texts),
            requests=1,
        )
