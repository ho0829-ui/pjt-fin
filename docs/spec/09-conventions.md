# 09. 코드·협업 규칙 (v2)

> 에이전트 공용 규칙의 원천은 루트 [`AGENTS.md`](../../AGENTS.md)다. 이 문서는 스택별 코드·협업 규칙을 정리한다.

## Python (`backend/`, `ai-proxy/`)
- **버전·도구**: Python 3.11, `uv`(`pyproject.toml`·`uv.lock`), `ruff`(lint + format), `pytest-django`.
  - 제출·배포용 `backend/requirements.txt`를 `uv export`로 동기화한다(CI에서 `pyproject.toml`/`uv.lock`과 일치 검사 — D50).
- **프레임워크**: Django 5.2 + Django REST Framework + Django Channels(`channels-redis`, Daphne) + Celery + beat.
  - FastAPI는 **내부 전용 `ai-proxy/`에서만** 사용한다(D47). v1 디렉토리(`services/`, `apps/web/`, `packages/common/`)는 새 코드에서 import하지 않는다.
- **앱 경계 규칙 (13앱, D50)**:
  - `backend/config/`(settings·루트 `urls.py`·`asgi.py`·`celery.py`)와 `backend/apps/common/`은 F-BASE에서 미리 연결한다. 이후 PR은 자기 담당 앱(`backend/apps/<앱>/`)만 수정한다.
  - 계층: `views/serializers → services → models/queries`. ViewSet·APIView에는 검증·권한·호출만 두고 비즈니스 로직은 `services.py`에 둔다.
  - `ViewSet`의 `http_method_names`로 허용 Method(`GET`·`POST`·`PUT`·`PATCH`·`DELETE`)를 명시적으로 제한한다(F1304). REST 경로는 끝 슬래시 없음(`APPEND_SLASH=False`, `DefaultRouter(trailing_slash=False)`), WS는 끝 슬래시 있음(D54).
- **Celery 작업 작성 규칙 (D56)**:
  - 작업 본문은 **"서비스 함수 + 얇은 Celery 래퍼"**로 분리한다(미결 1에서 Django 관리 명령 소비자로 전환하기 쉽게).
  - 모든 작업에 `acks_late=True`, `task_reject_on_worker_lost=True`, 브로커 `visibility_timeout` ≥ 최장 작업을 적용한다.
  - DB 변경 뒤 발행은 `transaction.on_commit`에서 수행하고, 발행 실패는 로그만 남기고 API 응답은 성공한다. 일시 장애만 지수 백오프 최대 3회 재시도하고 실패는 Redis `dlq:<task>` 목록에 남긴다.
