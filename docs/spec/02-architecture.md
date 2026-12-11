# 02. 아키텍처

## 전체 구조
```
[브라우저 / 휴대폰(연구원 단말기)]
        │  (같은 도메인)
   CloudFront ─┬─ /          → S3 : 프론트 빌드, 조감도, 3D 에셋, 전환 영상
               └─ /api /ai /rt → ALB
                                 ├── Core API   (FastAPI) : 인증, 사용자, 캠퍼스, 실험, 퀴즈, 기록, 지도교수 조회, 시설
                                 ├── AI Service (FastAPI) : 조교(RAG, SSE), 지도교수 에이전트, 검수
                                 └── Realtime   (FastAPI) : 골든벨 WebSocket, 캠퍼스 접속자
   Worker (Python) : Redis Streams 소비 — 답안 채점·집계, 지도교수 실행, 콘텐츠 반영·임베딩, 조회수 반영
   PostgreSQL + pgvector  |  Redis
   Prometheus + Grafana (모니터링)  |  k6 (부하 테스트)
```

## 저장소 구조 (모노레포)
```
cs-campus/
├── CLAUDE.md  AGENTS.md  README.md
├── docs/{spec, openapi, design, worklog, perf}/  docs/ownership.md
├── apps/web/                 # React + TS + Vite + R3F
├── services/{core, ai, realtime, worker}/
├── packages/common/          # 공통 Python: 설정, DB 세션·모델, 마이그레이션, 에러, 인증 의존성
├── content/{os,network,db,ds}/*.md   # 실험 콘텐츠 원본
├── infra/terraform/
├── loadtest/k6/
├── scripts/                  # setup-worktree.sh, seed 등
└── docker-compose.yml        # 인프라(기본) + 앱 서비스(full 프로필)
```

## 로컬 개발 환경 (D25)
**인프라만 Docker, 앱은 로컬에서 실행한다.**

| 구분 | 실행 | 개수 |
|---|---|---|
| postgres(pgvector 이미지, `container_name: campus-postgres`), redis, mailpit | 메인 체크아웃에서 `docker compose up -d` (compose 파일 최상단 `name: campus`) | **머신당 1벌** |
| Core·AI·Realtime | `uv run uvicorn ... --reload` | worktree마다 |
| Worker | `uv run python -m ...` | worktree마다 |
| 웹 | `pnpm dev` (Vite 프록시: `/api` → `API_MODE`에 따라 Prism 또는 Core, `/ai` → AI, `/rt` → Realtime(ws)) | worktree마다 |
| 목업 서버 | `pnpm mock` (Prism, 현재 worktree의 `docs/openapi`를 읽음) | worktree마다 |
| 전체 컨테이너 | `docker compose --profile full up --build` (서비스별 Dockerfile. 통합 확인·배포 이미지 검증용) | 필요할 때 |

