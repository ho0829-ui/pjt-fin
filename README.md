# [서비스 이름] — AI 기반 인터랙티브 CS 실험 캠퍼스

> 시뮬레이터로 직접 실험하고, AI 조교와 지도교수가 이해를 이끄는 CS 학습 플랫폼
> RAG·AI 에이전트와 대규모 트래픽을 고려한 실시간 백엔드로 구현

SSAFY 최종 관통 프로젝트 (2인: 최재호 조장 · 최기영) · 발표 준비 완료: **2026-12-24 오전**

## 문서 지도 (새 세션은 이 순서로 읽는다)

| 순서 | 문서 | 내용 |
|---|---|---|
| 1 | `CLAUDE.md` | 모든 에이전트 공통 규칙 |
| 2 | `docs/ownership.md` | 경로별 담당 (누가 무엇을 고칠 수 있는지) |
| 3 | `docs/handoff-checklist.md` | 시작 전 체크리스트, 주의사항, 아직 안 정한 것 |
| 4 | `docs/spec/00-overview.md` | 프로젝트 요약, 확정 결정 목록 (D01~D43) |
| 5 | `docs/spec/01-scope.md` | 연구동·시설·실험·기능 범위 |
| 6 | `docs/spec/02-architecture.md` | 서비스 구조, 로컬 개발 환경, 기술 선택 기록(ADR) |
| 7 | `docs/spec/03-database.md` | DB 스키마, Redis 키 |
| 8 | `docs/spec/03-database-erd.md` | ERD (테이블 관계도) |
| 9 | `docs/spec/04-api.md` | API 명세 (공통 규칙, 엔드포인트, WebSocket, 골든벨 진행) |
| 10 | `docs/spec/05-screens.md` | 화면 목록 (화면 ID ↔ API) |
| 11 | `docs/spec/06-ai.md` | 조교(RAG), 지도교수(에이전트), 목업 모드·GMS 점검 |
| 12 | `docs/spec/07-design-guide.md` | 시각 언어, 색, 실험 비유, 이미지 생성 규칙 |
| 13 | `docs/spec/08-performance.md` | 성능 목표, 부하 테스트, 시연 시나리오 |
| 14 | `docs/spec/09-conventions.md` | 코드·Git·PR·리뷰·시간·완료 기준 |
| 15 | `docs/spec/10-roles-schedule.md` | 역할 분담(확정), 일정 |
| 16 | `docs/spec/11-experiment-types.md` | 실험 타입별 설정 형식 (시뮬레이터·콘텐츠·지도교수 공용 계약) |

각 디렉토리(`apps/web`, `services/*`, `packages/common`, `content`, `infra`, `loadtest`)에는 그 영역 전용 `CLAUDE.md`가 있다.

- Orca 첫 세션 시작 프롬프트: `docs/first-session-prompts.md`
- 작업 일지 (사람별): `docs/worklog/`
- 이미지·영상 생성 기록: `docs/design/prompts.md`
- 실험 콘텐츠 형식: `content/_template.md`
- 새 worktree 설정: `scripts/setup-worktree.sh <메인 경로> <슬롯 1~9>`

## 디자인 시안
핵심 장면 3종(S10 지도, S13 실험, G7 골든벨 호스트)과 지도 시안 6종
- 저장소 보관본(소스): `docs/design/mockups/` — 읽는 법은 그 폴더의 README
- 원본 캔버스(보기용, 비공개): https://claude.ai/artifact/6m7ruF1F42gahTHvHiga6Z

## 로컬 실행

인프라(Postgres·Redis·Mailpit)만 Docker로 머신당 1벌 띄우고, 앱과 목업 서버는 worktree마다 로컬에서 실행한다 (`docs/spec/02-architecture.md`).

### 사전 도구
- Docker Desktop (메모리 4GB 이상)
- `uv` + Python 3.12 (`uv python install 3.12`)
- Node.js LTS + `pnpm`

### 메인 체크아웃 (슬롯 0)
```bash
# 1. 환경 변수 준비 (실제 비밀값은 커밋 금지)
cp .env.example .env

# 2. 로컬 인프라 실행 (머신당 1벌만: postgres pgvector, redis, mailpit)
docker compose up -d

# 3. 의존성 설치 및 pre-commit 훅 등록
uv sync --all-packages
pnpm install
uvx pre-commit install

# 4. DB 마이그레이션 (packages/common Alembic 설정 머지 후 실행)
uv run --directory packages/common alembic upgrade head

# 5. OpenAPI 린트, 프론트 API 타입 생성 및 Prism 목업 서버 실행 (Core: MOCK_PORT 기본 4010, AI: MOCK_PORT+1 기본 4011)
pnpm lint:api
pnpm gen:api
pnpm mock
```

