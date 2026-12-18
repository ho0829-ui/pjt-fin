# 작업 지시서 — F-SHELL: Vue 3 프론트 뼈대 (`frontend/` 초기화)

- 담당: B 최기영 · 기능 ID: F-SHELL · 화면 ID: 43개 라우트 사전 등록 + E01·E02·E03
- 브랜치: `feat/F-SHELL-vue-init` (최신 `main`에서 분기)
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`(전부), `docs/spec/05-screens.md`, `docs/spec/07-design-guide.md` §1, `docs/spec/04-api.md` §0, `docs/spec/09-conventions.md` "프론트" 절, `docs/ownership.md` "프론트엔드" 절

## 1. 목표
v2 Vue 앱의 뼈대를 만든다. 이후 A·B의 화면 PR이 **라우터·스타일·API 클라이언트를 건드리지 않고 자기 `src/views/<화면 폴더>`만 채우면 되도록** 공용 기반을 미리 연결한다.

## 2. [범위] — 이 파일들만 만들거나 고친다
- `frontend/` 아래 전부 (새 폴더)
  - `package.json`, `pnpm-lock.yaml`(frontend 전용), `vite.config.ts`, `tsconfig*.json`, `index.html`, `eslint.config.js`, `.prettierrc`(또는 동등), `env.d.ts`, `.env.example`(frontend 전용, `VITE_` 공개 값만)
  - `src/main.ts`, `src/App.vue`
  - `src/router/` (라우트 표 + 라우터)
  - `src/styles/` (`tokens.css`, `bootstrap.scss` 또는 `main.css`)
  - `src/api/` (Axios 클라이언트, 에러 정규화, 타입 생성 스크립트·생성 결과)
  - `src/stores/` (공용: 인증 세션)
  - `src/components/` (공용 상태·AI 상태·패널·화면 준비 중·단말기 프레임)
  - `src/views/E01-not-found/`, `src/views/E02-ai-budget/`, `src/views/E03-maintenance/`
  - 테스트 파일(`*.test.ts`)
- 범위 밖(고치지 말고 완료 보고 "변경 요청"에 적기): `.github/`, 루트 `package.json`, `pnpm-workspace.yaml`, `pnpm-lock.yaml`(루트), `docker-compose.yml`, `backend/`, `docs/`, `apps/web/`(v1 — 읽기만, import 금지), 모든 `CLAUDE.md`·`AGENTS.md`

## 3. 기술 스택·의존성
`frontend/`는 **루트 pnpm 작업공간에 넣지 않는 독립 프로젝트**로 만든다(작업공간 설정은 A 소유). `frontend/package.json`에 `"packageManager": "pnpm@12.14.0"`(루트와 같게), 엔진은 Node 24(CI와 같게).

| 구분 | 패키지 | 이유 |
|---|---|---|
| 런타임 | `vue`(3.5+), `vue-router`(4), `pinia`, `axios`, `bootstrap`(5.3) | 템플릿 지정 스택 (D46) |
| 빌드 | `vite`, `@vitejs/plugin-vue`, `typescript`, `vue-tsc`, `sass`(Bootstrap 변수 덮어쓰기에 SCSS를 쓸 때만) | Vue SPA 빌드·타입 검사 |
| 테스트 | `vitest`, `@vue/test-utils`, `jsdom` | 단위 테스트 (09-conventions) |
| 린트·포맷 | `eslint`, `eslint-plugin-vue`, `typescript-eslint`, `@vue/eslint-config-typescript`(선택), `prettier`, `eslint-config-prettier` | 린트·포맷 검사 |
| 타입 생성 | `openapi-typescript` | `/api/schema/` → TS 타입 (D50) |

- 위 표에 없는 의존성은 넣지 않는다. 꼭 필요하면 이유를 완료 보고에 적는다.
- **넣지 않는 것**: Three.js·TresJS(미결 1, 다음 PR), 웹폰트 패키지(이번엔 CSS `font-family` 스택만), UI 라이브러리(Bootstrap 외), 상태 관리 보조 라이브러리.

### `package.json` 스크립트 (이 이름 그대로 — 나중에 CI가 부른다)
| 스크립트 | 내용 |
|---|---|
| `dev` | `vite` |
| `build` | `vue-tsc -b && vite build` (또는 `vite build`만 두고 타입 검사는 `typecheck`로) |
| `typecheck` | `vue-tsc --noEmit` (`-b` 구성이면 그에 맞게) |
| `lint` | `eslint .` |
| `format:check` | `prettier --check .` |
| `format` | `prettier --write .` |
| `test` | `vitest run` |
| `gen:api` | §7 타입 생성 |

## 4. Vite 설정
- 포트: `VITE_PORT`가 있으면 그 값, 없으면 5173 (`02-architecture.md` 기본 포트, worktree는 +슬롯×10).
- 개발 프록시 (운영과 같은 출처를 만든다):
  - `/api` → `http://localhost:${BACKEND_PORT ?? 8000}`
  - `/ws` → `ws://localhost:${BACKEND_PORT ?? 8000}` (`ws: true`)
  - 프록시 대상 포트는 `vite.config.ts`에서 `loadEnv`로 읽는다. 이 값은 `VITE_` 접두사를 붙이지 않는다(빌드 결과에 넣을 필요 없음).
