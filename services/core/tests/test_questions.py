"""F-LAB 퀴즈 채점·힌트 API: POST /questions/{id}/attempts, GET /questions/{id}/hints/{level}."""

import asyncio
import logging
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests._fixtures import DbClient
from tests.openapi_contract import assert_matches_openapi
from tests.test_experiments import CPU_CONFIG, _seed

from app.main import app
from app.repositories import questions as questions_repo
from app.routers.questions import redis_client
from campus_common import get_settings
from campus_common.models import Experiment, ExperimentProgress, Question, QuizAttempt, User
from campus_common.redis import STREAM_EVENTS_ATTEMPT, get_redis, rate_limit_key

TEST_JWT_SECRET = "test-jwt-secret-for-core-questions"
ANON_RATE_LIMIT_ENV = "QUIZ_ANON_RATE_LIMIT_PER_MIN"


def _anon_limit() -> int:
    return get_settings().quiz_anon_rate_limit_per_min


@pytest.fixture
def anon_limit_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], None]]:
    def _set(value: str) -> None:
        monkeypatch.setenv(ANON_RATE_LIMIT_ENV, value)
        get_settings.cache_clear()

    yield _set
    get_settings.cache_clear()


@pytest.fixture
def make_token(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[int], str]]:
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    get_settings.cache_clear()

    def _make(user_id: int) -> str:
        now = datetime.now(UTC)
        payload = {
            "sub": str(user_id),
            "type": "access",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=5)).timestamp()),
        }
        return jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")

    yield _make
    get_settings.cache_clear()


async def _question_ids(db: DbClient) -> dict[str, int]:
    rows = (await db.session.execute(select(Question.key, Question.id))).all()
    return {key: qid for key, qid in rows}


async def _user(db: DbClient, *, verified: bool) -> User:
    user = User(
        email=f"{'v' if verified else 'u'}@example.com",
        nickname="연구원",
        email_verified_at=datetime.now(UTC) if verified else None,
    )
    db.session.add(user)
    await db.session.commit()
    return user


async def _latest_event() -> dict[str, str] | None:
    entries = await get_redis().xrevrange(STREAM_EVENTS_ATTEMPT, count=1)
    return entries[0][1] if entries else None


# ---------- 채점: 비로그인 ----------


async def test_anonymous_attempt_is_graded_but_not_saved(db_client: DbClient) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)

    res = await db_client.client.post(
        f"/api/v1/questions/{q['q1']}/attempts", json={"answer": "RR"}
    )

    assert res.status_code == 200
    body = res.json()
    assert_matches_openapi(body, "QuestionAttemptResponse")
    data = body["data"]
    assert data["attempt_id"] is None
    assert data["saved"] is False
    assert data["is_correct"] is False
    assert data["correct_answer"] == "SJF"  # 틀려도 정답·해설을 준다
    assert data["explanation"] == "SECRET-EXPLANATION"
    assert res.headers["X-RateLimit-Remaining"] == str(_anon_limit() - 1)
    assert await db_client.session.scalar(select(func.count()).select_from(QuizAttempt)) == 0


async def test_ox_answer_is_boolean(db_client: DbClient) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    url = f"/api/v1/questions/{q['q2']}/attempts"

    right = await db_client.client.post(url, json={"answer": False})
    wrong = await db_client.client.post(url, json={"answer": True})

    assert right.json()["data"]["is_correct"] is True
    assert right.json()["data"]["correct_answer"] is False
    assert wrong.json()["data"]["is_correct"] is False


