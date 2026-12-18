# 작업 지시서 — F-SIM: v1 시뮬레이터 엔진 4종 Vue 프론트로 이식

- 담당: B 최기영 · 기능 ID: F-SIM · 요구사항: F1309 (실험·시뮬레이터)
- 브랜치: `feat/F-SIM-engines-port`
  - **선행 조건**: F-SHELL(`feat/F-SHELL-vue-init`, `frontend/` 뼈대)이 `main`에 머지된 뒤 최신 `main`에서 분기한다. 아직 머지 전이면 시작하지 말고 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`(전부), `docs/spec/11-experiment-types.md`(전부), `docs/ownership.md` "프론트엔드" 절

## 1. 목표
v1에서 만들고 테스트까지 끝낸 **순수 TypeScript 엔진 4종**을 `frontend/src/simulators/`로 옮긴다. 엔진은 프레임워크와 무관하므로 **동작은 한 글자도 바꾸지 않는다**(`11-experiment-types.md` v2 주석). 바뀌는 것은 import 경로와 설정 타입의 출처뿐이다. 화면(Vue 컴포넌트)은 이번 범위가 아니다.

## 2. 원본 위치
| 엔진 | 원본 (git ref:경로) | 테스트 수 |
|---|---|---|
| 공용 타입 | `main:apps/web/src/simulators/types.ts` | — |
| cpu_scheduler | `main:apps/web/src/simulators/cpu_scheduler/` (`engine.ts`, `state.ts`, `index.ts`, `engine.test.ts`) | 20 |
| hash_table | `archive/v1-F-SIM-hash-table-engine:apps/web/src/simulators/hash_table/` | 20 |
| db_index | `archive/v1-F-SIM-db-index-engine:apps/web/src/simulators/db_index/` | 20 |
| url_journey | `archive/v1-F-SIM-url-journey-engine:apps/web/src/simulators/url_journey/` | 19 |

- 파일 꺼내기 예: `git fetch origin` 후 `git show origin/archive/v1-F-SIM-db-index-engine:apps/web/src/simulators/db_index/engine.ts > frontend/src/simulators/db_index/engine.ts`
- 원본 브랜치의 `docs/worklog/` 변경과 `cpu_scheduler` 사본은 **가져오지 않는다**(cpu_scheduler는 `main`의 것을 쓴다).
- `apps/web/`(v1)를 새 코드에서 import하지 않는다. 파일을 **옮겨 온 뒤** `frontend` 안에서만 참조한다.

## 3. [범위] — 이 파일들만 만들거나 고친다
- `frontend/src/simulators/types.ts`
- `frontend/src/simulators/<type_key>/{engine.ts, state.ts, index.ts, engine.test.ts}` × 4 (`cpu_scheduler`, `hash_table`, `db_index`, `url_journey`)
- `frontend/src/simulators/config.generated.ts` (§4에서 생성)
- `frontend/src/simulators/index.ts` (§5 등록표)
- `frontend/src/simulators/registry.test.ts` (§6)
- `frontend/scripts/gen-config-types.mjs`, `frontend/package.json`(스크립트·devDependency 추가만), `frontend/pnpm-lock.yaml`
- 범위 밖(고치지 말고 완료 보고 "변경 요청"에): `docs/openapi/schemas/experiment-types/*.json`, `docs/spec/`, `apps/web/`, `.github/`, 그 밖의 `frontend/` 파일(라우터·스타일·API 등 F-SHELL 영역)

## 4. 설정 타입 출처 바꾸기 (유일한 코드 변경)
v1 엔진은 설정 타입을 v1 OpenAPI 생성물에서 가져왔다:
```ts
import type { components } from "@/api/core";
export type HashTableConfig = components["schemas"]["hash_table"];
```
v2에는 `@/api/core`가 없다(`drf-spectacular`는 `JSONField`를 `any`로 내보냄). `11-experiment-types.md`의 권장안대로 **JSON Schema에서 TS 타입을 생성**한다.

1. devDependency `json-schema-to-typescript` 추가 (이유: 실험 `config` 계약 원천인 JSON Schema에서 타입을 만들어 엔진·화면·지도교수 과제 설정이 같은 타입을 쓰게 함 — PR 설명에 기재).
2. `frontend/scripts/gen-config-types.mjs`: `../docs/openapi/schemas/experiment-types/`의 `cpu_scheduler`, `url_journey`, `db_index`, `hash_table`, `cache_toggle`, `panel` 6개 JSON을 읽어 `src/simulators/config.generated.ts` 한 파일로 출력한다.
   - 파일 머리에 "자동 생성 — 직접 수정 금지, `pnpm gen:config-types`" 주석.
   - 생성되는 타입 이름은 각 스키마의 `title`(`CpuSchedulerConfig`, `HashTableConfig` 등)을 따른다. 이름이 겹치거나 하위 타입 이름이 충돌하면 스크립트에서 해결하고 완료 보고에 적는다.
   - `package.json` 스크립트 `gen:config-types` 추가. 생성 결과를 **커밋한다**.
3. 각 엔진의 첫 두 줄을 바꾼다:
   ```ts
   import type { HashTableConfig as HashTableConfigSchema } from "../config.generated";
   export type HashTableConfig = HashTableConfigSchema;
   ```
   (또는 같은 이름으로 다시 export). 엔진 안의 다른 줄은 바꾸지 않는다.
4. **생성 타입이 v1 타입과 모양이 같아야 한다.** `pnpm typecheck`가 통과하지 않으면 엔진을 고치지 말고 생성 옵션(필수 필드 처리, `additionalProperties`, 배열 항목 타입 등)을 조정한다. 그래도 안 맞으면 멈추고 어느 필드가 어떻게 다른지 보고한다.

## 5. 테스트 파일 경로 수정
각 `engine.test.ts`는 JSON Schema 파일을 상대 경로로 읽는다. 폴더 깊이가 한 단계 줄었으므로 경로만 고친다:
- v1: `resolve(__dirname, "../../../../../docs/openapi/schemas/experiment-types/<type>.json")` (5단계 위)
- v2: `frontend/src/simulators/<type>/` → 저장소 루트까지 **4단계 위** `"../../../../docs/openapi/schemas/experiment-types/<type>.json"`
- `__dirname`이 ESM에서 없으면 `fileURLToPath(new URL(".", import.meta.url))`로 바꾼다. **기대값·테스트 개수는 바꾸지 않는다** (선언 79개 그대로, 실행 수는 `.each` 때문에 더 많다 — 원본 브랜치 vitest 출력의 실행 수와 같아야 한다).

## 6. 등록표 `frontend/src/simulators/index.ts`
화면 PR(S13)이 `type_key`로 엔진을 찾도록 등록표를 둔다.
```ts
export const SIMULATORS = {
  cpu_scheduler: { run, withDefaults, validateConfig, toSimulatorState, DEFAULT_CONFIG },
  url_journey:   { ... },
  db_index:      { ... },
  hash_table:    { ... },
} as const;
export type SimulatorTypeKey = keyof typeof SIMULATORS;
export function isSimulatorTypeKey(v: string): v is SimulatorTypeKey;
export { SIMULATOR_STATE_MAX_BYTES } from "./types";
```
- 각 엔진 폴더의 `index.ts`는 v1과 같이 `export * from "./engine"; export * from "./state";`.
- 엔진마다 함수 이름이 다르면(예: `toSimulatorState`의 인자 모양) 등록표에서 감싸지 말고 각 엔진의 실제 시그니처를 그대로 노출한다. 공통 인터페이스로 억지로 맞추지 않는다.
- `panel`·`cache_toggle`은 엔진이 없으므로 등록표에 넣지 않는다(설정 타입만 생성).

`registry.test.ts`:
1. 4개 `type_key`가 모두 등록돼 있고 `isSimulatorTypeKey("panel") === false`.
2. 각 엔진의 `run(DEFAULT_CONFIG)` 결과로 만든 `toSimulatorState(...)`를 `JSON.stringify`한 크기가 `SIMULATOR_STATE_MAX_BYTES`(4096) 이하이고, `type`이 `type_key`와 같다.
3. 각 `DEFAULT_CONFIG`가 해당 JSON Schema의 `default` 값들과 같다(v1 테스트에 이미 있으면 중복하지 않는다).

## 7. 검증 (모두 통과한 결과를 보고)
```bash
cd frontend
pnpm install
pnpm gen:config-types && git diff --exit-code src/simulators/config.generated.ts   # 생성물이 최신인지
pnpm lint
pnpm typecheck
pnpm format:check
pnpm test        # 엔진(선언 79개, 실행 수는 원본과 같게) + 등록표 테스트 + F-SHELL 기존 테스트 전부
pnpm build
```
- 엔진 동작이 v1과 같은지 확인: 원본과 옮긴 파일의 차이가 §4·§5에서 말한 줄뿐인지 보여준다.
  ```bash
  git show origin/archive/v1-F-SIM-db-index-engine:apps/web/src/simulators/db_index/engine.ts | diff - frontend/src/simulators/db_index/engine.ts
  ```
  (4개 엔진 × `engine.ts`·`state.ts`·`engine.test.ts` 모두. 차이 출력을 완료 보고에 붙인다.)
- 실패한 검사는 "통과"라고 쓰지 않는다. 출력과 원인 추정을 그대로 보고한다.

## 8. 커밋 (Conventional Commits, 의미 단위 — 각 커밋에서 테스트 통과)
1. `chore(F-SIM): 실험 설정 타입 생성 — JSON Schema → config.generated.ts`
2. `feat(F-SIM): cpu_scheduler 엔진 이식 (v1 동일 동작)`
3. `feat(F-SIM): url_journey 엔진 이식`
4. `feat(F-SIM): db_index 엔진 이식`
5. `feat(F-SIM): hash_table 엔진 이식`
6. `feat(F-SIM): 시뮬레이터 등록표`
- `git add -A` 금지. 커밋 메시지·코드·주석에 AI 도구 서명(Co-Authored-By, "Generated with …")을 넣지 않는다.

## 9. 완료 보고 (AGENTS.md §8 형식) + 이 작업의 필수 항목
1. 브랜치·커밋 SHA·push 여부
2. 구현 요약
3. 명세에 없어서 정한 것(D 후보): 생성 타입 파일 이름·위치, 등록표 모양
4. 검증 결과(명령별, 테스트 개수) + §7 원본 대비 diff
5. **변경 요청 (A에게)** — v1 엔진 PR 때부터 남아 있던 것 포함:
   - `11-experiment-types.md`에 엔진별 규칙 요약 추가(각 `engine.ts` 머리 주석의 규칙: db_index 8개, url_journey 7개, hash_table·cpu_scheduler 규칙)
   - 상태 형식을 엔진 실제 값으로 갱신: db_index `phase`·`visited_pages`(구간 배열)·`leaf_range`·`pages_read`, url_journey `request`·`packets_omitted`, hash_table·cpu_scheduler는 `state.ts` 기준
   - JSON Schema `maxLength`: hash_table 문자열 키 10자, url_journey `url` 200자 (엔진은 이미 검증함)
   - CI가 `frontend/`를 검사하는지(F-SHELL 변경 요청이 반영됐는지) 확인
6. 남은 일: S13 실험 화면(엔진 + Vue UI), `scripts/verify-content`(D29 예측 퀴즈 정답 검증) — 별도 지시서
