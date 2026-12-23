# 컴원정 — AI 기반 인터랙티브 CS 실험 캠퍼스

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
| 5 | [`docs/spec/00-overview.md`](docs/spec/00-overview.md) | 프로젝트 요약, 관통 요구사항 대응, 결정 기록(D01~D64), 미결 목록 |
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
- v2 명세 초안(최기영): [`docs/planning/v2-spec-draft-kiyoung.md`](docs/planning/v2-spec-draft-kiyoung.md)
- 디자인 시안: [`docs/design/mockups/`](docs/design/mockups/) · 이미지 프롬프트: [`docs/design/prompts.md`](docs/design/prompts.md)
- 실험 콘텐츠 규칙·템플릿: [`content/CLAUDE.md`](content/CLAUDE.md) · [`content/_template.md`](content/_template.md)
- 작업 일지(사람별): `docs/worklog/jaeho/`, `docs/worklog/kiyoung/`

---

## 로컬 실행 안내 (v2)

- 로컬 인프라(Postgres 16 `pgvector`, Redis, Mailpit)는 메인 체크아웃에서 `docker compose up -d`로 머신당 1벌만 공유하고, worktree마다 별도 DB(`campus_<worktree 이름>`)·Redis DB 번호·포트 슬롯을 사용한다([`docs/spec/02-architecture.md`](docs/spec/02-architecture.md)).
- **백엔드 실행 방법**: [`backend/README.md`](backend/README.md) 참고 (`cd backend && uv sync --locked && uv run python -m config.daphne_server -b 0.0.0.0 -p ${BACKEND_PORT:-8000} config.asgi:application`).
- **AI 프록시 실행 방법**: [`ai-proxy/README.md`](ai-proxy/README.md) 참고 (`cd ai-proxy && uv sync --locked && uv run uvicorn app.main:app --host 127.0.0.1 --port ${AI_PROXY_PORT:-8001} --reload`, GMS 연결 점검은 `uv run python -m app.check`).
- **프론트엔드 실행 방법**: `cd frontend && pnpm install && pnpm dev` (http://localhost:5173). 전체 순서는 아래 7절을 본다.
- **배포 방법**: [`docs/deploy-ec2.md`](docs/deploy-ec2.md)

---

## 관통 프로젝트 제출 README

> 기준: GitHub `main`(2026-12-23, #142까지). 배포 주소: <https://comwonjeong.duckdns.org>
> 상태 표기: ✅ 구현 · 🟡 일부 구현 · ⏸ 보류(이번 제출 범위 밖)

### 1. 팀원 정보 및 업무 분담

| 역할 | 이름 | GitHub | 맡은 일 |
|---|---|---|---|
| A (조장) | 최재호 | `ho0829-ui` | 공용 뼈대·CI, 인증, AI(조교·지도교수·`ai-proxy/`), 실시간·골든벨, 관제실, 라운지, 모든 PR 최종 승인·GitLab 동기화 |
| B | 최기영 | `kyzxyzxyz` | Vue 셸·디자인 시스템, 지도·3D 연구실, 실험·퀴즈·시뮬레이터, 단말기, 내 연구실, 학회장·팔로우, 추천(F-REC), 학습 데이터(F-DATA) |

- 처음 분담은 [`docs/spec/10-roles-schedule.md`](docs/spec/10-roles-schedule.md)(A 23화면 · B 20화면)와 [`docs/ownership.md`](docs/ownership.md)를 따랐다.
- **12/13~12/20에는 A가 B 담당분을 맡았다.** B가 쓴 작업 지시서([`docs/planning/work-orders/`](docs/planning/work-orders/))대로 A가 구현해 병합했고, B는 병합된 PR을 지시서와 대조해 확인했다([`docs/worklog/kiyoung/2026-12-19.md`](docs/worklog/kiyoung/2026-12-19.md)). 12/21부터 B가 다시 구현을 맡아 캠퍼스 지도와 3D 연구실의 디자인, 커뮤니티·시뮬레이터 화면을 만들었다.
- 병합 기록 기준 실제 담당:

| 기능 ID / 화면 | 원래 담당 | 실제 구현 (PR) |
|---|---|---|
| F-BASE·F-AUTH·F-RT·F-GB·F-TA·F-ADV·F-LOUNGE·F-CTRL (백엔드) | A | A (#34~#37, #42, #44, #45, #49, #50) |
| S02~S06 인증 화면 | A | A (#53) |
| F-SHELL Vue 뼈대·F-SIM 엔진 이식 | B | A (#51, #52) |
| F-DATA 개념·선후 관계 / 강의 영상 | B | A (#46 / #61) |
| F-LAB 실험·퀴즈 API, S13 실험, S14 결과 | B | A (#47, #54, #58) |
| F-REC 추천 API·팔로우 신호 | B | A (#55, #57) |
| F-CONF 학회장·팔로우 API | B | A (#56) |
| S10 캠퍼스 지도, S12 3D 연구실 (첫 구현) | B | A (#60, #59) |
| 연구동 4곳 3D 방 모델, 캠퍼스 지도 새 건물·움직임, 호수 공원 | B | B (#89, #99, #105, #113, #125) |
| 완료한 실험만큼 채워지는 연구실, 서비스 이름·로고 | B | B (#132, #133, #137, #127, #135) |
| F-CONF 커뮤니티 샘플 fixture, S23 학회장 갤러리, F-MYLAB `/me/lab` | B | B (#62, #63, #67) |
| T2 조교 채팅, T3 과제함, S22·S26·S27 라운지, S01 첫 화면 | A | A (#70, #72, #71, #73) |
| S30 연구원 프로필, T7 관심사 문답, S20 내 연구실 | B | B (#64, #66, #75) |
| 시뮬레이터 화면 `db_index`·`hash_table` | B | B (#91) |
| 시뮬레이터 화면 `url_journey`, 3D 실험 무대·첫 화면 인트로 | B | A (#82, #139~#141) |
| DB·자료구조 실험 12개, 강의 영상 보강 | B | A (#102, #106, #117 / #104, #122) |
| S28·S29 학회 제출물 상세·제출 | B | A (#118) |
| S21 도서관, S24 관제실, A1~A4 관리자, F-INFRA 배포 | A | A (#108·#109, #120, #119, #126) |

- 병합된 PR 수(2026-12-23, #142까지): `ho0829-ui` 105개 · `kyzxyzxyz` 30개. v1(FastAPI) 시기 PR(#1~#31)을 포함한다.

### 2. 목표 서비스 및 실제 구현 정도

**기능 요구사항 (F1301~F1319)**

| 번호 | 요구사항 | 상태 | 근거 |
|---|---|---|---|
| F1301 | 실험 추천 | ✅ | `recommendations` 앱 4신호·콜드 스타트·클릭 로그(#55·#57), S14 다음 실험(#58), T7 관심사 문답(#66), S26 관련 실험(#71), T1 오늘의 추천(#99·#112) |
| F1302 | 외부 API 활용 | ✅ | GMS(`ai-proxy/` #42), Google OAuth PKCE(#35·S06 #53), YouTube Data API v3(영상 354개 #61·#104·#122), MediaWiki API(개념 579개 #46) |
| F1303 | 연구원 커뮤니티 | ✅ | 라운지 목록·상세·작성(#44·#71), 학회장 갤러리·상세·제출(#56·#63·#118), 연구원 프로필·팔로우(#64), 관리자 검수(#119), 샘플(#62). 라운지 개념·실험 태그(2단계)만 ⏸ |
| F1304 | RESTful 원칙 | ✅ | `/api/v1/` 리소스 URL, `http_method_names` 제한, `{data, meta}`·`{error}` 통일, 커서 페이지네이션 (5절) |
| F1305 | 서비스 배포 (선택) | ✅ | AWS EC2 1대에 Docker Compose로 배포, HTTPS(#126). <https://comwonjeong.duckdns.org> (7절) |
| F1306 | 회원·인증 | ✅ | 가입·이메일 인증·비밀번호 재설정·Google·refresh 회전(#35), S02~S06(#53), T6 설정(#99), 골든벨 게스트 토큰(백엔드) |
| F1307 | 캠퍼스 지도 | 🟡 | S10 3D 조감도·건물 안내·낮밤 전환(#60·#99·#113·#125), 접속자 WS `/ws/campus/`(#37). S25 공사 부지 화면 ⏸ |
| F1308 | 3D 연구실 | 🟡 | 연구동 4곳의 3D 방 모델(#89·#105), 완료한 실험 수만큼 물건이 채워지는 8단계 연구실(#132·#137), 품질 단계·2D 대체(#59). S11 진입 전환 영상 ⏸ |
| F1309 | 실험·시뮬레이터 | ✅ | 실험 24개 모두 공개(연구동마다 6개). S13 설명→실험→문제→결과(#54·#139). 시뮬레이터 화면 5종 `cpu_scheduler`·`url_journey`(#82)·`db_index`·`hash_table`(#91)·`panel`. CPU 스케줄링·페이지 교체·그래프 탐색·TCP는 3D 실험 무대(#139~#141) |
| F1310 | 퀴즈·학습 기록 | ✅ | 채점·힌트 단계·진행도 API(#47), `/me/progress`·`/me/lab`(#67), T4 학습 노선도(#99) |
| F1311 | AI 조교 | ✅ | RAG·힌트 3단계·SSE·예산 초과 정적 힌트(#50), T2·S13 조교 패널(#70), 조교 평가 질문과 `eval_rag` 명령(#110) |
| F1312 | 지도교수 | ✅ | 오개념 과제·SM-2 복습(#49), T3 과제함·오늘 복습(#72) |
| F1313 | CS 골든벨 | 🟡 | 백엔드: Lua 즉시 채점·Channels WS·Celery 확정(#36·#40). A1 회차 관리 화면(#119). **G1~G7 진행 화면 ⏸** |
| F1314 | 연구원 단말기 | ✅ | T1 홈·T4 학습 노선도·T5 내 연구실 요약·T6 설정(#99), T2 조교(#70), T3 과제함(#72), T7 관심사 문답(#66) |
| F1315 | 내 연구실 | ✅ | `GET /me/lab`(#67), S20 요약·진행도·풀이 기록·게시글·제출물·팔로우(#75) |
| F1316 | 도서관 | ✅ | 검색·문서 API(#108), S21 검색·문서 읽기 화면(#109). 실험 문서와 위키백과 개념을 함께 찾고 출처·라이선스를 보여 준다 |
| F1317 | 관제실 | ✅ | 지표·캐시 끄기 API(#45), S24 화면(#120): 5초마다 지표 갱신, 캐시를 켰을 때와 껐을 때의 응답 시간 비교 |
| F1318 | 관리자 | 🟡 | A1 골든벨 회차·A2 학회 검수·A3 콘텐츠 동기화·A4 AI 연결 상태(#119). 골든벨 시작 버튼은 진행 화면이 없어 두지 않음 |
| F1319 | 모의 면접장 (선택) | ⏸ | S25 공사 부지 화면 ⏸ |

**비기능 요구사항 (NF1301~NF1311)**

| 번호 | 요구사항 | 상태 | 근거 |
|---|---|---|---|
| NF1301 | Git 활용 | ✅ | GitHub Flow·Conventional Commits·Squash 병합, GitLab `13-pjt` 동기화 (8절) |
| NF1302 | API Key 관리 | ✅ | `.env`(`.env.example`만 커밋), GMS 키는 `ai-proxy/` 안에서만 사용, Vue는 공개 값만 `VITE_`, gitleaks(CI·pre-commit) |
<<<<<<< HEAD
| NF1303 | 학습 데이터 500개+ | ✅ | 실제 출처 1,858개(아래 표). 퀴즈 200개 목표는 미달(72개) |
| NF1304 | 페이지 다양성 | ✅ | 화면 43개 중 34개 구현. 남은 9개는 S11 진입 전환, S25 공사 부지, G1~G7 골든벨 진행. 커뮤니티 샘플 fixture |
| NF1305 | 응답 속도 | ✅ | 배포 서버 실측: 지도 첫 화면 0.85초(목표 2.5초), 일반 API p95 36~73ms(목표 200ms, 도서관 검색만 399ms), 3D 58~60fps(M2 Mac). 공개 GET 9개 Redis 응답 캐시(D54). 측정 기록 PR #143 |
| NF1306 | 대규모 동시 접속 | 🟡 | 로컬에서 동시 200명: 응답 p95 31ms, 실패 0건(PR #143). Channels Redis 레이어·IP 상한·드레이닝(#37). 배포 서버와 골든벨([`loadtest/k6/golden_bell.js`](loadtest/k6/golden_bell.js)) 동시 접속은 재지 않음 |
=======
| NF1303 | 학습 데이터 500개+ | ✅ | 실제 출처 1,656개(아래 표). 퀴즈 200개 목표는 미달(36개) |
| NF1304 | 페이지 다양성 | ✅ | 라우트 43개 등록, `main`에 실제 화면 15개(S01~S06·S10·S12·S13·S14·S23·T3·E01~E03) + 열린 PR 7개(T2·S22·S26·S27·S30·T7·S20), 커뮤니티 샘플 fixture |
| NF1305 | 응답 속도 | ✅ | 공개 GET 9개 Redis 응답 캐시(D54), three.js 동적 import로 첫 화면 분리(#59). 배포 서버에서 지도 첫 화면 0.85초(목표 2.5초), 일반 API p95 36~73ms(목표 200ms), 3D 58~60fps(M2 Mac) — [측정 기록](docs/perf/2026-12-23.md) |
| NF1306 | 대규모 동시 접속 | 🟡 | k6 스크립트 [`loadtest/k6/golden_bell.js`](loadtest/k6/golden_bell.js), Channels Redis 레이어·IP 상한·드레이닝(#37). [`browse.js`](loadtest/k6/browse.js)로 로컬에서 동시 200명: 응답 p95 31ms, 실패 0건([기록](docs/perf/2026-12-23.md)). 배포 서버·골든벨 부하는 재지 않음 |
>>>>>>> origin/docs/readme-submission
| NF1307 | 인증·남용 방지 | ✅ | refresh 회전·재사용 감지, 요청 제한(로그인·퀴즈·AI·골든벨·커뮤니티 쓰기·추천 클릭), CORS·Origin 검사, WS `OriginValidator`, DOMPurify |
| NF1308 | AI 예산 | ✅ | 일일 토큰 예산(`ai-proxy`), 사용자 일일 30회·분당 10회, 의미 캐시, 목업 모드 (6절) |
| NF1309 | 테스트·CI | ✅ | [`ci.yml`](.github/workflows/ci.yml) 필수 체크: ruff·pytest(백엔드·`ai-proxy`), 마이그레이션 검사, OpenAPI 스키마 검증, ESLint·타입·Vitest·빌드(프런트), gitleaks, Docker 빌드 |
| NF1310 | 상태 처리 | 🟡 | 공용 Loading/Empty/Error·AI 상태 컴포넌트(#51). 구현된 화면에만 적용 |
| NF1311 | 모바일 3D | ✅ | S12 기기 성능별 품질 단계 + fps 하향 + 2D 대체(#59) |

**NF1303 데이터 (저장소 파일에서 직접 셈)**

| 데이터 | 개수 | 파일 | 출처 · 라이선스 |
|---|---|---|---|
| CS 개념 | 579 (os 137 · network 123 · db 102 · ds 96 · 미분류 121) | [`backend/fixtures/concepts.json`](backend/fixtures/concepts.json) | 한국어 위키백과(MediaWiki API), 개념마다 `source_url`·CC BY-SA 4.0 저장 |
| 개념 선후 관계 | 925 | [`backend/fixtures/concept_links.json`](backend/fixtures/concept_links.json) | 위키백과 문서 링크 기반 |
| 강의 영상 | 354 (실험 개념 71 · 수집 개념 283) | [`backend/fixtures/videos.json`](backend/fixtures/videos.json) | YouTube Data API v3. 영상 ID·제목·채널만 저장, 재생은 임베드. 같은 영상을 여러 개념에 연결한 것이 있어 서로 다른 영상은 342개 |
| 실험 콘텐츠 | 24 (os 6 · network 6 · db 6 · ds 6) | [`content/`](content/) | 직접 작성, 실험마다 위키백과 출처(CC BY-SA 4.0) 표기 |
| 퀴즈 · 오개념 | 72 · 53 | `content/**/*.md` 머리말 | 직접 작성. `questions.json`(AI 보강·검수)은 만들지 않음 |
| 커뮤니티 샘플 | 사용자 10 · 글 30 · 댓글 60 · 학회 제출 5 (+좋아요·팔로우, 총 181개) | [`backend/fixtures/community.json`](backend/fixtures/community.json) | 직접 작성한 샘플(실제 출처 데이터 수에는 넣지 않음) |

- 실제 출처 합계: 개념 579 + 선후 관계 925 + 영상 354 = **1,858개**.

### 3. 데이터베이스 ERD

- 전체 관계도(34개 테이블)와 필드: [`docs/spec/03-database-erd.md`](docs/spec/03-database-erd.md). 아래는 실제 Django 모델 기준 핵심 관계다(`created_at`·`updated_at` 생략).
- 다른 점: 명세의 `post_tags`(라운지 태그)는 2단계라 모델이 아직 없다.

```mermaid
erDiagram
    USER ||--o{ EXPERIMENT_PROGRESS : "진행"
    USER ||--o{ QUIZ_ATTEMPT : "풀이"
    USER ||--o| INTEREST_PROFILE : "T7 관심사"
    USER ||--o{ RECOMMENDATION_LOG : "노출·클릭"
    USER ||--o{ FOLLOW : "팔로우"
    USER ||--o{ POST : "작성"
    USER ||--o{ SUBMISSION : "제출"
    USER ||--o{ TA_CONVERSATION : "조교 대화"
    USER ||--o{ ASSIGNMENT : "지도교수 과제"
    USER ||--o{ REVIEW_SCHEDULE : "SM-2 복습"
    BUILDING ||--o{ EXPERIMENT : "연구동"
    BUILDING |o--o{ CONCEPT : "분류"
    EXPERIMENT_TYPE ||--o{ EXPERIMENT : "설정 형식"
    EXPERIMENT ||--o{ EXPERIMENT_CONCEPT : ""
    CONCEPT ||--o{ EXPERIMENT_CONCEPT : ""
    CONCEPT ||--o{ CONCEPT_PREREQUISITE : "선행 개념"
    CONCEPT ||--o{ CONCEPT_SOURCE : "출처·라이선스"
    CONCEPT ||--o{ VIDEO : "강의 영상"
    EXPERIMENT ||--o{ QUESTION : "문제"
    QUESTION ||--o{ QUIZ_ATTEMPT : ""
    EXPERIMENT ||--o{ EXPERIMENT_PROGRESS : ""
    EXPERIMENT ||--o{ ITEM_SIMILARITY : "협업 필터링"
    EXPERIMENT ||--o{ RECOMMENDATION_LOG : "추천 실험"
    EXPERIMENT ||--o{ RAG_CHUNK : "RAG 청크"
    TA_CONVERSATION ||--o{ TA_MESSAGE : ""
    EXPERIMENT ||--o{ ASSIGNMENT : "재현 실험"
    POST ||--o{ COMMENT : "댓글·대댓글"
    POST ||--o{ POST_LIKE : ""
    POST |o--o{ SUBMISSION : "채택 시 토론 글"
    SUBMISSION ||--o{ SUBMISSION_LIKE : ""
    GB_EVENT ||--o{ GB_QUESTION : "스냅샷"
    GB_EVENT ||--o{ GB_PARTICIPANT : "회원·게스트"
    GB_PARTICIPANT ||--o{ GB_ANSWER : ""
```

### 4. 추천 알고리즘 설명 (F1301)

- 코드: [`backend/apps/recommendations/engine/`](backend/apps/recommendations/engine/), API `GET /api/v1/recommendations?context=result|home|post`, 기본 6개(1~10).
- 후보: 공개(published) 실험 중 이미 완료한 실험, 기준 실험(결과 화면), 관제실 시연 실험(`cache_toggle`)을 뺀다.

**① 개인화 점수 (풀이 기록이 있는 로그인 사용자)** — [`scoring.py`](backend/apps/recommendations/engine/scoring.py), [`signals.py`](backend/apps/recommendations/engine/signals.py)

| 신호 | 가중치 | 계산 (0~1) |
|---|---|---|
| 선수 개념 충족 | 0.35 | 실험 개념의 선행 개념 중 익힌 개념(완료 실험·맞힌 문항의 개념) 비율. 선행 개념이 없으면 0.5 |
| 오개념 보강 | 0.30 | 실험 개념 중 약한 개념(최근 14일 오답 뒤 아직 못 맞힌 문항의 개념) 비율 |
| 아이템 기반 협업 필터링 | 0.20 | 기준 실험(결과 화면) 또는 최근 완료 실험 최대 5개에서 후보로의 `ItemSimilarity` 최댓값 |
| 팔로우 활동 | 0.15 | 최근 30일 안에 그 실험을 완료한 팔로잉 연구원 수 / 3 (최대 1) |

- 라운지 글 기준(`context=post`)은 오개념 대신 **글 개념 일치도 0.30**을 쓴다.
- 최종 점수 = 가중합 × 관심 연구동 보정(T7에서 고른 연구동 ×1.2) × 수준별 난이도 보정(입문은 쉬운 실험 ×1.2·어려운 실험 ×0.8, 심화는 반대, 중급 ×1.0).

**② 콜드 스타트 (비로그인 또는 풀이 기록 0건)** — [`cold_start.py`](backend/apps/recommendations/engine/cold_start.py)
- 입문 실험(난이도 1 또는 선행 개념 없음) **0.5** + 인기(최근 30일 완료 수 / 최댓값) **0.3** + T7 관심 연구동 **0.2**.
- 라운지 글 기준은 글 개념 일치 0.5 + 입문 0.3 + 인기 0.2.

**③ 다양성 보정** — 점수 순으로 하나씩 고르며, 같은 연구동을 한 번 고를 때마다 그 연구동 남은 후보 점수에 **×0.8**을 곱한다(동점은 대표 실험 → 쉬운 난이도 → slug 순).

**④ 협업 필터링 유사도** — [`similarity.py`](backend/apps/recommendations/engine/similarity.py)
- 사용자×완료 실험 이진 행렬의 코사인 유사도. 공통 사용자 2명 이상인 쌍만, 실험마다 상위 20개를 `ItemSimilarity`에 저장한다.
- Celery beat가 **매시 정각** 다시 계산한다(`recommendations.recompute_similarities`, 일시 장애 3회 재시도 후 DLQ).

**⑤ T7 관심사 문답** — `PUT /api/v1/me/interests`로 관심 연구동·목표(면접 대비/CS 기초/프로젝트)·수준(입문/중급/심화)을 `InterestProfile`에 저장한다. 위 보정과 콜드 스타트 관심 점수에 쓴다. 화면은 단말기 T7(#66).

**⑥ 노출·클릭 로그** — 추천할 때마다 항목별 `RecommendationLog`(순위·점수·신호별 값·이유 문구)를 남기고, 누르면 `POST /recommendations/{log_id}/clicks`가 `clicked_at`을 한 번만 기록한다. 이유 문구는 가장 크게 기여한 신호로 만든다(예: "지난 퀴즈에서 틀린 ○○를 다시 다뤄요", 조사는 받침에 맞춤).
- 로그는 Django 관리자에서 문맥별로 볼 수 있다. 클릭률 집계 화면은 없다.

### 5. 핵심 기능

화면 흐름 순서. 각 줄 끝은 화면 ID와 PR.

1. **캠퍼스 지도** — 3D 조감도에서 연구동·시설을 눌러 이동한다. 낮과 밤을 바꿀 수 있고, 모바일은 건물 목록으로 보인다. (S10, #60·#99)

   ![캠퍼스 지도](docs/images/readme/s10-campus.jpg)

2. **3D 연구실** — 연구동마다 다른 3D 방에서 실험대를 고른다. 실험을 끝낼 때마다 방에 물건이 들어온다. 느린 기기는 품질을 낮추거나 2D 목록으로 바꾼다. (S12, #59·#89·#132)

   ![운영체제 연구실](docs/images/readme/s12-lab.jpg)

3. **실험** — ① 설명 ② 실험(시뮬레이터 조작) ③ 문제 풀이 ④ 결과. CPU 스케줄링은 두 알고리즘을 3D 무대에서 겨뤄 본다. 진행은 자동 저장된다. (S13, #54·#139)

   ![CPU 스케줄링 실험](docs/images/readme/s13-experiment.jpg)

4. **결과 + 다음 실험 추천** — 채점·해설, 지도교수 안내, 추천 이유가 붙은 다음 실험, 관련 강의 영상을 보여 준다. (S14, #58)

   ![실험 결과와 다음 실험 추천](docs/images/readme/s14-result.jpg)

5. **AI 조교** — 실험 화면 옆 패널과 단말기에서 질문한다. 힌트는 되묻기 → 개념 힌트 → 정답 3단계이고, 답은 SSE로 흘러나오며 출처 실험이 붙는다. (T2·S13 패널, #70)

   ![AI 조교](docs/images/readme/t2-ta.jpg)

   (로컬 목업 모드에서 찍은 화면이다. 배포 서버는 실제 AI로 답한다.)

6. **지도교수 과제** — 퀴즈를 틀리면 오개념을 재현하는 설정으로 실험 과제가 배정되고, 과제함에서 S13(`?assignment={id}`)으로 연다. 맞히든 틀리든 SM-2 복습 일정이 갱신된다. (T3, #72)

   ![지도교수 과제함](docs/images/readme/t3-assignments.jpg)

7. **연구원 커뮤니티** — 라운지에서 S13 화면 상태를 첨부해 질문하고, 댓글·채택·관련 실험 추천을 본다(S22·S26·S27, #71). 학회장에서는 직접 만든 실험 설정을 제출하고 다른 사람의 설정을 바로 돌려 본다(S23·S28·S29, #63·#118). 연구원 프로필에서 팔로우한다(S30, #64).

   ![라운지 글](docs/images/readme/s26-lounge.jpg)

   ![학회장 갤러리](docs/images/readme/s23-conference.jpg)

8. **도서관** — 실험 문서와 위키백과 개념을 한 번에 검색한다. 출처와 라이선스가 항상 보인다. (S21, #109)

   ![도서관 검색](docs/images/readme/s21-library.jpg)

9. **관제실** — 접속자, 응답 시간, 오류율, 캐시 적중률을 5초마다 보여 준다. (S24, #120)

   ![관제실](docs/images/readme/s24-control-room.jpg)

**F1304 RESTful 설계 근거** ([`docs/spec/04-api.md`](docs/spec/04-api.md) §0)
- **리소스 URL**: `/api/v1/` 아래 명사 복수형(`/experiments/{slug}`, `/posts/{id}/comments`), 내 자원은 `/me/*`. 끝 슬래시 없음.
- **Method 제한**: 뷰마다 `http_method_names`로 허용 Method를 명시한다. 그 밖의 Method는 405.
- **상태 코드**: 200·201·204, 400 `VALIDATION_FAILED`, 401 `AUTH_REQUIRED`, 403, 404, 409, 429 `RATE_LIMITED`, 503 `SERVICE_UNAVAILABLE`/`AI_UNAVAILABLE`.
- **통일 형식**: 성공 `{"data": ..., "meta": {}}`, 에러 `{"error": {"code", "message", "details", "trace_id"}}`. `trace_id`는 응답 헤더 `X-Request-ID`와 같다.
- **커서 페이지네이션**: 목록은 `meta.next_cursor`(불투명 토큰, 마지막은 `null`). 조작된 커서는 400.
- **예외 — 골든벨 상태 전이 컨트롤러 리소스**: `POST /golden-bell/events/{id}/join`, `POST /admin/golden-bell/events/{id}/{start|next|reveal|end}`. 서버 상태 기계의 전이라서 리소스 생성·수정으로 표현하지 않고, 잘못된 전이는 `409 INVALID_STATE`로 막는다.

### 6. 생성형 AI 활용

**서비스 안의 AI** ([`docs/spec/06-ai.md`](docs/spec/06-ai.md))

| 기능 | 구현 |
|---|---|
| AI 조교 (RAG) | 실험 콘텐츠를 `##` 절 단위, 1,200자 이하 청크로 나눠 임베딩(1536차원, pgvector). 질문마다 벡터 상위 20 + trigram 상위 20을 **RRF(k=60)**로 합쳐 5개 사용(지금 하는 실험의 자료는 한 번 더 더해 앞으로 올린다). 같은 실험·힌트 단계의 같은 질문이고 cosine ≥ 0.95면 **의미 캐시**(7일)로 답을 재사용. 답은 **SSE**(`meta` → `token`… → `sources` → `done`/`error`). 힌트 단계별 출력 상한 300/500/800 토큰 |
| 지도교수 (에이전트) | 오답 문항에 연결된 오개념이 있으면 **규칙 경로**(콘텐츠의 오개념 설정으로 과제 배정, LLM 미사용). 없으면 **LLM 에이전트**가 도구 6개(`get_learning_history`·`get_wrong_answers`·`get_prerequisites`·`search_experiments`·`build_simulator_config`·`assign_task`)를 최대 5단계 호출. 만든 설정은 실험 타입 JSON Schema로 검증. 복습은 SM-2(LLM 미사용) |
| `ai-proxy/` (내부 전용 FastAPI) | GMS 호출을 대신하고 **일일 토큰 예산**을 예약·정산(초과 시 `AI_BUDGET_EXCEEDED`). **목업 모드**(`LLM_MODE=mock`)와 실패 시나리오로 키 없이도 화면·가드를 같은 흐름으로 확인. DB 접근 없음, `X-Internal-Token` 필수 |
| Django 가드 | 이메일 인증 사용자만, 사용자 **분당 10회**·**하루 30회**(실패 시 1회 환불, 관리자는 하루 제한 없음), 질문 2,000자·화면 상태 4KB·이력 6개 상한. 자료·화면 상태·질문을 요청별 무작위 **nonce 구분자**로 감싸 프롬프트 주입을 막는다. 예산 초과·장애 시 정적 힌트로 대체 |

**개발 과정의 AI 활용** ([`AGENTS.md`](AGENTS.md), [`docs/spec/09-conventions.md`](docs/spec/09-conventions.md))
- **사람이 범위를 정한다**: 조장이 기능·화면마다 작업 지시서(`[작업]·[명세]·[범위]·[완료 기준]·[금지]`)를 쓴다. 에이전트는 `[범위]` 경로만 고치고, 범위 밖은 "변경 요청"으로 보고한다.
- **구현과 검수를 나눈다**: 구현 에이전트(Antigravity·Claude Code)가 작업마다 독립 worktree·DB·포트에서 구현한다. 별도 세션의 검수 에이전트(Claude)가 PR을 리뷰한다.
- **사람이 병합한다**: 조장이 변경 파일을 [`docs/ownership.md`](docs/ownership.md)와 대조하고, 테스트 삭제·skip 여부와 비밀값(gitleaks)을 확인한 뒤 CI 통과 PR만 Squash 병합한다.
- **한계도 있었다**: 에이전트가 지시서 범위 밖 공용 파일을 만든 일(S13 `simulatorState.ts`, 승인 후 유지), 스키마 선언과 실제 응답이 어긋난 채 병합된 일(라운지 목록, #71에서 수정)이 있었다. 둘 다 사람이 확인 단계에서 찾아 기록했다.

### 7. 배포 URL

**<https://comwonjeong.duckdns.org>**

- AWS 서울 리전 EC2 1대에 Docker Compose로 PostgreSQL, Redis, 백엔드, Celery, `ai-proxy/`, 웹(Caddy)을 함께 올렸다. HTTPS 인증서는 Caddy가 자동으로 받는다. 구성은 [`infra/ec2/`](infra/ec2/), 순서는 [`docs/deploy-ec2.md`](docs/deploy-ec2.md)에 있다.
- 지도, 연구실, 라운지, 학회장, 도서관은 로그인 없이 볼 수 있다. AI 조교와 풀이 기록은 가입해야 쓸 수 있다.

**로컬에서 실행하기**

- 준비물: Docker, Python 3.11 + `uv`, Node + `pnpm`. `.env`는 `.env.example`을 복사해 쓴다(GMS 키가 없으면 `LLM_MODE=mock`).

```bash
# 1) 로컬 인프라 (Postgres+pgvector, Redis, Mailpit)
docker compose up -d

# 2) 백엔드 DB·콘텐츠·데이터 (backend/)
cd backend && uv sync --locked
uv run python manage.py migrate
uv run python manage.py sync_content            # content/**/*.md → 실험·퀴즈
uv run python manage.py loaddata fixtures/concepts.json fixtures/concept_links.json \
  fixtures/videos.json fixtures/community.json   # 개념·선후 관계·영상·커뮤니티 샘플
uv run python manage.py embed_content           # RAG 청크 임베딩 (ai-proxy 실행 필요)

# 3) 서버 (각각 새 터미널)
cd ai-proxy && uv sync --locked && uv run uvicorn app.main:app --port 8001
cd backend && uv run python -m config.daphne_server -b 127.0.0.1 -p 8000 config.asgi:application
cd backend && uv run celery -A config worker -l info   # 지도교수·조회수 등
cd backend && uv run celery -A config beat -l info     # 추천 유사도 매시 재계산
cd frontend && pnpm install && pnpm dev
```

- `loaddata`를 `embed_content` 앞에 둔다. `embed_content`가 수집 개념 요약도 함께 임베딩하기 때문이다. `videos.json`은 `sync_content`가 만든 실험 연계 개념을 참조하므로 `sync_content` 뒤에 적재한다.
- 자세한 설정: [`backend/README.md`](backend/README.md), [`ai-proxy/README.md`](ai-proxy/README.md), [`docs/spec/02-architecture.md`](docs/spec/02-architecture.md).

### 8. Git 원칙 · 브랜치 용도 · 커밋 스크린샷 (NF1301)

| 항목 | 규칙 ([`docs/spec/09-conventions.md`](docs/spec/09-conventions.md)) |
|---|---|
| 흐름 | **GitHub Flow**. GitHub `ho0829-ui/pjt-fin`에서 개발·PR·CI·리뷰 |
| 제출 동기화 | 조장이 GitHub `main`·태그를 GitLab `13-pjt`로 히스토리 그대로 push. GitLab `main`은 동기화 전용(팀원·에이전트 직접 push 금지) |
| 커밋 | Conventional Commits(`feat:` `fix:` `docs:` `refactor:` `test:` `chore:`), 테스트가 통과하는 의미 단위, `git add -A` 금지 |
| PR | 하나의 PR = 하나의 화면 또는 기능. 무엇을·왜·관련 ID·테스트 방법·스크린샷 |
| 병합 | `main` ruleset: PR 필수, 승인 1명, CI 필수, force push·삭제 금지, **Squash 병합** |

| 브랜치 접두사 | 용도 | 예 |
|---|---|---|
| `feat/<기능·화면 ID>-…` | 기능·화면 구현 | `feat/F-REC-api`, `feat/S23-conference-gallery` |
| `fix/…` | 버그 수정·리뷰 반영 | `fix/auth-refresh-reload` |
| `docs/…` | 명세·지시서·작업 일지 | `docs/v2-spec`, `docs/worklog-kiyoung-1221` |
| `content/…` | 실험 콘텐츠 초안·검수 | `content/publish-os-network` |
| `data/…` | 수집 데이터 fixture | `data/videos-fixture` |
| `chore/…` | 설정·선행 작업 | `chore/F-BASE-b-prereqs` |

<!-- TODO(A): GitLab 커밋 그래프 스크린샷 -->

**트러블슈팅 기록**

| 문제 | 원인 | 해결 |
|---|---|---|
| 쌓은 PR의 add/add 충돌 (#63 → #64) | S30(#64)을 S23(#63) 브랜치 위에 쌓았다. #63이 Squash 병합되면서 원래 커밋과 다른 새 커밋이 되어, 같은 파일(`conference.ts`)을 양쪽이 "새로 만든" 충돌이 났다 | `git merge origin/main`으로 충돌을 풀어 S23 위에 S30 함수만 남겼다(rebase·force push 없이) |
| 라운지 목록 스키마 불일치 (#71) | `GET /posts` 스키마는 `data: PostListItem[]`(배열)인데 실제 응답은 `data: {posts: [...]}`였다. 프런트가 두 모양을 다 받는 분기를 넣어야 했다(#64 변경 요청) | 뷰에 페이지네이션 클래스를 선언해 스키마를 실제 응답과 맞추고, 스키마 모양 테스트를 추가했다 |
| 로컬 슬롯끼리 refresh 쿠키 충돌 (#74) | 쿠키는 포트를 구분하지 않는다. 여러 worktree가 `localhost`의 같은 `refresh_token` 쿠키를 덮어써서, 새로고침하면 refresh가 401이 되고 로그아웃됐다 | 슬롯 1 이상이면 쿠키 이름에 슬롯 번호를 붙였다(`refresh_token_s1` 등). 슬롯 0·운영은 그대로, 회귀 테스트 11개 |
| gitleaks가 모든 PR CI를 막음 ([`docs/worklog/jaeho/2026-12-11.md`](docs/worklog/jaeho/2026-12-11.md)) | gitleaks는 모든 ref를 검사한다. 비밀값처럼 보이는 테스트 문자열이 원격 브랜치 하나에만 있어도 전체 CI가 실패했다 | 테스트 비밀값을 실행마다 `secrets.token_urlsafe()`로 만들도록 규칙화했다 |

### 9. 단계별 배운 점 · 어려웠던 점 · 느낀 점

**최재호 (A)** <!-- 초안: 재호님 검토 -->

| 단계 | 배운 점 · 어려웠던 점 |
|---|---|
| 기획·설계 | 계약 PR과 구현 PR을 병렬로 만들면 NULL 허용 같은 세부가 갈라진다. 병합 전에 스키마끼리 대조해야 한다. v1(FastAPI 4서비스)에서 v2(Django)로 바꾸며 명세를 다시 정리한 비용이 컸다 |
| 구현 | 임베딩처럼 느린 외부 호출을 동기화 트랜잭션에 두면 콘텐츠 갱신이 네트워크 지연만큼 막힌다. "상태 맞추기(조정)"로 분리하니 재시도·모델 교체·부분 실패가 한 경로로 정리됐다 |
| 구현 (실시간) | WS 서버는 자기 연결만 메모리에 두고, 합계는 TTL 있는 서버별 키를 더하면 리더 선출 없이 장애 서버가 몇 초 안에 숫자에서 빠진다. `asyncio.CancelledError`는 `except Exception`에 잡히지 않아 정리 코드를 따로 챙겨야 한다 |
| 구현 (AI) | OpenAI 호환이라도 모델마다 받는 파라미터가 다르다. 추론형 모델은 작은 출력 상한을 추론에 다 써서 본문이 비었다. 연결 점검 요청은 가장 단순하게 만들어야 한다 |
| 테스트·CI | 기본값을 검사하는 설정 테스트는 관련 환경 변수를 직접 지워야 한다. 로컬에서 통과해도 CI 환경 변수에 걸린다. gitleaks는 모든 ref를 검사하므로 테스트 비밀값은 실행마다 만든다 |
| 협업 | 리뷰 세션에는 "코드 수정·push 금지"를 분명히 적어야 한다. 리뷰 세션이 스스로 수정 PR을 만들면 병렬 수정과 겹친다 |
| 느낀 점 | 에이전트가 많은 코드를 빠르게 만들어도 범위·계약·검증은 사람이 정해야 했다. 지시서와 소유권 표가 그 기준이 됐다 |

**최기영 (B)**

| 단계 | 배운 점 · 어려웠던 점 |
|---|---|
| 기획·설계 | 구현을 맡길 작업 지시서를 30개 썼다. 아직 없는 기능을 "선행 조건"으로 분명히 적어 두지 않으면 추측해서 만들게 된다는 걸 알았다. 만드는 것만큼 무엇을 만들지 정확히 쓰는 일이 어려웠다 |
| 구현 (백엔드) | 퀴즈를 동시에 제출하면 진도가 덮어써지는 문제가 있었다. 행을 잠가서 해결했다. API를 동시에 두 번 부르는 테스트는 고치기 전 코드에서도 통과했고, 세션 두 개로 순서를 고정해야 버그가 드러났다 |
| 구현 (3D) | 블렌더로 만든 캠퍼스와 연구실을 웹에 올렸다. 호수 공원이 흐릿했던 이유는 먼 도시와 텍스처 한 장을 나눠 썼기 때문이었다. 따로 떼어 선명하게 만들면서 용량과 뜨는 시간도 함께 재야 했다 |
| 테스트 | 테스트를 다 통과했는데도 직접 써 보니 이상한 곳이 있었다. 실험 중에 물건이 갑자기 나타나고, 연구동으로 돌아가면 연구원이 사라졌다. 두 화면이 완성도를 다른 기준으로 세고 있었다. 화면 하나씩이 아니라 사용자가 움직이는 순서대로 확인해야 했다 |
| 배포 | EC2 서버와 도메인을 준비했다. 내 컴퓨터에서 되는 것과 누구나 접속할 수 있는 것은 다른 일이었다. 병합해도 다시 배포해야 사이트가 바뀐다는 것도 직접 겪었다 |
| 협업 | 여러 브랜치가 같은 일지 파일을 고쳐 병합할 때마다 충돌했다. 일지 전용 브랜치를 따로 쓰기로 정한 뒤 해결됐다. 작은 규칙 하나가 시간을 많이 아껴 줬다 |
| 느낀 점 | CS를 글로만 외우지 않고 직접 만져 보며 배우는 곳을 만들고 싶었다. AI 덕분에 빠르게 만들 수 있었지만, 무엇이 불편한지 알아채고 어떻게 바꿀지 정하는 건 결국 사람의 몫이었다. 마지막까지 직접 써 보며 고친 시간이 가장 기억에 남는다 |