### worktree 격리
| 자원 | 메인 (슬롯 0) | worktree (슬롯 N = 1~9) |
|---|---|---|
| Postgres | DB `campus` | 같은 서버, DB `campus_<worktree 이름>` — 브랜치마다 마이그레이션 상태가 달라서 DB를 공유하면 Alembic이 깨진다 |
| Redis | DB 0 | DB N. ⚠️ Pub/Sub 채널은 DB 번호와 무관하게 공유된다 → 골든벨·접속자를 두 worktree에서 동시에 돌리면 메시지가 섞인다 |
| 앱 포트 | 기본값 | 기본값 + N×10 |
| Google 로그인 | ✅ | ❌ (리디렉션 URI가 포트까지 일치해야 함. 필요하면 URI 추가 등록) |
| 메일 | Mailpit 하나에 모두 모인다 (http://localhost:8025) | 〃 |

새 worktree: `scripts/setup-worktree.sh <메인 경로> <슬롯>` → `.env` 복사, 포트·DB 이름·Redis 번호 설정, DB 생성.

### 기본 포트
| 웹 | Core | AI | Realtime | Worker 지표 | Prism | Postgres | Redis | Mailpit SMTP / UI |
|---|---|---|---|---|---|---|---|---|
| 5173 | 8000 | 8001 | 8002 | 8003 | 4010 | 5432 | 6379 | 1025 / 8025 |
앞의 6개는 worktree마다 +슬롯×10, 뒤의 인프라 포트는 머신당 1벌이라 고정.

### 전부 Docker로 하지 않는 이유
- worktree마다 전체 스택(서비스 4개 + 웹 + DB + Redis + 관측)을 띄우면 메모리·포트가 부족하다 (개발 Mac의 Docker 메모리 약 4GB)
- 에이전트가 테스트를 자주 돌린다: `uv run pytest`가 컨테이너 안 실행보다 빠르고 단순하다
- macOS에서 폴더를 컨테이너에 연결하면 파일 변경 감지가 느려 자동 재시작·화면 갱신(HMR)이 굼뜨다
- 배포(Fargate)는 이미지로 하므로 Dockerfile은 처음부터 만들고 CI에서 빌드한다 → 운영과의 차이는 `full` 프로필로 확인

## 서비스를 나눈 이유
| 서비스 | 이유 |
|---|---|
| Core API | 일반 요청-응답. 가장 흔하고 가벼운 트래픽 |
| AI Service | 느리고 비쌈. 같이 두면 AI 몰릴 때 로그인까지 느려짐 → 따로 확장·제한 |
| Realtime | 연결 유지형으로 성격이 다름. 골든벨 때만 대폭 확장 |
| Worker | 사용자를 기다리게 할 필요 없는 일을 비동기로 |

## 서비스 간 통신과 내부 API 보호 (D30)
CloudFront·ALB는 서비스 단위 접두사(`/ai`)로 경로를 나누므로, 막지 않으면 서비스 안의 **모든 경로가 인터넷에 공개**된다. 내부 API는 세 겹으로 막는다.
1. **내부 주소로만 호출**: Worker·Core → AI 내부 API는 ECS Service Connect 주소(`AI_SERVICE_URL`)로 호출한다. ALB·CloudFront를 거치지 않는다
2. **외부 경로 차단**: CloudFront에서 `/ai/v1/internal/*`는 403
3. **내부 토큰 검증**: 내부 API는 `X-Internal-Token` 헤더(`INTERNAL_API_TOKEN`)가 없거나 틀리면 403 `FORBIDDEN`. 1·2가 설정 실수로 뚫려도 막힌다

| 호출 | 경로 |
|---|---|
| 브라우저 → 서비스 | CloudFront → ALB → 서비스 (`/api`, `/ai`, `/rt`) |
| Worker → AI (`/ai/v1/internal/*`) | Service Connect 내부 주소 + 내부 토큰 |
| Core → AI (`/ai/v1/internal/search`, 도서관 검색) | Service Connect 내부 주소(`AI_SERVICE_URL`) + 내부 토큰(`X-Internal-Token`) |
| Core → Redis Streams → Worker | Redis (HTTP 호출 없음) |

## 기술 선택 기록 (ADR 요약)
| ID | 결정 | 이유 | 대안 → 안 쓴 이유 |
|---|---|---|---|
| ADR-01 | 백엔드 Python + FastAPI 통일 | 둘 다 Python 주력, 규칙 하나, AI 결과물 검증 쉬움 | Django(비동기 약함), Spring(14일에 새 언어) |
| ADR-02 | 서비스 4분리 | 트래픽 성격별 독립 확장 | 단일 서버 → AI·실시간 부하가 전체에 전파 |
| ADR-03 | PostgreSQL + pgvector | 일반 데이터와 벡터 검색을 DB 하나로 | 별도 벡터 DB → 운영 대상 증가 |
| ADR-04 | Redis 다목적 | 캐시·세션·제한·Pub/Sub·순위표·큐를 하나로 | Memcached → 캐시 외 기능 없음 |
| ADR-05 | 큐 = Redis Streams | 추가 운영 없음, 지연 짧음 | SQS/Kafka → 이 규모에서 과함. 커지면 Kafka 전환 |
| ADR-06 | ECS Fargate | 컨테이너만 올리면 됨, 자동 확장 시연 쉬움 | EKS → 14일 안에 완성도 위험 |
| ADR-07 | Terraform | 부하 테스트 때만 키우고 즉시 축소, 재현성 | 콘솔 수작업 → 재현 불가 |
| ADR-08 | GitHub Actions + ECR | 빌드·배포·콘텐츠 파이프라인 자동화 | Jenkins → 별도 서버 |
| ADR-09 | Prometheus + Grafana | 관제실 전시 데이터 원천, 화면 자유도 | CloudWatch만 → 커스터마이즈 어려움 |
| ADR-10 | 같은 도메인 경로 분기 | CORS·쿠키 문제 제거 | 서브도메인 분리 → SameSite·CORS 설정 부담 |
| ADR-11 | API 계약 우선(OpenAPI) | 병렬 개발 시 프론트·백 결합점 고정, 타입 자동 생성 | 코드 우선 → 에이전트가 필드 지어냄 |
| ADR-12 | quiz_attempts 월별 파티셔닝 (**후순위**: 14일 범위 밖) | 가장 많이 쌓이는 테이블 | 단일 테이블 → 커지면 인덱스 비대. 도입 시 PK에 `created_at`을 포함해야 한다 |

## 기술 스택 상세
| 영역 | 선택 |
|---|---|
| Python | 3.12, FastAPI, SQLAlchemy 2.0(async), Pydantic v2, Alembic, uv, ruff, pytest |
| 프론트 | TypeScript, React, Vite, React Three Fiber + drei, TanStack Query, Zustand, Tailwind, openapi-typescript |
| 3D·영상 | Blender(glTF, Draco/KTX2), Higgsfield(전환 영상·컨셉), Nano Banana(이미지) |
| 인증 | OAuth2(Authorization Code + PKCE), 자체 JWT(Access 15분, Refresh httpOnly 쿠키 + rotation), Argon2 |
| 메일 | AWS SES |
| 인프라 | AWS(ECS Fargate, ALB, CloudFront, S3, ECR, SES, Route 53, ACM), Terraform |
| 관측 | Prometheus, Grafana, JSON 로그 + trace_id |
| 테스트 | pytest, k6, (프론트) Vitest |

## 비용 운영 원칙
- 평소: 서비스당 1개 태스크, 최소 사양
- 부하 테스트·발표: Terraform 변수로 확장 → 끝나면 즉시 축소
- NAT Gateway 사용 안 함, 로그 보존 기간 설정, Budgets 알림

## 배포 구성 (AWS, F-INFRA)
절차·비용·문제 해결은 `infra/README.md`. Terraform = `infra/terraform/`(bootstrap = 상태 저장소, prod = 본 구성), 배포 = `.github/workflows/deploy.yml`(수동 실행).

| 항목 | 구성 |
|---|---|
| 네트워크 | VPC 1개, AZ 2개(2a·2c). 퍼블릭 서브넷 = ALB·Fargate(퍼블릭 IP, NAT 없음), 프라이빗 서브넷 = RDS·ElastiCache(인터넷 경로 없음, 서비스 SG만) |
| 데이터 | RDS PostgreSQL 16(`db.t4g.micro`, 단일 AZ, gp3 20GB, 백업 1일) + ElastiCache Redis 7(`cache.t4g.micro` 1개) |
| ALB 보호 | 보안 그룹 = CloudFront 관리형 접두사 목록만. `/ai/v1/internal/*`는 CloudFront 함수(인코딩·중복 슬래시 정규화 후 검사)와 ALB 규칙 둘 다 403 |
| 경로 | CloudFront: `/` → S3(OAC, SPA 라우팅은 기본 동작의 CloudFront 함수 — 배포 전체 403/404 오류 페이지는 API 오류까지 바꾸므로 쓰지 않는다), `/api/*` `/ai/*` `/rt/*` → ALB(캐시·압축 끔, Host 외 뷰어 헤더 전달) |
| 타임아웃 | ALB 유휴 120초(WS 유휴 75초보다 길게), CloudFront 오리진 응답 60초(SSE 무응답 간격 상한), Service Connect 요청 300초 |
| 서비스 간 | Service Connect: AI = 서버(`http://ai:8001` = `AI_SERVICE_URL`), Core·Worker = 클라이언트 |
| 비밀값 | SSM Parameter Store SecureString `/campus/prod/<이름>`, 태스크 정의는 ARN만 참조(Terraform state에 값 없음). DB 비밀번호는 RDS 생성 직후 사람이 바꾸고 `DATABASE_URL`에 넣는다 |
| 크기 | `scale_profile` = `off`(0개) / `min`(1개, 0.25 vCPU·0.5GB) / `demo`(Realtime 4 × 1 vCPU 등) + 서비스별 덮어쓰기. `demo_mode`로 발표장 IP 한도·`CONTROL_ROOM_DEMO` 전환 |
| 배포 | GitHub OIDC 역할(main만) → 이미지 push(SHA 태그, 변경 불가) → 마이그레이션(Core 이미지 one-off `alembic -c /app/packages/common/alembic.ini upgrade head`) → 서비스 갱신·안정화 → 콘텐츠 반영(Worker 이미지 one-off `python -m app.content sync`, 실패 = 배포 실패·서비스는 유지) → 웹 S3·무효화 |
