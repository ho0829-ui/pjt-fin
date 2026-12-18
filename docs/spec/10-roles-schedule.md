# 10. 역할 분담·일정 (v2)

> v2 전환(2026-12-11, D46~D50) 기준 분담·일정이다. 기존 분담 기조(A 60 : B 40, 기능 단위 풀스택)를 유지하면서 관통 필수 기능(**F-REC 추천, F-DATA 학습 데이터 500개, F-LOUNGE/F-CONF 커뮤니티 필수 승격**)을 반영했다.
> 경로 단위 소유권은 [`docs/ownership.md`](../ownership.md)를 본다.

## 팀
| 역할 | 이름 | GitHub | 맡는 일의 성격 |
|---|---|---|---|
| **A** | 최재호 (조장) | `ho0829-ui` | 공용 영역 소유. Django 뼈대·설정·CI, 배포, 인증, AI(조교·지도교수·`ai-proxy`), Channels, 골든벨, 관제실, 도서관, 라운지. **모든 PR 최종 승인·GitLab 매일 동기화** |
| **B** | 최기영 (조원) | `kyzxyzxyz` | Vue 앱 셸·디자인 시스템, 지도·3D 연구실, 실험·퀴즈, 시뮬레이터, 단말기, 내 연구실, 학회장·팔로우, **추천(F-REC)**, **학습 데이터 수집(F-DATA)** |

## 분담 원칙
1. **기능 단위 풀스택 (D19 유지)**: 한 기능의 Django 앱(API)과 Vue 화면을 같은 사람이 만든다.
2. **크리티컬 패스는 A**: 공용 뼈대(F-BASE), 인증(F-AUTH), AI·실시간·골든벨(F-TA·F-ADV·F-RT·F-GB), 라운지(F-LOUNGE)는 A.
3. **UI 일관성·추천·데이터는 B**: 디자인 토큰·Bootstrap 테마·Vue 라우터·공용 컴포넌트·단말기 프레임(F-SHELL)과 추천(F-REC)·500개 실데이터 수집(F-DATA)·학회장/팔로우(F-CONF)는 B.
4. **에이전트 역할 (D49)**: 구현은 Antigravity(Gemini 4 Neon), A·B PR 검수는 Claude Opus 5.5, 조정자 테스트 검증 후 최재호(A) 병합.

