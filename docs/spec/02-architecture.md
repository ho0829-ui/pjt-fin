# 02. 아키텍처 (v2)

> v1(FastAPI 4서비스 + React 19) 구조 설명은 [`docs/v1/spec/02-architecture.md`](../v1/spec/02-architecture.md)에 보관되어 있다.

## 전체 구조 (v2)

```mermaid
flowchart TB
    Browser["브라우저 / 휴대폰(연구원 단말기)"]
    CF["CloudFront (같은 도메인)"]
    S3["S3 (Vue 3 SPA 빌드·조감도·3D·전환 영상)"]
    ALB["ALB (또는 Nginx)"]
    Django["Django 5.2 ASGI (Daphne, 13앱)<br/>DRF /api/v1/* · Channels /ws/*"]
    CeleryW["Celery Worker<br/>(골든벨 종료 확정·지도교수·콘텐츠·임베딩·추천 유사도)"]
    CeleryB["Celery Beat<br/>(골든벨 미확정 재시도·일일 복습·만료·유사도 갱신·조회수 반영)"]
    AIProxy["AI 프록시 (FastAPI, 내부 전용)<br/>채팅 스트리밍·임베딩·목업·일일 예산"]
    GMS["외부: GMS (OpenAI 호환)"]
    EXT["외부 API: Google OAuth · YouTube Data API v3 · MediaWiki"]
    PG[("PostgreSQL 16<br/>pgvector · pg_trgm")]
    Redis[("Redis<br/>캐시 · Channels · Celery 브로커<br/>요청 제한 · 골든벨 즉시 채점/상태")]

    Browser --> CF
    CF -->|"/"| S3
    CF -->|"/api/*, /ws/*"| ALB
    ALB --> Django
    Django --> PG
    Django --> Redis
    Django -->|"내부 주소 + X-Internal-Token"| AIProxy
    Django --> EXT
    CeleryW --> PG
    CeleryW --> Redis
    CeleryW -->|"내부 주소 + X-Internal-Token"| AIProxy
    CeleryW --> EXT
    CeleryB --> Redis
    AIProxy --> Redis
    AIProxy --> GMS
```

- **단일 도메인 경로 분기**: `/`는 S3(Vue 3 정적 빌드·에셋), `/api/*`(끝 슬래시 없음, `APPEND_SLASH=False` — D54)와 `/ws/*`(끝 슬래시 있음)는 ALB(또는 Nginx)를 거쳐 Django ASGI(Daphne)로 간다.
- **Django ASGI(Daphne)**: HTTP(DRF)와 WebSocket(Channels)을 하나의 ASGI 서버로 처리한다. 운영·컨테이너 실행기는 `python -m config.daphne_server`(Daphne `CommandLineInterface.server_class` 확장)로 SIGTERM 드레이닝(503/1012)과 slow consumer(4503)를 제공한다(D60). 다중 태스크로 수평 확장하고, Channels Redis 레이어(그룹 `gb.{id}`)로 서버 간 WebSocket 이벤트를 전달한다. 골든벨 답안은 Consumer의 Redis Lua 안에서 즉시 채점한다(D51).
- **Celery Worker + Beat**: Redis를 브로커로 비동기 작업(골든벨 종료 확정 저장 `finalize_event`·미확정 재시도 `refinalize_stale`, 지도교수 실행, 콘텐츠 동기화·청크 임베딩, 협업 필터링 유사도 갱신, 조회수 반영, 일일 복습·과제 만료)을 처리한다. 워커 수를 늘려 수평 확장한다. *(미결 1: 강사 확인에서 Celery 불가 시 Django 관리 명령 + Redis 소비자로 대체 — 작업은 서비스 함수 + 얇은 Celery 래퍼로 분리, D56)*
- **AI 프록시(`ai-proxy/`, FastAPI — D47·D52)**: 외부에 노출하지 않는 내부 전용 프록시다. GMS(OpenAI 호환) 채팅 스트리밍·임베딩 호출, 목업 모드, 일일 토큰 예산(`ai:budget:{date}`) 예약·정산, 모델 이름 설정, 타임아웃·재시도만 담당한다(사용자 분당 제한은 Django, D52). **DB에 접근하지 않는다.** Google OAuth·YouTube·MediaWiki는 Django/Celery가 직접 호출하며 프록시를 거치지 않는다.

