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
| D11 | 로그인: 이메일+비밀번호(이메일 인증, 재설정) + Google. 계정 연결은 하지 않음(별도 계정) *(v2: `simplejwt` Access 전용 + 자체 DRF 뷰 + `accounts.SocialAccount`, 자동 연결 안 함 · 같은 이메일 로컬 계정 존재 시 409 `EMAIL_TAKEN` — D55·D58)* |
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
| D32 | 인증: 미인증 계정 로그인 허용·AI만 이메일 인증 필요, 인증 메일 재발송 API, Google 콜백은 쿠키 + `/auth/refresh`, 비로그인 퀴즈 채점 허용(저장 안 함) — D13 보완 *(v2: 로그인·이메일 인증 정책은 유지, 경로·PKCE·쿠키 규칙은 D58로 확정)* |
| D33 | 임베딩 1536차원 고정(`rag_chunks`·`ta_semcache`는 별도 마이그레이션), 한국어 검색은 pg_trgm + 벡터를 RRF로 결합, 의미 캐시는 Postgres *(v2: GMS 임베딩 모델 확정 후 차원 재확인 — 미결 2)* |
| D34 | 서버 여러 대가 같이 세는 값은 서버별 키 + TTL, 서비스 날짜 = KST *(v2: `apps.common.time.service_date()` — D50)* |
| D35 | F-BASE 공통 계약: Access JWT(HS256, `sub`·`exp`·`iat`·`type`, role·이메일 인증은 매 요청 DB에서), 500 `INTERNAL_ERROR`, 목록은 도메인 키 + limit 기본 20·최대 100, 실험 진행 상태는 뒤로 가지 않음, `best_score`·`attempts`는 서버 계산 (`04-api.md` §0·§1, `03-database.md` §5) *(v2: Access JWT는 simplejwt HS256·Refresh는 Redis 불투명 세션 — D58, 나머지 공통 계약은 유지)* |
| D36 | F-BASE·PR #8 리뷰 후 확정: (1) 실험 마크다운 본문은 DB `experiments.content`(`text NOT NULL DEFAULT ''`)에 저장 (`03-database.md` §2), (2) 사용자당 하루 AI 질문 한도 `AI_USER_DAILY_LIMIT`(정수, 기본 30, KST) (`06-ai.md` §4), (3) "오늘의 복습"은 KST 날짜 기준 `next_review_at < 내일 0시(KST)` 통일 (`04-api.md` §1), (4) `best_score`는 `context=experiment` 풀이만 집계·퀴즈 0개면 null (`03-database.md` §5), (5) 비개인화 조회 6개 완전 공개(인증 없음·CDN 캐시) (`04-api.md` §1), (6) 골든벨 참가자 G1~G6 단일 경로 `/golden-bell/:eventId`(WS 상태 전환)·호스트 G7 `/golden-bell/:eventId/host` (`05-screens.md` E), (7) 목업 LLM 모델명은 채팅·임베딩 모두 항상 `mock` (`06-ai.md` §0) |
| D37 | PR #10(F-LAB) 요청 반영: (1) 힌트 열람은 따로 저장하지 않고 채점 제출의 `hint_level`(답하기 전에 본 최대 단계)로 `quiz_attempts`에 기록, (2) 로그인 선택 API(퀴즈 채점·힌트)의 비로그인 요청은 IP당 1분 30회 제한(`QUIZ_ANON_RATE_LIMIT_PER_MIN`, 기본 30) (`04-api.md` §0·§1) |
| D38 | PR #10 리뷰 후 확정: (1) 실험 조회(`/experiments/{slug}`, `/questions`)는 `status=published`만, draft·없는 slug는 404, (2) 실험 퀴즈 목록은 `source=content` 문제만(AI가 만든 문제는 지도교수 과제로만), (3) 백엔드 공용 테스트 픽스처(`conftest.py`)는 A·B 공용(변경 시 상대 리뷰) *(v2: 경로는 `backend/tests/conftest.py` 또는 공용 테스트 모듈)* |
| D39 | F-AUTH 1단계 확정: 가입 즉시 로그인, refresh 세션 회전(10초 유예)·재사용 전체 폐기, `Origin` 검사, 메일 토큰 SHA-256·`#token=`, 구글 `email_verified=true`만 인증 처리·계정 미연결, IP·이메일 요청 제한, `TRUSTED_PROXY_HOPS`, `/auth/test-token` (`04-api.md` §1, `03-database.md` Redis) *(v2: D55·D58로 확정 — refresh 회전·10초 유예·Origin·잠금·409 정책 유지, 메일 토큰은 Django 서명 토큰 `?token=` 사용)* |
| D40 | 콘텐츠 동기화(F-TA-1) 확정: 건물 원천 `content/_buildings.yaml`, 시설 실험 경로, 자연 키 단일 트랜잭션 갱신, 파일 삭제 시 `draft` 강등·풀이 기록 있는 퀴즈 삭제 금지, `verified`·`question_concepts`·`sort_order`·YAML 안전 제한, 임베딩 호출 분리 *(v2: `assistant` 앱 관리 명령 + Celery 작업이 `origin=content` 개념만 관리하고 `ai-proxy/` 임베딩 API 호출 — D53)* |
| D41 | RAG 자료 준비(F-TA-2) 확정: 임베딩 입력 제한(64개·4,000자·100,000자), 일일 예산 제외, `##` 단위 1,200자 청크·`content_hash`, published만 유지, `(content_hash, embed_model)` 차분 조정·세션 advisory lock, 출처는 `experiments.sources` *(v2: `assistant` 앱 관리 명령·Celery 작업이 `ai-proxy/`를 호출해 조정 — D53)* |
| D42 | Realtime 캠퍼스 접속자(F-RT) 확정: 공개 WS(티켓 없음), Origin·IP당 연결 상한·토큰 버킷·1KiB 제한, 평평한 `{type, ...}` 메시지, 25초 ping·75초 유휴·닫기 코드 표, 1초 `presence`·5초 무수신 재접속, Redis 서버별 키 + `TIME` 10초 합산, 종료 드레이닝 *(v2: 경로는 `/ws/campus/`, Django Channels consumer로 구현)* |
| D43 | AI 조교(F-TA-3) 확정: RRF(k=60) 하이브리드 검색(벡터 20 + trigram 20 → 5), 게스트 판정 규칙, 오류 전달(429·503·200 SSE error + `fallback_hint`), 확인 순서, 일일 예산 soft cap 예약·정산, 의미 캐시 조건(기본 화면 서버 값·0.95·7일), 대화=실험 1:1, 목업 답 조립, 고정 로그 필드 *(v2: 검색·캐시·대화 저장·권한·분당 제한·일일 한도는 Django `assistant` 앱, LLM·임베딩·일일 토큰 예산은 `ai-proxy/` — D47·D52)* |
| D44 | 계약 2차(골든벨·지도교수·도서관·관제실·관리자) 확정: 골든벨 게스트·`join` 멱등·인덱스 답안·점수/순위·`HSETNX`·마감 유예·확정 후 `results`·WS `ping`/`pong`; 지도교수 과제 중복 방지·`skipped`·`ADVISOR_USER_DAILY_RUNS`; 도서관 하이브리드/키워드 검색·문서=published 실험; 관제실 `CONTROL_ROOM_DEMO=1`; 관리자 `content:sync:last` *(v2: Django 13앱 + Channels + Celery로 이식, 라운지·학회장 계약은 v2에서 추가)* |
| D45 | PR #29 리뷰 반영(D44 보완): 골든벨 Redis `TIME` 시계 통일·Lua CAS 원자성·채점/저장 분리 및 교착 방지(`failed:{seq}`·`question` 단계 `end` 허용)·`kind=end` 확정(`gb_events.finalized_at`)·신호 전용 방송·서버별 집계·`board` 역산·6종 409 `reason`; 지도교수 복습 간격 무조건 갱신·일시/영구 실패 구분; 관제실 응답 캐시 대상 공개 GET 8개; `content:sync:last` 9필드 고정 *(v2: 채점 방식은 D51로 대체, 응답 캐시 allow-list는 `/concepts/{slug}/videos` 포함 9개 — D54. 나머지 Redis TIME·Lua CAS·방송·확정 규칙 유지)* |

