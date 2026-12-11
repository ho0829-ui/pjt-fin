# 00. 프로젝트 개요 (v2)

> v1(FastAPI 4서비스 + React 19) 문서는 [`docs/v1/spec/00-overview.md`](../v1/spec/00-overview.md)에 보관되어 있다. v2 전환 결정은 D46~D50을 본다.

## 한 줄 주제
**AI 기반 인터랙티브 CS 실험 캠퍼스**
시뮬레이터로 직접 실험하고, AI 조교·지도교수와 맞춤형 실험 추천이 이해를 이끄는 CS 학습 플랫폼.
Django 5.2 + DRF, Vue 3 SPA, FastAPI AI 프록시, Django Channels·Celery 기반으로 대규모 실시간 트래픽과 SSAFY 13회차 관통 필수 요구사항을 함께 충족한다.

## 세계관
- 사용자 = **신입 연구원**. 캠퍼스 지도에서 분야별 연구동(운영체제·네트워크·DB·자료구조)에 들어가 시뮬레이터로 실험한다.
- AI = **조교**(질문에 힌트 3단계로 답함) + **지도교수**(오개념을 찾아 재현 과제를 내고 간격 반복 복습을 관리함)
- 추천·커뮤니티 = 다음 실험 추천(**F1301**), 연구원 간 질문·실험 공유·팔로우(**F1303**)
- 이벤트 = **대강당 라이브 CS 골든벨** (휴대폰으로 동시 참여, 게스트 가능)
- 메뉴 = **연구원 단말기** (스마트폰 UI — 데스크톱 오버레이 / 모바일 전체 화면)

## 차별점
1. CS 개념을 **물리적 비유의 실험**으로 보여준다 (컨베이어 위 프로세스, 여행하는 패킷, 도서관 서고 인덱스, 사물함 해시 테이블).
2. AI가 **지금 화면의 시뮬레이터 상태**를 알고 답하며, 정답 대신 유도 질문을 한다.
3. 지도교수 에이전트가 **오개념이 드러나도록 시뮬레이터를 세팅**해서 과제로 내고, 개념 그래프·오개념·협업 필터링·팔로우 신호로 다음 실험을 추천한다.
4. 이 서비스의 **실제 트래픽을 관제실에서 전시**하고, 골든벨로 대규모 동시 접속과 수평 확장을 시연한다.

## SSAFY 13회차 관통 요구사항 대응 (v2)
| 구분 | 요구사항 | 본 서비스 적용 | 관련 문서 |
|---|---|---|---|
| 기술 조건 | 백엔드 Django 5.2 + DRF, 프론트 Vue 3 + Bootstrap 5.3 + Axios, Python 3.11, Node.js LTS. FastAPI는 Proxy 서버 예외 조항만 사용 | Django 13앱 + Vue 3 SPA + 내부 전용 FastAPI `ai-proxy/` (D46·D47) | `02-architecture.md` |
| F1301 (필수) | 추천 알고리즘 | 선수 개념·오개념·협업 필터링·팔로우 4신호 가중합 + 관심사 문답으로 다음 실험 추천 | `01-scope.md`, `04-api.md` |
| F1302 (필수) | 외부 API 활용 | GMS(생성형 AI), Google OAuth, YouTube Data API v3, MediaWiki API | `01-scope.md`, `06-ai.md` |
| F1303 (필수) | 커뮤니티 | 라운지(질문·자유 게시판, 댓글·대댓글·좋아요·채택), 학회장(실험 설정 공유·실행·좋아요), 연구원 프로필·팔로우 | `01-scope.md`, `05-screens.md` |
| F1304 (필수) | RESTful 원칙 | `/api/v1/` 리소스 복수 명사, `http_method_names` 제한, 표준 상태 코드, 통일 에러 형식, 커서 페이지네이션 | `04-api.md` |
| F1305 (선택) | 서비스 배포 | AWS(ECS Fargate 또는 EC2, RDS, ElastiCache, CloudFront + S3) | `02-architecture.md` |
| NF1301 (필수) | Git 활용 | GitHub `ho0829-ui/pjt-fin` 주 개발 + GitLab `13-pjt` 매일 동기화 (D48), GitHub Flow + Conventional Commits | `09-conventions.md` |
| NF1302 (필수) | API Key 보안 | Django `python-dotenv`, Vue `VITE_` 공개 값만, 비밀값 커밋 금지(gitleaks) | `09-conventions.md`, `AGENTS.md` |
| NF1303 (필수) | 데이터 500개 이상 fixture | 실제 출처 CS 개념 500개 이상 + 선후 관계 + 강의 영상 + 퀴즈 + 커뮤니티 샘플 `loaddata` fixture | `01-scope.md`, `03-database.md` |
| NF1304 (필수) | 페이지 5개 이상 | Vue Router 기준 43개 화면 + 커뮤니티 샘플 데이터 포함 | `05-screens.md` |

