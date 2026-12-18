# AGENTS.md — 에이전트 공용 규칙 (Antigravity 등)

이 파일은 구현을 맡는 에이전트(주로 Antigravity, Gemini 4 Neon)가 **이 파일 하나만 읽어도 지킬 수 있게** 쓴 규칙이다.
작업 지시서와 이 파일이 다르면 **작업 지시서**를, v1 시절의 `CLAUDE.md`와 이 파일이 다르면 **이 파일**을 따른다.
그래도 판단이 안 서면 추측하지 말고 멈추고 질문한다(Orca 작업자는 `ask`).

## 1. 지금 상태 (2026-12-11 기준)

- 프로젝트: AI 기반 인터랙티브 CS 실험 캠퍼스(SSAFY 13회차 관통, 2인). 발표 12/24 오전, **기능 동결 12/20**.
- **v2 전환 중**: SSAFY 템플릿 조건(백엔드 Django, 프론트 Vue 또는 Vanilla JS)에 맞춰 다시 만든다.
  - v1(FastAPI 4개 서비스 + React)은 태그 `v1-fastapi`와 `archive/v1-*` 브랜치에 보관돼 있다.
    **설계·로직은 v1에서 옮겨 쓰되, v1 디렉토리(`services/`, `apps/web/`, `packages/common/`)를 새 코드에서 import하지 않는다.**
  - v2 명세: `docs/spec/`(v2 반영 PR 이후). 그 전에는 작업 지시서에 붙은 명세 발췌를 따른다.
- 저장소: GitHub `ho0829-ui/pjt-fin`이 주 개발 위치. 제출은 GitLab `13-pjt`(조장이 매일 올린다). 에이전트는 GitLab에 push하지 않는다.

## 2. 역할

| 누가 | 하는 일 |
|---|---|
| A 최재호(조장) | Django 뼈대·설정·CI(F-BASE), 배포, 인증, 조교, 지도교수, 실시간, 골든벨, 관제실, 도서관, 라운지. 공용 영역 소유, 모든 PR 최종 승인 |
| B 최기영 | Vue 셸·디자인 시스템, 지도·연구실, 실험·퀴즈, 시뮬레이터, 단말기, 내 연구실, 학회장·팔로우, 추천, 학습 데이터 수집 |
| 구현 에이전트(agy) | 작업 지시서의 [범위]만 구현하고 커밋한다. 리뷰·병합은 하지 않는다 |
| 검수(Claude Opus 5.5) | PR 리뷰. 조정자가 테스트를 다시 돌려 확인한 뒤 병합 |

## 3. 절대 규칙

- **수정 범위 = 작업 지시서의 [범위].** 범위 밖 파일을 고쳐야 하면 고치지 말고 완료 보고에 "변경 요청"으로 남긴다.
- 🔒 **공용 영역**은 A의 작업 지시서가 [범위]로 명시할 때만 수정한다:
  `docs/spec/`, `docs/ownership.md`, `docs/handoff-checklist.md`, API 계약 문서(`docs/openapi/`), DB 마이그레이션(`backend/apps/*/migrations/`), 공용 설정(`backend/config/`), 공용 앱(`backend/apps/common/`), `content/_template.md`, `content/_buildings.yaml`, `infra/`, CI(`.github/`), `docker-compose.yml`, `.env.example`, `.pre-commit-config.yaml`, `scripts/`(단 `scripts/verify-content*`는 B), `AGENTS.md`, 모든 `CLAUDE.md`, `README.md`.
- 비밀값(키·토큰·비밀번호, GMS 키 포함)을 코드·로그·커밋·출력·보고서에 넣지 않는다. 환경 변수로만 읽는다.
  - 테스트에도 비밀처럼 보이는 문자열 리터럴을 쓰지 않는다(gitleaks가 모든 브랜치를 검사). 필요하면 `secrets.token_urlsafe()`로 만든다.
- 커밋 금지: `.env`(`.env.example`만 커밋), `*.tfstate`, `*.tfvars`, `*.pem`, 대용량 바이너리(`.blend`, `.glb` 원본, 영상), `node_modules/`, 빌드 결과물.
- 사람의 명시적 승인 없이 실행 금지: `git push --force`, `rm -rf`, DB 초기화·삭제, `terraform apply/destroy`, AWS 리소스 생성·삭제.
- 테스트를 통과시키려고 테스트를 지우거나, skip하거나, 기대값을 약화하지 않는다.
- 새 의존성을 추가하면 완료 보고와 PR 설명에 **이유**를 적는다. 쓰지 않는 의존성은 넣지 않는다.