### 2026-12-11 v2 전환 결정 (Django REST + Vue 3)
| # | 결정 |
|---|---|
| D46 | **v2 전환**: SSAFY 13회차 관통 템플릿 조건에 맞춰 백엔드를 **Django 5.2 + DRF**, 프론트를 **Vue 3 SPA + Bootstrap 5.3 + Axios**로 다시 만든다. v1은 태그 `v1-fastapi`(`main` `fc3e246`)와 `archive/v1-*` 브랜치·`docs/v1/`에 보관한다. v1의 프레임워크 무관 설계 결정(D01~D45)과 도메인 로직(골든벨 Redis TIME·Lua CAS·채점·확정, 지도교수 SM-2·멱등 키, 조교 RRF 하이브리드 검색·예산·의미 기반 캐시, 응답 캐시 allow-list, 에러·페이지네이션 공통 규칙 등)은 그대로 이어받으며, 바뀌는 것은 실행 구조뿐이다. |
| D47 | **AI 프록시(FastAPI)**: 템플릿 예외 조항("Proxy 서버를 사용하는 경우에 한해 FastAPI 사용 가능")에 맞춰 `ai-proxy/`의 경계를 얇게 둔다. `ai-proxy/`는 **GMS(OpenAI 호환) 호출 대리만** 담당한다: 채팅(스트리밍)·임베딩 호출, 목업 모드(`LLM_MODE=mock`), 일일 토큰 예산(`ai:budget:{date}`) 예약·정산, 모델 이름 설정, 타임아웃·재시도 *(분당 제한은 Django, D52)*. **DB에 접근하지 않으며**, 외부에 노출하지 않고 Django만 내부 주소 + `X-Internal-Token`(`INTERNAL_API_TOKEN`)으로 호출한다. Django는 RAG 검색(pgvector·pg_trgm), 대화 저장, 의미 기반 캐시, 지도교수 실행(Celery), 권한·이메일 인증·분당 제한·사용자 일일 한도 검사를 맡는다. 흐름: `브라우저 → Django(SSE) → AI 프록시 → GMS`. |
| D48 | **저장소·제출**: GitHub `ho0829-ui/pjt-fin`이 주 개발 위치다(PR·CI·리뷰·포트폴리오). 조장이 매일 09:00 KST에 `main`과 태그를 GitLab `13-pjt`로 히스토리 그대로 push한다. GitHub ruleset·squash 병합 규칙은 v1과 같다. GitLab `main`은 조장 동기화 전용이며, 팀원 push 권한은 제출 요건용으로 직접 push하지 않는다. 에이전트는 GitLab에 push하지 않는다. |
| D49 | **에이전트 역할**: 구현은 Antigravity(Gemini 4 Neon) 작업자가 맡고, 검수(A·B PR 리뷰)는 Claude Opus 5.5가 맡는다. 조정자가 테스트를 다시 돌려 확인한 뒤 병합한다. 에이전트 공용 규칙의 원천은 루트 [`AGENTS.md`](../../AGENTS.md)다. |
| D50 | **백엔드 규칙**: Python 3.11. `uv`(`backend/pyproject.toml`·`uv.lock`)로 의존성을 관리하고, 제출·배포용 `backend/requirements.txt`를 export한다(CI에서 일치 검사). Django 앱은 13개를 둔다: `common`(공용) + `accounts`·`campus`·`labs`·`quizzes`·`recommendations`·`assistant`·`advisor`·`goldenbell`·`lounge`·`conference`·`library`·`control_room`. 루트 `urls.py`와 `settings`는 F-BASE에서 미리 연결해 두고 이후 PR은 자기 앱만 수정한다. 실시간은 Django Channels(`/ws/` 아래), 비동기 작업은 Celery + beat다. `TIME_ZONE=UTC`, KST 날짜 경계는 `apps.common.time.service_date()`(D34 유지). API 공통 규칙(성공 `{data, meta}`, 에러 `{error: {code, message, details, trace_id}}` 대문자 코드, 커서 페이지네이션)은 `04-api.md` §0을 유지한다. API 계약 원천은 `drf-spectacular`가 생성하는 OpenAPI(`/api/schema/`)이며 프론트 타입도 여기서 생성한다. v1 `docs/openapi/`는 이식 참고용으로만 남긴다. |
| D51 | **골든벨 즉시 채점 (D45 "채점/저장 분리" 대체)**: 정답 키(`gb:{id}:answer_key`)가 Redis에 있으므로 **답안 접수 Lua 안에서 바로 채점**한다. 접수(`HSETNX answered:{seq}`)와 동시에 정답이면 `SADD correct:{seq}`와 정답 기록(`gb:{id}:ans:{seq}` Hash: 선택지·`is_correct`·`latency_ms`·`answer_id`·`received_at`) 및 분포(`HINCRBY dist:{seq}`)를 남기고, 점수(`ZINCRBY board`, M3 점수 인코딩 유지)는 **`reveal`/`end` Lua가 `scored_seq` 가드로 1회 반영 — 공개 전 순위로 정답이 새지 않게(D59 보완)**. 별도 채점 소비자·답안 스트림·채점 상태 집합·채점 대기 판정·채점 DLQ는 모두 제거한다. `reveal` Lua는 마감+유예(Redis `TIME`) 판정 후 즉시 점수 반영 및 탈락을 계산한다(409 사유: `not_closed`·`wrong_phase`·`not_live`). `end` 요청은 Lua 성공(`question` 단계 종료 시 이미 채점된 정답을 점수에 1회 반영) 직후 **같은 요청 안에서 DB `gb_events.status=ended`를 저장**(부분 UNIQUE 해제)하고 Celery `goldenbell.finalize_event`를 발행한다. `finalize_event`는 Redis에서 `gb_answers` 일괄 INSERT(`ON CONFLICT DO NOTHING`), 최종 점수·누적 시간·경쟁 순위·`eliminated_at_seq`·`finalized_at = COALESCE(...)`를 멱등 저장하고 키 TTL을 건다. Celery Beat `goldenbell.refinalize_stale`(1분마다)가 `status=ended ∧ finalized_at IS NULL ∧ updated_at < now()−1분` 회차와 Redis 종료/유실로 고착된 `live` 회차에 `finalize_event`를 재발행하며(관리 명령 `gb_finalize <event_id>` 병행), 확정 재시도는 Beat가 보장한다(D56 발행 실패 규칙 보완). `results`는 확정 전 409 `not_finalized`. D45의 나머지(Redis `TIME` 단일 시계, Lua CAS, 방송 `{kind, seq}`, `host_stats` `online`·`answers_per_sec`, 부분 UNIQUE live)는 유지한다. |
| D52 | **AI 가드 순서와 분당 제한 위치 (D47 보완)**: 사용자별 분당 제한(`rl:ai_chat:{user}`)은 **Django**가 담당한다. `ai-proxy/`는 일일 토큰 예산 예약·정산, 목업, 모델 설정, 타임아웃·재시도만 담당하며 `user_id`를 알지 않는다. 확인 순서(D43 유지): 인증·이메일 인증 → 실험·대화 검증 → 분당 제한(Django) → 사용자 일일 한도(`ai:usage`, Django) → 질문 임베딩(프록시 `/internal/embed`, 전체 예산 검사·예약) → 의미 기반 캐시(Django) → 검색 → LLM(프록시 `/internal/chat/stream`, 예산 예약·정산). 프록시가 `AI_BUDGET_EXCEEDED`나 장애를 반환하면 Django가 `ai:usage`를 1 되돌리고 SSE `error` + `fallback_hint`로 변환한다. |
| D53 | **데이터 모델 원칙 및 앱 경계**: 복합 PK는 쓰지 않는다. 모든 테이블은 `BigAutoField` 대리 키를 두고 조합 유일성은 `UniqueConstraint`로 건다(예외 3건: `ta_conversations.id` uuid, `interest_profiles.user_id` OneToOne PK, `experiment_types.key` 문자열 자연 키 PK — JSON Schema 파일명과 1:1, `type_key` FK 대상). `Concept`은 `building_id` NULL 허용 + `origin`(`content`\|`collected`)을 두고, 콘텐츠 동기화는 `origin=content`만 생성·삭제한다(같은 slug면 `content` 우선). fixture는 자연 키(slug)로 참조한다(`natural_key`, `dumpdata --natural-foreign --natural-primary`). 앱 배치 확정: `InterestProfile`·`/me/interests` → `recommendations`(B), `Follow`·프로필·팔로우 API(`/researchers/*`, `/me/following`, `/me/followers`) → `conference`(B), `accounts`(A)에는 인증·`/me`만 유지. 콘텐츠 동기화·임베딩 명령과 작업(`sync_content`, `embed_content`, `sync_and_embed_content`) → `assistant`(A). 캠퍼스 접속자 WS consumer는 `backend/apps/campus/consumers.py` = A 예외 명시. |
| D54 | **REST 규칙 (F1304)**: REST 경로는 끝 슬래시 없음(`APPEND_SLASH=False`, `DefaultRouter(trailing_slash=False)`, 인증 뷰 포함 모든 뷰를 명세 경로에 직접 매핑), WebSocket은 끝 슬래시 있음. 성공 코드: 200 조회·수정, 201 생성, 202 비동기 접수, 204 삭제(멱등 생성 재요청 200, 취소 204). 405는 `VALIDATION_FAILED` 유지(에러 표에 명시). 동사형 경로 대체: `PUT·DELETE /posts/{id}/accepted-comment`, `PATCH /admin/submissions/{id}`, `GET /admin/submissions?status=`, `PATCH /advisor/assignments/{id}` `{status:"done"}`. 골든벨 `join`·`start`·`next`·`reveal`·`end`는 상태 전이 컨트롤러 리소스 예외로 명시. 추천은 `GET /recommendations?context=result\|home\|post&experiment=&post=&limit=`(로그인 선택, limit 기본 6·최대 10)으로 옮기고 `/me/*`는 모두 로그인 필수로 통일한다. `GET /posts?author={nickname\|me}` 필터 추가. 공개·캐시 GET allow-list는 `/concepts/{slug}/videos`를 포함해 **9개**로 통일한다. |
| D55 | **인증 정책 (v2)**: Google 로그인은 자동 연결하지 않는다. 같은 이메일의 로컬 계정이 있으면 409 `EMAIL_TAKEN`을 반환한다(D58 자체 `accounts.SocialAccount` + 서비스 계층 검사). F-AUTH에서도 필수 보안 규칙(쿠키 refresh `Origin` 검사, 이메일별 5회 실패 15분 423, IP·이메일 요청 제한, 계정 존재 비노출 202, 비밀번호 재설정 시 refresh 전부 폐기)을 유지한다. 비밀번호 8~128자·영문+숫자, 닉네임 NFKC·**2~12자**·**대소문자 무시 유일(`Lower(nickname)`)**·제어/서식 문자(Unicode `Cc`·`Cf`) 거부(중복 시 signup·`PATCH /me` 모두 `409 NICKNAME_TAKEN`), `TRUSTED_PROXY_HOPS` 규칙을 유지한다. |
| D56 | **Celery 신뢰성**: 모든 Celery 작업은 `acks_late=True`, `task_reject_on_worker_lost=True`, 브로커 `visibility_timeout` ≥ 최장 작업 시간을 적용한다. 일시 장애만 지수 백오프로 최대 3회 재시도하고 실패는 Redis `dlq:<task>` 목록에 남긴다. 작업 발행은 `transaction.on_commit`에서 수행하며, 발행 실패는 로그만 남기고 API 응답은 성공한다. 작업 본문은 "서비스 함수 + 얇은 Celery 래퍼"로 분리해 미결 1의 관리 명령 전환 비용을 최소화한다. `content:sync:last.message_id`는 Celery task id를 저장한다. |
| D57 | **데이터 범위**: 개념 500개는 학습 노선도·추천·도서관 검색에 쓴다. **조교 RAG는 published 실험 청크만** 사용하며, 개념 summary 청크는 도서관 하이브리드 검색에서만 사용한다. 강의 영상은 실험 연계 개념(약 60~100개)당 1개를 필수로 하고 나머지는 선택으로 한다. |
| D58 | **인증 구현 확정 (F-AUTH)**: `django-allauth`·`dj-rest-auth`·simplejwt `token_blacklist`는 쓰지 않고 자체 DRF 뷰 + `accounts.SocialAccount(provider, uid, user, email)`로 구현한다. Access JWT만 `djangorestframework-simplejwt`(HS256, `JWT_SECRET` 운영 필수 32바이트 이상, 15분)를 사용하고, Refresh는 불투명 토큰 `{sid}.{secret}` + Redis `auth:refresh:{sid}`(SHA-256 Hash, 최근 N=3 이전 해시 보관, Redis `TIME` 기준 10초 동시 유예, 유예 밖 이전 해시 재사용 전 세션 폐기)·`auth:sessions:{user_id}`(Set, 14일 슬라이딩) + HttpOnly 쿠키 `refresh_token`(`Path=/api/v1/auth`, `SameSite=Lax`, prod `Secure`, `Origin` 필수 검사)으로 관리한다. Google OAuth는 Authorization Code + PKCE(`GET /auth/google/start` → `oauth_state` 쿠키·Redis `auth:google:state:{state}` 10분 1회용 → `POST /auth/google {code, state}` 서버 `httpx` 교환)이며, `email_verified=false`인 Google 계정은 로그인·가입 모두 `403 FORBIDDEN`으로 거부한다. 메일 토큰은 Django 서명 토큰 `{uidb64}.{token}`(인증 24시간·재설정 1시간, `?token=` 링크)과 Celery `accounts.send_email`·`accounts.dispatch_auth_email`(`publish_on_commit`, SMTP/Mailpit·SES SMTP). 비밀번호 해시는 `argon2-cffi`(Argon2id). 닉네임 중복은 signup·`PATCH /me` 모두 `409 NICKNAME_TAKEN`. |
| D59 | **골든벨 구현 확정 (F-GB)**: B의 `quizzes.Question` 진입 전 분리를 위해 `GbQuestion`은 출제 시점 스냅샷(`kind`·`body`·`choices`·`answer`·`explanation`·`experiment_slug`·`building_slug`)을 저장하고 `question_id`는 nullable `BigIntegerField`(인덱스)로 둔다(`quizzes.Question` 진입 후 후속 PR에서 `FK(on_delete=SET_NULL)` 전환 — A). 문제 조회는 `QuestionSource` 어댑터(`GOLDEN_BELL_QUESTION_SOURCE`)로 분리하며 `quizzes.Question` 미존재 시 관리자 생성·문제 풀은 `503 SERVICE_UNAVAILABLE`, 시연·E2E는 `python manage.py gb_create_demo`를 사용한다. 서버 간 방송은 Channels 그룹 `gb.{id}`(`gb.signal` 신호만 전달)로 단일화하고 원시 Pub/Sub `gb:{id}:broadcast`는 제거한다. 비동기 Redis는 `apps.common.redis.get_async_redis()`(모든 키 `rkey()`), 설정은 `GB_ANSWER_GRACE_MS`(0~5000)·`GB_TICKET_TTL_SEC`(30). *(12/12 후속: `join_event`는 `FOR SHARE`로 동시 join 직렬화를 풀고 `end`/`finalize`의 `FOR UPDATE`와만 직렬화, 종료 뒤 첫 접속도 `seq≥1`이면 `state→board→ended`, `finalize_event(repair=True)`는 `live`·`ended`만 허용(`scheduled` 409 `not_started`), Beat 복구 및 `end_event` DB 경합 경로에서도 `ENDED` 신호 방송)* |
| D60 | **실시간 공통 · 캠퍼스 접속자 확정 (F-RT · D42)**: 공용 WS 모듈 `apps.common.ws`에 닫기 코드(`codes.py`), 프레임·토큰 버킷·유휴 가드(`GuardedWebsocketConsumer`), 프로세스 단일 인스턴스 ID(`{hostname}-{pid}-{8hex}`), **캠퍼스·골든벨 합산 IP당 연결 상한**(`RT_MAX_CONNECTIONS_PER_IP`), SIGTERM 드레이닝(`RealtimeRuntime`)을 통합한다. 캠퍼스 접속자 `/ws/campus/`(`apps/campus/{consumers,presence,routing}.py` = A 예외 소유)는 공개 WS로 `campus.Building` 모델 미존재 시 `CAMPUS_BUILDINGS_YAML`(기본 `content/_buildings.yaml`)로 폴백해 60초마다 갱신한다. 커스텀 Daphne 실행기 `python -m config.daphne_server`가 SIGTERM 시 `/api/v1/health`·`/health/ready` 503, 새 WS 핸드셰이크 HTTP 503(`ConnectionDeny(503)`), 기존 연결 앞쪽 절반 분산 `1012 server_restart`, Redis 인스턴스 키 정리를 수행한다(`RT_DRAIN_TIMEOUT_SEC`, 기본 10초). slow consumer는 Twisted `IPushProducer` + `transport.bufferSize`(`RT_SEND_BUFFER_LIMIT_BYTES`, 기본 65536B) 5초 연속 초과 시 `4503 slow_consumer` 닫기 후 소켓 중단으로 정리한다. *(12/12 후속: 캠퍼스 건물 slug 첫 로드 실패 시 `SLUG_RETRY_SEC`(5초) 간격으로 단일 백그라운드 재시도, 로드 성공 뒤 60초 주기 복귀)* |
| D61 | **AI 프록시 · Django AI 가드 확정 (F-TA-1 · D47 · D52)**: 독립 uv 프로젝트 `ai-proxy/`(Python 3.11, FastAPI + `uvicorn` + `openai` + `redis` + `python-dotenv`, `backend/` import·DB 접근·`user_id` 금지)를 구축한다. `/internal/*`는 `X-Internal-Token` 상수 시간 검증(미일치 403 `FORBIDDEN`; 빈 토큰은 `ENV=prod` 시작 거부·개발 403+경고 1회), `/health`는 공개 상태만 반환한다. 오류 본문은 Django 표준 엔벨로프 + `X-Request-ID`(`400 VALIDATION_FAILED`, `403 FORBIDDEN`, `429 AI_BUDGET_EXCEEDED`, `503 AI_UNAVAILABLE` + `details.reason`: `config_missing`/`upstream_error`/`timeout`/`dimension_mismatch`). 엔드포인트: `POST /internal/chat/stream`(SSE `meta`→`token`→`done`·스트림 중 장애 `error`, 클라이언트 끊김 시 상위 스트림 취소·실사용 정산, 목업 4종 `ok`/`slow`/`error`/`budget_exceeded`), `POST /internal/chat`(지도교수용 `tools`/`tool_choice`/`response_format`), `GET·POST /internal/embed`(64개·4,000자·100,000자 상한, `purpose=content` 예산 제외·`query` 예산 포함, 차원 불일치 503), `GET /internal/llm-check` + CLI `python -m app.check`(5항목, 비밀값·URL 비노출). 일일 예산 `ai:budget:{YYYYMMDD}`(KST, TTL 2일)는 Django `rkey`와 동일 규칙이며 Lua soft-cap 예약→실사용 보정→실패 환불(`ENV=prod`+`LLM_MODE=live` 필수). 타임아웃: 연결 5초·첫 토큰 20초·읽기 30초, 첫 바이트 전 연결·타임아웃·5xx 최대 2회 지수 백오프 재시도(스트림 시작 후 0회). Django `apps.assistant.{proxy,guards}`는 `httpx` 프록시 클라이언트·오류 매핑, 분당 제한(`rl:ai_chat:{user_id}`), 원자적 일일 질문 한도(`ai:usage:{user_id}:{date}`), 읽기 전용 예산 판정(`is_budget_exceeded`), `GET /api/v1/me/ai-usage`·`GET /api/v1/admin/ai/check`를 제공한다(`LLM_MODE=live` 운영 설정 시 `INTERNAL_API_TOKEN` 필수). F-TA 2단계(콘텐츠 동기화·임베딩, RAG, 의미 캐시, `/ta/chat` SSE)는 F-LAB 병합 후 이어서 구현한다. **보강(GMS 실측)**: `/models` 미지원(401·403 외 실패) → 최소 채팅으로 연결 판정, 점검 채팅·스트리밍 상한 256·내용 필수, `LLM_REASONING_EFFORT`(기본 `none`, 400 거부 시 프로세스당 1회 폴백)·`/internal/chat` `reasoning_effort` 덮어쓰기, effort≠`none`이면 `LLM_REASONING_HEADROOM_TOKENS`(기본 1024)를 상한·예약에 더함, `reasoning_tokens` 응답·`done`·로그 추가, 상류 오류 `details.reason` = `auth`/`model_not_found`/`unsupported_parameter`/`timeout`/`upstream_error`(코드만), 임베딩 `text-embedding-3-large`+`dimensions=1536`. **보강(PR #42 검수)**: 스트림 끊김 정리·정산·로그를 취소에서 보호하고 첫 토큰 전 끊김도 즉시 상류 종료, `stream_options` 폴백은 해당 파라미터 거부일 때만, 타임아웃 계층(비스트림 40초·첫 토큰 25초·llm-check 45초 < Django `AI_PROXY_TIMEOUT_SEC` 50초), 상류 HTTP 클라이언트 프로세스 공유. |
| D62 | **F-BASE 보강 · B 1단계 선행 확정**: (1) 캠퍼스 건물 slug 로더(`campus/presence.py`)는 `campus.Building` 모델이 있고 행이 1개 이상일 때만 DB를 쓰고, 미존재 또는 0행이면 YAML로 폴백하며 경로 전환 시에만 INFO 1회 로그를 남긴다. (2) 골든벨 503 테스트는 `apps.get_model` 패치로 `quizzes.Question` 유무와 독립시킨다. (3) 공용 공개 GET 응답 캐시(`apps.common.cache`, D54 allow-list 9개 공유)는 Django `CACHES` 대신 `get_redis()`+`rkey("cache", scope, hash)`를 직접 쓰고, 2xx·비개인화 공개 GET만 저장(인증 요청 응답 미저장, 캐시 뷰는 `authentication_classes=[]`+`AllowAny`), 키에는 뷰가 선언한 `query_params`만 넣고 그 밖의 파라미터·128자 초과 값은 우회, 본문 512KB 초과 미저장, Redis 오류 뒤 5초 우회, `rkey("control", "cache_off")` 존재 시 읽기·쓰기 모두 우회, 기본 TTL `PUBLIC_CACHE_TTL_SEC`(60초, 1~3600), 무효화 `invalidate(scope=None)`(커밋 뒤 호출, 최대 TTL만큼 늦게 반영 가능)를 제공한다. Django `CACHES` `KEY_PREFIX`는 `dj`로 바꿔 `cache:*`와 겹치지 않게 하고, 테스트는 루트 `conftest.py`가 테스트마다 캐시와 끄기 플래그(`control:cache_off`)를 비운다. 허용 파라미터라도 같은 이름이 반복되면(`?building_slug=os&building_slug=os`) 캐시를 우회한다. (4) `apps.common.models.TimeStampedModel` 추상 모델(`created_at`, `updated_at`)을 제공한다(기존 `accounts`·`goldenbell` 모델은 유지). (5) `pyyaml`·`jsonschema`를 백엔드 직접 의존성으로 올린다(버전 업그레이드 없음). (6) `advisor.run_for_attempt` 인자는 `attempt_id` 하나로 통일하고 작업이 DB에서 시도·사용자·문항·정답 여부를 읽는다. (7) 소유권·규칙 정리: `frontend/src/components/assistant/**` = A 예외, `backend/apps/campus/tests/test_presence_ws.py` = A, `docs/planning/work-orders/` = B, 작업 일지는 A·B 공통 일지 전용 PR로만 제출. (8) B 확인 완료(D57·퀴즈 fixture) 및 `/concepts` 커서 예외·`rl:recommend_anon` 키를 명세에 반영한다. |

## 미결 목록 (v2)
1. **Celery·Channels·TresJS 허용 여부 강사 확인**: 템플릿의 "Django·Vue 외 프레임워크 불가" 조건에 걸리는지 확인한다. 불가 시 대안: Celery → Django 관리 명령 + Redis 소비자, TresJS → Three.js 직접 사용.
2. **GMS 접속 정보 확정**: GMS base URL, 채팅·임베딩 모델 이름, 일일 크레딧 한도 확인 → AI 예산 기본값(`AI_DAILY_BUDGET_TOKENS`)과 임베딩 차원(`EMBED_DIM`) 확정.
3. **학습 데이터 500개 종류·출처 확정**: 위키백과 CS 문서 등 500개 이상 실데이터 구성 및 CC BY-SA 4.0 출처·라이선스 표기 방식 확정.
4. **YouTube Data API 키 발급 및 할당량**: `search.list` = 100 unit/회, 기본 할당량 10,000 unit/일(하루 최대 100회) → 실험 연계 개념(약 60~100개) 우선 수집 기준 및 일일 할당량 확인(D57).
5. **12/15 체크포인트 범위 재판단**: 필수 요구사항 1차 충족 여부를 점검하고, 일정 지연 시 범위 축소 순서(`01-scope.md`·`10-roles-schedule.md`)에 따라 조정.

기타 사람 작업 및 대기 항목은 [`docs/handoff-checklist.md`](../handoff-checklist.md)를 본다.