## 저장소 구조 (v2)
```text
cs-campus/
├── AGENTS.md  CLAUDE.md  README.md
├── docs/
│   ├── spec/                # v2 명세 (현재 원천)
│   ├── v1/                  # v1 문서 아카이브
│   ├── planning/            # v2 명세 초안 등 기획 문서
│   ├── openapi/             # v1 계약 참고본 + 실험 타입 JSON Schema (schemas/experiment-types/)
│   ├── design/              # 시안·레퍼런스·프롬프트
│   ├── worklog/             # 사람별 작업 일지 (jaeho/, giyoung/)
│   ├── perf/                # 부하 테스트 결과
│   ├── ownership.md
│   └── handoff-checklist.md
├── backend/                 # Django 5.2 + DRF 프로젝트 (Python 3.11, uv + requirements.txt)
│   ├── config/              # settings(base·dev·prod), urls, asgi, celery
│   ├── apps/
│   │   ├── common/          # 공용: 예외 처리기, 페이지네이션, time.service_date(), 권한, 캐시
│   │   ├── accounts/        # 사용자·인증·/me (A)
│   │   ├── campus/          # 연구동·시설·지도 (B, consumers.py는 A)
│   │   ├── labs/            # 실험·실험 타입·개념·출처·영상·데이터 수집 (B)
│   │   ├── quizzes/         # 퀴즈·풀이·진행도 (B)
│   │   ├── recommendations/ # 다음 실험 추천·관심사 문답 (F1301, B)
│   │   ├── assistant/       # 조교 RAG·SSE·의미 캐시·대화·콘텐츠 동기화/임베딩 (A)
│   │   ├── advisor/         # 지도교수·과제·복습 (A)
│   │   ├── goldenbell/      # 골든벨 REST + Channels consumer (A)
│   │   ├── lounge/          # 라운지 게시판 (F1303, A)
│   │   ├── conference/      # 학회장 실험 공유·연구원 프로필·팔로우 (F1303, B)
│   │   ├── library/         # 도서관 하이브리드 검색·문서·영상 (A)
│   │   └── control_room/    # 관제실 지표·캐시 끄기 (A)
│   ├── fixtures/            # 500개 이상 실데이터 + 커뮤니티 샘플 (NF1303)
│   ├── pyproject.toml       # uv 관리
│   └── requirements.txt     # uv export (제출·배포용, CI 일치 검사)
├── ai-proxy/                # FastAPI 내부 전용 AI 프록시 (D47, DB 미접근)
├── frontend/                # Vue 3 SPA + Vite + Pinia + Bootstrap 5.3 + Axios + Three.js
│   └── src/{router, stores, api, views, components, simulators, three}
├── content/                 # 실험 마크다운 원본 ({os,network,db,ds,control-room}/*.md)
├── infra/                   # AWS Terraform·배포 설정 (F1305)
├── loadtest/k6/             # k6 부하 테스트 스크립트
├── scripts/                 # setup-worktree.sh, verify-content 등
└── docker-compose.yml       # 공유 인프라 (Postgres pgvector, Redis, Mailpit)
```

## 서비스 간 통신과 내부 API 보호 (D30 · D47)
`ai-proxy/`는 브라우저에서 직접 호출할 수 없다.
1. **내부 네트워크 전용**: ALB·CloudFront 라우팅 대상에 `ai-proxy/`를 등록하지 않는다. Django·Celery만 내부 주소(`AI_PROXY_URL`)로 호출한다.
2. **내부 토큰 검증**: `ai-proxy/`의 모든 호출 엔드포인트는 `X-Internal-Token` 헤더(`INTERNAL_API_TOKEN`)가 없거나 틀리면 403 `FORBIDDEN`을 반환한다(상수 시간 바이트 비교).
3. **DB 무접근 경계**: `ai-proxy/`는 Postgres에 연결하지 않으며, Redis의 일일 예산 키(`ai:budget:{date}`)만 사용한다. 권한·이메일 인증·분당 제한·사용자 일일 한도·RAG 검색·의미 캐시·대화 저장은 모두 Django가 처리한다(D52).

| 호출 | 경로·수단 |
|---|---|
| 브라우저 → Django REST | CloudFront → ALB → Django ASGI (`/api/v1/*`) |
| 브라우저 → Django Channels | CloudFront → ALB → Django ASGI (`/ws/campus/`, `/ws/golden-bell/{id}/`) |
| 브라우저 → 조교 SSE | 브라우저 → Django(`POST /api/v1/ta/chat`, SSE) → `ai-proxy` → GMS |
| Django / Celery → AI 프록시 | 내부 주소(`AI_PROXY_URL`) + `X-Internal-Token` (채팅 스트리밍·임베딩·GMS 점검) |
| Django → Celery Worker | Redis 브로커 (비동기 작업 큐) |