## 기능 ID와 담당 (v2)
| ID | 기능 | 포함 (앱·화면) | 담당 |
|---|---|---|---|
| F-BASE | 공용 뼈대 | `backend/config/`, `backend/apps/common/`, 13앱 초기 구조·마이그레이션, `uv`+`requirements.txt`, `docker-compose.yml`, CI, pre-commit | **A** |
| F-INFRA | 인프라·배포 (F1305) | AWS(ECS Fargate 또는 EC2, RDS, ElastiCache, CloudFront + S3), Terraform, CD, 비용 관리 | **A** |
| F-AUTH | 인증 (F1306) | `accounts`(인증·`/me`만 — D53·D58, `users.deleted_at`·`SocialAccount` 추가), `simplejwt`(Access 전용)·Redis 불투명 refresh·Google PKCE·Argon2id, S01~S06 | **A** |
| F-TA | 조교·콘텐츠 파이프라인 (F1311) | **1단계(D61)**: `ai-proxy/`(FastAPI 내부 GMS 프록시·예산·목업·점검 CLI) + Django `apps.assistant.{proxy,guards}`·`/me/ai-usage`·`/admin/ai/check` / **2단계(F-LAB 후)**: 콘텐츠 동기화·임베딩(`sync_content`/`embed_content` — D53), RRF RAG·의미 캐시·`/ta/chat` SSE·대화 저장, T2, A3, A4 | **A** |
| F-ADV | 지도교수 (F1312) | `advisor` 앱(Celery 에이전트·SM-2 복습·과제), T3 | **A** |
| F-RT | 실시간 공통 (F1307) | 공용 WS 모듈 `apps.common.ws`·커스텀 실행기 `config.daphne_server`(SIGTERM 드레이닝 503/1012·slow consumer 4503·캠퍼스/골든벨 합산 IP 상한 — D60), `/ws/campus/`(`apps/campus/{consumers,presence,routing}.py` 예외 소유 — D53·D60) | **A** |
| F-GB | 골든벨 (F1313) | `goldenbell` 앱(REST + Channels 그룹 `gb.{id}` + Redis Lua 즉시 채점 + `GbQuestion` 스냅샷·`QuestionSource` 어댑터·`gb_create_demo` + Celery `finalize_event`·Beat `refinalize_stale`·`gb_finalize` — D51·D59), G1~G7, A1 | **A** |
| F-CTRL | 관제실 (F1317) | `control_room` 앱(1단계 백엔드: `redis_only` 지표·캐시 끄기, 공용 `apps.common.metrics` 요청·캐시 카운터 — D64), S24, `cache_toggle` | **A** |
| F-LIB | 도서관 (F1316) | `library` 앱(하이브리드 검색·문서·YouTube 연계), S21 | **A** |
| F-LOUNGE | 라운지 (F1303 필수) | `lounge` 앱(1단계: 글·댓글·대댓글·좋아요·채택, 조회수 Celery `lounge.flush_view_counts`, `create_discussion_post` — D63 / 2단계: `PostTag`·`?tag=` — F-LAB 뒤), S22, S26, S27 | **A** |
| F-SHELL | Vue 셸·디자인 시스템 (NF1304) | `frontend/` 초기화, Vue Router(43화면 사전 등록), Pinia, Axios, Bootstrap 5.3 + 디자인 토큰, 공용 컴포넌트, 단말기 프레임, OpenAPI 타입 생성, E01~E03 | **B** |
| F-MAP | 캠퍼스 지도·진입 (F1307·F1308) | `campus` 앱, S10, S11, S25 | **B** |
| F-LAB | 연구실·실험·퀴즈 (F1308~F1310) | `labs`·`quizzes` 앱(`Question` 모델이 들어오면 `GbQuestion.question_id` FK 후속 — A), S12, S13, S14 | **B** |
| F-SIM | 시뮬레이터 (F1309) | `cpu_scheduler`, `url_journey`, `db_index`, `hash_table`, `panel` (v1 순수 TS 엔진 이식 + Vue 화면), 콘텐츠 정답 검증 스크립트 | **B** |
| F-TERM | 연구원 단말기 (F1314) | T1, T4, T5, T6 (T2는 A, T3는 A, T7은 F-REC) | **B** |
| F-MYLAB | 내 연구실 (F1315) | `/me/lab`, `/me/submissions`, S20 | **B** |
| F-CONF | 학회장·팔로우 (F1303 필수) | `conference` 앱(학회장 + 연구원 프로필·팔로우 `Follow` — D53), S23, S28, S29, S30, A2 | **B** |
| **F-REC** | **실험 추천 (F1301 필수)** | `recommendations` 앱(4신호 추천·관심사 문답 `InterestProfile`·Celery 유사도 갱신·클릭 로그 — D53), T7 + S14·T1·S26 추천 위젯 | **B** |
| **F-DATA** | **학습 데이터 수집 (NF1303 필수)** | `collect_concepts`(위키백과 500+, `origin=collected`), `collect_videos`(YouTube — 실험 연계 개념 약 60~100개당 1개 필수·나머지 선택, D57), `backend/fixtures/` (`concepts`, `concept_links`, `videos`, `questions` — `source=ai_generated`·검수 후 `verified=true`·`golden_bell_ok`만, 실험 예측 퀴즈는 `content/**/*.md`로만 추가, `community` JSON, 자연 키) | **B** |
| **F-ADMIN** | **관리자 (F1318)** | A1(골든벨)·A3(콘텐츠)·A4(AI 상태) = **A** / A2(학회 검수) = **B** | A·B |
| F-ASSET | 디자인 에셋 | 생성: A / 압축·화면 적용: B | A·B |
| F-CONTENT | 실험 콘텐츠 24개 | 초안 작성 / 검수: A = os·network, B = db·ds | A·B |
| **F-PERF** | **성능 (NF1305·NF1306·NF1311)** | 백엔드·Channels/Celery 확장·k6 부하 테스트: **A** / 3D·모바일 품질 단계·지도 첫 화면: **B** | A·B |

### 화면 ID 담당 요약 (총 43개, `05-screens.md` 일치)
- **A 최재호 (23개)**: `S01`~`S06`, `T2`, `T3`, `S21`, `S22`, `S26`, `S27`, `S24`, `G1`~`G7`, `A1`, `A3`, `A4`
  - 라운지 `S22·S26·S27`은 F-LOUNGE(A) 기능 단위 풀스택(D19)에 따라 A 담당으로 확정했다. 단, 12/15 체크포인트에서 A 일정이 밀리면 `S22·S27`(목록·작성 뷰)만 B로 넘기고 API·`S26`은 A가 유지한다.
- **B 최기영 (20개)**: `S10`~`S14`, `T1`, `T4`, `T5`, `T6`, `T7`, `S20`, `S23`, `S28`, `S29`, `S30`, `S25`, `A2`, `E01`~`E03`

