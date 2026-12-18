# 소유권 (경로 → 담당, v2)

A = 최재호(조장), B = 최기영. 기능 ID는 [`docs/spec/10-roles-schedule.md`](spec/10-roles-schedule.md), 공용 규칙 원천은 [`AGENTS.md`](../AGENTS.md).

- 에이전트 세션의 수정 범위는 **작업 지시서의 [범위]**. [범위]가 없으면 세션을 연 사람의 담당 경로만 고친다.
- 🔒 **공용 영역**은 A 소유. A의 작업 지시서가 [범위]로 명시할 때만 수정한다. 그 외에는 완료 보고·이슈·PR 설명에 변경 요청만 남긴다.
- 새 파일도 이 표의 담당 경로 안에 만든다. 표에 없는 경로가 필요하면 PR 설명에 적고 리뷰(최재호)에서 정한다.
- 모든 PR은 `.github/CODEOWNERS`에 따라 최재호에게 리뷰가 요청된다(검수: Claude Opus 5.5, 최종 승인: 최재호 — D49).

## 🔒 공용 영역 (A — `AGENTS.md` §3 일치)
| 경로 | 기능 |
|---|---|
| `docs/spec/`, `docs/ownership.md`, `docs/handoff-checklist.md` | 명세 |
| `docs/openapi/` (v1 계약 참고본, `schemas/experiment-types/` 공용 스키마) | API 계약 |
| `backend/apps/*/migrations/` (모든 앱의 Django 마이그레이션) | F-BASE / DB |
| `backend/config/` (`settings/`, 루트 `urls.py`, `asgi.py`, `celery.py` — F-BASE에서 13앱 모두 사전 연결) | F-BASE |
| `backend/apps/common/` (공통 예외 처리기, 페이지네이션, `time.service_date()`, 권한, 캐시) | F-BASE |
| `infra/` | F-INFRA |
| `.github/`, `docker-compose.yml`, `.env.example`, `.pre-commit-config.yaml` | F-BASE |
| `AGENTS.md`, 모든 `CLAUDE.md`, `README.md` | 공용 문서 |
| `scripts/` (단, `scripts/verify-content*`는 B) | F-BASE |

락 파일(`uv.lock`, `backend/requirements.txt`, `ai-proxy/requirements.txt`, 프론트 락 파일)은 의존성을 추가한 PR에서 갱신하고, 추가 이유를 PR 설명과 완료 보고에 적는다(`backend/requirements.txt`·`ai-proxy/requirements.txt`는 CI에서 `uv export` 일치 검사).

## 백엔드: Django 13앱 (`backend/apps/`)
루트 `urls.py`와 `settings`는 F-BASE에서 미리 연결해 두므로, 이후 PR은 자기 담당 앱 폴더만 수정한다(D50).

| 앱 | 주요 기능·엔드포인트 | 담당 |
|---|---|---|
| `common` | 공용 모델·예외·페이지네이션·시간·캐시 | 🔒 A |
| `accounts` | `/auth/*`, `/me`, `User` *(인증·`/me`만 — D53)* | A |
| `campus` | `/campus/map`, `/buildings/*` *(경로 예외: `backend/apps/campus/{consumers,presence,routing}.py` 및 `backend/apps/campus/tests/test_presence_ws.py` = A, F-RT — D53·D60·D62. B 지시서는 `campus/tests/`의 새 파일만 만든다)* | B *(WS·테스트 4파일 A)* |
| `labs` | `/experiments/*`, `/concepts/*`, `/concepts/{slug}/videos`, 데이터 수집 명령(`collect_concepts`, `collect_videos`) | B |
| `quizzes` | `/experiments/{slug}/questions`, `/questions/*`, `/me/progress`, `/me/attempts`, `/me/lab` | B |
| `recommendations` | `GET /recommendations`, `/recommendations/{log_id}/clicks`, `PUT /me/interests`, `InterestProfile`·`ItemSimilarity`·`RecommendationLog` (D53) | B (F-REC) |
| `assistant` | `/ta/chat`(SSE), `/ta/conversations/{id}`, `/me/ai-usage`, `/admin/ai/check`, `/admin/content/sync`, RRF 검색·의미 캐시, **콘텐츠 동기화·임베딩 명령/작업**(`sync_content`, `embed_content`, `assistant.sync_and_embed_content` — D53) | A (F-TA) |
| `advisor` | `/advisor/*`, 지도교수 Celery 작업·SM-2 | A (F-ADV) |
| `goldenbell` | `/golden-bell/*`, `/admin/golden-bell/*`, `/ws/golden-bell/{id}/` consumer(Redis Lua 즉시 채점), 종료 확정 Celery `finalize_event`·Beat `refinalize_stale`·`gb_finalize` (D51) | A (F-GB) |
| `lounge` | `/posts/*`, `/comments/*`, 조회수 반영 Celery 작업 | A (F-LOUNGE) |
| `conference` | `/submissions/*`, `/me/submissions`, `/admin/submissions`, `/admin/submissions/{id}`, **연구원 프로필·팔로우(`/researchers/*`, `/me/following`, `/me/followers`, `Follow`)** (D53·D54) | B (F-CONF) |
| `library` | `/library/search`, `/library/docs`, `/library/docs/{slug}` | A (F-LIB) |
| `control_room` | `/control-room/metrics`, `/control-room/cache` | A (F-CTRL) |