## 로컬 개발 환경 (D25)
**인프라(Postgres·Redis·Mailpit)만 메인 체크아웃에서 Docker로 머신당 1벌 띄우고, 앱은 worktree마다 로컬에서 실행한다.**

| 구분 | 실행 | 개수 |
|---|---|---|
| Postgres 16(`pgvector` 이미지, `container_name: campus-postgres`), Redis, Mailpit | 메인 체크아웃에서 `docker compose up -d` (`name: campus`) | **머신당 1벌 (공유)** |
| Django ASGI (DRF + Channels) | `uv run python -m config.daphne_server ...` (또는 `daphne` / `manage.py runserver`) | worktree마다 |
| Celery Worker / Beat | `uv run celery -A config worker` / `beat` | worktree마다 |
| AI 프록시 (`ai-proxy/`) | `cd ai-proxy && uv run uvicorn app.main:app --port $AI_PROXY_PORT --reload` (Dockerfile 기본 `ENV=prod`, 포트 8001) | worktree마다 |
| Vue 프론트 (`frontend/`) | Vite dev 서버 (`/api`·`/ws` → 해당 슬롯 Django로 프록시) | worktree마다 |

### worktree 격리 규칙
여러 작업자가 한 머신의 Docker 인프라를 공유하므로 아래 격리 규칙을 반드시 지킨다(`AGENTS.md` §4).

| 자원 | 메인 (슬롯 0) | worktree (슬롯 N = 1~9) |
|---|---|---|
| Postgres | DB `campus_v2` *(v1 메인 `campus`와 분리)* | 같은 컨테이너, DB `campus_<worktree 이름>` (테스트 DB는 `campus_test_*`만 생성 후 자기 것만 삭제) |
| Redis | DB 0 | DB N (`FLUSHDB`·`FLUSHALL` 금지, 자기 접두사·테스트 키만 삭제). Channels 레이어는 worktree별 `prefix`(`CHANNEL_LAYERS.CONFIG.prefix = "campus_<슬롯>"`)를 사용한다. 단, 원시 Pub/Sub(`gb:*:broadcast`)은 DB 번호와 무관하게 공유되므로 골든벨 실시간 기능은 한 worktree에서만 동시 실행 |
| 앱 포트 | 기본값 | 기본값 + N×10 (이미 사용 중이면 프로세스를 죽이지 말고 다른 포트 사용 후 보고) |
| Google 로그인 | ✅ | ❌ (리디렉션 URI 포트 일치 필요) |
| 메일 | Mailpit 공유 (`http://localhost:8025`) | 〃 |

> 금지: `docker compose down`, `down -v`, 공유 컨테이너·볼륨 삭제, 메인 DB 조작.

### 기본 포트 (v2)
| Vue (Vite) | Django ASGI | AI 프록시 | Postgres | Redis | Mailpit SMTP / UI |
|---|---|---|---|---|---|
| 5173 | 8000 | 8001 | 5432 | 6379 | 1025 / 8025 |

앞의 3개(Vue·Django·AI 프록시)는 worktree마다 `+슬롯×10`, 뒤의 인프라 포트는 머신당 1벌이라 고정한다.

## 수평 확장 (v2)
- **HTTP·WebSocket**: Django ASGI(Daphne) 태스크를 여러 대로 늘리고 ALB 뒤에 배치한다. Channels `channels-redis` 레이어(그룹 이름 `gb.{id}`, Redis 키 이름과 별개 — D59)로 서버 간 WebSocket 신호 이벤트를 전달한다.
- **비동기 작업**: Celery 워커 프로세스·태스크 수를 늘려 골든벨 종료 확정 저장·지도교수·임베딩·추천 유사도 처리량을 확보한다.
- **AI 프록시**: 상태를 메모리 대신 Redis(`ai:budget:{date}`)에 두므로 독립 확장이 가능하다.

