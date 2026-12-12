# 작업 지시서 — F-MYLAB (백엔드): 내 연구실 요약 `/me/lab` + 진행 목록 개념 확장

- 담당: B 최기영 · 기능 ID: F-MYLAB · 요구사항: F1315(내 연구실), F1310(학습 노선도 진행 표시)
- 브랜치: `feat/F-MYLAB-api`
  - **선행 조건**: F-LAB 백엔드(`feat/F-LAB-api`)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `backend/CLAUDE.md`(전부), `docs/spec/04-api.md` §0·"내 정보·내 연구실" 표, `docs/spec/03-database.md` §5(학습 기록)·지도교수 `review_schedules`, `docs/spec/00-overview.md` D36·D54

## 1. 목표
S20(내 연구실)·T5(단말기 요약)가 쓰는 `GET /me/lab`을 만들고, T4(학습 노선도)가 개념별 진행을 칠할 수 있게 `GET /me/progress` 항목에 실험의 개념 slug를 더한다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `backend/apps/quizzes/{views,serializers,urls,services}.py` | `/me/lab` 추가, `/me/progress` 응답에 `concept_slugs` 추가 |
| `backend/apps/quizzes/tests/` | 테스트 |
- 범위 밖(변경 요청으로): 🔒 마이그레이션(이번 PR은 모델 변경 없음 — 생기면 멈추고 보고), `backend/config/`, `apps/common/`, `pyproject.toml`·`uv.lock`·`conftest.py`, 다른 앱(`advisor`·`lounge`·`conference`는 **읽기만**, 그것도 §4 방식으로), `docs/`.

## 3. `GET /api/v1/me/lab` (로그인 필수 — 비로그인·게스트 401)
```json
{ "data": {
  "progress": { "overall": { "completed": 3, "total": 24, "percent": 13 },
                "buildings": [ { "slug": "os", "name": "운영체제 연구동", "completed": 2, "total": 6, "percent": 33 } ] },
  "recent_experiments": [ { "slug": "...", "title": "...", "building_slug": "os", "status": "completed", "best_score": 67, "last_visited_at": "..." } ],
  "weak_concepts": [ { "slug": "...", "name": "...", "wrong_count": 3, "last_wrong_at": "..." } ],
  "due_reviews_count": 2,
  "posts_count": 0, "following_count": 0, "followers_count": 0
}, "meta": {} }
```
- `progress`: published 실험 기준. `total` = 연구동의 published 실험 수, `completed` = 내 `ExperimentProgress.status=completed`. `percent` = 반올림 정수(total 0이면 0). `buildings`는 `kind=lab`·`status=open` 연구동만, `sort_order` 순.
- `recent_experiments`: `last_visited_at` 최신순 최대 5.
- `weak_concepts`: 최근 30일 오답(`QuizAttempt.is_correct=false`)의 개념(`QuestionConcept`)별 오답 수, 그 뒤에 같은 문제를 맞혔으면 그 오답은 빼고, 많은 순 → 최근 순 최대 5. **D 후보**.
- `due_reviews_count`: 지도교수 `ReviewSchedule`(A)에서 `next_review_at < 내일 0시(KST)` 개수(`apps.common.time.service_date()` 사용, D36).
- `posts_count`(라운지 `Post`, A — `user`=나 **이고 `deleted_at IS NULL`**인 글만), `following_count`·`followers_count`(`conference.Follow`, F-CONF).
- 쿼리 수 고정(`django_assert_max_num_queries`로 상한 — 측정값 + 2).

## 4. 다른 앱 모델 읽기 (아직 없을 수 있음)
- `advisor.ReviewSchedule`, `lounge.Post`, `conference.Follow`는 **직접 import하지 않고** `django.apps.apps.get_model("advisor", "ReviewSchedule")`처럼 가져온다. `LookupError`면 해당 값은 `0`. 필드 이름(`ReviewSchedule.user`·`next_review_at`, `Post.user`·`deleted_at`, `Follow.follower`/`following`)은 각 모델이 생긴 뒤 명세(`03-database.md`)대로 맞는지 확인하고, 다르면 0을 반환하고 변경 요청에 적는다.
- 이 방식은 서비스 함수 한 곳(`services.py`)에 모은다.

## 5. `GET /me/progress` 확장
- 항목마다 `concept_slugs: string[]`(그 실험의 `ExperimentConcept` slug, 정렬) 추가. 기존 필드는 그대로(하위 호환). N+1 없이 `prefetch_related`.

## 6. 테스트 (pytest-django)
1. 비로그인·게스트 401, 정상 200 형식.
2. 진척도: published만 셈(draft 제외), 연구동별·전체 percent, 실험 0개 연구동 0%, 시설·공사 건물 제외.
3. 최근 실험 5개·순서, 약점 개념(30일 경계, 뒤에 맞히면 제외, 동률 정렬, 5개 상한).
4. `due_reviews_count` KST 경계(23:59 / 00:00), 다른 앱 모델이 없을 때 0(`apps.get_model` 모킹으로 `LookupError`).
5. 남의 기록이 섞이지 않음.
6. `/me/progress`의 `concept_slugs`, 쿼리 수 상한.
7. `spectacular` 스키마에 새 필드가 나옴.

## 7. 검증 · 커밋 · 완료 보고
```bash
cd backend
uv run ruff check . && uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py spectacular --file /dev/null --validate --fail-on-warn
uv run pytest apps/quizzes && uv run pytest
```
- Postgres·Redis가 필요하면 `docker compose up -d db redis`. `docker compose down` 금지, 메인 DB 초기화·삭제 금지. 실패한 검사는 그대로 보고한다.
- 커밋: `feat(F-MYLAB): GET /me/lab — 진척도·최근 실험·약점 개념·복습·커뮤니티 수`, `feat(F-MYLAB): /me/progress에 concept_slugs 추가`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(약점 개념 30일·정정 규칙, percent 반올림, 다른 앱 모델 없을 때 0), 변경 요청((A) `ReviewSchedule` 필드 이름 확인, `04-api.md`에 `/me/lab` 응답 예시 추가).