- `@` → `src` 경로 별칭.
- `frontend/.env.example`: `BACKEND_PORT=8000`, `VITE_PORT=5173`, (선택) `VITE_APP_NAME`. **비밀값 금지** (NF1302).

## 5. 라우터 — 43개 화면 사전 등록 (`src/router/`)
1. `routes.ts`에 **라우트 표**를 데이터로 둔다. 항목마다:
   - `path`, `name`(화면 ID 기반, 예 `S13`, `S21-docs`), `meta.screenIds: string[]`, `meta.title`(화면 이름), `meta.owner: "A" | "B"`, `meta.layout`(§5-4)
   - `component`: 아직 없는 화면은 공용 `ScreenPlaceholder`(화면 ID·이름·담당·경로 표시). E01~E03은 §8의 실제 뷰.
   - 모든 화면 컴포넌트는 지연 로딩(`() => import(...)`).
2. 경로는 `05-screens.md`와 **글자 그대로** 맞춘다. 경로가 둘인 화면·경로를 나누는 화면:
   - S21: `/library`, `/library/docs/:slug` (라우트 2개, 둘 다 `screenIds: ["S21"]`)
   - S27: `/lounge/write`, `/lounge/posts/:id/edit` (라우트 2개)
   - G1~G6: `/golden-bell/:eventId` 하나 (`screenIds: ["G1","G2","G3","G4","G5","G6"]`) — WS 상태로 화면 전환은 A가 나중에
   - G7: `/golden-bell/:eventId/host`
   - E01: `/:pathMatch(.*)*`
   - 결과적으로 **43개 화면 ID가 모두 정확히 한 번 이상** 어떤 라우트의 `screenIds`에 나와야 한다.
3. 단말기 화면 T1~T7(`/campus/terminal/*`)은 **`/campus`(S10)의 자식 라우트**로 둔다. 단말기를 열어도 지도가 뒤에 남아 있어야 한다(데스크톱 오버레이). S10 자리는 이번엔 `ScreenPlaceholder` + `<RouterView />`를 품은 임시 지도 셸로 둔다. `/campus/enter/:slug`(S11)·`/campus/sites/:slug`(S25)는 자식이 아닌 별도 최상위 라우트.
4. `meta.layout`: `"default"`(기본), `"fullscreen"`(S11 전환 영상, G7 호스트), `"terminal"`(T1~T7). `App.vue`는 레이아웃에 따라 감싸는 구조만 바꾼다.
5. 라우트 가드는 이번에 넣지 않는다(로그인 필요 여부는 화면 PR에서 결정). `meta.requiresAuth`도 만들지 않는다.
6. `scrollBehavior`: 뒤로 가기는 저장 위치, 그 외 맨 위.

## 6. 디자인 토큰·스타일 (`src/styles/`)
- `tokens.css`: `07-design-guide.md` §1의 값을 CSS 변수로.
  - 건물 12색: `--color-building-<slug>` (`os`, `network`, `db`, `ds`, `control-room`, `hall`, `my-lab`, `library`, `lounge`, `conference`, `interview-hall`, `arch`) — HEX는 가이드 표 그대로
  - 중립 10종: `--color-base`, `--color-device`, `--color-device-frame`, `--color-card`, `--color-line`, `--color-ink-strong`, `--color-ink`, `--color-ink-muted`, `--color-ink-subtle`, `--color-live`
  - 패널: `--panel-bg: rgba(12,16,22,0.85)`, `--panel-border: rgba(255,255,255,0.12)`, `--panel-radius: 12px`
  - 글꼴: `--font-heading: "Space Grotesk", "Noto Sans KR", system-ui, sans-serif`, `--font-body: "Noto Sans KR", system-ui, sans-serif`, `--font-mono: "JetBrains Mono", ui-monospace, monospace`
