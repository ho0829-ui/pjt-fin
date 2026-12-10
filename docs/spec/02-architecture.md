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
├── docs/{spec, adr, openapi}/
├── apps/web/                 # React + TS + Vite + R3F
├── services/{core, ai, realtime, worker}/
├── packages/common/          # 공통 Python: 설정, DB 세션·모델, 마이그레이션, 에러, 인증 의존성
├── content/{os,network,db,ds}/*.md   # 실험 콘텐츠 원본
├── infra/terraform/
├── loadtest/k6/
├── scripts/                  # setup-worktree.sh, seed 등
└── docker-compose.yml
```

## 서비스를 나눈 이유
| 서비스 | 이유 |
|---|---|
| Core API | 일반 요청-응답. 가장 흔하고 가벼운 트래픽 |
| AI Service | 느리고 비쌈. 같이 두면 AI 몰릴 때 로그인까지 느려짐 → 따로 확장·제한 |
| Realtime | 연결 유지형으로 성격이 다름. 골든벨 때만 대폭 확장 |
| Worker | 사용자를 기다리게 할 필요 없는 일을 비동기로 |

## 기술 선택 기록 (ADR 요약)
| ID | 결정 | 이유 | 대안 → 안 쓴 이유 |
|---|---|---|---|
| ADR-01 | 백엔드 Python + FastAPI 통일 | 둘 다 Python 주력, 규칙 하나, AI 결과물 검증 쉬움 | Django(비동기 약함), Spring(16일에 새 언어) |
| ADR-02 | 서비스 4분리 | 트래픽 성격별 독립 확장 | 단일 서버 → AI·실시간 부하가 전체에 전파 |
| ADR-03 | PostgreSQL + pgvector | 일반 데이터와 벡터 검색을 DB 하나로 | 별도 벡터 DB → 운영 대상 증가 |
| ADR-04 | Redis 다목적 | 캐시·세션·제한·Pub/Sub·순위표·큐를 하나로 | Memcached → 캐시 외 기능 없음 |
| ADR-05 | 큐 = Redis Streams | 추가 운영 없음, 지연 짧음 | SQS/Kafka → 이 규모에서 과함. 커지면 Kafka 전환 |
| ADR-06 | ECS Fargate | 컨테이너만 올리면 됨, 자동 확장 시연 쉬움 | EKS → 16일 안에 완성도 위험 |
| ADR-07 | Terraform | 부하 테스트 때만 키우고 즉시 축소, 재현성 | 콘솔 수작업 → 재현 불가 |
| ADR-08 | GitHub Actions + ECR | 빌드·배포·콘텐츠 파이프라인 자동화 | Jenkins → 별도 서버 |
| ADR-09 | Prometheus + Grafana | 관제실 전시 데이터 원천, 화면 자유도 | CloudWatch만 → 커스터마이즈 어려움 |
| ADR-10 | 같은 도메인 경로 분기 | CORS·쿠키 문제 제거 | 서브도메인 분리 → SameSite·CORS 설정 부담 |
| ADR-11 | API 계약 우선(OpenAPI) | 병렬 개발 시 프론트·백 결합점 고정, 타입 자동 생성 | 코드 우선 → 에이전트가 필드 지어냄 |
| ADR-12 | quiz_attempts 월별 파티셔닝(예정) | 가장 많이 쌓이는 테이블 | 단일 테이블 → 커지면 인덱스 비대 |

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
