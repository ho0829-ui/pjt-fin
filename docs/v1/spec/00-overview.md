# 00. 프로젝트 개요

## 한 줄 주제
**AI 기반 인터랙티브 CS 실험 캠퍼스**
시뮬레이터로 직접 실험하고, AI 조교와 지도교수가 이해를 이끄는 CS 학습 플랫폼.
RAG·AI 에이전트와 대규모 트래픽을 고려한 실시간 백엔드로 구현.

## 세계관
- 사용자 = **신입 연구원**. 캠퍼스 지도에서 분야별 연구동에 들어가 실험한다.
- AI = **조교**(질문에 힌트 3단계로 답함) + **지도교수**(오개념을 찾아 과제를 내고 복습을 관리함)
- 이벤트 = **대강당 라이브 CS 골든벨** (휴대폰으로 동시 참여)
- 메뉴 = **연구원 단말기** (스마트폰 UI)

## 차별점
1. CS 개념을 **물리적 비유의 실험**으로 보여준다 (컨베이어 위 프로세스, 여행하는 패킷, 도서관 서고 인덱스, 사물함 해시 테이블).
2. AI가 **지금 화면의 시뮬레이터 상태**를 알고 답하며, 정답 대신 유도 질문을 한다.
3. 지도교수 에이전트가 **오개념이 드러나도록 시뮬레이터를 세팅**해서 과제로 낸다.
4. 이 서비스의 **실제 트래픽을 관제실에서 전시**하고, 골든벨로 대규모 동시 접속을 시연한다.

## 확정된 결정 (Decision Log)
| # | 결정 |
|---|---|
| D01 | 주제: CS 학습, 컨셉: 캠퍼스 연구소 (박물관 컨셉은 폐기) |
| D02 | 메인 지도: 실사풍 건축 조감도 이미지 + HTML 오버레이 (아이소메트릭 아님) |
| D03 | 연구동 진입: 전환 영상 → 3D 연구실. 조작이 필요한 실험은 2D 패널 |
| D04 | 연구동 4개: 운영체제, 네트워크, 데이터베이스, 자료구조. 추가는 공사 부지로 |
| D05 | 연구동 = 연구실 템플릿 1개 + 테마 스킨. 실험 = 타입 + 설정값 |
| D06 | 시설: 관제실, 대강당, 도서관, 내 연구실, 라운지, 학회장 / 모의 면접장은 1순위 확장(공사 중) / 코딩 테스트 센터 제외 |
| D07 | 백엔드: FastAPI로 통일 (Spring은 다음 프로젝트로) |
| D08 | 서비스 분리: Core API / AI Service / Realtime / Worker |
| D09 | 데이터: PostgreSQL + pgvector, Redis (캐시, 세션, 요청 수 제한, Pub/Sub, 순위표, Streams 큐) |
| D10 | 인프라: AWS ECS Fargate, Terraform, GitHub Actions, CloudFront + S3 |
| D11 | 로그인: 이메일+비밀번호(이메일 인증, 재설정) + Google. 계정 연결은 하지 않음(별도 계정) |
| D12 | 게스트: 골든벨만 참여 가능, AI 기능 사용 불가 |
| D13 | 비로그인 둘러보기: 지도와 실험(시뮬레이터) 체험 가능, 기록 저장·AI 불가 |
| D14 | AI 이름: 조교, 지도교수. 힌트는 항상 3단계 |
| D15 | 지도교수 첫 범위: 오개념 재현 실험 + 복습 시점 관리 |
| D16 | AI 비용: 일일 예산 상한 + 요청 수 제한 + 의미 기반 캐시 |
| D17 | 모바일 3D: 지원하되 기기 성능별 품질 단계 + 저사양은 2D로 대체 |
| D18 | 병렬 개발: Orca, 에이전트 1개 = worktree 1개 = 영역 1개 |
| D19 | 분담 방식: 기능 단위 풀스택. 공용 영역(common, openapi, spec, 마이그레이션, infra)은 한 사람 소유 |
| D20 | SSAFY 필수 조건: 사실상 없음 (자율) |

