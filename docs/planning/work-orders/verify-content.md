# 작업 지시서 — verify-content: 예측 퀴즈 정답을 시뮬레이터 엔진으로 검증 (D29)

- 담당: B 최기영 · 기능 ID: F-SIM (콘텐츠 정답 검증) · 결정: **D29**
- 브랜치: `feat/F-SIM-verify-content`
  - **선행 조건**: F-SIM(`feat/F-SIM-engines-port` — 엔진 4종 `frontend/src/simulators/`)이 `main`에 머지된 뒤 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/11-experiment-types.md` "콘텐츠 정답 검증 (D29)", `content/CLAUDE.md`, `content/_template.md`(머리말·`verify` 블록 예시)

## 1. 목표
`content/**/*.md`의 예측 퀴즈에 있는 `verify` 블록을 **순수 TS 엔진으로 계산**해 `answer`와 비교한다. 다르면 실패해서 AI가 쓴 초안의 계산 실수를 막는다. 오개념 설정(`misconceptions[].config`)도 엔진이 받아들이는지 확인한다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/simulators/verify.ts` | 검증 순수 로직 (파일 I/O 없음) |
| `frontend/src/simulators/verify.test.ts` | 테스트 |
| `scripts/verify-content.ts` | CLI: 파일 찾기·머리말 파싱·결과 출력·종료 코드 (`scripts/verify-content*`는 B 소유) |
| `frontend/package.json`, `frontend/pnpm-lock.yaml` | devDependency `yaml`(머리말 파싱), `tsx`(TS 스크립트 실행) 추가 + 스크립트 `verify:content` — 이유를 PR에 적는다 |
- 범위 밖(변경 요청으로): 🔒 CI(`.github/`), 루트 `package.json`, `content/` 파일(검증만 하고 고치지 않음), 엔진 파일, `docs/`.

## 3. 규칙 (`verify.ts`)
- 입력: 머리말 객체 `{slug, type, config, misconceptions, quizzes}`.
- 대상 퀴즈: `verify` 블록이 있는 퀴즈. 엔진이 없는 타입(`panel`·`cache_toggle`)에 `verify`가 있으면 오류.
- 계산: 선택지마다 `variants[선택지]`를 실험 `config`에 **얕은 병합이 아니라 키 단위 덮어쓰기**(배열은 통째 교체)해 엔진 `run()` → 결과의 `metric` 값(숫자 최상위 필드만 — `avg_wait`·`avg_turnaround`·`context_switches`·`total_ms`·`retransmissions`·`pages_read`·`relative_time`·`collisions`·`avg_probe`·`rehashes` 등, 숫자가 아니거나 없으면 오류).
- 정답 결정: `pick: min|max`로 가장 작은(큰) 값의 선택지. 최솟값(최댓값)이 둘 이상 같으면(부동소수 `1e-9` 허용) `tie` 선택지가 정답, `tie`가 없으면 오류("동률인데 tie 없음").
- `variants`에 없는 선택지는 `tie` 선택지만 허용, 그 외는 오류. `variants` 키가 `choices`에 없으면 오류.
- 계산한 정답 ≠ `answer` → 오류(메시지에 선택지별 값 표시: `RR=4.0, SJF=9.75 → 정답 RR, 머리말 answer=SJF`).
- `misconceptions[].config`를 병합한 설정이 엔진 `validateConfig`를 통과하는지(실패 → 오류).
- 결과: `{ file, quizId, ok, message, values }[]`.

## 4. CLI (`scripts/verify-content.ts`)
- `pnpm --dir frontend verify:content` (= `tsx ../scripts/verify-content.ts`)로 실행. 저장소 루트 기준 `content/**/*.md`(밑줄로 시작하는 파일 제외)를 찾아 `---` 머리말만 `yaml`로 파싱(안전 모드, 별칭 금지).
- 출력: 파일·퀴즈별 한 줄(통과는 요약 수만, 실패는 전부), 마지막에 "검사 n개, 실패 m개". 실패가 하나라도 있으면 종료 코드 1, 파싱 오류도 1.
- `--json` 옵션: 결과 배열 JSON 출력(CI 주석용).
- 현재 `content/`에 실험 파일이 없으면 "검사할 파일 없음" + 종료 코드 0.

## 5. 테스트 (`verify.test.ts`, 실제 엔진 사용)
1. `_template.md`의 q1 예시(RR vs SJF, 평균 대기 4.0 vs 9.75 → RR) 통과.
2. `answer`를 틀리게 바꾸면 실패 + 메시지에 값.
3. 동률 + `tie` → tie가 정답, 동률 + tie 없음 → 오류.
4. `pick: max`.
5. 없는 metric·숫자 아님 → 오류, 엔진 없는 타입에 verify → 오류.
6. variants 키가 choices에 없음 → 오류.
7. 배열 통째 교체 병합(processes).
8. 오개념 설정 `validateConfig` 실패 → 오류(예: quantum 0).
9. 4개 엔진 타입 각각 최소 1개 통과 사례.
- CLI는 임시 폴더에 가짜 `content/` 두 파일(통과·실패)을 만들어 종료 코드 1과 출력 형식을 확인하는 테스트 1개(`node:child_process`로 실행 — 느리면 1개만).

## 6. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
pnpm verify:content
```
- 실패한 검사는 그대로 보고한다. 커밋: `feat(F-SIM): 예측 퀴즈 정답 검증 로직`, `feat(F-SIM): verify-content CLI`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(병합 규칙 — 배열 통째 교체, 부동소수 허용 오차, 지원 metric 목록), 변경 요청((A) CI에 `content/**`·`frontend/src/simulators/**` 변경 시 `pnpm --dir frontend verify:content` 단계 추가, `11-experiment-types.md`에 metric 목록 추가).