- `backend/fixtures/` (`concepts.json`, `concept_links.json`, `videos.json`, `questions.json` — `source=ai_generated`만·실험 예측 퀴즈는 `content/**/*.md`로만 추가, `community.json`): **B** (F-DATA, F-CONF)
- 백엔드 공용 테스트 픽스처(`backend/tests/conftest.py` 등): **A·B 공용** (변경 시 상대 리뷰 — D38)

## 백엔드: AI 프록시 및 부하 테스트
| 경로 | 담당 |
|---|---|
| `ai-proxy/` (`app/{config,logging,errors,redis_store,budget,llm,sse,schemas,auth,check,main}.py`, `tests/`, `pyproject.toml`, `uv.lock`, `requirements.txt`, `Dockerfile`, `.dockerignore`, `CLAUDE.md`, `README.md` — FastAPI 내부 전용 GMS 프록시, D47·D61) | A |
| `loadtest/` (k6 부하 테스트) | A |

## 프론트엔드 (`frontend/`)
| 경로 | 담당 |
|---|---|
| `src/main.ts`, `src/App.vue`, `src/router/`(43화면 사전 등록), `src/styles/`(Bootstrap 5.3 + 디자인 토큰), `vite.config.*`, `package.json` | B (F-SHELL) |
| `src/components/`, `src/three/`, `src/stores/`(공용) *(경로 예외: `frontend/src/components/assistant/**` = A 예외 — 조교 패널, S13은 props 계약만 사용하며 props 계약은 F-TA 2단계에서 확정. 파일이 없으면 S13은 props 계약을 따르는 placeholder 1개만 만들 수 있고, 내용은 A가 채운다 — D62)* | B *(assistant A)* |
| `src/simulators/` (v1 순수 TS 엔진 이식 + Vue UI) | B (F-SIM) |
| `src/api/` (`drf-spectacular` `/api/schema/` 기반 클라이언트·타입 생성 스크립트) | B |
| `src/views/` — `S01~S06`, `T2`, `T3`, `S21`, `S22`, `S26`, `S27`, `S24`, `G1~G7`, `A1`, `A3`, `A4` | A |
| `src/views/` — `S10~S14`, `T1`, `T4`, `T5`, `T6`, `T7`, `S20`, `S23`, `S28`, `S29`, `S30`, `S25`, `A2`, `E01~E03` | B |

A가 공용 Vue 컴포넌트가 필요하면 B에게 요청한다. 급하면 자기 뷰 폴더 안에 먼저 만들고 나중에 B가 `components/`로 옮긴다.

## 콘텐츠·문서
| 경로 | 담당 |
|---|---|
| `content/_template.md`, `content/_buildings.yaml` | 🔒 A |
| `content/os/`, `content/network/` (`_concepts.yaml` 포함) | 검수 A |
| `content/db/`, `content/ds/` (`_concepts.yaml` 포함) | 검수 B |
| `docs/design/prompts.md` | 이미지를 생성한 사람이 추가 |
| `docs/design/mockups/` | B (시안 반영·갱신) |
| `docs/perf/` | A |
| `docs/v1/`, `docs/planning/`(단, `docs/planning/work-orders/` 제외) | 보관 문서 (수정 불필요) |
| `docs/planning/work-orders/` | B 작업 지시서 (B 소유, 지시서 PR로만 변경 — D62) |
| `docs/worklog/jaeho/` | A만 |
| `docs/worklog/giyoung/` | B만 |