## 기술 선택 기록 (ADR 요약, v2)
| ID | 결정 | 이유 | 대안 → 안 쓴 이유 |
|---|---|---|---|
| ADR-01 (v2) | 백엔드 Django 5.2 + DRF 단일 프로젝트(13앱) | 관통 템플릿 필수 조건 충족, ORM·마이그레이션·admin·drf-spectacular 통합 | v1 FastAPI 4서비스 → 템플릿 조건 위반(D46) |
| ADR-02 (v2) | 내부 전용 FastAPI `ai-proxy/` 분리 (D47) | 템플릿의 Proxy 서버 예외 조항 활용, LLM 호출·스트리밍·예산·목업을 얇게 격리 | Django 직접 호출 → 동기/비동기 LLM 스트리밍·재시도 경계 혼재 |
| ADR-03 | PostgreSQL 16 + pgvector + pg_trgm | 일반 데이터와 하이브리드 검색(벡터 + 한국어 trigram)을 DB 하나로 | 별도 벡터 DB → 운영 대상 증가 |
| ADR-04 (v2) | Redis 다목적 | 캐시·요청 제한·순위표·골든벨 상태 + Channels 레이어 + Celery 브로커를 하나로 | 별도 브로커(RabbitMQ 등) → 운영 대상 증가 |
| ADR-05 (v2) | 비동기 큐 = Celery + Redis (미결 1 시 Django 관리 명령 소비자) | Django 생태계 표준, beat 주기 작업(복습·유사도 갱신) 내장 | v1 자체 Streams Worker → Django 모델 공유 비용 |
| ADR-06 (v2) | 프론트 Vue 3 SPA + Bootstrap 5.3 + Axios | 관통 템플릿 필수 조건 충족, Composition API + Pinia + 순수 TS 시뮬레이터 엔진 재사용 | v1 React + Tailwind → 템플릿 조건 위반(D46) |
| ADR-07 | AWS 배포 (ECS Fargate 또는 EC2) + Terraform + CloudFront + S3 | 부하 테스트·발표 시 확장 후 즉시 축소, 재현성 (F1305 선택) | 콘솔 수작업 → 재현 불가 |
| ADR-08 (v2) | GitHub 주 개발 + GitLab `13-pjt` 매일 동기화 (D48) | PR·CI·ruleset·포트폴리오 유지 + 관통 제출 요건 충족 | GitLab 단독 → 기존 CI·리뷰 워크플로 상실 |
| ADR-09 | 관측(Prometheus/Grafana 또는 Redis 지표) + k6 | 관제실 전시 원천 + 골든벨·API 부하 테스트 검증 | 수동 측정 → 재현 불가 |
| ADR-10 | 같은 도메인 경로 분기 | CORS·쿠키(SameSite) 문제 제거 | 서브도메인 분리 → 쿠키·CORS 설정 부담 |
| ADR-11 (v2) | OpenAPI 원천 = `drf-spectacular` (`/api/schema/`) | 코드·시리얼라이저와 문서 일치 보장, 프론트 TS 타입 자동 생성 (D50) | 수동 YAML 관리 → Django 전환 시 이중 관리 부담 |
| ADR-12 | `quiz_attempts` 월별 파티셔닝 (**후순위**: 14일 범위 밖) | 가장 많이 쌓이는 테이블 | 단일 테이블 → 커지면 인덱스 비대 |

## 기술 스택 상세 (v2)
| 영역 | 선택 |
|---|---|
| Python / 백엔드 | Python 3.11, Django 5.2, Django REST Framework, `uv` + `requirements.txt`, `ruff`, `pytest-django` |
| 인증 | `djangorestframework-simplejwt`(Access JWT 전용), 자체 DRF 뷰 + Redis 불투명 refresh 세션 + `accounts.SocialAccount` + `argon2-cffi` + `httpx` (D58) |
| 실시간·비동기 | Django Channels, `channels-redis`, Daphne(ASGI), Celery + beat |
| AI 프록시 | FastAPI (`ai-proxy/`, 내부 전용), OpenAI 호환 클라이언트(GMS) |
| API 문서 | `drf-spectacular` (OpenAPI 3, `/api/schema/`, `/api/docs/`) |
| DB·캐시 | PostgreSQL 16 (`pgvector`, `pg_trgm`), Redis |
| 프론트 | Vue 3 (Composition API `<script setup>`), TypeScript, Vite, Vue Router, Pinia, Axios, Bootstrap 5.3 + 디자인 토큰(CSS 변수), Three.js(TresJS는 미결 1 확인 후), Vitest, ESLint |
| 3D·영상 | Blender(glTF, Draco/KTX2), Higgsfield(전환 영상·컨셉), Nano Banana(이미지) |
| 환경 변수 | `python-dotenv`(Django), Vite `.env`(Vue `VITE_` 공개 값만) |
| 메일 | AWS SES (로컬 Mailpit) |
| 인프라 | AWS(ECS Fargate 또는 EC2, ALB/Nginx, CloudFront, S3, RDS, ElastiCache, SES), Terraform |
| 테스트 | `pytest-django`, Vitest, k6 |

## 비용 운영 원칙
- 평소: 최소 사양 단일 태스크/인스턴스
- 부하 테스트·발표: 확장 → 끝나면 즉시 축소
- NAT Gateway 미사용, CloudWatch 로그 보존 기간 설정, AWS Budgets 알림