## 확정된 결정 (Decision Log)
> 기존 v1 결정(D01~D45) 중 프레임워크와 무관한 설계·로직은 그대로 이어받는다. v2에서 실행 구조나 의미가 바뀐 항목에는 `(v2: …)` 주석을 붙였다.

| # | 결정 |
|---|---|
| D01 | 주제: CS 학습, 컨셉: 캠퍼스 연구소 (박물관 컨셉은 폐기) |
| D02 | 메인 지도: 실사풍 건축 조감도 이미지 + HTML 오버레이 (아이소메트릭 아님) |
| D03 | 연구동 진입: 전환 영상 → 3D 연구실. 조작이 필요한 실험은 2D 패널 |
| D04 | 연구동 4개: 운영체제, 네트워크, 데이터베이스, 자료구조. 추가는 공사 부지로 |
| D05 | 연구동 = 연구실 템플릿 1개 + 테마 스킨. 실험 = 타입 + 설정값 |
| D06 | 시설: 관제실, 대강당, 도서관, 내 연구실, 라운지, 학회장 / 모의 면접장은 1순위 확장(공사 중) / 코딩 테스트 센터 제외 *(v2: 라운지·학회장을 필수 F1303으로 승격)* |
| D07 | 백엔드: FastAPI로 통일 (Spring은 다음 프로젝트로) *(v2: D46·D47로 대체 — 백엔드는 Django 5.2 + DRF, FastAPI는 내부 전용 `ai-proxy/`에서만 사용)* |
| D08 | 서비스 분리: Core API / AI Service / Realtime / Worker *(v2: D46·D47·D50으로 대체 — Django ASGI 13앱 + Celery worker/beat + 내부 전용 FastAPI `ai-proxy/`)* |
| D09 | 데이터: PostgreSQL + pgvector, Redis (캐시, 세션, 요청 수 제한, Pub/Sub, 순위표, Streams 큐) *(v2: Redis에 Channels 채널 레이어·Celery 브로커 역할 추가)* |
| D10 | 인프라: AWS ECS Fargate, Terraform, GitHub Actions, CloudFront + S3 *(v2: F1305 선택, ECS Fargate 또는 EC2 + Docker Compose)* |
| D11 | 로그인: 이메일+비밀번호(이메일 인증, 재설정) + Google. 계정 연결은 하지 않음(별도 계정) *(v2: `dj-rest-auth` + `django-allauth` + `simplejwt` 기반, 세부 규칙은 F-AUTH 확정)* |
| D12 | 게스트: 골든벨만 참여 가능, AI 기능 사용 불가 |
| D13 | 비로그인 둘러보기: 지도와 실험(시뮬레이터) 체험 가능, 기록 저장·AI 불가 |
| D14 | AI 이름: 조교, 지도교수. 힌트는 항상 3단계 |
| D15 | 지도교수 첫 범위: 오개념 재현 실험 + 복습 시점 관리 |
| D16 | AI 비용: 일일 예산 상한 + 요청 수 제한 + 의미 기반 캐시 |
| D17 | 모바일 3D: 지원하되 기기 성능별 품질 단계 + 저사양은 2D로 대체 |
| D18 | 병렬 개발: Orca, 에이전트 1개 = worktree 1개 = 영역 1개 |
| D19 | 분담 방식: 기능 단위 풀스택. 공용 영역(common, openapi, spec, 마이그레이션, infra)은 한 사람 소유 *(v2: 공용 영역은 `backend/config/`, `backend/apps/common/`, 앱별 마이그레이션, `docs/spec/` 등 — `AGENTS.md` §3)* |
| D20 | SSAFY 필수 조건: 사실상 없음 (자율) *(v2: D46으로 대체 — SSAFY 13회차 관통 필수 조건 F1301~F1304·NF1301~NF1304 적용)* |

