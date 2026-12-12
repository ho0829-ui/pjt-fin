# [서비스 이름] — AI 기반 인터랙티브 CS 실험 캠퍼스

> 시뮬레이터로 직접 실험하고, AI 조교·지도교수와 맞춤형 실험 추천이 이해를 이끄는 CS 학습 플랫폼.
> Django 5.2 + DRF, Vue 3 SPA + Bootstrap 5.3 + Axios, Django Channels·Celery, 내부 전용 FastAPI AI 프록시로 구현한다.

SSAFY 13회차 최종 관통 프로젝트 (2인: 최재호 조장 · 최기영) · 기능 동결: **2026-12-20** · 발표 준비 완료: **2026-12-24 오전**

---

## 문서 지도 (v2 — 새 세션은 이 순서로 읽는다)

| 순서 | 문서 | 내용 |
|---|---|---|
| 1 | [`AGENTS.md`](AGENTS.md) | **에이전트 공용 규칙 원천** (절대 규칙, 로컬 격리, Git, v2 기술 규칙, 완료 보고) |
| 2 | [`CLAUDE.md`](CLAUDE.md) | 프로젝트 개요, 팀·작업 방식, DoD, 용어 |
| 3 | [`docs/ownership.md`](docs/ownership.md) | 경로별 담당 (🔒 공용 영역, Django 13앱, Vue 뷰, `ai-proxy/`) |
| 4 | [`docs/handoff-checklist.md`](docs/handoff-checklist.md) | v2 시작 전 체크리스트, 주의사항, 미정 항목 |
| 5 | [`docs/spec/00-overview.md`](docs/spec/00-overview.md) | 프로젝트 요약, 관통 요구사항 대응, 결정 기록(D01~D57), 미결 목록 |
| 6 | [`docs/spec/01-scope.md`](docs/spec/01-scope.md) | 연구동·시설, 요구사항 표(F1301~F1319·NF1301~NF1311), 추천·실데이터·범위 축소 순서 |
| 7 | [`docs/spec/02-architecture.md`](docs/spec/02-architecture.md) | v2 시스템 아키텍처, 저장소 구조, 로컬 worktree 격리, ADR |
| 8 | [`docs/spec/03-database.md`](docs/spec/03-database.md) | Django 13앱·모델 대응표, DB 스키마, Redis 키 |
| 9 | [`docs/spec/03-database-erd.md`](docs/spec/03-database-erd.md) | ERD (Mermaid 테이블 관계도) |
| 10 | [`docs/spec/04-api.md`](docs/spec/04-api.md) | REST(`/api/v1/`), WebSocket(`/ws/`), AI 프록시(내부 전용), Celery 비동기 작업 |
| 11 | [`docs/spec/05-screens.md`](docs/spec/05-screens.md) | 43개 화면 목록 (Vue Router 경로 ↔ API ↔ 담당) |
| 12 | [`docs/spec/06-ai.md`](docs/spec/06-ai.md) | 조교(RAG)·지도교수(에이전트)·D47 AI 프록시 경계·목업 모드·GMS 점검 |
| 13 | [`docs/spec/07-design-guide.md`](docs/spec/07-design-guide.md) | Bootstrap 5.3 + 디자인 토큰(CSS 변수), 시각 언어, 물리적 비유, 3D 규칙 |
| 14 | [`docs/spec/08-performance.md`](docs/spec/08-performance.md) | 성능 목표, k6 부하 테스트, 시연 시나리오 |
| 15 | [`docs/spec/09-conventions.md`](docs/spec/09-conventions.md) | Python(Django)·Vue 3·API·Git·리뷰·DoD 규칙 |
| 16 | [`docs/spec/10-roles-schedule.md`](docs/spec/10-roles-schedule.md) | 역할 분담(A·B), 일정(12/11~12/24), 제출 산출물 |
| 17 | [`docs/spec/11-experiment-types.md`](docs/spec/11-experiment-types.md) | 실험 타입별 설정 형식 (`docs/openapi/schemas/experiment-types/` 공용 계약) |

