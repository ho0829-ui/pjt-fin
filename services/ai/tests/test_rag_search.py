"""Hybrid search module (D33): scope, RRF, published + current model, mock trigram, EXPLAIN."""

from __future__ import annotations

import math

import pytest
from sqlalchemy import text
from tests.ta_helpers import TaEnv, insert_chunk

from app.rag.search import (
    RRF_K,
    SearchQuery,
    rrf_fuse,
    search_chunks,
    set_search_settings,
    trigram_statement,
    vector_statement,
)
from campus_common.db import get_session_factory

DIM = 1536


def one_hot(index: int, *, mix: tuple[int, float] | None = None) -> list[float]:
    vec = [0.0] * DIM
    vec[index] = 1.0
    if mix is not None:
        other, weight = mix
        vec[other] = weight
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec]


def test_rrf_fuse_orders_by_summed_reciprocal_ranks() -> None:
    fused = rrf_fuse([[10, 20, 30], [30, 20, 40]], limit=5)
    # 20: 1/62 + 1/62, 30: 1/63 + 1/61, 10: 1/61, 40: 1/63
    assert [f.id for f in fused] == [30, 20, 10, 40]
    assert fused[0].score == pytest.approx(1 / (RRF_K + 3) + 1 / (RRF_K + 1))
    assert fused[0].ranks == (3, 1)
    assert fused[2].ranks == (1, None)


def test_rrf_fuse_ties_break_on_best_single_rank_then_id() -> None:
    # 7 and 8 both 1/61 + 1/62; 7's best rank is 1 (list 0), 8's is 1 (list 1) → id order.
    fused = rrf_fuse([[7, 8], [8, 7]], limit=2)
    assert [f.id for f in fused] == [7, 8]
    # Single-list items: same score shape decided by the rank itself.
    assert [f.id for f in rrf_fuse([[5], [], [6, 5]], limit=3)] == [5, 6]


def test_rrf_fuse_limit_and_empty() -> None:
    assert rrf_fuse([[], []]) == []
    assert len(rrf_fuse([list(range(30)), list(range(30, 60))], limit=5)) == 5


async def test_trigram_only_when_no_vector_and_building_scope(ta_env: TaEnv) -> None:
    seeded = ta_env.seeded
    async with get_session_factory()() as session:
        os_hits = await search_chunks(
            session,
            SearchQuery(
                text="왜 RR이 SJF보다 느려?",
                embed_model="mock",
                building_id=seeded.buildings["os"],
            ),
        )
        all_hits = await search_chunks(
            session, SearchQuery(text="왜 RR이 SJF보다 느려?", embed_model="mock")
        )

    assert os_hits, "trigram should match Korean text"
    assert all(h.vector_rank is None and h.trgm_rank is not None for h in os_hits)
    assert {h.experiment_slug for h in os_hits} <= {"cpu-scheduling", "round-robin"}
    assert "tcp-handshake" not in {h.experiment_slug for h in os_hits}
    # Global scope (T2) reaches the other lab too; drafts never.
    assert "tcp-handshake" in {h.experiment_slug for h in all_hits}
    assert "old-draft" not in {h.experiment_slug for h in all_hits + os_hits}
    # Ranked by trigram list order.
    assert [h.trgm_rank for h in os_hits] == sorted(h.trgm_rank for h in os_hits)
    assert os_hits[0].heading == "퀀텀과 문맥 교환"


async def test_vector_list_uses_current_model_and_published_only(ta_env: TaEnv) -> None:
    exp = ta_env.seeded.experiments
    async with get_session_factory()() as session:
        current = await insert_chunk(
            session,
            experiment_id=exp["cpu-scheduling"],
            heading="현재 모델",
            content="zzz",
            vector=one_hot(1),
            embed_model="model-b",
        )
        stale = await insert_chunk(
            session,
            experiment_id=exp["cpu-scheduling"],
            heading="낡은 모델",
            content="yyy",
            vector=one_hot(1),
            embed_model="model-a",
        )
        draft = await insert_chunk(
            session,
            experiment_id=exp["old-draft"],
            heading="초안",
            content="xxx",
            vector=one_hot(1),
            embed_model="model-b",
        )
        await session.commit()
        # A query with no trigram overlap: only the vector list can contribute.
        hits = await search_chunks(
            session, SearchQuery(text="qqqq", embed_model="model-b", vector=one_hot(1))
        )

    ids = [h.chunk_id for h in hits]
    assert ids[0] == current
    assert stale not in ids and draft not in ids
    assert all(h.trgm_rank is None for h in hits)


