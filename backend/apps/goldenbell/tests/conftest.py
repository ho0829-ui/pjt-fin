from __future__ import annotations

from collections.abc import Iterator

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.common.redis import delete_by_prefix
from apps.goldenbell.question_source import InMemoryQuestionSource, QuestionSnapshot


@pytest.fixture(autouse=True)
def _clean_goldenbell_redis_and_source() -> Iterator[None]:
    prefix = settings.REDIS_KEY_PREFIX
    assert prefix.startswith("test:")
    delete_by_prefix(prefix)
    InMemoryQuestionSource.clear()
    yield
    InMemoryQuestionSource.clear()
    delete_by_prefix(prefix)


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


def sample_snapshots() -> list[tuple[QuestionSnapshot, bool, bool]]:
    return [
        (
            QuestionSnapshot(
                question_id=101,
                experiment_slug="cpu-scheduling",
                experiment_title="CPU 스케줄링",
                building_slug="os",
                kind="choice",
                body="FIFO 자료구조는?",
                choices=["스택", "큐", "힙"],
                answer=1,
                explanation="큐가 FIFO입니다.",
            ),
            True,
            True,
        ),
        (
            QuestionSnapshot(
                question_id=102,
                experiment_slug="url-journey",
                experiment_title="URL 여정",
                building_slug="network",
                kind="ox",
                body="DNS는 도메인을 IP로 바꾼다.",
                choices=["O", "X"],
                answer=0,
                explanation="DNS의 핵심 역할입니다.",
            ),
            True,
            True,
        ),
        (
            QuestionSnapshot(
                question_id=103,
                experiment_slug="db-index",
                experiment_title="DB 인덱스",
                building_slug="db",
                kind="predict",
                body="B+Tree 범위 검색에 유리한 구조는?",
                choices=["리프 연결", "해시 버킷", "랜덤 배열"],
                answer=0,
                explanation="리프 노드 연결 리스트 덕분입니다.",
            ),
            True,
            True,
        ),
        (
            QuestionSnapshot(
                question_id=104,
                experiment_slug="db-index",
                experiment_title="DB 인덱스",
                building_slug="db",
                kind="choice",
                body="미검증 문제",
                choices=["A", "B"],
                answer=0,
                explanation="검증 전",
            ),
            False,
            True,
        ),
        (
            QuestionSnapshot(
                question_id=105,
                experiment_slug="os-lab",
                experiment_title="OS",
                building_slug="os",
                kind="choice",
                body="골든벨 비허용 문제",
                choices=["A", "B"],
                answer=0,
                explanation="골든벨 제외",
            ),
            True,
            False,
        ),
    ]