- pre-commit 전체 수동 검사: `uvx pre-commit run --all-files` (ruff, ruff-format, gitleaks, YAML·대용량 파일, 프론트 eslint·prettier 검사)

- `pnpm mock`은 Core API(`MOCK_PORT`, 기본 `4010`, `/api/v1/...`)와 AI Service(`MOCK_PORT + 1`, 기본 `4011`, `/ai/v1/...`) Prism 목업을 함께 띄운다 (예: `GET http://localhost:4010/api/v1/campus/map`, `GET http://localhost:4011/ai/v1/me/usage`).
- 로그인 필수 API(`/me/lab`, `/me/progress`, `/ai/v1/*` 등)는 Prism에서 `Authorization: Bearer dev`(아무 값) 헤더를 함께 보내야 `401 AUTH_REQUIRED` 없이 응답을 받는다.
- 목업은 `slug` 값과 상관없이 기본 예시를 돌려주며, 에러 응답은 `Prefer: code=404`, 다른 예시는 `Prefer: example=<이름>`(예: `Prefer: example=panel`) 헤더로 받는다.
- 한계: Prism은 SSE(`/ai/v1/ta/chat`)를 실시간 스트리밍하지 못한다(예시 본문을 한 번에 반환). 스트리밍 동작 확인은 AI 서비스를 `LLM_MODE=mock`으로 직접 실행한다.
- 프론트 API 타입 생성은 루트에서 `pnpm gen:api`로 실행한다 (`pnpm --dir apps/web gen:api`).
- Python 전체 테스트·린트:
  ```bash
  ./scripts/pytest-all.sh
  uv run ruff check .
  uv run ruff format --check .
  ```
- 백엔드 서비스 개별 실행 예시:
  ```bash
  uv run --directory services/core uvicorn app.main:app --reload --port 8000
  uv run --directory services/ai uvicorn app.main:app --reload --port 8001
  uv run --directory services/realtime uvicorn app.main:app --reload --port 8002 --ws-max-size 4096
  uv run --directory services/worker python -m app --check
  ```

### 새 worktree (슬롯 1~9)
인프라는 메인에서 이미 떠 있는 1벌을 공유하고, worktree마다 별도 DB·Redis 번호·포트를 사용한다.
```bash
# worktree 루트에서 1회 실행 (.env 복사, 포트 +슬롯×10, Redis DB N, Postgres DB 자동 생성)
scripts/setup-worktree.sh <메인 저장소 경로> <슬롯 1~9>

uv sync --all-packages
pnpm install
uv run --directory packages/common alembic upgrade head  # packages/common Alembic 설정 머지 후
pnpm mock   # worktree .env의 MOCK_PORT(4010 + 슬롯×10, AI는 MOCK_PORT+1)로 실행
```

### 전체 컨테이너 실행 (`full` 프로필)
통합 확인·배포 이미지 검증용으로 **메인 체크아웃(슬롯 0)에서만 실행**한다.
`docker-compose.yml`은 `name: campus` 프로젝트 하나에 앱 컨테이너 한 벌(`campus` DB · Redis DB 0)만 띄우므로, worktree에서 실행하면 메인의 앱 컨테이너를 대체한다.

```bash
# 인프라 + 백엔드 4개 서비스 빌드 및 실행
docker compose --profile full up --build
# 백그라운드 실행 시
docker compose --profile full up -d --build

# 앱 컨테이너 4개만 중지·삭제 (인프라 postgres·redis·mailpit과 볼륨은 유지)
docker compose --profile full rm -sf core ai realtime worker
```

> 현재 4개 서비스 Docker 이미지에는 Alembic(`alembic.ini`·`migrations/`)이 포함되어 있지 않다. 마이그레이션 실행 경로는 F-INFRA에서 정한다.
>
> `docker compose down`(특히 `-v`)은 공유 인프라 컨테이너와 DB 볼륨까지 내리므로 쓰지 않는다.

### GMS 연결 점검
GMS 키가 나오기 전에는 기본값 `LLM_MODE=mock`으로 동작하며, `LLM_MOCK_SCENARIO` (`ok`, `slow`, `error`, `budget_exceeded`)로 화면 상태를 점검할 수 있다.
키를 받은 뒤 `.env`에 `LLM_MODE=live`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `EMBED_MODEL`을 설정하고 아래 CLI 또는 관리자 API로 5개 항목(설정·연결·채팅·스트리밍·임베딩 1536차원)을 확인한다.

```bash
# 표 형식 출력 (전체 통과 시 exit 0, 실패 시 exit 1)
cd services/ai && uv run python -m app.llm.check

# JSON 출력
cd services/ai && uv run python -m app.llm.check --json
```

- 관리자 API: `GET /ai/v1/admin/llm-check` (`role=admin` 필요, 비밀값은 출력하지 않음).