### 두 사람이 만나는 지점 (계약)
| 지점 | 주는 쪽 → 받는 쪽 | 계약 기준 |
|---|---|---|
| API 계약 전체 | 백엔드 각 앱 → 프론트 | `drf-spectacular` `/api/schema/` + `04-api.md` §0 공통 규칙 |
| 실험 설정 형식 | B(시뮬레이터) ↔ A(지도교수·콘텐츠 동기화) | `11-experiment-types.md` → `docs/openapi/schemas/experiment-types/` |
| 시뮬레이터 상태 | B → A(조교·라운지 질문 첨부) | `simulator_state` (`11-experiment-types.md`) |
| 공용 UI·라우터 | B → A | `frontend/src/components/`, 디자인 토큰(CSS 변수), `frontend/src/router/` |
| 실시간 WS | A → B(지도 접속자 캐릭터) | `04-api.md` §3 (`/ws/campus/`) |
| 지도교수 과제 → 실험 | A → B | `advisor_assignments.simulator_config`로 S13 열기(`?assignment={id}`) |
| 추천 위젯 → 라운지 | B → A(S26) | `GET /api/v1/recommendations?context=post&post={id}` |

## 일정 (마감: 2026-12-24 오전)
| 날짜 | A 최재호 | B 최기영 | 체크포인트 |
|---|---|---|---|
| 12/11(금)~12(토) | Django 뼈대(F-BASE), 13앱 구조, 인증(F-AUTH), `ai-proxy/` 뼈대, CI, GitLab `13-pjt` 연동 | Vue 뼈대·라우터·Bootstrap 테마(F-SHELL), v1 순수 TS 시뮬레이터 엔진 이식, 데이터 수집 명령(F-DATA) | 로그인 → 지도 → 실험 1개 |
| 12/13(일)~15(화) | 조교(RAG·SSE), Channels 접속자, 라운지 API+화면(F-LOUNGE) | 실험·퀴즈 API+화면(F-LAB), 개념 500개 fixture(F-DATA), 추천 v1(선수 개념·오개념, F-REC) | **필수 요건 1차 충족 (12/15 범위 재판단)** — 추천·커뮤니티·데이터 500+ |
| 12/16(수)~18(금) | 골든벨(F-GB), 지도교수(F-ADV) | 학회장·팔로우(F-CONF), 단말기(F-TERM), 추천 v2(협업 필터링·팔로우), 3D 연구실 | 매일 머지·데모 |
| 12/19(토) | 관제실(F-CTRL), 도서관(F-LIB, YouTube 연계) | 내 연구실(F-MYLAB), 지도 접속자 캐릭터 | |
| **12/20(일)** | **기능 동결**, k6 부하 테스트·확장 검증(F-PERF) | 3D·모바일 품질 단계(F-PERF) | 이후 버그 수정만 |
| 12/21(월)~23(수) | AWS 배포·안정화(F-INFRA), 시연 백업 영상 | README(제출 항목)·ERD(`graph_models`)·스크린샷·발표 자료 | 전체 리허설 |
| 12/24(목) 오전 | 발표 준비 완료 · 최종 제출 | | |

- **선행 의존 (D62·D63)**: A의 F-TA 2단계·F-ADV는 `labs` FK가 필요하므로 B의 F-DATA·F-LAB 병합 뒤에 시작한다. F-LOUNGE는 `labs`와 무관한 1단계(글·댓글·좋아요·채택·조회수)를 먼저 넣고, `PostTag`·`?tag=` 2단계만 F-LAB 뒤에 한다(D63).
- **GMS 키 수령 즉시 (A)**: `ai-proxy/` `LLM_MODE=live` 전환 → `/api/v1/admin/ai/check` 점검 → 콘텐츠 재임베딩 → 조교·지도교수 실제 모델 전환(`06-ai.md` §0).
- **일정 지연 시 범위 축소 순서**: 모의 면접장 → D42 WS 종료 드레이닝 → 골든벨 `host_stats` 서버별 지표 → 관제실 Prometheus(Redis 지표만) → 3D 연구실(2D 목록 대체) → 관제실 캐시 끄기 → 지도 접속자 캐릭터. 필수 요구사항(F1301~F1304, NF1301~NF1304)은 내리지 않는다.

## 제출·산출물
- **코드**: GitLab `13-pjt` (팀 대표 계정, 담당 강사 Maintainer — GitHub `main`·태그를 조장이 매일 09:00 KST 동기화, D48). GitLab `main`은 조장 동기화 전용이며, 팀원 push 권한은 제출 요건용으로 직접 push하지 않는다.
- **발표 자료**: edu.ssafy.com 제출, 화면별 실행 캡처 및 기획·설계 문서 전체(`docs/spec/`, `docs/v1/` 포함).
- **README.md 제출 필수 항목**: 팀원·분담, 구현 정도(요구사항 번호별 체크), ERD, 추천 알고리즘 설명, 핵심 기능, 생성형 AI 활용, 배포 URL, Git 원칙·브랜치 용도·커밋 스크린샷, 배운 점.

## 매일 루틴
- 매일 09:00 KST(A): GitHub `main`·태그를 GitLab `13-pjt`로 push.
- 아침 10분: `main` rebase, 오늘 작업(기능 ID·화면 ID) 공유.
- 저녁 15분: PR 검수·병합, 화면 데모, 작업 일지 기록(`docs/worklog/`), 막힐 것 공유.
