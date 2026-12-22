# 작업 지시서 — F-REC (백엔드): 실험 추천 API (F1301 필수)

- 담당: B 최기영 · 기능 ID: **F-REC** · 요구사항: **F1301**(실험 추천, 필수), F1304(RESTful)
- 브랜치: `feat/F-REC-api`
  - **선행 조건**: F-LAB 백엔드(`feat/F-LAB-api` — `Experiment`·`Question`·`QuestionConcept`·`ExperimentProgress`·`QuizAttempt`)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 시작하지 말고 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`(전부), `backend/CLAUDE.md`(전부 — Redis 키·Celery·요청 제한 공용 도구 규칙), `docs/spec/01-scope.md` "실험 추천 (F1301 / F-REC)", `docs/spec/03-database.md` §6(추천·관심사), `docs/spec/04-api.md` §0·"실험 추천·관심사"·Celery 작업 표(`recommendations.recompute_similarities`), `docs/spec/00-overview.md` D53·D54·D56, `docs/planning/work-orders/S14-experiment-result.md` §5(프론트가 기대하는 응답 형식)

## 1. 목표
S14(실험 결과)·T1(단말기 홈)·S26(라운지 글)에 "다음 실험"을 추천하는 API를 만든다. 추천마다 **4신호 가중합 점수**와 **이유 문구**를 내고, 노출·클릭을 기록한다. T7(관심사 문답)이 저장할 API도 만든다. 화면(T7 등)은 이번 범위가 아니다.

### 일정상 범위 (`10-roles-schedule.md`: 추천 v1 12/13~15, v2 12/16~18)
| 신호 (가중치) | 이번 PR |
|---|---|
| 선수 개념 충족 (0.35) | 구현 |
| 오개념 보강 (0.30) | 구현 |
| 협업 필터링 (0.20) | 구현 (Celery 유사도 계산 포함) |
| 팔로우 활동 (0.15) | **틀만** — `Follow` 모델(F-CONF)이 없으므로 항상 0. 함수·신호 이름·로그 스냅샷 키(`follow`)는 지금 만든다 |

## 2. [범위] — 이 파일들만 만들거나 고친다
| 경로 | 내용 |
|---|---|
| `backend/apps/recommendations/models.py`, `admin.py` | `InterestProfile`, `ItemSimilarity`, `RecommendationLog` |
| `backend/apps/recommendations/migrations/0001_initial.py` | 🔒 **공용 영역 — A 승인 필요.** `makemigrations`로만 생성 |
| `backend/apps/recommendations/{views,serializers,urls}.py` | API 3개 |
| `backend/apps/recommendations/engine/` (`signals.py`, `scoring.py`, `reasons.py`, `cold_start.py` 등) | 점수 계산 순수 로직. 뷰는 얇게 |
| `backend/apps/recommendations/tasks.py` | `recommendations.recompute_similarities` |
| `backend/apps/recommendations/tests/` | 테스트 |

- 범위 밖(변경 요청으로): 🔒 `backend/config/`(Celery Beat 등록 포함), `backend/apps/common/`, `backend/pyproject.toml`·`uv.lock`·`conftest.py`, 다른 앱(`labs`·`quizzes`는 **읽기만**, `lounge`·`conference`), `docs/`, `frontend/`.

## 3. 모델 (`03-database.md` §6 그대로)
- 모든 모델은 `apps.common.models.TimeStampedModel`을 상속한다(`created_at`·`updated_at` — §0). `RecommendationLog.created_at`도 이것으로 얻는다(`InterestProfile`은 `user` PK 그대로).
| 모델 | 요점 |
|---|---|
| `InterestProfile` | `user` OneToOne **PK**(D53 예외), `preferred_buildings` JSON(연구동 slug 배열), `goal`(`interview`/`fundamentals`/`project`), `level`(`beginner`/`intermediate`/`advanced`), `weights` JSON(`{"building_boost": {"os": 1.2}, ...}`) |
| `ItemSimilarity` | `source_experiment`·`target_experiment` FK, `score`(0~1), `computed_at`. `UniqueConstraint(source, target)`, 인덱스 `(source, -score)` |
| `RecommendationLog` | `user` FK NULL, `experiment` FK, `context`(`result`/`home`/`post`), `source_experiment` FK NULL, `rank`, `score`, `reason`, `signals` JSON(`prereq`·`misconception`·`cf`·`follow`), `clicked_at` NULL, `created_at`. 인덱스 `(user, -created_at)`, `(context, -created_at)` |
- `Experiment` FK는 `on_delete=CASCADE`(로그·유사도는 파생 데이터).

## 4. API (`/api/v1`, 끝 슬래시 없음, `{data, meta}`)
### 4-1. `PUT /me/interests` (로그인 — 비로그인 401, 게스트 401)
- 본문 `{preferred_buildings: string[], goal, level}`. `preferred_buildings`는 0~4개, 각 값은 `kind=lab`·`status=open` 건물 slug(아니면 400, 중복 제거).
- `weights`는 서버가 만든다: `building_boost` = 선택한 연구동마다 `1.2`. 본문에 `weights`가 와도 무시.
- 없으면 생성, 있으면 교체 → `200` + 저장된 프로필(`weights` 제외).

### 4-2. `GET /recommendations` (로그인 선택)
- 쿼리: `context`(필수, `result`/`home`/`post`), `experiment`(`context=result`면 필수), `post`(`context=post`면 필수), `limit`(기본 6, 최대 10, 1 미만·10 초과·숫자 아님 → 400).
- `context=result`에서 없는·draft 실험 slug → 404.
- 응답 (S14 지시서 §5와 **같은 형식**):
  ```json
  { "data": { "recommendations": [
      { "log_id": 123, "rank": 1, "reason": "프로세스를 끝냈으니 다음은 CPU 스케줄링",
        "experiment": { "slug": "cpu-scheduling", "title": "...", "building_slug": "os",
                        "type_key": "cpu_scheduler", "difficulty": 1, "is_flagship": true } } ] },
    "meta": {} }
  ```
  `score`·`signals`는 응답에 넣지 않는다(로그에만).
- 반환한 항목마다 `RecommendationLog`를 `bulk_create`로 남긴다(비로그인은 `user=NULL`). 후보가 0개면 빈 배열 + 로그 없음.
- 비로그인 요청은 IP당 분당 30회 제한(공용 `enforce_ip_rate_limit(request, "recommend_anon", 30)` — 키는 공용 함수가 `rkey`로 만든다. 로그 남용 방지, **D 후보**). 초과 429 + `Retry-After`.
- 캐시하지 않는다(개인화 + 로그 생성).

### 4-3. `POST /recommendations/{log_id}/clicks` (조건부)
- 로그의 `user`가 있으면 **같은 사용자만**(다른 사용자·비로그인 → 404 — 존재 여부를 드러내지 않음). `user`가 NULL이면 누구나.
- `clicked_at`이 비어 있으면 지금 시각으로 채우고, 이미 있으면 그대로(멱등). 둘 다 `200` + `{log_id, clicked_at}`. 본문 없음 허용.

## 5. 추천 계산 (`engine/`)
### 5-1. 후보
- `status=published` 실험 전체에서: 로그인 사용자가 `completed`한 실험, `context=result`의 기준 실험 제외. `type_key=cache_toggle`(관제실 시연) 제외.

### 5-2. 신호 (각 0~1)
기호: `C(E)` = 실험 E의 개념(`ExperimentConcept`), `P(E)` = `C(E)`의 선행 개념 합집합(`ConceptPrerequisite`), `M` = 사용자가 **익힌 개념**(completed 실험의 개념 ∪ 정답을 맞힌 퀴즈의 `QuestionConcept`), `W` = **최근 오답 개념**(최근 14일 오답 퀴즈의 개념 중 그 뒤에 같은 퀴즈를 맞히지 않은 것).
| 신호 | 계산 |
|---|---|
| `prereq` | `P(E)`가 비면 0.5(입문 실험), 아니면 `|P(E) ∩ M| / |P(E)|` |
| `misconception` | `C(E)`가 비면 0, 아니면 `min(1, |C(E) ∩ W| / |C(E)|)` |
| `cf` | 기준 집합 S(= `context=result`면 기준 실험, 아니면 최근 completed 실험 최대 5개)에서 E로의 `ItemSimilarity.score` 최댓값. 없으면 0 |
| `follow` | 항상 0 (F-CONF 후 구현 — 함수 시그니처만) |
- 가중합 `base = 0.35·prereq + 0.30·misconception + 0.20·cf + 0.15·follow`. 가중치는 `engine/scoring.py` 상수 한 곳에.
- 관심사 보정: `InterestProfile`이 있으면 `base × building_boost[E.building]`(없으면 1.0) × 난이도 보정(`beginner`: 난이도 1 ×1.2·3 ×0.8 / `advanced`: 1 ×0.8·3 ×1.2 / `intermediate`: 1.0).
- `context=post`: 글에 붙은 실험·개념 태그를 기준으로 `C(E)`와 겹치는 정도를 `misconception` 대신 쓴다 — **라운지 모델(A, F-LOUNGE)이 아직 없으면 콜드 스타트로 처리**하고, 라운지 모델을 직접 import하지 말고 `apps.get_model("lounge", "Post")`를 `LookupError`로 감싸 확인한다. 글이 없으면 404(모델이 있을 때만).

### 5-3. 다양성 보정·정렬
- 점수 내림차순으로 하나씩 고르되, 이미 고른 항목과 같은 연구동이면 남은 후보 점수에 ×0.8(고를 때마다 누적). 동점은 `is_flagship` 우선 → `difficulty` 낮은 순 → slug 순(결정적).

### 5-4. 콜드 스타트 (비로그인, 또는 풀이 기록·completed 실험이 하나도 없는 사용자)
- 점수 = `0.5·입문(난이도 1이거나 P(E)가 비면 1) + 0.3·인기(최근 30일 completed 수 / 최댓값) + 0.2·관심(InterestProfile 선택 연구동이면 1)`. 5-3 다양성 보정 동일. 로그 `signals`는 `{"cold_start": {...}}`.

### 5-5. 이유 문구 (`engine/reasons.py`)
- 가중 기여(가중치 × 신호)가 가장 큰 신호로 문구를 고른다. 한국어 조사(을/를, 이/가)는 받침으로 처리하는 작은 함수로.
| 신호 | 문구 |
|---|---|
| prereq (P 있음) | "{익힌 선행 개념 이름}을(를) 끝냈으니 다음은 {E의 개념 중 아직 익히지 않은 첫 개념 이름}". E의 개념을 모두 익혔으면 "{E의 첫 개념 이름}을(를) 더 깊게 살펴봐요" |
| prereq (P 없음) | "기초를 다지기 좋은 입문 실험이에요" |
| 신호가 모두 0 | 난이도 1이거나 P가 없으면 "기초를 다지기 좋은 입문 실험이에요", 그 외 "다음 단계로 도전해 보기 좋은 실험이에요" |
| misconception | "지난 퀴즈에서 틀린 {개념 이름}을(를) 다시 다뤄요" |
| cf | "비슷한 연구원들이 다음에 한 실험이에요" |
| 콜드 스타트 | 관심 연구동이면 "관심 있는 {연구동 이름}의 실험이에요", 인기가 가장 크면 "많은 연구원이 해 본 실험이에요", 그 외 "처음 시작하기 좋은 입문 실험이에요" |
- 모든 추천은 빈 문자열이 아닌 `reason`을 가진다.

### 5-6. 쿼리 수
- 실험·개념·선행 관계·사용자 기록을 **요청당 고정 횟수**로 미리 읽고 파이썬에서 계산한다(후보 수만큼 쿼리 반복 금지). 테스트에서 `django_assert_max_num_queries`로 상한을 고정한다(구현 후 측정값 + 여유 2).

## 6. Celery 작업 `recommendations.recompute_similarities`
- 사용자 × 실험 이진 행렬(1 = completed 또는 `context=experiment` 풀이 기록 있음)로 실험 간 코사인 유사도 계산. 공통 사용자 2명 미만인 쌍은 버린다.
- 기준 실험마다 상위 20개만 남겨 **기준 실험 단위로 한 트랜잭션에서 교체**(지우고 넣기), `computed_at` 갱신.
- `@shared_task(name="recommendations.recompute_similarities", acks_late=True, reject_on_worker_lost=True)`(D56), 일시 장애만 재시도 최대 3회, 최종 실패는 공용 `apps.common.tasks.record_dlq()`로 기록. 태스크는 얇은 래퍼, 본문은 서비스 함수(`backend/CLAUDE.md`).
- 순수 계산 함수(`compute_similarities(pairs) -> dict`)를 분리해 DB 없이 테스트한다. 의존성 추가 금지(numpy 등 없이 파이썬으로 — 실험 수십 개 규모).
- **Beat 등록(1시간마다)은 `backend/config`(A) 영역** → 변경 요청.

## 7. 테스트 (pytest-django) — 정상 + 400/401/404/429 해당 항목
1. `PUT /me/interests`: 생성·교체 200, 비로그인 401, 없는·시설·planned 건물 slug 400, goal·level 잘못된 값 400, 본문 `weights` 무시, `building_boost` 1.2.
2. 쿼리 검증: `context` 없음·잘못됨 400, `result`인데 `experiment` 없음 400, 없는 실험 404, `limit` 0·11·"abc" 400, 기본 6.
3. 신호 단위 테스트(작은 개념 그래프로): `prereq`(P 없음 0.5, 2/3 충족), `misconception`(14일 경계, 뒤에 맞히면 제외), `cf`(기준 집합 최댓값), `follow` 항상 0, 관심사·난이도 보정, 가중치 합.
4. 정렬: completed·기준 실험·`cache_toggle` 제외, 다양성 보정(같은 연구동 연속 억제), 동점 결정적 순서.
5. 콜드 스타트: 비로그인·기록 없는 사용자, 관심 연구동 우선, 인기 30일 경계.
6. 이유 문구: 신호별 문구, 받침 조사(`프로세스를`/`스케줄링을`/`해시 테이블을` 등 — 받침 유무 둘 다), 빈 문구 없음.
7. 로그: 반환 개수만큼 생성, 비로그인 `user=NULL`, `rank` 1부터, `signals` 키 4개(콜드 스타트는 `cold_start`), `source_experiment`(result만).
8. 응답 형식: S14 §5 형식 그대로, `score`·`signals` 미노출.
9. 클릭: 본인 200, 남의 로그 404, 비로그인이 user 있는 로그 404, NULL 로그는 비로그인도 200, 두 번째 클릭 `clicked_at` 그대로 200, 없는 id 404.
10. 비로그인 31번째 요청 429 + `Retry-After`.
11. `context=post`: 라운지 모델이 없으면 콜드 스타트(모델 없음 상황은 `apps.get_model` 모킹).
12. 유사도: 순수 함수(공통 사용자 2명 미만 버림, 상위 20), 작업 실행 후 `ItemSimilarity` 교체, 재실행 시 중복 없음.
13. 쿼리 수 상한.

## 8. 검증 (모두 통과한 결과를 보고)
```bash
cd backend
uv run ruff check .
uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py spectacular --file /dev/null --validate --fail-on-warn
uv run pytest apps/recommendations
uv run pytest
```
- Postgres·Redis가 필요하면 `docker compose up -d db redis`. `docker compose down` 금지, 메인 DB 초기화·삭제 금지.
- 실패한 검사는 "통과"라고 쓰지 않는다. 출력과 원인 추정을 그대로 보고한다.

## 9. 커밋 (Conventional Commits, 의미 단위 — 각 커밋에서 테스트 통과)
1. `feat(F-REC): 관심사·유사도·추천 로그 모델`
2. `chore(F-REC): recommendations 0001 마이그레이션` (🔒 A 승인 범위)
3. `feat(F-REC): PUT /me/interests`
4. `feat(F-REC): 추천 점수 — 선수 개념·오개념·협업 필터링·팔로우 틀, 다양성 보정, 콜드 스타트`
5. `feat(F-REC): 추천 이유 문구`
6. `feat(F-REC): GET /recommendations, 클릭 기록 API`
7. `feat(F-REC): 협업 필터링 유사도 재계산 Celery 작업`
- `git add -A` 금지. 커밋 메시지·코드·주석에 AI 도구 서명(Co-Authored-By, "Generated with …")을 넣지 않는다.

## 10. 완료 보고 (AGENTS.md §8 형식) + 이 작업의 필수 항목
1. 브랜치·커밋 SHA·push 여부
2. 구현 요약 + 예시 응답(로그인 사용자·비로그인 각 1개)
3. 명세에 없어서 정한 것(D 후보): 익힌 개념·최근 오답 개념 정의(14일), `prereq` 빈 선행 0.5, 관심사·난이도 보정 배수, 다양성 ×0.8, 콜드 스타트 점수식, 이유 문구 규칙, 비로그인 추천 요청 제한(`recommend_anon` 30/분), 클릭 첫 기록도 200, `cache_toggle` 제외
4. 검증 결과(명령별, 테스트 개수, 쿼리 수 상한)
5. **변경 요청 (A에게)**:
   - 🔒 `recommendations 0001` 마이그레이션 승인
   - Celery Beat에 `recommendations.recompute_similarities` 1시간마다 등록(`backend/config`)
   - `rl:recommend_anon:{ip}` 키를 `03-database.md` Redis 표에 추가할지
   - F-LOUNGE: `context=post`에 쓸 글 태그(실험·개념) 조회 방법 — 모델·필드 이름 확정 후 알려 주기
   - `GET /me/interests`(T6에서 기존 관심사 표시용) 추가 여부
6. 남은 일: `follow` 신호(F-CONF 후), T7 관심사 문답 화면, T1 추천 위젯 배치, 가중치 조정(실데이터 쌓인 뒤)
