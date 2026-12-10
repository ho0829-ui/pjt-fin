# 소유권 (경로 → 담당)

A = 최재호, B = 최기영. 기능 ID는 `docs/spec/10-roles-schedule.md`.

- 에이전트 세션의 수정 범위는 **작업 지시서의 [범위]**. [범위]가 없으면 세션을 연 사람의 담당 경로만 고친다.
- 🔒 **공용 영역**은 A 소유. A의 작업 지시서가 [범위]로 명시할 때만 수정한다. 그 외에는 변경 요청(이슈 또는 PR 설명)만 남긴다.
- 새 파일도 이 표의 담당 경로 안에 만든다. 표에 없는 경로가 필요하면 PR 설명에 적고 리뷰(최재호)에서 정한다.
- 모든 PR은 `.github/CODEOWNERS`에 따라 최재호에게 리뷰가 요청된다.

## 🔒 공용 영역 (A)
| 경로 | 기능 |
|---|---|
| `packages/common/` (설정·DB 세션·모델·에러·인증 의존성·시간·Redis 키) | F-BASE |
| `packages/common/migrations/` — 마이그레이션은 A만 생성 | F-BASE |
| `docs/openapi/` (API 계약, `schemas/experiment-types/`) | F-BASE |
| `docs/spec/`, `docs/ownership.md`, 모든 `CLAUDE.md`, `AGENTS.md`, `README.md` | 명세 |
| `infra/` | F-INFRA |
| `docker-compose.yml`, `.github/`, `.pre-commit-config.yaml`, 루트 `package.json`·`pnpm-workspace.yaml`·`pyproject.toml` | F-BASE |
| `scripts/` (단, `scripts/verify-content*`는 B) | F-BASE |
| `services/core/app/main.py` — F-BASE에서 모든 도메인 라우터를 미리 등록해 두므로 이후 수정할 일이 없어야 한다 | F-BASE |

락 파일(`uv.lock`, `pnpm-lock.yaml`)은 소유자가 없다. 의존성을 추가한 PR이 머지 직전에 main으로 rebase하고 다시 생성한다. 의존성 추가 이유는 PR 설명에 적는다.

## 백엔드: Core API (`services/core/app/`)
도메인 하나 = 같은 이름의 `routers/`·`services/`·`repositories/`·`schemas/` 파일 + `tests/test_<도메인>.py`. 관리자 엔드포인트도 해당 도메인 파일에 둔다.

| 도메인 | 엔드포인트 | 담당 |
|---|---|---|
| `auth` | `/auth/*` | A |
| `me` | `/me` (GET·PATCH·DELETE) | A |
| `my_lab` | `/me/lab`, `/me/progress`, `/me/attempts`, `/me/submissions` | B |
| `campus` | `/campus/map`, `/buildings/*` | B |
| `experiments` | `/experiments/*` | B |
| `questions` | `/questions/*`, `/concepts/*` | B |
| `advisor` | `/advisor/*` | A |
| `library` | `/library/*` | A |
| `lounge` | `/lounge/*` | A |
| `conference` | `/conference/*`, `/admin/conference/*` | B |
| `golden_bell` | `/golden-bell/*`, `/admin/golden-bell/*` | A |
| `control_room` | `/control-room/*` | A |
| `content_admin` | `/admin/content/sync` | A |

`services/core/tests/conftest.py`(도메인 공용 테스트 픽스처)는 A·B 공용이다. 바꿀 때는 상대의 리뷰를 받는다 (D38).

## 백엔드: 나머지 서비스
| 경로 | 담당 |
|---|---|
| `services/ai/` | A |
| `services/realtime/` | A |
| `services/worker/` | A |
| `loadtest/` | A |

## 프론트 (`apps/web/`)
| 경로 | 담당 |
|---|---|
| `src/main.tsx`, `src/routes.tsx`(모든 화면 ID를 미리 등록), 레이아웃, Vite·Tailwind 설정, `package.json` | B (F-SHELL) |
| `src/components/`, `src/three/`, `src/stores/`(공용) | B |
| `src/simulators/` | B (F-SIM) |
| `src/api/` (생성물, 직접 수정 금지 — `pnpm gen:api`) | B (생성 스크립트) |
| `src/screens/` S01~S06, S21, S22, S24, T2, T3, G1~G7, A1, A3, A4 | A |
| `src/screens/` S10~S14, S20, S23, S25, T1, T4, T5, T6, A2, E01~E03 | B |

A가 공용 컴포넌트가 필요하면 B에게 요청한다. 급하면 자기 화면 폴더 안에 먼저 만들고, 나중에 B가 `components/`로 옮긴다.

## 콘텐츠·문서
| 경로 | 담당 |
|---|---|
| `content/_template.md` | 🔒 A |
| `content/os/`, `content/network/` (`_concepts.yaml` 포함) | 검수 A |
| `content/db/`, `content/ds/` (`_concepts.yaml` 포함) | 검수 B |
| `docs/design/prompts.md` | 이미지를 생성한 사람이 추가 |
| `docs/design/mockups/` | B (시안 반영·갱신) |
| `docs/perf/` | A |
| `docs/worklog/jaeho/` | A만 |
| `docs/worklog/giyoung/` | B만 |