- **설정·보안 (NF1302)**: `python-dotenv`로 `.env`에서 읽는다. 기본값에 비밀값 금지. 키 이름은 `.env.example`에 추가(A 범위).
- **에러·응답·추적 (D50 · F-BASE PR #34)**:
  - 성공 응답은 `{"data": ..., "meta": {}}` — `meta`는 항상 객체(목록이 아니면 `{}`, 커서 목록은 `next_cursor` 포함, 마지막 페이지는 `null`), 204는 본문 없음.
  - `next_cursor`는 URL-safe base64 불투명 토큰이며 형식 오류·조작 시 `400 VALIDATION_FAILED`.
  - 에러는 `apps.common.exceptions`가 `{"error": {"code", "message", "details", "trace_id"}}`로 통일한다. 검증 실패 `details`는 DRF 필드 매핑 형식(`{"field": ["메시지"]}`, 중첩 dict, 필드 밖 `non_field_errors` — v1의 `details.errors[]`에서 변경). 요청 본문 크기 초과·의심 요청도 `400 VALIDATION_FAILED`, 비로그인은 `401 AUTH_REQUIRED` + `WWW-Authenticate: Bearer`. 503은 의존성 준비 실패 `SERVICE_UNAVAILABLE`와 AI 프록시 장애 `AI_UNAVAILABLE`로 구분한다.
  - 추적 ID: 서버가 항상 `tr_<hex>`를 생성해 응답 헤더 `X-Request-ID`와 에러 본문 `trace_id`에 같은 값으로 싣는다(v1 `X-Trace-Id` 대체). 클라이언트가 보낸 `X-Request-ID`는 응답 헤더·`trace_id`에는 쓰지 않고 로그의 `client_request_id`로만 남긴다.
- **로그**: JSON, `trace_id` 필수. 비밀값·토큰·비밀번호·이메일 원문 로그 금지.
- **마이그레이션**: 앱별 Django migrations(`backend/apps/<앱>/migrations/`). 복합 PK 금지(`BigAutoField` + `UniqueConstraint`, D53). 🔒 공용 영역이므로 F-BASE·최재호(A) 지시서로만 생성한다. 커밋 전 `python manage.py makemigrations --check --dry-run` 확인.

## 시간 (D34 · D50)
- 저장·API: UTC (`TIME_ZONE = "UTC"`, ISO 8601).
- 날짜 경계("오늘", 일일 한도, 작업 일지 파일명): **서비스 날짜 = KST**. 백엔드는 `apps.common.time.service_date()`만 사용한다.
- 화면 표시: KST.

## 프론트 (`frontend/`)
- **스택**: Vue 3(Composition API, `<script setup>`), TypeScript, Vite, Vue Router, Pinia, Axios, Bootstrap 5.3 + 디자인 토큰(CSS 변수), Three.js(TresJS는 미결 1 확인 후).
- **품질 도구**: Vitest(단위 테스트), ESLint(린트), `vite build`.
- **환경 변수 (NF1302)**: `VITE_` 변수는 빌드에 포함되어 공개된다. API 주소 등 공개 값만 넣고, 비밀 키가 필요한 외부 API는 Django가 대신 호출한다.
- **API 타입 생성**: `drf-spectacular`가 내보내는 OpenAPI 스키마(`/api/schema/`)에서 생성한다(손으로 중복 타입 작성 최소화).
- **폴더 구조**: `src/views/`(화면 ID별 폴더/뷰), `src/components/`(공용 UI), `src/simulators/`(순수 TS 엔진 재사용), `src/three/`, `src/router/`, `src/stores/`, `src/api/`.
  - 모든 화면 라우트(43개)는 `src/router/`(B, F-SHELL)에 미리 등록해 둔다.

## API 계약·스키마 규칙 (D50)
1. API 계약의 원천은 `drf-spectacular`(`/api/schema/`)다. Serializer·ViewSet에 `@extend_schema`로 요청·응답·에러를 명시한다.
2. 응답 형식(`{data, meta}`), 에러 형식(`{error: {code, message, details, trace_id}}`), 커서 페이지네이션은 `04-api.md` §0을 따른다.
3. 실험 타입 `config` 계약 원천은 계속 `docs/openapi/schemas/experiment-types/*.json`이다(`11-experiment-types.md`).

## Git·제출·리뷰 (D48 · D49 · NF1301)
| 항목 | 규칙 |
|---|---|
| 저장소 | **GitHub `ho0829-ui/pjt-fin`** 이 주 개발 위치(PR·CI·리뷰). 조장이 매일 09:00 KST에 `main`과 태그를 **GitLab `13-pjt`** 로 히스토리 그대로 push. GitLab `main`은 조장 동기화 전용이며 팀원은 직접 push하지 않는다(에이전트도 GitLab push 금지) |
| 브랜치 | GitHub Flow. `feat/<기능·화면 ID>-<설명>`, `fix/…`, `docs/…` (예: `feat/F-REC-recommendation-api`, `feat/S26-lounge-detail`) |
| 커밋 | Conventional Commits (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`). 테스트가 통과하는 의미 단위로 분할. `git add -A` 금지 |
| PR | 작게(하나의 PR = 하나의 화면/기능). 템플릿: 무엇을 / 왜 / 관련 화면·기능 ID / 테스트 방법 / 스크린샷 |
| 머지 | GitHub `main` ruleset: PR 필수, 승인 1명, CI 필수, force push·삭제 금지, Squash 병합 |
| 리뷰 흐름 (D49) | 구현: **Antigravity(Gemini 4 Neon)** 작업자 → 검수(A·B PR 리뷰): **Claude Opus 5.5** → 조정자 테스트 재검증 → **최재호(A) 최종 승인·병합**. 변경 파일 목록을 `docs/ownership.md`와 대조하고 테스트 삭제·skip 여부를 먼저 확인 |
| 작업 일지 | `docs/worklog/<jaeho\|giyoung>/YYYY-MM-DD.md`(KST). 지시서가 [범위]로 줄 때만 **추가**(덮어쓰기 금지) |
| 문제 기록 | 브랜치 충돌·되돌리기 등 Git 이슈는 작업 일지에 원인을 남기고 제출 시 README에 정리(NF1301) |

## 완료 기준 (DoD)
1. 명세(화면 ID, 기능 ID, API)대로 동작
2. 로딩 / 비어 있음 / 에러(+AI 화면은 예산 초과·목업 모드) 상태 처리
3. 새 기능마다 테스트 1개 이상 추가(정상 + 401/403/400/409 검증)
4. 린트·포맷·테스트·빌드·마이그레이션 체크 통과
5. 범위 밖 수정이 필요하면 직접 고치지 않고 완료 보고에 변경 요청으로 남김

## 에이전트 작업 지시 템플릿
```text
[작업] F-REC 실험 추천 API — 4신호 가중합 + 클릭 로그
[명세] docs/spec/01-scope.md (실험 추천), docs/spec/04-api.md (실험 추천·관심사)
[범위] backend/apps/recommendations/ 만 수정 (docs/ownership.md 기준)
[완료 기준] GET /api/v1/recommendations, POST /api/v1/recommendations/{log_id}/clicks, PUT /api/v1/me/interests, 콜드 스타트·완료 제외·다양성 보정, pytest-django·ruff 통과
[금지] backend/config/·마이그레이션·타 앱 직접 수정
[기록] 완료 보고는 AGENTS.md §8 형식
```
