# 작업 지시서 — F-LAB (백엔드): 실험·퀴즈·개념·학습 기록 API

- 담당: B 최기영 · 기능 ID: F-LAB · 요구사항: F1309(실험), F1310(퀴즈·학습 기록), F1304(RESTful)
- 브랜치: `feat/F-LAB-api`
  - **선행 조건**: F-DATA(`feat/F-DATA-concepts-collect` — `Building`·`Concept` 등 모델과 `campus`·`labs` `0001` 마이그레이션)와 A 선행 PR `chore/F-BASE-b-prereqs`(공용 `TimeStampedModel`·`apps.common.cache`·presence 로더 폴백·`pyyaml`/`jsonschema` 직접 의존성)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 시작하지 말고 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`(전부), `backend/CLAUDE.md`(전부 — 공용 도구 사용 규칙), `docs/spec/04-api.md` §0 전체·§1 "캠퍼스·실험·퀴즈"·"내 정보" 표, `docs/spec/03-database.md` §2·§4·§5, `docs/spec/11-experiment-types.md`, `docs/spec/00-overview.md` D36·D37·D38·D40·D54·D59
- 참고(이식 참고용, 계약 원천 아님): v1 `docs/openapi/core.yaml`의 `BuildingDetail`, `ExperimentDetail`(+타입별 6종), `ExperimentProgress`, `QuestionAttemptResult`, `QuestionHintResponse`, `ConceptDetail` 스키마와 v1 PR #10(F-LAB, `archive` 태그 `v1-fastapi`)의 동작

## 1. 목표
실험 화면(S13)·3D 연구실(S12)·학습 노선도(T4)가 쓸 백엔드 API를 만든다. 화면은 이번 범위가 아니다(S12·S13·S14는 별도 지시서).

## 2. [범위] — 이 파일들만 만들거나 고친다
| 경로 | 내용 |
|---|---|
| `backend/apps/labs/models.py`, `admin.py` | `ExperimentType`, `Experiment`, `ExperimentConcept` 추가 (F-DATA의 `Concept` 등은 그대로) |
| `backend/apps/quizzes/models.py`, `admin.py` | `Question`, `QuestionConcept`, `ExperimentProgress`, `QuizAttempt` |
| `backend/apps/labs/migrations/0002_*.py`, `backend/apps/quizzes/migrations/0001_initial.py` | 🔒 **공용 영역 — A 승인 필요.** `makemigrations`로만 생성, 손으로 고치지 않는다 |
| `backend/apps/campus/{views,serializers,urls}.py` | `GET /buildings/{slug}`만 (`/campus/map`은 F-MAP) |
| `backend/apps/labs/{views,serializers,urls}.py` | `/experiments/*`(진행 상태 제외), `/concepts/*` |
| `backend/apps/quizzes/{views,serializers,urls,services}.py` | `/experiments/{slug}/progress`, `/experiments/{slug}/questions`, `/questions/*`, `/me/progress`, `/me/attempts` |
| `backend/apps/{labs,quizzes}/tests/`, `backend/apps/campus/tests/`의 **새 파일** | 테스트 |

- **A 테스트 보호**: `backend/apps/campus/tests/`에는 **새 파일만** 만든다. A의 `test_presence_ws.py`는 고치지 않는다 — 깨지면 고치지 말고 멈추고 보고한다.
- **골든벨 테스트**: `quizzes.Question`이 생기면서 `apps/goldenbell/` 테스트(예: `test_admin_auth_question_source_503_and_in_memory_source_crud`)가 깨지면 고치지 말고 멈추고 보고한다(goldenbell은 A).
- 루트 `urls.py`는 F-BASE에서 앱 `urls.py`를 이미 연결해 두었다(D50). 연결이 없으면 고치지 말고 멈춰서 보고한다.
- 범위 밖(변경 요청으로): 🔒 `backend/config/`, `backend/apps/common/`, `backend/pyproject.toml`·`uv.lock`·`conftest.py`, 다른 앱(`advisor`·`goldenbell`·`assistant` 등), `docs/`, `content/`, `frontend/`.
- **하지 않는 것**: `/campus/map`(F-MAP), `/me/lab`(F-MYLAB), 추천(F-REC), 콘텐츠 동기화 `sync_content`(A — `Experiment`·`Question(source=content)`을 채우는 쪽), `GbQuestion.question_id` FK 전환(A 후속, D59), 지도교수 작업 본체(A).

## 3. 모델 (`03-database.md` 그대로 — 아래 표 외의 필드를 더하거나 빼지 않는다)
- 모든 모델은 `apps.common.models.TimeStampedModel`을 상속한다(`created_at`·`updated_at` — `03-database.md` §0, F-TA 의미 캐시가 `Experiment.updated_at`을 쓴다). 표의 `created_at`도 이것으로 얻는다.
- `type` FK(`db_column="type_key"`)의 파이썬 속성은 `type_id`다(의도). 응답 필드 이름은 `type_key`로 내보낸다(`source="type_id"`).
| 앱 | 모델 | 요점 |
|---|---|---|
| labs | `ExperimentType` | `key` PK(`cpu_scheduler`/`url_journey`/`db_index`/`hash_table`/`cache_toggle`/`panel`), `name`, `config_schema` JSON, `version` |
| labs | `Experiment` | `slug` UNIQUE, `building` FK, `type` FK(`db_column="type_key"`), `title`, `config`, `misconceptions`, `is_flagship`, `difficulty`(1~3), `content` text DEFAULT `''`, `sources` JSON DEFAULT `[]`, `content_path`, `content_hash`, `status`(`draft`/`published`), `sort_order` |
| labs | `ExperimentConcept` | `UniqueConstraint(experiment, concept)` |
| quizzes | `Question` | `experiment` FK, `key`, `kind`(`predict`/`choice`/`ox`), `body`, `choices`, `answer`, `hints`(3단계), `explanation`, `misconception` NULL, `source`(`content`/`ai_generated`), `verified`, `golden_bell_ok`. `UniqueConstraint(experiment, key)` |
| quizzes | `QuestionConcept` | `UniqueConstraint(question, concept)` |
| quizzes | `ExperimentProgress` | `UniqueConstraint(user, experiment)`, `status`, `best_score` NULL(0~100), `attempts`, `last_state` JSON, `last_visited_at` |
| quizzes | `QuizAttempt` | `user`, `question`, `context`(`experiment`/`review`/`advisor`), `answer` JSON, `is_correct`, `hint_level`(0~3), `elapsed_ms` NULL, `created_at`. 인덱스 `(user, -created_at)`, `(question, is_correct)` |
- 자연 키: `Experiment`(slug), `ExperimentType`(key), `Question`(`experiment.slug`, `key`) — `sync_content`·fixture가 쓴다.
- `on_delete`: 사용자 기록(`ExperimentProgress`·`QuizAttempt`)이 가리키는 `Question`·`Experiment`는 `PROTECT`(D40: 기록 있는 퀴즈 삭제 금지).

## 4. API (`/api/v1`, 끝 슬래시 없음, 응답 `{data, meta}`)
| 메서드·경로 | 권한 | 규칙 |
|---|---|---|
| `GET /buildings/{slug}` | 공개·캐시 | 건물 정보 + `published` 실험 목록(`sort_order`, slug 순). 실험 항목: slug·title·type_key·is_flagship·difficulty. 로그인 사용자도 같은 응답(개인 진행도는 `/me/progress`) |
| `GET /experiments/{slug}` | 공개·캐시 | 타입·기본 `config`·`content`·`sources`·`misconceptions`(id·text만)·개념 목록. `published`만, 그 외 404 (D38) |
| `GET /experiments/{slug}/questions` | 공개·캐시 | `source=content` + published 실험의 퀴즈. **`answer`·`explanation`·`hints` 제외** |
| `GET /experiments/{slug}/progress` | 로그인 | 행이 없으면 200 `{status:"not_started", best_score:null, attempts:0, last_state:null}` |
| `PUT /experiments/{slug}/progress` | 로그인 | 본문 `{status: in_progress|completed, last_state}`. 상태 후퇴 금지(`completed` 유지), `best_score`·`attempts`는 본문에서 받지 않음. `last_state`는 JSON 직렬화 4096바이트 이하 + `type`이 실험의 `type_key`와 같아야 함 → 아니면 400. `last_visited_at` 갱신 |
| `POST /questions/{id}/attempts` | 로그인 선택 | 아래 §5 |
| `GET /questions/{id}/hints/{level}` | 로그인 선택 | `level` 1~3, `{level, hint, has_next}`. 범위 밖 400. 저장 없음(D37). 비로그인은 `quiz_anon` 제한 |
| `GET /concepts` | 공개·캐시 | 전체 개념 그래프 `{concepts:[{slug,name,building_slug,origin,prerequisite_slugs}]}`, `?building_slug=` 필터(없는 slug·빈 값 400 — §6). 페이지네이션 없음(500+ 한 번에 — T4 노선도) |
| `GET /concepts/{slug}` | 공개·캐시 | 요약·출처(`sources`)·선행/후속 개념(slug·name)·관련 published 실험 |
| `GET /concepts/{slug}/videos` | 공개·캐시 | `{videos:[{youtube_id,title,channel,published_at}]}` |
| `GET /me/progress` | 로그인 | 실험별 진행 상태(`last_state` 제외), `?building_slug=`. 목록 `{progress:[...]}` |
| `GET /me/attempts` | 로그인 | 커서 페이지네이션(`DomainCursorPagination`, 기본 20·최대 100), `?experiment_slug=&is_correct=`, 최신순. `{attempts:[...]}` + `meta.next_cursor` |
- 허용 Method는 뷰마다 `http_method_names`로 제한(그 외 405). 요청 본문은 JSON만(415).
- 없는 slug·id는 404 `NOT_FOUND`. `/me/*`는 비로그인 401 `AUTH_REQUIRED`(D54). 게스트 토큰은 401.
- 에러·응답 형식은 `apps.common`의 렌더러·예외(`ValidationFailed`, `NotFound` 등)를 그대로 쓴다. 직접 형식을 만들지 않는다.
- drf-spectacular: 모든 뷰에 요청·응답 serializer를 연결해 `/api/schema/`에 정확히 나오게 한다(`manage.py spectacular --validate --fail-on-warn` 통과).

## 5. 퀴즈 채점 `POST /questions/{id}/attempts`
- 본문 `{answer, context, hint_level, elapsed_ms?}`. `context`는 `experiment`/`review`/`advisor`, `hint_level` 0~3, `elapsed_ms` 0 이상 정수.
- 채점: `predict`·`choice`는 문자열 일치(선택지에 없는 값은 400), `ox`는 bool. 응답 `{is_correct, answer, explanation, misconception}`.
- 대상 퀴즈: `verified=true`이고 실험이 published인 것만. 그 외 404.
- **로그인**: 한 트랜잭션에서 `QuizAttempt` 저장 → `context=experiment`면 `ExperimentProgress` 갱신(`attempts` +1, `best_score` 재계산 = `round(100 × 맞힌 적 있는 서로 다른 퀴즈 수 ÷ 그 실험의 퀴즈 수)`, 분자는 `context=experiment`만, 상태가 `not_started`면 `in_progress`) → `transaction.on_commit`으로 지도교수 작업 발행.
  - 발행: **이메일 인증 사용자만**, 공용 `apps.common.tasks.publish_on_commit(celery_app.signature("advisor.run_for_attempt"), attempt_id)` — 커밋 후 발행·trace_id 전파·브로커 오류 로그 처리를 공용 함수가 한다(`transaction.on_commit`을 직접 쓰지 않음). 작업은 **이름으로** 지정한다(`advisor` 코드를 import하지 않음).
- **비로그인**: 저장·발행 없이 채점만. `enforce_ip_rate_limit(request, "quiz_anon", settings.QUIZ_ANON_RATE_LIMIT_PER_MIN)` → 초과 429 `RATE_LIMITED` + `Retry-After`, 응답에 `X-RateLimit-Remaining`.

## 6. 공개 GET 응답 캐시 (D36·D54 — 9개 중 이 PR에 해당하는 6개)
대상: `/buildings/{slug}`, `/experiments/{slug}`, `/experiments/{slug}/questions`, `/concepts`, `/concepts/{slug}`, `/concepts/{slug}/videos` (+ `/campus/map`은 F-MAP, `/library/docs*`는 A).
- **공용 도구 `apps.common.cache`(A 선행 PR #41, `backend/CLAUDE.md`에 같은 규칙)만 쓴다.** 아래 예시 그대로 적용한다.
```python
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.common.cache import cached_public_get

class ConceptListView(APIView):
    authentication_classes = []           # 캐시하는 뷰는 인증 없음 + AllowAny (개인화 금지)
    permission_classes = [AllowAny]

    @cached_public_get("labs", query_params=("building_slug",))  # 가장 안쪽, 뷰가 실제로 읽는 파라미터만
    def get(self, request):
        return Response({"concepts": list_concepts(request.query_params.get("building_slug"))})

# 이 PR에서 scope: /buildings/{slug}만 "campus", 나머지 5개는 "labs"
# 쿼리 없는 경로: @cached_public_get("labs") 또는 @cached_public_get("campus")
# 함수 뷰 순서: @api_view(["GET"]) → @authentication_classes([]) → @permission_classes([AllowAny]) → @cached_public_get(...)
```
- **scope**: 건물(`/buildings/{slug}`)은 `campus`, 실험·퀴즈·개념(`/experiments/*`, `/concepts*`)은 `labs`.
- **`query_params`**: 뷰가 실제로 읽는 쿼리 파라미터만 적는다(`/concepts` → `("building_slug",)`, 나머지는 생략). 목록에 없는 파라미터나 128자를 넘는 값이 오면 도구가 캐시를 건너뛴다. 512KB를 넘는 본문과 2xx가 아닌 응답은 저장하지 않는다.
- **`/concepts?building_slug=` 값 검증**: 없는 건물 slug는 **400 `VALIDATION_FAILED`**로 돌려준다(필터를 무시하고 전체 목록을 돌려주면 값마다 약 80KB짜리 캐시 키가 쌓인다 — 검수 실측 200값 → 16MB). 빈 값(`?building_slug=`)도 400.
- **무효화**: 콘텐츠를 바꾸는 쪽(`sync_content` 등)은 커밋 뒤 `transaction.on_commit(invalidate)`로 **전체**를 비운다(`invalidate()` 인자 없음). `/buildings/{slug}`는 `campus` scope지만 실험 목록을 담고 있으므로 `labs`만 비우면 안 된다. 반영은 최대 TTL(60초)만큼 늦을 수 있다.
- Django 캐시(`django.core.cache`)·`django_redis`·`delete_by_prefix`를 직접 쓰지 않는다. 앱에 따로 캐시 파일을 만들지 않는다.
- 캐시하는 경로는 로그인 여부와 관계없이 같은 응답이어야 한다(개인 데이터 섞지 않음 — 개인 진행도는 `/me/progress`).

## 7. 테스트 (pytest-django) — 엔드포인트마다 정상 + 401/403/400/404/409 해당 항목
1. 모델 제약: Unique·자연 키, 기록 있는 `Question` 삭제 → `ProtectedError`.
2. 공개 조회: published만 노출(draft 404), 퀴즈 목록에 `answer`·`hints`·`explanation`이 **없음**, `ai_generated` 퀴즈 제외, 개념 그래프 `prerequisite_slugs`·`?building_slug=`.
3. 진행 상태: 없음 → `not_started`, PUT 후 조회, `completed → in_progress` 후퇴 금지, `last_state` 4097바이트 400, `type` 불일치 400, 비로그인 401, `best_score` 본문 무시.
4. 채점: 정답·오답, 선택지 밖 400, `hint_level` 4 → 400, 로그인 시 저장·`best_score` 계산(3문제 중 2개 맞힘 → 67, 같은 문제 두 번 맞혀도 분자 1), `context=review`는 `best_score`에 영향 없음, 이메일 인증 사용자만 `send_task` 호출(`django_capture_on_commit_callbacks`로 확인 + 발행 대상 모킹), 비로그인은 저장 없음, 비로그인 31번째 요청 429 + `Retry-After`.
5. 힌트: 1~3 정상, `has_next`, 0·4 → 400, 비로그인 제한.
6. `/me/attempts`: 커서 2페이지, 잘못된 커서 400, 필터, 남의 기록 안 보임.
7. 캐시: 비로그인 두 번째 요청이 DB를 치지 않음(`django_assert_num_queries(0)`), 캐시 끄기는 `get_redis().set(cache_off_key(), "1", ex=30)`로 설정해 우회 확인, DB를 바꾼 뒤 `django_capture_on_commit_callbacks(execute=True)` 안에서 `transaction.on_commit(invalidate)`가 실행되면 새 값(`sync_content`는 아직 없고 이 PR 범위 밖 — 찾지 않는다), `/concepts?building_slug=없는값` 400. **캐시 정리 코드는 쓰지 않는다**(루트 `backend/conftest.py`가 테스트마다 비운다, `delete_by_prefix` 금지).
8. Method 제한 405, 잘못된 `Content-Type` 415.

## 8. 검증 (모두 통과한 결과를 보고)
```bash
cd backend
uv run ruff check .
uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py spectacular --file /dev/null --validate --fail-on-warn
uv run pytest apps/campus apps/labs apps/quizzes
uv run pytest
```
- Postgres·Redis가 필요하면 `docker compose up -d db redis`. `docker compose down` 금지, 메인 DB 초기화·삭제 금지.
- 실패한 검사는 "통과"라고 쓰지 않는다. 출력과 원인 추정을 그대로 보고한다.

## 9. 커밋 (Conventional Commits, 의미 단위 — 각 커밋에서 테스트 통과)
1. `feat(F-LAB): 실험·실험 타입·퀴즈·진행 기록 모델`
2. `chore(F-LAB): labs 0002·quizzes 0001 마이그레이션` (🔒 A 승인 범위)
3. `feat(F-LAB): 건물·실험·개념 공개 조회 API + 응답 캐시`
4. `feat(F-LAB): 진행 상태 조회·저장 API`
5. `feat(F-LAB): 퀴즈 채점·힌트 API (비로그인 제한, 지도교수 작업 발행)`
6. `feat(F-LAB): /me/progress, /me/attempts`
- `git add -A` 금지. 커밋 메시지·코드·주석에 AI 도구 서명(Co-Authored-By, "Generated with …")을 넣지 않는다. 테스트에 비밀값처럼 보이는 문자열을 넣지 않는다(gitleaks).

## 10. 완료 보고 (AGENTS.md §8 형식) + 이 작업의 필수 항목
1. 브랜치·커밋 SHA·push 여부
2. 구현 요약 (엔드포인트별)
3. 명세에 없어서 정한 것(D 후보): 응답 캐시 대상 경로·scope 이름, `/concepts?building_slug=` 없는 값·빈 값 400(`04-api.md`에 아직 없음), `/buildings/{slug}` 실험 항목 필드, `/concepts` 페이지네이션 없음, `last_state` `type` 검사, 지도교수 작업을 이름으로 발행
4. 검증 결과(명령별, 테스트 개수)
5. **변경 요청 (A에게)**:
   - 🔒 `labs 0002`·`quizzes 0001` 마이그레이션 승인
   - `sync_content` 후 `transaction.on_commit(invalidate)`로 전체 무효화
   - ~~`advisor.run_for_attempt` 작업 이름·인자(`attempt_id`) 확정~~ → 해결: A가 명세를 `attempt_id` 하나로 바꿈(M4)
   - `quizzes.Question` 준비 완료 → `GbQuestion.question_id` FK 전환·`/admin/golden-bell/questions` 503 해제(D59)
   - `sync_content`가 `Experiment`·`ExperimentType`·`Question(source=content)`·`ExperimentConcept`를 채우도록 연결
6. 남은 일: S13 실험 화면, S12 3D 연구실, S14 결과(+F-REC), `/campus/map`(F-MAP), `/me/lab`(F-MYLAB), 시연용 실험 데이터(콘텐츠 24개는 `content/`에 아직 없음)