@pytest.mark.parametrize(
    ("key", "answer"),
    [
        ("q2", "false"),  # ox 에 문자열
        ("q1", True),  # predict 에 boolean
        ("q1", "FCFS"),  # 선택지에 없는 답
        ("q1", ""),  # 빈 문자열
        ("q1", 1),  # 숫자
    ],
)
async def test_attempt_rejects_wrong_answer_shape(
    db_client: DbClient, key: str, answer: object
) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    res = await db_client.client.post(
        f"/api/v1/questions/{q[key]}/attempts", json={"answer": answer}
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_FAILED"


@pytest.mark.parametrize(
    "payload",
    [
        {"answer": "SJF", "hint_level": 4},
        {"answer": "SJF", "x": 1},
        {"answer": "SJF", "hint_level": True},  # StrictInt: true 가 1 로 통과하지 않는다
        {"answer": "SJF", "hint_level": "1"},
        {"answer": "SJF", "elapsed_ms": 3_000_000_000},  # INTEGER(int32) 범위 밖 → 500 대신 400
        {"answer": "SJF", "elapsed_ms": 1.5},
    ],
)
async def test_attempt_validates_request_body(db_client: DbClient, payload: dict) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    res = await db_client.client.post(f"/api/v1/questions/{q['q1']}/attempts", json=payload)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_attempt_accepts_int32_max_elapsed_ms(db_client: DbClient) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    res = await db_client.client.post(
        f"/api/v1/questions/{q['q1']}/attempts",
        json={"answer": "SJF", "elapsed_ms": 2_147_483_647},
    )
    assert res.status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/questions/99999999999999999999/attempts",
        "/api/v1/questions/9223372036854775808/hints/1",  # BIGINT 최대 + 1
    ],
)
async def test_question_id_beyond_bigint_is_400(db_client: DbClient, path: str) -> None:
    await _seed(db_client)
    if path.endswith("attempts"):
        res = await db_client.client.post(path, json={"answer": "SJF"})
    else:
        res = await db_client.client.get(path)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_question_id_at_bigint_max_is_404(db_client: DbClient) -> None:
    await _seed(db_client)
    res = await db_client.client.get("/api/v1/questions/9223372036854775807/hints/1")
    assert res.status_code == 404


async def test_attempt_404_for_missing_or_draft_question(db_client: DbClient) -> None:
    await _seed(db_client)
    draft = await db_client.session.scalar(select(Experiment).where(Experiment.slug == "draft-exp"))
    assert draft is not None
    draft_q = Question(
        experiment_id=draft.id,
        key="d1",
        kind="ox",
        body="b",
        answer=True,
        hints=["a", "b", "c"],
        explanation="e",
        source="content",
    )
    db_client.session.add(draft_q)
    await db_client.session.commit()

    for qid in (999999, draft_q.id):
        res = await db_client.client.post(
            f"/api/v1/questions/{qid}/attempts", json={"answer": True}
        )
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "NOT_FOUND"


# ---------- 채점: 로그인 ----------


async def test_logged_in_attempt_is_saved_and_publishes_event(
    db_client: DbClient, make_token: Callable[[int], str]
) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    user = await _user(db_client, verified=True)

    res = await db_client.client.post(
        f"/api/v1/questions/{q['q1']}/attempts",
        json={"answer": "SJF", "hint_level": 2, "elapsed_ms": 18400},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )

    assert res.status_code == 200
    body = res.json()
    assert_matches_openapi(body, "QuestionAttemptResponse")
    data = body["data"]
    assert data["saved"] is True
    assert data["is_correct"] is True
    assert "X-RateLimit-Remaining" not in res.headers  # 로그인은 제한 대상 아님

    attempt = await db_client.session.get(QuizAttempt, data["attempt_id"])
    assert attempt is not None
    assert (attempt.user_id, attempt.context, attempt.answer) == (user.id, "experiment", "SJF")
    assert (attempt.hint_level, attempt.elapsed_ms, attempt.is_correct) == (2, 18400, True)

    assert await _latest_event() == {
        "attempt_id": str(attempt.id),
        "user_id": str(user.id),
        "question_id": str(q["q1"]),
        "is_correct": "1",
        "context": "experiment",
    }


async def test_unverified_user_is_saved_without_event(
    db_client: DbClient, make_token: Callable[[int], str]
) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    user = await _user(db_client, verified=False)
    before = await _latest_event()

    res = await db_client.client.post(
        f"/api/v1/questions/{q['q1']}/attempts",
        json={"answer": "RR"},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )

    assert res.json()["data"]["saved"] is True
    assert await _latest_event() == before