async def test_rrf_combines_vector_and_trigram_lists(ta_env: TaEnv) -> None:
    exp = ta_env.seeded.experiments
    async with get_session_factory()() as session:
        # A: best vector match, weak text. B: second vector, best text. C: text only.
        a = await insert_chunk(
            session,
            experiment_id=exp["round-robin"],
            heading="A",
            content="문맥 교환 비용",
            vector=one_hot(5),
            embed_model="model-v",
        )
        b = await insert_chunk(
            session,
            experiment_id=exp["round-robin"],
            heading="B",
            content="퀀텀 크기와 응답 시간의 관계",
            vector=one_hot(5, mix=(6, 0.5)),
            embed_model="model-v",
        )
        c = await insert_chunk(
            session,
            experiment_id=exp["round-robin"],
            heading="C",
            content="퀀텀 크기와 응답 시간",
            vector=one_hot(9),
            embed_model="other-model",
        )
        await session.commit()
        hits = await search_chunks(
            session,
            SearchQuery(
                text="퀀텀 크기와 응답 시간",
                embed_model="model-v",
                vector=one_hot(5),
                building_id=ta_env.seeded.buildings["os"],
            ),
        )

    by_id = {h.chunk_id: h for h in hits}
    assert by_id[a].vector_rank == 1 and by_id[b].vector_rank == 2
    assert by_id[c].vector_rank is None and by_id[c].trgm_rank is not None
    # B is in both lists → first; then A/C by their single-list ranks.
    assert hits[0].chunk_id == b
    assert hits[0].score == pytest.approx(1 / (60 + 2) + 1 / (60 + by_id[b].trgm_rank))
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)
    assert len(hits) <= 5


async def test_unknown_building_or_no_match_returns_empty(ta_env: TaEnv) -> None:
    async with get_session_factory()() as session:
        assert (
            await search_chunks(session, SearchQuery(text="RR", embed_model="mock", building_id=-1))
            == []
        )
        assert await search_chunks(session, SearchQuery(text="   ", embed_model="mock")) == []


async def test_explain_uses_trigram_and_hnsw_indexes(ta_env: TaEnv) -> None:
    ids = list(ta_env.seeded.experiments.values())
    async with get_session_factory()() as session:
        # A realistic table: thousands of chunks spread over the scope, none matching the
        # query, so the planner sees the trigram filter as the selective one.
        await session.execute(
            text(
                "INSERT INTO rag_chunks (experiment_id, heading, content, embedding, "
                "embed_model, content_hash) "
                "SELECT (ARRAY[CAST(:a AS bigint), CAST(:b AS bigint), "
                "CAST(:c AS bigint)])[1 + g % 3], "
                "'절 ' || g, "
                "'문서 ' || g || ' 본문 ' || md5(g::text), "
                "('[' || repeat('0.01,', 1535) || '0.01]')::vector, 'mock', md5(g::text) "
                "FROM generate_series(1, 3000) AS g"
            ),
            {"a": ids[0], "b": ids[1], "c": ids[2]},
        )
        await session.commit()
        await session.execute(text("ANALYZE rag_chunks"))
        conn = await session.connection()

        async def explain(stmt: object) -> str:
            sql = stmt.compile(dialect=session.bind.dialect, compile_kwargs={"literal_binds": True})
            rows = await conn.exec_driver_sql(f"EXPLAIN {sql}")
            return "\n".join(r[0] for r in rows)

        await set_search_settings(session)
        await session.execute(text("SET LOCAL enable_seqscan = off"))
        vector_plan = await explain(vector_statement(ids, "mock", one_hot(3)))
        trgm_plan = await explain(trigram_statement(ids, "RR이 SJF보다 느려"))
        # At this size the planner prefers the experiment_id index + recheck, which is
        # cheaper. Without it, the trigram predicate must still be answerable by the GIN
        # index (what large corpora use). DDL is rolled back with the transaction.
        await session.execute(text("DROP INDEX ix_rag_chunks_experiment_id"))
        trgm_gin_plan = await explain(trigram_statement(ids, "RR이 SJF보다 느려"))
        await session.rollback()

    assert "ix_rag_chunks_embedding_hnsw" in vector_plan, vector_plan
    assert "Seq Scan" not in trgm_plan, trgm_plan
    assert "ix_rag_chunks_content_trgm" in trgm_gin_plan, trgm_gin_plan
    assert "%>" in trgm_gin_plan, trgm_gin_plan
