# 작업 지시서 — 시뮬레이터 화면: 해시 테이블 (`hash_table`)

- 담당: B 최기영 · 기능 ID: F-SIM · 화면: S13 ③ 조작 단계(자료구조 연구동 대표 실험) · 요구사항: F1309
- 브랜치: `feat/F-SIM-hash-table-ui`
  - **선행 조건**: S13(`feat/S13-experiment-screen`)이 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/11-experiment-types.md` hash_table, `docs/spec/07-design-guide.md` §3(해시 기계·사물함 비유), `docs/planning/work-orders/S13-experiment-screen.md` §5·§7·§9, `frontend/src/simulators/hash_table/engine.ts`

## 1. 목표
"해시 기계가 사물함 번호를 뽑는다. 충돌하면 사물함 안에 줄줄이(체이닝) 또는 옆 칸으로(선형 탐사), 가득 차면 사물함 벽이 커지며 재배치(리해시)."

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/simulators/hash_table/ui/` | Vue 화면 컴포넌트 (엔진 **수정 금지**) |
| `frontend/src/simulators/SimulatorHost.vue` | `hash_table` 등록 한 줄 |
| 테스트 `*.test.ts` | |
- 범위 밖: 엔진·`config.generated.ts`, S13 뷰 파일, F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 화면
- **설정**(스키마 범위): 사물함 수 4~64, 해시 함수 mod/multiplicative/bad, 충돌 처리 chaining/linear_probing, 최대 적재율 0.5~1.0, 키 목록 0~64개(정수 또는 10자 이하 문자열 — 칩 입력, 추가·삭제·"무작위 10개").
- **장면**: 왼쪽 해시 기계(현재 키 → `home` 번호), 오른쪽 사물함 벽(`capacity`칸 격자).
  - 삽입 프레임마다 키 블록이 `home` 칸으로 날아감 → 충돌(`collided`)이면 흔들림 + "충돌"
  - chaining: 칸 안에 세로로 쌓임 / linear_probing: `probes`만큼 옆 칸으로 이동하는 화살표 후 `index`에 들어감
  - `rehashed`면 벽이 2배로 커지는 연출 후 모든 키가 새 위치로 재배치
- **계기판**: 충돌 수, 평균 탐색 길이(`avg_probe`), 리해시 수, 적재율(`load_factor`), 대기 키(`pending_keys`).
- **비교**: "해시 함수만 bad로" / "충돌 처리 반대로" 결과를 옆에(충돌·평균 탐색 길이).
- **재생**: 엔진 `frames`를 실행 / 일시정지 / 한 단계 / 초기화 / 속도 3단계.
- **상태**: `toSimulatorState(result, t)`로 S13에 전달, 복원.

## 4. 접근성·스타일
- 키보드 조작, `aria-live`("키 33 → 사물함 1, 충돌, 2칸 이동"), 충돌·재배치는 글자로도, reduced-motion 대응.
- 자료구조 연구동 토큰(`--color-building-ds`) 계열, `.vue`에 HEX·`rgb()` 금지, SVG/CSS 격자.

## 5. 테스트
1. 키 입력 검증(11자 문자열·65번째 키 거부, 중복 키 허용 여부는 엔진 규칙 그대로 표시).
2. 한 단계: 프레임별 `last` 표시(home·index·probes·collided).
3. chaining 칸 안 쌓임 / linear_probing 이동 칸 수.
4. 리해시 프레임에서 칸 수 2배, 끝 결과의 `buckets`가 엔진과 같음.
5. 계기판 값 = 엔진 결과.
6. 비교 결과.
7. `toSimulatorState` 전달·복원, 4096바이트 이하.

## 6. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 가능하면 S13에서 `hash_table` 실험을 진행하고 스크린샷(체이닝·선형 탐사·리해시 각 1장)을 첨부한다. 실패한 검사는 그대로 보고한다.
- 커밋: `feat(F-SIM): hash_table 화면 — 해시 기계·사물함·리해시·비교`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(무작위 키 생성 규칙, 비교 항목), 엔진에 고칠 점이 보이면 변경 요청.