### 2026-12-10 핸드오프 검토 후 결정
| # | 결정 |
|---|---|
| D21 | 역할: **최재호(A, 조장)**·**최기영(B)**. 학습 목표가 아니라 크리티컬 패스·작업량 기준, A가 약 60% (`10-roles-schedule.md`) *(v2: B에 F-REC·F-DATA·팔로우 추가, 전체 60:40 기조 유지)* |
| D22 | 리뷰: 모든 PR의 최종 승인은 최재호. 최재호 본인 PR은 AI 리뷰 + CI 통과 후 직접 머지 (ruleset 우회 권한) *(v2: D49로 구체화 — 구현은 Antigravity, A·B PR 검수는 Claude Opus 5.5, 조정자 검증 후 병합)* |
| D23 | 소유권: 경로 단위 표(`docs/ownership.md`). 수정 범위는 작업 지시서의 [범위], 공용 영역은 최재호의 지시서로만 수정 |
| D24 | 작업 일지: `docs/worklog/<이름>/` 사람별 기록. 분담 밖 영역은 "공부할 것"으로 보충 |
| D25 | 로컬 개발: 인프라만 Docker(머신당 1벌), 앱은 uv·pnpm으로 로컬 실행, worktree별 DB·Redis 번호·포트 슬롯. Dockerfile은 배포·통합 확인용 (`02-architecture.md`) *(v2: Django ASGI·Celery·`ai-proxy`·Vue를 로컬 실행)* |
| D26 | 목업 서버: Prism(openapi 예시 기반), F-BASE(최재호) 소유. 최기영은 `gen:api`와 화면 *(v2: 계약 원천은 drf-spectacular `/api/schema/` — D50. v1 `docs/openapi/`는 이식 참고용)* |
| D27 | AI: GMS 키 전까지 목업 모드(`LLM_MODE=mock`, 실제와 같은 인터페이스) + GMS 연결 점검(CLI·API·A4 화면) (`06-ai.md` §0) *(v2: 목업·GMS 호출은 `ai-proxy/`가 담당 — D47)* |
| D28 | 실험 설정 계약: `docs/openapi/schemas/experiment-types/` JSON Schema가 원천(`11-experiment-types.md`). panel = 설명 + 단계 카드 + 퀴즈. 개념은 `content/<연구동>/_concepts.yaml`, 퀴즈는 고정 `key` |
| D29 | 대표 시뮬레이터 예측 퀴즈의 정답은 CI에서 시뮬레이터 엔진으로 검증 (`verify` 블록) |
| D30 | 내부 API: 내부 주소로만 호출 + CloudFront 경로 차단 + `X-Internal-Token` *(v2: `ai-proxy/`는 외부 노출 자체가 없으며, Django만 내부 주소 + `X-Internal-Token`으로 호출 — D47)* |
| D31 | 골든벨(1차안): 호스트 수동 진행, 마감은 서버 시각 비교, join 멱등, 오답·미응답 탈락, 동점은 누적 응답 시간. 구현 상태를 보고 발전 |
| D32 | 인증: 미인증 계정 로그인 허용·AI만 이메일 인증 필요, 인증 메일 재발송 API, Google 콜백은 쿠키 + `/auth/refresh`, 비로그인 퀴즈 채점 허용(저장 안 함) — D13 보완 *(v2: 로그인·이메일 인증 정책은 유지, 콜백·토큰 경로는 F-AUTH에서 dj-rest-auth/allauth 기준으로 재확정)* |
| D33 | 임베딩 1536차원 고정(`rag_chunks`·`ta_semcache`는 별도 마이그레이션), 한국어 검색은 pg_trgm + 벡터를 RRF로 결합, 의미 캐시는 Postgres *(v2: GMS 임베딩 모델 확정 후 차원 재확인 — 미결 2)* |
| D34 | 서버 여러 대가 같이 세는 값은 서버별 키 + TTL, 서비스 날짜 = KST *(v2: `apps.common.time.service_date()` — D50)* |
| D35 | F-BASE 공통 계약: Access JWT(HS256, `sub`·`exp`·`iat`·`type`, role·이메일 인증은 매 요청 DB에서), 500 `INTERNAL_ERROR`, 목록은 도메인 키 + limit 기본 20·최대 100, 실험 진행 상태는 뒤로 가지 않음, `best_score`·`attempts`는 서버 계산 (`04-api.md` §0·§1, `03-database.md` §5) *(v2: JWT·토큰 세부 규칙은 simplejwt 기준 F-AUTH에서 재확정, 나머지 공통 계약은 유지)* |
| D36 | F-BASE·PR #8 리뷰 후 확정: (1) 실험 마크다운 본문은 DB `experiments.content`(`text NOT NULL DEFAULT ''`)에 저장 (`03-database.md` §2), (2) 사용자당 하루 AI 질문 한도 `AI_USER_DAILY_LIMIT`(정수, 기본 30, KST) (`06-ai.md` §4), (3) "오늘의 복습"은 KST 날짜 기준 `next_review_at < 내일 0시(KST)` 통일 (`04-api.md` §1), (4) `best_score`는 `context=experiment` 풀이만 집계·퀴즈 0개면 null (`03-database.md` §5), (5) 비개인화 조회 6개 완전 공개(인증 없음·CDN 캐시) (`04-api.md` §1), (6) 골든벨 참가자 G1~G6 단일 경로 `/golden-bell/:eventId`(WS 상태 전환)·호스트 G7 `/golden-bell/:eventId/host` (`05-screens.md` E), (7) 목업 LLM 모델명은 채팅·임베딩 모두 항상 `mock` (`06-ai.md` §0) |
| D37 | PR #10(F-LAB) 요청 반영: (1) 힌트 열람은 따로 저장하지 않고 채점 제출의 `hint_level`(답하기 전에 본 최대 단계)로 `quiz_attempts`에 기록, (2) 로그인 선택 API(퀴즈 채점·힌트)의 비로그인 요청은 IP당 1분 30회 제한(`QUIZ_ANON_RATE_LIMIT_PER_MIN`, 기본 30) (`04-api.md` §0·§1) |
| D38 | PR #10 리뷰 후 확정: (1) 실험 조회(`/experiments/{slug}`, `/questions`)는 `status=published`만, draft·없는 slug는 404, (2) 실험 퀴즈 목록은 `source=content` 문제만(AI가 만든 문제는 지도교수 과제로만), (3) 백엔드 공용 테스트 픽스처(`conftest.py`)는 A·B 공용(변경 시 상대 리뷰) *(v2: 경로는 `backend/tests/conftest.py` 또는 공용 테스트 모듈)* |
| D39 | F-AUTH 1단계 확정: 가입 즉시 로그인, refresh 세션 회전(10초 유예)·재사용 전체 폐기, `Origin` 검사, 메일 토큰 SHA-256·`#token=`, 구글 `email_verified=true`만 인증 처리·계정 미연결, IP·이메일 요청 제한, `TRUSTED_PROXY_HOPS`, `/auth/test-token` (`04-api.md` §1, `03-database.md` Redis) *(v2: dj-rest-auth·allauth·simplejwt 이식 시 F-AUTH에서 재확정)* |
| D40 | 콘텐츠 동기화(F-TA-1) 확정: 건물 원천 `content/_buildings.yaml`, 시설 실험 경로, 자연 키 단일 트랜잭션 갱신, 파일 삭제 시 `draft` 강등·풀이 기록 있는 퀴즈 삭제 금지, `verified`·`question_concepts`·`sort_order`·YAML 안전 제한, 임베딩 호출 분리 *(v2: Django 관리 명령 + Celery 작업이 `ai-proxy/` 임베딩 API 호출)* |
| D41 | RAG 자료 준비(F-TA-2) 확정: 임베딩 입력 제한(64개·4,000자·100,000자), 일일 예산 제외, `##` 단위 1,200자 청크·`content_hash`, published만 유지, `(content_hash, embed_model)` 차분 조정·세션 advisory lock, 출처는 `experiments.sources` *(v2: Django 관리 명령·Celery 작업이 `ai-proxy/`를 호출해 조정)* |
| D42 | Realtime 캠퍼스 접속자(F-RT) 확정: 공개 WS(티켓 없음), Origin·IP당 연결 상한·토큰 버킷·1KiB 제한, 평평한 `{type, ...}` 메시지, 25초 ping·75초 유휴·닫기 코드 표, 1초 `presence`·5초 무수신 재접속, Redis 서버별 키 + `TIME` 10초 합산, 종료 드레이닝 *(v2: 경로는 `/ws/campus/`, Django Channels consumer로 구현)* |
| D43 | AI 조교(F-TA-3) 확정: RRF(k=60) 하이브리드 검색(벡터 20 + trigram 20 → 5), 게스트 판정 규칙, 오류 전달(429·503·200 SSE error + `fallback_hint`), 확인 순서, 일일 예산 soft cap 예약·정산, 의미 캐시 조건(기본 화면 서버 값·0.95·7일), 대화=실험 1:1, 목업 답 조립, 고정 로그 필드 *(v2: 검색·캐시·대화 저장·권한은 Django `assistant` 앱, LLM·임베딩·예산·분당 제한은 `ai-proxy/` — D47)* |
| D44 | 계약 2차(골든벨·지도교수·도서관·관제실·관리자) 확정: 골든벨 게스트·`join` 멱등·인덱스 답안·점수/순위·`HSETNX`·마감 유예·확정 후 `results`·WS `ping`/`pong`; 지도교수 과제 중복 방지·`skipped`·`ADVISOR_USER_DAILY_RUNS`; 도서관 하이브리드/키워드 검색·문서=published 실험; 관제실 `CONTROL_ROOM_DEMO=1`; 관리자 `content:sync:last` *(v2: Django 13앱 + Channels + Celery로 이식, 라운지·학회장 계약은 v2에서 추가)* |
| D45 | PR #29 리뷰 반영(D44 보완): 골든벨 Redis `TIME` 시계 통일·Lua CAS 원자성·채점/저장 분리 및 교착 방지(`failed:{seq}`·`question` 단계 `end` 허용)·`kind=end` 확정(`gb_events.finalized_at`)·신호 전용 방송·서버별 집계·`board` 역산·6종 409 `reason`; 지도교수 복습 간격 무조건 갱신·일시/영구 실패 구분; 관제실 응답 캐시 대상 공개 GET 8개; `content:sync:last` 9필드 고정 *(v2: 프레임워크 무관 Redis·도메인 규칙 그대로 유지, Worker는 Celery로 대체)* |