- Bootstrap 5.3 다크 테마: `<html data-bs-theme="dark">`, 그리고 `--bs-body-bg`→`--color-base`, `--bs-body-color`→`--color-ink-strong`, `--bs-border-color`→`--color-line`, `--bs-card-bg`→`--color-card`, `--bs-secondary-color`→`--color-ink-muted` 등으로 매핑.
- **`.vue` 파일에 HEX·`rgb()` 색 직접 쓰기 금지.** 색은 토큰 변수나 Bootstrap 클래스로만.
- 공용 유틸 클래스: `.panel`(반투명 패널), `.text-muted-ink` 등 필요한 만큼만.
- 터치 영역: 버튼·링크 최소 44px (`07` 접근성).

## 7. API 클라이언트 (`src/api/`)
### 7-1. Axios 인스턴스 `client.ts`
- `baseURL: "/api/v1"`, `withCredentials: true`(refresh 쿠키), 요청 `Content-Type: application/json`.
- 요청 인터셉터: 인증 스토어에 access 토큰이 있으면 `Authorization: Bearer <access>`.
- 응답 처리:
  - 성공: 본문 `{data, meta}`를 그대로 돌려주되, 편의 함수 `unwrap<T>(res) → { data: T, meta }` 제공. 204는 `data: null`.
  - 실패: 모든 에러를 **`ApiError`** 하나로 정규화 — `{ status, code, message, details, traceId, retryAfter? }`.
    - 본문 `{error: {code, message, details, trace_id}}`가 있으면 그대로.
    - 본문이 없거나 형식이 다르면(네트워크 오류·프록시 HTML 등) `code: "NETWORK_ERROR"`(status 0) 또는 `"INTERNAL_ERROR"`.
    - `traceId`는 본문 `trace_id`, 없으면 응답 헤더 `X-Request-ID`.
    - 429면 `Retry-After` 헤더를 `retryAfter`(초)로.
  - 검증 실패 `details`는 DRF 형식 `{field: ["메시지"]}` / `non_field_errors`. 이를 `fieldErrors(err): Record<string, string[]>`로 꺼내는 함수 제공 (v1 `details.errors[]` 형식 아님 — `04-api.md` §0).
- **토큰 갱신**: 응답이 401 `AUTH_TOKEN_EXPIRED`이면 `POST /auth/token/refresh`(쿠키)를 **한 번만** 호출해 새 access를 저장하고 원 요청을 한 번 재시도한다.
  - 동시에 여러 요청이 만료되면 refresh는 **하나만** 날리고 나머지는 그 결과를 기다린다.
  - refresh 자체가 실패하면 인증 스토어를 비우고 원래 에러를 던진다. refresh 요청에는 이 재시도 로직을 적용하지 않는다(무한 루프 방지).
  - `AUTH_REQUIRED`(401)는 갱신을 시도하지 않는다.
- 에러 코드 상수는 `04-api.md` §0 표의 코드 + `NETWORK_ERROR`를 문자열 유니온 `ErrorCode`로 둔다(생성 타입에 enum이 생기면 그걸로 교체 가능하게 한 곳에만 정의).

### 7-2. 인증 스토어 `src/stores/auth.ts` (공용, B)
- Pinia 스토어. **access 토큰은 메모리에만**(localStorage·sessionStorage 금지 — XSS 노출 방지). `me`(사용자 정보) 보관.
- 액션: `setSession(AuthSession)`, `clear()`, `refresh()`(7-1의 refresh 호출). 로그인·가입 화면 로직은 A(S02·S03)가 만든다 — 여기서는 저장소와 refresh만.
- 새로고침 후 세션 복구: 앱 시작 시 `refresh()`를 한 번 시도하고 실패하면 비로그인으로 진행(에러 화면 띄우지 않음).

### 7-3. 타입 생성 `gen:api`
- 스크립트 `frontend/scripts/gen-api.mjs`(또는 package.json 한 줄):
  1. `../backend`에서 `uv run python manage.py spectacular --file <임시 파일> --validate` 로 스키마를 파일로 내보낸다(서버를 띄우지 않는다).
  2. `openapi-typescript <임시 파일> -o src/api/schema.d.ts`.