- v1 문서 아카이브 (FastAPI 4서비스 + React 19): [`docs/v1/README.md`](docs/v1/README.md) · [`docs/v1/spec/`](docs/v1/spec/) · [`docs/v1/first-session-prompts.md`](docs/v1/first-session-prompts.md)
- v2 명세 초안(최기영): [`docs/planning/v2-spec-draft-giyoung.md`](docs/planning/v2-spec-draft-giyoung.md)
- 디자인 시안: [`docs/design/mockups/`](docs/design/mockups/) · 이미지 프롬프트: [`docs/design/prompts.md`](docs/design/prompts.md)
- 실험 콘텐츠 규칙·템플릿: [`content/CLAUDE.md`](content/CLAUDE.md) · [`content/_template.md`](content/_template.md)
- 작업 일지(사람별): `docs/worklog/jaeho/`, `docs/worklog/giyoung/`

---

## 로컬 실행 안내 (v2)

- 로컬 인프라(Postgres 16 `pgvector`, Redis, Mailpit)는 메인 체크아웃에서 `docker compose up -d`로 머신당 1벌만 공유하고, worktree마다 별도 DB(`campus_<worktree 이름>`)·Redis DB 번호·포트 슬롯을 사용한다([`docs/spec/02-architecture.md`](docs/spec/02-architecture.md)).
- **백엔드 실행 방법**: [`backend/README.md`](backend/README.md) 참고 (`cd backend && uv sync --locked && uv run python -m config.daphne_server -b 0.0.0.0 -p ${BACKEND_PORT:-8000} config.asgi:application`).
- **AI 프록시 실행 방법**: [`ai-proxy/README.md`](ai-proxy/README.md) 참고 (`cd ai-proxy && uv sync --locked && uv run uvicorn app.main:app --host 127.0.0.1 --port ${AI_PROXY_PORT:-8001} --reload`, GMS 연결 점검은 `uv run python -m app.check`).
- **프론트엔드 실행 방법**: F-SHELL Vue 3 뼈대 PR 병합 후 `frontend/README.md`를 참고한다.

---

## 관통 프로젝트 제출 README (발표 전 작성 예정)

> 아래 목차는 최종 제출(GitLab `13-pjt`) 전에 실제 구현 결과·스크린샷·수치로 채운다.

### 1. 팀원 정보 및 업무 분담
- *(작성 예정 — A 최재호(조장) / B 최기영 역할 및 기능 ID별 분담 요약)*

### 2. 목표 서비스 및 실제 구현 정도
- *(작성 예정 — F1301~F1319, NF1301~NF1311 요구사항 번호별 구현 체크표)*

### 3. 데이터베이스 ERD
- *(작성 예정 — `django-extensions graph_models` ERD 이미지 + [`docs/spec/03-database-erd.md`](docs/spec/03-database-erd.md) 요약)*

### 4. 추천 알고리즘 설명 (F1301)
- *(작성 예정 — 선수 개념 0.35 · 오개념 보강 0.30 · 아이템 기반 협업 필터링 0.20 · 팔로우 활동 0.15 가중합, 콜드 스타트·T7 관심사 문답, 노출/클릭 로그 분석)*

### 5. 핵심 기능
- *(작성 예정 — 4대 CS 시뮬레이터, AI 조교·지도교수, 실시간 CS 골든벨, 연구원 커뮤니티(라운지·학회장·팔로우), 도서관·관제실 화면 캡처, F1304 RESTful 설계 및 골든벨 상태 전이 컨트롤러 리소스 예외 근거)*

### 6. 생성형 AI 활용
- *(작성 예정 — 서비스 내 GMS 기반 AI 조교·지도교수 및 `ai-proxy/` 가드 + 개발 과정의 에이전트 협업 방식)*

### 7. 배포 URL
- *(작성 예정 — AWS 배포 URL 또는 로컬 시연 안내, F1305)*

### 8. Git 원칙 · 브랜치 용도 · 커밋 스크린샷 (NF1301)
- *(작성 예정 — GitHub Flow + Conventional Commits, GitHub → GitLab `13-pjt` 조장 매일 동기화(GitLab `main` 직접 push 금지), 브랜치 용도, 커밋 그래프·PR 스크린샷, 트러블슈팅 기록)*

### 9. 단계별 배운 점 · 어려웠던 점 · 느낀 점
- *(작성 예정 — 기획·설계·구현·테스트·배포 단계별 팀원별 회고)*