### 2026-12-11 v2 전환 결정 (Django REST + Vue 3)
| # | 결정 |
|---|---|
| D46 | **v2 전환**: SSAFY 13회차 관통 템플릿 조건에 맞춰 백엔드를 **Django 5.2 + DRF**, 프론트를 **Vue 3 SPA + Bootstrap 5.3 + Axios**로 다시 만든다. v1은 태그 `v1-fastapi`(`main` `fc3e246`)와 `archive/v1-*` 브랜치·`docs/v1/`에 보관한다. v1의 프레임워크 무관 설계 결정(D01~D45)과 도메인 로직(골든벨 Redis TIME·Lua CAS·채점·확정, 지도교수 SM-2·멱등 키, 조교 RRF 하이브리드 검색·예산·의미 기반 캐시, 응답 캐시 allow-list, 에러·페이지네이션 공통 규칙 등)은 그대로 이어받으며, 바뀌는 것은 실행 구조뿐이다. |
| D47 | **AI 프록시(FastAPI)**: 템플릿 예외 조항("Proxy 서버를 사용하는 경우에 한해 FastAPI 사용 가능")에 맞춰 `ai-proxy/`의 경계를 얇게 둔다. `ai-proxy/`는 **GMS(OpenAI 호환) 호출 대리만** 담당한다: 채팅(스트리밍)·임베딩 호출, 목업 모드(`LLM_MODE=mock`), 일일 토큰 예산(`ai:budget:{date}`)과 사용자별 분당 요청 수 제한(Redis), 모델 이름 설정, 타임아웃·재시도. **DB에 접근하지 않으며**, 외부에 노출하지 않고 Django만 내부 주소 + `X-Internal-Token`(`INTERNAL_API_TOKEN`)으로 호출한다. Django는 RAG 검색(pgvector·pg_trgm), 대화 저장, 의미 기반 캐시, 지도교수 실행(Celery), 권한·이메일 인증 검사를 맡는다. 흐름: `브라우저 → Django(SSE) → AI 프록시 → GMS`. |
| D48 | **저장소·제출**: GitHub `ho0829-ui/pjt-fin`이 주 개발 위치다(PR·CI·리뷰·포트폴리오). 조장이 매일 09:00 KST에 `main`과 태그를 GitLab `13-pjt`로 히스토리 그대로 push한다. GitHub ruleset·squash 병합 규칙은 v1과 같으며, GitLab에서도 팀원이 push할 수 있도록 권한을 둔다. 에이전트는 GitLab에 push하지 않는다. |
| D49 | **에이전트 역할**: 구현은 Antigravity(Gemini 4 Neon) 작업자가 맡고, 검수(A·B PR 리뷰)는 Claude Opus 5.5가 맡는다. 조정자가 테스트를 다시 돌려 확인한 뒤 병합한다. 에이전트 공용 규칙의 원천은 루트 [`AGENTS.md`](../../AGENTS.md)다. |
| D50 | **백엔드 규칙**: Python 3.11. `uv`(`backend/pyproject.toml`·`uv.lock`)로 의존성을 관리하고, 제출·배포용 `backend/requirements.txt`를 export한다(CI에서 일치 검사). Django 앱은 13개를 둔다: `common`(공용) + `accounts`·`campus`·`labs`·`quizzes`·`recommendations`·`assistant`·`advisor`·`goldenbell`·`lounge`·`conference`·`library`·`control_room`. 루트 `urls.py`와 `settings`는 F-BASE에서 미리 연결해 두고 이후 PR은 자기 앱만 수정한다. 실시간은 Django Channels(`/ws/` 아래), 비동기 작업은 Celery + beat다. `TIME_ZONE=UTC`, KST 날짜 경계는 `apps.common.time.service_date()`(D34 유지). API 공통 규칙(성공 `{data, meta}`, 에러 `{error: {code, message, details, trace_id}}` 대문자 코드, 커서 페이지네이션)은 `04-api.md` §0을 유지한다. API 계약 원천은 `drf-spectacular`가 생성하는 OpenAPI(`/api/schema/`)이며 프론트 타입도 여기서 생성한다. v1 `docs/openapi/`는 이식 참고용으로만 남긴다. |