- 생성 결과 `src/api/schema.d.ts`를 **커밋한다**(CI·다른 작업자가 백엔드 없이 빌드할 수 있게). 파일 머리에 "자동 생성 — 직접 수정 금지, `pnpm gen:api`" 주석.
- 백엔드를 실행할 수 없는 환경이면 생성은 건너뛰고 완료 보고에 적는다(빌드가 생성 파일 없이도 통과해야 함 — 이번 PR 코드에서는 생성 타입을 필수로 import하지 않는다).

## 8. 공용 컴포넌트·공통 화면
`src/components/` (모두 `<script setup lang="ts">`, props 타입 명시):
| 컴포넌트 | 내용 |
|---|---|
| `states/LoadingState.vue` | 스피너 또는 스켈레톤. `label`(기본 "불러오는 중…"), `role="status"`, `aria-live="polite"` |
| `states/EmptyState.vue` | 제목·설명 + 다음 행동 슬롯/버튼(`actionLabel`, `@action`) |
| `states/ErrorState.vue` | `ApiError`를 받아 원인 문구 + 재시도 버튼(`@retry`). `traceId`가 있으면 작게 표시(문의용). 코드별 기본 문구: `NETWORK_ERROR`, `INTERNAL_ERROR`, `SERVICE_UNAVAILABLE`, `RATE_LIMITED`(retryAfter 초 안내), `NOT_FOUND`, `FORBIDDEN`, `AUTH_REQUIRED` |
| `ai/AiModeBadge.vue` | `ai_mode === "mock"`일 때만 "목업 모드" 배지 |
| `ai/AiAccessNotice.vue` | `EMAIL_NOT_VERIFIED`(인증 메일 재발송 안내 슬롯), `GUEST_NOT_ALLOWED`, 비로그인(로그인 유도) 안내. 바뀌는 문구에만 `aria-live="polite"` |
| `ai/AiBudgetExceeded.vue` | `AI_BUDGET_EXCEEDED` 안내 + 정적 힌트(`fallbackHint` prop) 표시. `titleAs` prop으로 제목 태그 선택(E02에서는 `h1`) |
| `ai/aiState.ts` | 에러 코드 → AI 상태(`"budget" | "email" | "guest" | "login" | "unavailable" | null`) 매핑 함수. `AI_UNAVAILABLE`·`AI_BUDGET_EXCEEDED`·`EMAIL_NOT_VERIFIED`·`GUEST_NOT_ALLOWED`·`AUTH_REQUIRED` |
| `Panel.vue` | 반투명 패널(토큰 사용), `accent` prop으로 건물 색 테두리(`--color-building-<slug>`) |
| `ScreenPlaceholder.vue` | 라우트 `meta`의 화면 ID·이름·담당·경로를 보여주는 "준비 중" 화면 |
| `terminal/TerminalFrame.vue` | 연구원 단말기 프레임: 데스크톱 ≥ 768px에서는 화면 오른쪽 아래 스마트폰 모양 오버레이(닫기 → `/campus`), 모바일에서는 전체 화면. 안에 `<RouterView />`. 하단 탭(홈 T1·노선도 T4·내 연구실 T5·설정 T6)과 조교 T2·과제 T3 진입 링크. ESC로 닫기, 열릴 때 포커스 이동 |

참고: v1 React 구현 `apps/web/src/components/states/`, `apps/web/src/components/ai/`, `apps/web/src/lib/api.ts`의 **동작·문구를 참고해 Vue로 새로 작성**한다. v1 파일을 import·복사 의존하지 않는다.

공통 화면 `src/views/`:
- `E01-not-found/`: 404 안내 + 지도(`/campus`)·처음(`/`) 이동 버튼. 라우트 `/:pathMatch(.*)*`.
- `E02-ai-budget/`: `AiBudgetExceeded`(`titleAs="h1"`) + 돌아가기.
- `E03-maintenance/`: 점검 중 안내 + 새로고침 버튼.
- 각 화면은 `<title>`을 `meta.title` 기반으로 바꾼다(라우터 `afterEach`).