## 4. 로컬 환경 안전 규칙 (여러 작업자가 한 Mac을 같이 쓴다)

- Docker의 Postgres(`campus-postgres`)·Redis는 모든 worktree가 공유한다.
  - **메인 DB `campus`는 건드리지 않는다.** 자기 worktree DB(`campus_<worktree 이름>`)만 쓴다.
  - 테스트는 `campus_test_*` 이름의 DB만 만들고, 끝나면 자기가 만든 것만 지운다. 다른 작업자의 `campus_test_*`는 건드리지 않는다.
  - Redis는 자기 슬롯의 DB 번호만 쓴다. `FLUSHDB`·`FLUSHALL` 금지(키 삭제는 자기 접두사·자기 테스트 키만).
  - `docker compose down`, `down -v`, 컨테이너·볼륨 삭제 금지.
- 포트는 지시서의 슬롯 규칙(기본 포트 + 슬롯×10)을 따른다. 포트가 이미 쓰이고 있으면 그 프로세스를 죽이지 말고 다른 포트를 쓰고 보고한다.
- 자기가 띄운 프로세스는 작업이 끝나면 정리한다. 남이 띄운 프로세스는 건드리지 않는다.
- 다른 worktree의 파일을 수정하지 않는다.

## 5. Git

- 브랜치: 지시서가 정해 준 이름. 없으면 `feat/<기능·화면 ID>-<설명>`, `fix/…`, `docs/…`.
- 커밋: Conventional Commits(`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`). 테스트가 통과하는 의미 단위로 나눈다. 제목은 한국어 가능, 무엇을·왜가 드러나게.
- `git add -A`로 한꺼번에 담지 말고 의도한 파일만 담는다. 커밋 전에 `git status`와 `git diff --cached`로 확인한다.
- **push는 지시서가 허락할 때만**, 일반 push만. 이미 push한 커밋은 amend·rebase하지 않는다.
- main에 직접 커밋하지 않는다. PR 생성·병합은 조정자가 한다(지시서가 따로 시키지 않는 한).

## 6. v2 기술 규칙

> 강사 확인(Channels·Celery·TresJS 허용 여부)과 F-BASE 뼈대 PR 이후 확정한다. 그 전에는 작업 지시서를 따른다.

- 백엔드: Python 3.11, Django 5.2 + Django REST Framework, `backend/`(설정 `backend/config/`, 앱 `backend/apps/<앱>/`).
  - 실시간: Django Channels(Redis 채널 레이어). 비동기 작업: Celery + Redis.
  - Celery 작업(D56): 본문은 **서비스 함수 + 얇은 Celery 래퍼**로 분리하고, `acks_late=True`·`task_reject_on_worker_lost=True`·`transaction.on_commit` 발행·일시 장애만 지수 백오프 최대 3회 재시도(실패는 Redis `dlq:<task>`)를 지킨다.
  - 설정은 `python-dotenv`로 `.env`에서 읽는다. 기본값에 비밀값 금지. 키 이름은 `.env.example`에 추가(A 범위일 때).
  - 마이그레이션은 앱별 Django migrations. 모델을 바꾸는 작업은 지시서에 마이그레이션이 [범위]로 있을 때만 만든다.
  - API 문서는 drf-spectacular(OpenAPI 3)가 만든다.
- FastAPI: **AI 프록시 서비스에서만** 쓴다(템플릿 예외 조항 "Proxy 서버를 사용하는 경우에 한해 FastAPI 사용 가능"). 범위·경계는 v2 명세를 따른다.
- 프론트: Vue 3(Composition API, `<script setup>`), Vite, Vue Router, Pinia, Axios, Bootstrap 5.3 + 디자인 토큰(CSS 변수), 3D는 Three.js(TresJS는 확인 후). `frontend/`.
  - `VITE_` 변수는 빌드에 포함돼 공개된다. 공개해도 되는 값(API 주소 등)만 넣는다. 비밀 키가 필요한 외부 API는 백엔드가 대신 호출한다.