async def test_event_publish_failure_keeps_attempt(
    db_client: DbClient,
    make_token: Callable[[int], str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    user = await _user(db_client, verified=True)

    class FailingRedis:
        async def xadd(self, *args: object, **kwargs: object) -> None:
            raise RedisConnectionError("down")

    app.dependency_overrides[redis_client] = FailingRedis
    try:
        with caplog.at_level(logging.WARNING, logger="app.services.questions"):
            res = await db_client.client.post(
                f"/api/v1/questions/{q['q1']}/attempts",
                json={"answer": "SJF"},
                headers={"Authorization": f"Bearer {make_token(user.id)}"},
            )
    finally:
        app.dependency_overrides.pop(redis_client, None)

    assert res.status_code == 200
    data = res.json()["data"]
    assert data["saved"] is True
    assert await db_client.session.get(QuizAttempt, data["attempt_id"]) is not None
    assert (
        f"events:attempt publish failed attempt_id={data['attempt_id']} (ConnectionError)"
        in caplog.messages
    )


async def test_invalid_token_is_401_not_anonymous(
    db_client: DbClient, make_token: Callable[[int], str]
) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    res = await db_client.client.post(
        f"/api/v1/questions/{q['q1']}/attempts",
        json={"answer": "SJF"},
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    assert res.status_code == 401


async def test_attempts_update_progress_scores(
    db_client: DbClient, make_token: Callable[[int], str]
) -> None:
    ids = await _seed(db_client)
    q = await _question_ids(db_client)
    user = await _user(db_client, verified=False)
    user_id = user.id  # expire_all 뒤에 지연 로딩되지 않게
    auth = {"Authorization": f"Bearer {make_token(user_id)}"}

    async def submit(key: str, answer: object, context: str = "experiment") -> None:
        res = await db_client.client.post(
            f"/api/v1/questions/{q[key]}/attempts",
            json={"answer": answer, "context": context},
            headers=auth,
        )
        assert res.status_code == 200

    async def progress() -> tuple[str, int | None, int]:
        db_client.session.expire_all()
        row = await db_client.session.get(ExperimentProgress, (user_id, ids["published"]))
        assert row is not None
        return row.status, row.best_score, row.attempts

    await submit("q1", "RR")  # 오답
    assert await progress() == ("in_progress", 0, 1)

    await submit("q1", "SJF")
    await submit("q1", "SJF")  # 같은 퀴즈를 또 맞혀도 1개로 센다
    assert await progress() == ("in_progress", 50, 3)

    # 복습 맥락 풀이는 점수·횟수 모두에 세지 않는다 (D36-4)
    row = await db_client.session.get(ExperimentProgress, (user_id, ids["published"]))
    assert row is not None
    row.status = "completed"
    await db_client.session.commit()
    await submit("q2", False, context="review")
    assert await progress() == ("completed", 50, 3)  # 상태는 뒤로 가지 않는다

    # 다음 실험 풀이로 다시 계산해도 복습에서 맞힌 q2 는 세지 않는다
    await submit("q1", "RR")
    assert await progress() == ("completed", 50, 4)


async def _add_ai_question(db: DbClient, experiment_id: int) -> int:
    question = Question(
        experiment_id=experiment_id,
        key="ai1",
        kind="ox",
        body="AI가 만든 오개념 재현 문제",
        choices=None,
        answer=True,
        hints=["힌트"],
        explanation="해설",
        source="ai_generated",
    )
    db.session.add(question)
    await db.session.commit()
    return question.id


async def test_progress_counts_content_questions_only(
    db_client: DbClient, make_token: Callable[[int], str]
) -> None:
    ids = await _seed(db_client)
    q = await _question_ids(db_client)
    ai_id = await _add_ai_question(db_client, ids["published"])
    user = await _user(db_client, verified=False)
    user_id = user.id
    auth = {"Authorization": f"Bearer {make_token(user_id)}"}

    async def submit(qid: int, answer: object) -> None:
        res = await db_client.client.post(
            f"/api/v1/questions/{qid}/attempts", json={"answer": answer}, headers=auth
        )
        assert res.status_code == 200
        assert res.json()["data"]["saved"] is True

    # AI 생성 문제만 풀면 빈 진도 행을 만들지 않는다
    await submit(ai_id, True)
    assert await db_client.session.scalar(select(func.count()).select_from(ExperimentProgress)) == 0

    # 콘텐츠 퀴즈 2/2 → 100 (AI 문제가 분모·횟수에 들어가지 않는다)
    await submit(q["q1"], "SJF")
    await submit(q["q2"], False)
    await submit(ai_id, False)
    db_client.session.expire_all()
    row = await db_client.session.get(ExperimentProgress, (user_id, ids["published"]))
    assert row is not None
    assert (row.best_score, row.attempts) == (100, 2)


async def test_concurrent_attempts_do_not_overwrite_progress(db_client: DbClient) -> None:
    """두 세션이 같은 진도 행을 동시에 갱신: B는 A가 커밋할 때까지 기다렸다가 A의 풀이까지 센다.

    잠금이 없으면 B는 A의 커밋 전 풀이를 못 보고 (50, 1)을 덮어쓴다 (리뷰 재현).
    순서를 고정하려고 API 대신 저장소 함수를 두 세션으로 직접 부른다.
    """
    ids = await _seed(db_client)
    q = await _question_ids(db_client)
    user = await _user(db_client, verified=False)
    user_id, experiment_id = user.id, ids["published"]
    # 진도 행이 이미 있는 경우 (INSERT 충돌 대기 없이 FOR UPDATE 만으로 막아야 한다)
    db_client.session.add(
        ExperimentProgress(user_id=user_id, experiment_id=experiment_id, status="in_progress")
    )
    await db_client.session.commit()

    factory = async_sessionmaker(db_client.session.bind, expire_on_commit=False)

    async def submit(session: AsyncSession, key: str, answer: object) -> None:
        await questions_repo.add_attempt(
            session,
            user_id=user_id,
            question_id=q[key],
            context="experiment",
            answer=answer,
            is_correct=True,
            hint_level=0,
            elapsed_ms=None,
        )
        await questions_repo.refresh_progress_scores(
            session, user_id=user_id, experiment_id=experiment_id
        )

    async with factory() as first, factory() as second:
        await submit(first, "q1", "SJF")  # 커밋 전, 진도 행을 잠근 상태

        async def second_submit() -> None:
            await submit(second, "q2", False)
            await second.commit()

        task = asyncio.create_task(second_submit())
        await asyncio.sleep(0.3)
        assert not task.done()  # A의 잠금을 기다린다
        await first.commit()
        await asyncio.wait_for(task, timeout=5)

    db_client.session.expire_all()
    row = await db_client.session.get(ExperimentProgress, (user_id, experiment_id))
    assert row is not None
    assert (row.best_score, row.attempts) == (100, 2)


async def test_review_only_attempts_do_not_create_progress(
    db_client: DbClient, make_token: Callable[[int], str]
) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    user = await _user(db_client, verified=False)

    res = await db_client.client.post(
        f"/api/v1/questions/{q['q1']}/attempts",
        json={"answer": "SJF", "context": "review"},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )

    assert res.json()["data"]["saved"] is True
    assert await db_client.session.scalar(select(func.count()).select_from(ExperimentProgress)) == 0


# ---------- 요청 수 제한 ----------


async def test_anonymous_rate_limit_returns_429(db_client: DbClient) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    redis = get_redis()
    await redis.set(rate_limit_key("quiz-attempt", db_client.ip), _anon_limit(), ex=60)

    res = await db_client.client.post(
        f"/api/v1/questions/{q['q1']}/attempts", json={"answer": "SJF"}
    )

    assert res.status_code == 429
    error = res.json()["error"]
    assert error["code"] == "RATE_LIMITED"
    assert 1 <= error["details"]["retry_after_sec"] <= 60
    assert res.headers["Retry-After"] == str(error["details"]["retry_after_sec"])
    assert res.headers["X-RateLimit-Remaining"] == "0"

    # 힌트는 따로 센다
    hint = await db_client.client.get(f"/api/v1/questions/{q['q1']}/hints/1")
    assert hint.status_code == 200


async def test_logged_in_user_is_not_rate_limited(
    db_client: DbClient, make_token: Callable[[int], str]
) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    user = await _user(db_client, verified=False)
    await get_redis().set(rate_limit_key("quiz-attempt", db_client.ip), 999, ex=60)

    res = await db_client.client.post(
        f"/api/v1/questions/{q['q1']}/attempts",
        json={"answer": "SJF"},
        headers={"Authorization": f"Bearer {make_token(user.id)}"},
    )
    assert res.status_code == 200


async def test_rate_limit_reads_env(
    db_client: DbClient, anon_limit_env: Callable[[str], None]
) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    anon_limit_env("2")
    url = f"/api/v1/questions/{q['q1']}/hints/1"
    codes = [(await db_client.client.get(url)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


async def test_rate_limit_counts_down(db_client: DbClient) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    url = f"/api/v1/questions/{q['q1']}/hints/1"
    remaining = [
        (await db_client.client.get(url)).headers["X-RateLimit-Remaining"] for _ in range(3)
    ]
    assert remaining == [str(_anon_limit() - n) for n in (1, 2, 3)]
    assert await get_redis().ttl(rate_limit_key("quiz-hint", db_client.ip)) > 0


async def test_rate_limit_zero_disables(
    db_client: DbClient, anon_limit_env: Callable[[str], None]
) -> None:
    """공용 enforce_rate_limit 규칙: 0이면 제한 없음 (헤더도 없음)."""
    await _seed(db_client)
    q = await _question_ids(db_client)
    anon_limit_env("0")
    res = await db_client.client.get(f"/api/v1/questions/{q['q1']}/hints/1")
    assert res.status_code == 200
    assert "X-RateLimit-Remaining" not in res.headers


async def test_rate_limit_uses_forwarded_client_ip(
    db_client: DbClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TRUSTED_PROXY_HOPS 뒤에서는 X-Forwarded-For의 사용자 IP로 센다 (공용 get_client_ip)."""
    await _seed(db_client)
    q = await _question_ids(db_client)
    monkeypatch.setenv("TRUSTED_PROXY_HOPS", "1")
    get_settings.cache_clear()
    try:
        await db_client.client.get(
            f"/api/v1/questions/{q['q1']}/hints/1", headers={"X-Forwarded-For": "203.0.113.7"}
        )
        redis = get_redis()
        assert await redis.exists(rate_limit_key("quiz-hint", "203.0.113.7")) == 1
        assert await redis.exists(rate_limit_key("quiz-hint", db_client.ip)) == 0
        await redis.delete(rate_limit_key("quiz-hint", "203.0.113.7"))
    finally:
        monkeypatch.delenv("TRUSTED_PROXY_HOPS")
        get_settings.cache_clear()


# ---------- 힌트 ----------


@pytest.mark.parametrize(
    ("level", "hint", "has_next"), [(1, "되묻기", True), (3, "풀이 핵심", False)]
)
async def test_hint_levels(db_client: DbClient, level: int, hint: str, has_next: bool) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)

    res = await db_client.client.get(f"/api/v1/questions/{q['q1']}/hints/{level}")

    assert res.status_code == 200
    body = res.json()
    assert_matches_openapi(body, "QuestionHintResponse")
    assert body["data"] == {
        "question_id": q["q1"],
        "level": level,
        "hint": hint,
        "max_level": 3,
        "has_next": has_next,
    }


async def test_hint_level_out_of_range(db_client: DbClient) -> None:
    await _seed(db_client)
    q = await _question_ids(db_client)
    for level in (0, 4):
        res = await db_client.client.get(f"/api/v1/questions/{q['q1']}/hints/{level}")
        assert res.status_code == 400


async def test_hint_beyond_question_max_level_is_404(db_client: DbClient) -> None:
    await _seed(db_client)
    exp = await db_client.session.scalar(
        select(Experiment).where(Experiment.slug == "cpu-scheduling")
    )
    assert exp is not None
    short = Question(
        experiment_id=exp.id,
        key="q3",
        kind="choice",
        body="b",
        choices=["a", "b"],
        answer="a",
        hints=["h1", "h2"],
        explanation="e",
        source="content",
    )
    db_client.session.add(short)
    await db_client.session.commit()

    ok = await db_client.client.get(f"/api/v1/questions/{short.id}/hints/2")
    assert ok.json()["data"]["has_next"] is False
    assert ok.json()["data"]["max_level"] == 2
    missing = await db_client.client.get(f"/api/v1/questions/{short.id}/hints/3")
    assert missing.status_code == 404


def test_cpu_config_fixture_is_valid() -> None:
    # 다른 테스트가 재사용하는 시드 설정이 openapi config 스키마를 따르는지
    from tests.openapi_contract import assert_matches_openapi as check

    check(
        {
            "data": {
                "id": 1,
                "slug": "x",
                "building_slug": "os",
                "title": "t",
                "is_flagship": False,
                "difficulty": 1,
                "content": "",
                "concepts": [],
                "type_key": "cpu_scheduler",
                "config": CPU_CONFIG,
            }
        },
        "ExperimentDetailResponse",
    )