## 9. 테스트 (Vitest + @vue/test-utils, jsdom)
최소 아래를 포함한다. 정상 경로만 쓰지 않는다.
1. **라우트 표**: `05-screens.md`의 43개 화면 ID 목록을 테스트 안에 상수로 두고, 모든 ID가 어떤 라우트의 `screenIds`에 있고, 경로가 명세와 같은지(S21·S27 2개 경로, G1~G6 공유 경로 포함), 화면 ID가 중복 등록되지 않았는지.
2. **라우팅**: 없는 경로 → E01, `/campus/terminal/home` → S10 셸 안에 단말기 프레임 + T1 placeholder, `/errors/ai-budget` → E02.
3. **API 클라이언트** (axios를 모킹하거나 `axios-mock-adapter` 없이 어댑터 주입으로):
   - 성공 `{data, meta}` unwrap, 204 → `data: null`
   - 에러 본문 → `ApiError`(code·message·details·traceId), 본문 없음 → `NETWORK_ERROR`, 429 → `retryAfter`
   - DRF `details` → `fieldErrors`
   - 401 `AUTH_TOKEN_EXPIRED` → refresh 1회 → 원 요청 재시도 성공
   - 동시 만료 요청 2개 → refresh는 1번만
   - refresh 실패 → 스토어 비움 + 원래 에러
   - 401 `AUTH_REQUIRED` → refresh 시도 안 함
4. **공용 컴포넌트**: ErrorState 재시도 이벤트·코드별 문구·traceId 표시, EmptyState 액션, AiModeBadge(mock일 때만), `aiState` 매핑 표 전체, AiBudgetExceeded의 `titleAs`, TerminalFrame ESC 닫기.
5. **토큰 규칙**: `src/**/*.vue`에 HEX 색(`#[0-9a-fA-F]{3,8}\b`)이 없는지 검사하는 테스트(파일을 읽어 정규식 검사).

## 10. 검증 (모두 통과한 결과를 보고)
```bash
cd frontend
pnpm install
pnpm lint
pnpm typecheck
pnpm format:check
pnpm test
pnpm build
```
- 가능하면 `pnpm dev`로 띄워 `/`, `/campus`, `/campus/terminal/home`, `/experiments/x`, `/없는경로`, `/errors/ai-budget`을 열어 콘솔 에러가 없는지 확인하고, 띄운 프로세스는 끝나면 정리한다.
- 백엔드가 돌 수 있으면 `pnpm gen:api`도 실행해 결과를 커밋한다.
- 실패한 검사는 "통과"라고 쓰지 않는다. 출력과 원인 추정을 그대로 보고한다.

## 11. 커밋 (Conventional Commits, 의미 단위)
예시 순서 (각 커밋에서 테스트 통과):
1. `chore(F-SHELL): frontend Vite·Vue 3·TS·린트·테스트 설정`
2. `feat(F-SHELL): 디자인 토큰과 Bootstrap 5.3 다크 테마`
3. `feat(F-SHELL): API 클라이언트 — 응답 정규화·토큰 갱신·인증 스토어`
4. `feat(F-SHELL): 43개 화면 라우트 사전 등록·단말기 프레임`
5. `feat(F-SHELL): 공용 상태·AI 상태 컴포넌트, E01·E02·E03`
- `git add -A` 금지, 의도한 파일만. `node_modules/`, `dist/`, `.env`는 커밋하지 않는다(`frontend/.gitignore`).
- 커밋 메시지·코드·주석에 AI 도구 서명(Co-Authored-By, "Generated with …")을 넣지 않는다.

## 12. 완료 보고 (AGENTS.md §8 형식) + 이 작업의 필수 항목
1. 브랜치·커밋 SHA·push 여부
2. 구현 요약(파일·기능별)
3. 명세에 없어서 정한 것(D 후보) — 최소: 단말기 자식 라우트 구조, access 토큰 메모리 보관, `schema.d.ts` 커밋 여부, 독립 pnpm 프로젝트 구성
4. 검증 결과(명령별 통과·실패, 테스트 개수)
5. **변경 요청 (A에게)**:
   - CI: `web` 작업이 `apps/web` 대신 `frontend/`를 검사하도록(경로 필터 `frontend/**`, `pnpm --dir frontend install --frozen-lockfile` 후 lint·typecheck·format:check·test·build)
   - `pnpm-workspace.yaml`: `frontend`를 작업공간에 넣을지, 독립으로 둘지 결정
   - 루트 `package.json`의 `gen:api` 스크립트를 `pnpm --dir frontend gen:api`로 바꿀지
   - `apps/web`(v1) 삭제 시점
6. 남은 일·알려진 문제