## 미결 목록 (v2)
1. **Celery·Channels·TresJS 허용 여부 강사 확인**: 템플릿의 "Django·Vue 외 프레임워크 불가" 조건에 걸리는지 확인한다. 불가 시 대안: Celery → Django 관리 명령 + Redis 소비자, TresJS → Three.js 직접 사용.
2. **GMS 접속 정보 확정**: GMS base URL, 채팅·임베딩 모델 이름, 일일 크레딧 한도 확인 → AI 예산 기본값(`AI_DAILY_BUDGET_TOKENS`)과 임베딩 차원(`EMBED_DIM`) 확정.
3. **학습 데이터 500개 종류·출처 확정**: 위키백과 CS 문서 등 500개 이상 실데이터 구성 및 CC BY-SA 4.0 출처·라이선스 표기 방식 확정.
4. **YouTube Data API 키 발급 및 할당량**: 일일 할당량 확인 → 강의 영상 수집 범위·주기 결정.
5. **12/15 체크포인트 범위 재판단**: 필수 요구사항 1차 충족 여부를 점검하고, 일정 지연 시 범위 축소 순서(`01-scope.md`·`10-roles-schedule.md`)에 따라 조정.

기타 사람 작업 및 대기 항목은 [`docs/handoff-checklist.md`](../handoff-checklist.md)를 본다.