- API 공통 규칙:
  - REST는 `/api/v1/` 아래 리소스 복수 명사 + 관계(`/experiments/{slug}/questions`)로 두고 **끝 슬래시 없음**(`APPEND_SLASH=False`, `DefaultRouter(trailing_slash=False)`). WebSocket은 `/ws/` 아래 **끝 슬래시 있음**(D54).
  - Method: 조회 GET, 생성 POST, 단일 리소스 전체 교체 PUT, 부분 수정 PATCH, 삭제 DELETE. ViewSet의 `http_method_names`로 허용 Method를 제한한다.
  - 상태 코드: 200·201·202·204·400·401·403·404·405·409·423·429·500·503(`503`은 의존성 준비 실패 `SERVICE_UNAVAILABLE`, AI 프록시 장애 `AI_UNAVAILABLE`로 구분).
  - 성공 응답은 `{"data": ..., "meta": {}}`(`meta`는 항상 객체, 204는 본문 없음).
  - 에러 본문은 `{"error": {"code", "message", "details", "trace_id"}}` 하나로 통일한다(검증 실패 `details`는 DRF 필드 매핑 `{"field": ["메시지"]}`·`non_field_errors`, 응답 헤더 `X-Request-ID` = 서버 생성 `tr_<hex>` = `trace_id`, 클라이언트 `X-Request-ID`는 로그 `client_request_id`로만 기록).
  - 목록은 커서 페이지네이션(기본 20, 최대 100). `next_cursor`는 URL-safe base64 불투명 토큰이며 형식 오류·조작 시 400 `VALIDATION_FAILED`.
- 시간: 저장·API는 UTC(ISO 8601). "오늘"·일일 한도의 날짜 경계는 **KST 서비스 날짜**.
- 로그에 비밀값·토큰·비밀번호·이메일 원문을 남기지 않는다.

## 7. 완료 전 검증

지시서의 검증 명령을 모두 돌리고, 통과한 결과를 보고한다. 지시서에 없으면 최소한:

- 백엔드: 테스트(pytest), `ruff check`, `ruff format --check`, `python manage.py makemigrations --check --dry-run`(모델 변경이 없거나 마이그레이션이 이미 포함됐는지).
- 프론트: 린트, 단위 테스트(Vitest), 빌드.
- 새 기능마다 테스트를 1개 이상 추가한다. 정상 경로만이 아니라 권한(401·403)·검증 실패(400)·충돌(409)도 확인한다.
- 실패한 검사가 있으면 "통과"라고 쓰지 않는다. 실패 출력과 원인 추정을 그대로 보고한다.

## 8. 완료 보고 형식

1. 브랜치와 커밋 SHA 목록(push 여부)
2. 구현 요약(파일·기능별)
3. 명세가 말하지 않은 부분을 채운 결정(D 후보) — 무엇을, 왜
4. 검증 결과(명령별 통과·실패와 숫자)
5. [범위] 밖 변경 또는 변경 요청(공용 영역·명세·상대 담당)
6. 남은 일·알려진 문제

작업 일지 `docs/worklog/<jaeho|giyoung>/YYYY-MM-DD.md`(KST)는 기능 PR에 넣지 않고 **일지 전용 PR로만** 올린다(A·B 공통, D62; 일지 전용 지시서가 `[범위]`로 줄 때만 덮어쓰지 않고 **추가**, 형식은 `docs/worklog/_template.md`).

## 9. 용어

| 용어 | 뜻 |
|---|---|
| 연구동 (lab) | 학습 분야 건물: 운영체제, 네트워크, DB, 자료구조 |
| 시설 (facility) | 기능 건물: 관제실, 대강당, 도서관, 라운지, 학회장, 내 연구실, 모의 면접장(예정) |
| 실험 | 실험 타입 + 설정값(`config`). 시뮬레이터 4종(cpu_scheduler, url_journey, db_index, hash_table) + panel |
| 조교 | RAG 질의응답 AI. 힌트 3단계(되묻기 → 개념 힌트 → 정답) |
| 지도교수 | 학습 에이전트. 오개념 재현 과제, 간격 반복 복습 |
| 연구원 단말기 | 스마트폰 UI. 데스크톱은 오버레이, 모바일은 전체 화면 |
| 골든벨 | 대강당 실시간 CS 퀴즈(게스트 참여 가능) |
| 화면 ID / 기능 ID | S01·T1·G1·A1·E01 등 / F-AUTH·F-GB 등. 브랜치·커밋·PR에 붙인다 |