### 2026-12-10 핸드오프 검토 후 결정
| # | 결정 |
|---|---|
| D21 | 역할: **최재호(A, 조장)**·**최기영(B)**. 학습 목표가 아니라 크리티컬 패스·작업량 기준, Claude 사용량 여유가 큰 A가 약 60% (`10-roles-schedule.md`) |
| D22 | 리뷰: 모든 PR의 최종 승인은 최재호. 최재호 본인 PR은 AI 리뷰 + CI 통과 후 직접 머지 (ruleset 우회 권한) |
| D23 | 소유권: 경로 단위 표(`docs/ownership.md`). 수정 범위는 작업 지시서의 [범위], 공용 영역은 최재호의 지시서로만 수정 |
| D24 | 작업 일지: `docs/worklog/<이름>/` 사람별 기록. 분담 밖 영역은 "공부할 것"으로 보충 |
| D25 | 로컬 개발: 인프라만 Docker(머신당 1벌), 앱은 uv·pnpm으로 로컬 실행, worktree별 DB·Redis 번호·포트 슬롯. Dockerfile은 배포·통합 확인용 (`02-architecture.md`) |
| D26 | 목업 서버: Prism(openapi 예시 기반), F-BASE(최재호) 소유. 최기영은 `gen:api`와 화면 |
| D27 | AI: GMS 키 전까지 목업 모드(`LLM_MODE=mock`, 실제와 같은 인터페이스) + GMS 연결 점검(CLI·API·A4 화면) (`06-ai.md` §0) |
| D28 | 실험 설정 계약: `docs/openapi/schemas/experiment-types/` JSON Schema가 원천(`11-experiment-types.md`). panel = 설명 + 단계 카드 + 퀴즈. 개념은 `content/<연구동>/_concepts.yaml`, 퀴즈는 고정 `key` |
| D29 | 대표 시뮬레이터 예측 퀴즈의 정답은 CI에서 시뮬레이터 엔진으로 검증 (`verify` 블록) |
| D30 | 내부 API: 내부 주소로만 호출 + CloudFront 경로 차단 + `X-Internal-Token` |
| D31 | 골든벨(1차안): 호스트 수동 진행, 마감은 서버 시각 비교, join 멱등, 오답·미응답 탈락, 동점은 누적 응답 시간. 구현 상태를 보고 발전 |
| D32 | 인증: 미인증 계정 로그인 허용·AI만 이메일 인증 필요, 인증 메일 재발송 API, Google 콜백은 쿠키 + `/auth/refresh`, 비로그인 퀴즈 채점 허용(저장 안 함) — D13 보완 |
| D33 | 임베딩 1536차원 고정(`rag_chunks`·`ta_semcache`는 별도 마이그레이션), 한국어 검색은 pg_trgm + 벡터를 RRF로 결합, 의미 캐시는 Postgres |
| D34 | 서버 여러 대가 같이 세는 값은 서버별 키 + TTL, 서비스 날짜 = KST |
| D35 | F-BASE 공통 계약: Access JWT(HS256, `sub`·`exp`·`iat`·`type`, role·이메일 인증은 매 요청 DB에서), 500 `INTERNAL_ERROR`, 목록은 도메인 키 + limit 기본 20·최대 100, 실험 진행 상태는 뒤로 가지 않음, `best_score`·`attempts`는 서버 계산 (`04-api.md` §0·§1, `03-database.md` §5) |
| D36 | F-BASE·PR #8 리뷰 후 확정: (1) 실험 마크다운 본문은 DB `experiments.content`(`text NOT NULL DEFAULT ''`)에 저장 (`03-database.md` §2), (2) 사용자당 하루 AI 질문 한도 `AI_USER_DAILY_LIMIT`(정수, 기본 30, KST) (`06-ai.md` §4, `ai.yaml`), (3) "오늘의 복습"은 KST 날짜 기준 `next_review_at < 내일 0시(KST)` 통일 (`04-api.md` §1, `core.yaml`), (4) `best_score`는 `context=experiment` 풀이만 집계·퀴즈 0개면 null (`03-database.md` §5, `core.yaml`), (5) 비개인화 조회 6개 완전 공개(인증 없음·CDN 캐시) (`04-api.md` §1, `core.yaml`), (6) 골든벨 참가자 G1~G6 단일 경로 `/golden-bell/:eventId`(WS 상태 전환)·호스트 G7 `/golden-bell/:eventId/host` (`05-screens.md` E), (7) 목업 LLM 모델명은 채팅·임베딩 모두 항상 `mock` (`06-ai.md` §0) |
| D37 | PR #10(F-LAB) 요청 반영: (1) 힌트 열람은 따로 저장하지 않고 채점 제출의 `hint_level`(답하기 전에 본 최대 단계)로 `quiz_attempts`에 기록, (2) 로그인 선택 API(퀴즈 채점·힌트)의 비로그인 요청은 IP당 1분 30회 제한(`QUIZ_ANON_RATE_LIMIT_PER_MIN`, 기본 30) (`04-api.md` §0·§1, `core.yaml`) |
| D38 | PR #10 리뷰 후 확정: (1) 실험 조회(`/experiments/{slug}`, `/questions`)는 `status=published`만, draft·없는 slug는 404, (2) 실험 퀴즈 목록은 `source=content` 문제만(AI가 만든 문제는 지도교수 과제로만), (3) `services/core/tests/conftest.py`는 A·B 공용(변경 시 상대 리뷰) (`04-api.md` §1, `core.yaml`, `ownership.md`) |
| D39 | F-AUTH 1단계 확정: (1) 가입하면 바로 로그인(201 + 세션), (2) refresh는 세션(`sid`) 단위로 회전 — 직전 토큰 10초 유예, 그 밖의 재사용은 세션 전체 폐기, (3) `/auth/refresh`·`/auth/logout`은 `Origin` 검사(logout은 Bearer 없이 쿠키만, 204 멱등), (4) 메일 토큰은 Redis 키에 SHA-256만, 링크는 `#token=` 프래그먼트, (5) 구글은 `email_verified=true`일 때만 인증 처리, 로컬 계정과 연결하지 않음, (6) IP당 분당 제한 login 30·signup 20·guest 60(`GUEST_RATE_LIMIT_PER_MIN`)·resend·forgot 5 + 주소당 1, 클라이언트 IP는 `TRUSTED_PROXY_HOPS`(운영 2), (7) `/auth/test-token`은 `ENV=test` + `X-Internal-Token` (`04-api.md` §1, `03-database.md` Redis) |
| D40 | 콘텐츠 동기화(F-TA-1) 확정: (1) 건물 원천은 `content/_buildings.yaml`이고, 목록에서 빠져도 행은 지우지 않는다, (2) 시설 실험도 `content/<건물 slug>/<slug>.md`, (3) 자연 키(slug·`experiment_types.key`·퀴즈 `(experiment_id, key)`)로 한 트랜잭션에서 갱신해 행 id를 유지한다. 오류가 하나라도 있으면 DB를 바꾸지 않는다, (4) 파일이 사라진 실험은 `draft`로 내린다(기록 유지). 풀이 기록이 있는 퀴즈를 지우면 동기화 실패, 기록 없는 퀴즈와 참조 없는 개념은 삭제, (5) 콘텐츠 퀴즈 `verified` = 실험이 `published`인지. `question_concepts`는 퀴즈 `concepts`(선택), 없으면 실험 concepts 전부, (6) `sort_order`는 선택(기본 flagship 1·나머지 100). 오개념 `config`는 병합한 전체 설정. `experiment_types.version`은 스키마가 바뀌면 +1, (7) YAML은 앵커·별칭·중복 키 금지, 파일 512KB 상한, (8) 임베딩은 Worker가 AI 내부 API `/ai/v1/internal/embed`를 호출한다(F-TA-2) (`03-database.md` §2~§4, `04-api.md` §4) |
| D41 | RAG 자료 준비(F-TA-2) 확정: (1) 임베딩은 AI 내부 API `GET·POST /ai/v1/internal/embed`(`X-Internal-Token`, 64개·각 4,000자·합계 100,000자, 초과 400). `model`은 설정값(목업 `mock`), (2) 임베딩은 일일 AI 예산에 넣지도 막지도 않음(tokens는 로그), (3) 청크는 DB `experiments.content` + 제목에서 코드 펜스 밖 `##` 단위, 1,200자 넘으면 문단→줄→문장→글자로 나눔. `content_hash` = sha256("제목 — 절 제목\n\n본문"), (4) `rag_chunks`에는 published 실험 청크만 둔다(draft가 되면 삭제), (5) 조정(reconcile): 같은 `(content_hash, embed_model)`은 유지, 없는 것만 임베딩, 남는 것 삭제. 모델이 바뀌면 전체 재임베딩. 임베딩 호출은 트랜잭션 밖, 쓰기는 실험별 짧은 트랜잭션. 조정 전체는 세션 advisory lock으로 Worker 한 대만, (6) 출처는 `experiments.sources`(마이그레이션 0005), 실험 청크의 `source_url`·`license`는 NULL, (7) Worker 루프 `python -m app`: 시작 시·동기화 커밋 뒤·30분마다·실패 뒤 백오프로 조정. 조정 실패는 메시지 결과와 무관(ACK) (`06-ai.md` §1, `03-database.md`, `04-api.md` §2·§4) |
| D42 | Realtime 캠퍼스 접속자(F-RT) 확정: (1) `/rt/v1/campus`는 공개(티켓 없음). `ws_ticket`은 골든벨 전용, (2) 남용 방지: `Origin` = `DOMAIN` origin(아니면 HTTP 403), IP당 동시 연결 `RT_MAX_CONNECTIONS_PER_IP`(서버마다, 기본 200, 0 = 없음), 연결별 토큰 버킷(10, 초당 2), 수신 1KiB·프로토콜 4KiB, (3) WS 메시지는 평평한 `{type, ...필드}`(골든벨도 같음), 캠퍼스 C→S `ping`(25초, 응답 없음), 75초 무수신이면 4408, (4) 닫기 코드 1009·1011·1012·4400·4408·4429·4503, 4401·4403은 골든벨 예약, (5) `presence`는 1초마다 전송(변화 없어도), 클라이언트는 5초 무수신이면 재접속, (6) 합산은 서버마다 Redis에서 직접(Lua로 자기 해시 TTL 10초 + `presence:instances` 점수 = Redis TIME, 최근 10초만 합산). `campus:presence` Pub/Sub은 쓰지 않음, (7) `building_slug`는 DB `buildings` 목록(60초마다 갱신)에 있어야 집계, 없으면 건물 밖, (8) 종료: SIGTERM → 새 연결 503 → 1012를 2초에 나눠 보냄 → 최대 8초 → 자기 presence 즉시 삭제 (`04-api.md` §3, `03-database.md` Redis, `services/realtime/CLAUDE.md`) |
| D43 | AI 조교(F-TA-3) 확정: (1) 검색은 `services/ai/app/rag/search.py`. 벡터 top 20(HNSW, 현재 `embed_model`) + trigram top 20(`content`만, `word_similarity` ≥ 0.2) → RRF k=60 → 상위 5. 범위는 질문한 실험이 속한 연구동의 공개 실험, 실험이 없으면 공개 실험 전체. 목업은 trigram만, (2) 게스트 판정은 `Authorization: Bearer`의 점 없는 값에 Redis `guest:{token}`이 있으면 403 `GUEST_NOT_ALLOWED`(만료면 401). 새 헤더 없음. `/ta/conversations/{id}`·`/me/usage`도 같음, (3) 오류 전달: HTTP 429는 분당 `RATE_LIMITED`만, live 설정 누락은 스트림 전 HTTP 503 `AI_UNAVAILABLE`. 전체 예산·사용자 일일 한도 초과는 200 SSE에 `meta` 없이 `error AI_BUDGET_EXCEEDED` + `fallback_hint` 하나, 스트림 시작 뒤 LLM 장애는 `meta` 다음 `error AI_UNAVAILABLE`, (4) 확인 순서: 인증·검증 → 실험·대화(404/400) → 분당 제한(`rl:ai_chat:{user}`, `AI_USER_RPM` 비면 10, 0 = 끔) → LLM 설정 → 사용자 일일 한도(캐시 적중도 1회, LLM 장애·예산 초과는 환불, 연결 끊김은 환불 없음, 0 = 전부 거절) → 전체 예산 → 캐시 → 검색·LLM, (5) 전체 예산 `ai:budget:{date}` = 조교 in + out + 질문 임베딩 토큰. 예상치를 예약하고 끝나면 실제 값으로 정산(soft cap). `AI_DAILY_BUDGET_TOKENS`가 비면 무제한이지만 `ENV=prod` + live면 AI 서비스가 시작하지 않음, (6) 의미 기반 캐시는 실험이 있는 대화의 첫 질문이고 `simulator_state`가 없거나 (`config` = 실험 기본값, `t`·`step` 없음 또는 0)일 때만 조회·저장. 이때 프롬프트의 화면 구역은 클라이언트 상태가 아니라 서버 값(실험 기본 config, t=0)으로 만들어 공유되는 답이 클라이언트가 넣은 값에 좌우되지 않게 한다. 출처가 없거나 잘린 답은 저장하지 않음. 키 = 실험 + 단계 + `embed_model`, 유사도 ≥ 0.95, 7일, `created_at` ≥ `experiments.updated_at`만 적중, (7) 대화 하나 = 실험 하나(다른 실험으로 이으면 400). 남의 대화·없는 대화는 404. `ta_messages`는 질문을 먼저 쓰고 답은 정상 완료 때만 씀. `(conversation_id, created_at)` 인덱스(마이그레이션 0006), (8) 목업 답은 콘텐츠 퀴즈 `hints[단계-1]`(3단계는 해설 포함)로 만들어 `llm/client.py`의 `mock_reply`로 넘김. `fallback_hint`도 같은 퀴즈의 힌트, (9) 지표는 지금 로그 필드(`tokens_in`·`tokens_out`·`cache_hit`·`latency_ms`·`first_token_ms`·`result`)만, Prometheus는 F-CTRL. heading 매칭·trigram 기준값은 F-TA-4 평가 뒤 |
| D44 | 계약 2차(골든벨·지도교수·도서관·관제실·관리자) 확정 — 세부는 04-api.md: 골든벨 (1) 게스트는 `join`·`results`에만 `Authorization: Bearer <guest_token>`(점 없는 값 = Redis `guest:{token}`, D43(2)와 같은 규칙), Realtime은 `ws_ticket`만, (2) `join`은 `live`일 때만(아니면 409 `INVALID_STATE`), `waiting`에 처음 들어온 사람만 생존자·이후는 관전자, 재 join은 멱등, 주체당 1분 30회(IP 아님), (3) 답·정답·분포는 `choices` 인덱스(ox = `["O","X"]`), HTTP 시각은 ISO 8601·WS는 epoch ms + `server_ts`, (4) 점수 = 맞힌 수, 동점은 맞힌 답의 응답 시간 합, 경쟁 순위(1, 2, 2, 4), `board` 점수 = 맞힌 수×10⁷ − 누적 ms, (5) 답안 거부는 연결을 닫지 않고 `rejected{reason}`, 같은 문제 답은 `HSETNX`(같은 `answer_id`면 ack 재전송), (6) 마감 유예 `GB_ANSWER_GRACE_MS`(기본 500): 접수 = 수신 ≤ 마감 + 유예, `reveal`은 마감 + 유예 뒤, 채점 대기가 3초 안에 0이 안 되면 409 `grading_pending`, (7) `end` → `kind=end` → Worker가 최종 순위를 한 트랜잭션으로 저장한 뒤 `results` 열림, 동시에 `live` 회차 1개, (8) 골든벨 WS는 `ping`/`pong`(25초·10초), 닫기 4401·4403·1000; 지도교수 (9) Core는 과제·복습을 읽기만(완료만 예외), 쓰기는 AI `/internal/advisor/run`, 같은 (사용자·실험·오개념)의 `assigned` 과제는 다시 만들지 않음, `expired`는 Worker 일일 작업, (10) 실행하지 않으면 429 대신 200 `skipped` + `reason`, 사용자당 하루 `ADVISOR_USER_DAILY_RUNS`(기본 20), 지도교수 토큰은 `ai:budget`에 포함, (11) `events:attempt` 필드는 PR #25 그대로, 소비자 그룹 `advisor`, DLQ 규칙은 `events:content`와 같음, 부하 테스트는 이메일 미인증 토큰; 도서관 (12) Core → AI `/internal/search`(Service Connect + 내부 토큰), 검색은 공개 + IP당 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`(기본 30), 임베딩 불가·예산 초과면 `mode=keyword`, (13) 문서 = published 실험(slug 같음, 문서 테이블 없음), `/library/docs` 색인 추가; 관제실·관리자 (14) 캐시 끄기는 `CONTROL_ROOM_DEMO=1`일 때만(아니면 403 `demo_only`), (15) `GET /admin/content/sync` 상태 조회 추가(Worker가 `content:sync:last` 기록). 학회장·라운지는 아직 계약 없음 |
| D45 | PR #29 리뷰 반영(D44 보완) — 세부는 04-api.md §3·§4: 골든벨 (1) 시계: 진행 판정 시각(출제·마감, 답안 수신, `reveal` 마감 판정)은 모두 Redis `TIME`(ms), `latency_ms = max(0, 수신 − 출제)`, WS `server_ts`는 서버 시각 허용(카운트다운용, 판정에 안 씀), (2) 원자성: `next`·`reveal`·`end`는 Redis Lua CAS(겹친 둘째 요청 409), `reveal`은 최대 3초 폴링 뒤 판정·phase 전환·탈락 계산을 Lua 하나로(답안 Lua와 같은 시계 + Redis 직렬 실행 → ack 받은 정답이 탈락하지 않음), `end`의 `kind=end`도 같은 Lua, 동시에 `live` 1개는 DB 부분 UNIQUE 인덱스(마이그레이션 0007), 처음 `join`의 Redis 초기화도 Lua 하나, (3) 교착 방지: Worker는 Redis 채점을 먼저·DB 저장은 따로, 채점 못 한 답은 DLQ + `gb:{id}:failed:{seq}` → 채점 대기 = answered − graded − failed, `host_stats.lost` = 공개한 문제의 failed 합, 안전밸브로 `end`를 `question`에서도 허용(그 문제는 공개·탈락 없이 끝남), (4) `kind=end`: 자기 버퍼 flush → 그룹의 다른 pending·lag 0일 때만 최종 저장(멱등) → TTL → `SREM gb:active` → ACK, (5) 확정 표시 `gb_events.finalized_at`(0007, 최종 저장과 같은 트랜잭션), `results`는 `ended` ∧ `finalized_at` 있음일 때만 200(참가자 0명도), (6) 방송은 신호 `{kind, seq}`만, 각 서버가 Redis 최신 값을 읽어 보내고 `eliminated`·`board`·`ended`·`state.me`는 같은 참가자의 모든 연결에, (7) 서버별 집계 `gb:{id}:instances`(Redis TIME 10초) + `gb:{id}:stats:{instance}` `{online, answers_per_sec, p95_ms}`(합·합·최댓값), `KEYS`·`SCAN` 금지, (8) `board` 역산 `final_score = ceil(z/10⁷)`·`total_latency_ms = final_score×10⁷ − z`, `GB_ANSWER_GRACE_MS` 0~5000, (9) `state.choice_count` + 답안 Lua 범위 검사, 정답 인덱스 변환(ox 참 0·거짓 1, choice·predict = `choices.index`)과 `gb:{id}:answer_key`, (10) 진행 API 400 추가, 409 `details.reason` 6종 고정, `reveal`의 마감 값은 직전 문제 유지, 관전자도 0점 참가자로 순위 포함, 종료 키 TTL 목록·DLQ 7일, 요청 제한 키 `rl:gb_join:u:`·`g:`; 지도교수 (11) `trigger=attempt`는 미인증 확인 → 복습 간격 갱신(상한·예산과 무관, 같은 풀이 1회) → 오답 분석·과제 배정에만 일일 상한·예산·중복 검사, (12) 일시 장애는 503(재시도), `200 failed`는 영구 실패만(Worker ACK), `cache_toggle` 과제 없음, 과제 문제는 `verified`·published만, `attempt_id` 없는 attempt는 400; 도서관 (13) `/internal/search` 예시를 hybrid(실제 모델)·keyword(mock)로 분리; 관제실·관리자 (14) `cache-toggle` 검사 순서 인증 → admin → 시연 환경, `control:cache_off` 대상 = 응답 캐시를 두는 공개 GET 8개, 스위치를 바꿀 때 `metrics` 서버 캐시도 지움, `ai.mode`·`budget_tokens`는 Core·AI 태스크에 같은 값 전제(F-INFRA), (15) `content:sync:last` 필드 9개·문자열 인코딩 고정, 보고서 있는 결과만 기록, `lag` null·스트림 없음이면 대기 0, 게스트 토큰은 골든벨 밖 Core에서 401(현행), `results`는 만료 게스트 토큰을 비인증으로 |

결정 대기 항목은 `docs/handoff-checklist.md` §7.
