# 작업 지시서 — 시뮬레이터 화면: 인덱스 실험 (`db_index`)

- 담당: B 최기영 · 기능 ID: F-SIM · 화면: S13 ③ 조작 단계(DB 연구동 대표 실험) · 요구사항: F1309
- 브랜치: `feat/F-SIM-db-index-ui`
  - **선행 조건**: S13(`feat/S13-experiment-screen`)이 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/11-experiment-types.md` db_index, `docs/spec/07-design-guide.md` §3(사서·B+트리 안내판 비유), `docs/planning/work-orders/S13-experiment-screen.md` §5·§7·§9, `frontend/src/simulators/db_index/engine.ts`(결과 타입·규칙 주석)

## 1. 목표
"인덱스 없음 = 사서가 책장 전체를 훑음 / 있음 = B+트리 안내판을 따라 몇 번 만에 도착." 읽은 페이지 수와 상대 소요 시간을 비교한다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/simulators/db_index/ui/` | Vue 화면 컴포넌트 (엔진 **수정 금지**) |
| `frontend/src/simulators/SimulatorHost.vue` | `db_index` 등록 한 줄 |
| 테스트 `*.test.ts` | |
- 범위 밖: 엔진·`config.generated.ts`, S13 뷰 파일, F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 화면
- **설정**(스키마 범위): 행 수(1,000~1,000,000 — 로그 스케일 슬라이더 + 숫자 입력), 인덱스 없음/B+트리, 조회 point/range, 선택도(range일 때만, 0.0001~1 로그 스케일), fanout 4~200, 페이지당 행 10~200.
- **장면**: 서고 = 데이터 페이지 띠(`data_pages`개를 최대 200칸으로 묶어 표시 — 묶음 칸에는 "n페이지"), 방문한 페이지 구간(`visited_pages`)을 칸 색으로 채움, 목표 구간(`target`) 테두리.
  - 인덱스 없음: 사서 아이콘이 왼쪽부터 칸을 훑음(`phase=data`, 순차 읽기).
  - B+트리: 위에 트리 층(`level_nodes`, 높이 `height`)을 안내판 계단으로, `path`를 따라 한 층씩 내려옴(`descend`) → 리프 구간(`leaf_range`) 스캔(`leaf_scan`) → 데이터 페이지(`data`, 무작위 읽기).
- **계기판**: 읽은 페이지(`pages_read`), 순차/무작위 읽기(`seq_reads`/`random_reads`), 상대 시간(`relative_time`), 가져온 행(`rows_fetched`) — 프레임마다 갱신.
- **비교**: "같은 조건, 인덱스 반대로" 결과를 옆에 막대 2개(읽은 페이지·상대 시간)로. range + 높은 선택도에서 인덱스가 오히려 느려지는 경우가 보이도록 막대 길이는 같은 축.
- **재생**: 엔진 `frames`(단계당 최대 24)를 실행 / 일시정지 / 한 단계 / 초기화 / 속도 3단계로 재생.
- **상태**: `toSimulatorState(result, t)`로 S13에 전달, 복원.

## 4. 접근성·스타일
- 키보드 조작, 단계 전환을 `aria-live`로("트리 2층 → 3층", "리프 12페이지 스캔"), 색만으로 구분하지 않음(방문 칸에 빗금·숫자), reduced-motion 대응.
- DB 연구동 토큰(`--color-building-db`) 계열, `.vue`에 HEX·`rgb()` 금지, SVG + CSS.

## 5. 테스트
1. 로그 스케일 변환(최솟값·최댓값 왕복), 범위 밖 입력 → 실행 비활성.
2. range가 아니면 선택도 비활성.
3. 페이지 묶음 표시 함수(1,000페이지 → 200칸, 방문 구간 매핑 경계).
4. 인덱스 없음: 프레임 끝 `pages_read`가 엔진 값과 같음, 사서 진행.
5. B+트리: 층 수 = `height`, `path` 순서대로 강조, 리프 구간 표시.
6. 비교 막대 값 = 반대 설정 `run` 결과.
7. `toSimulatorState` 전달·복원, 4096바이트 이하.

## 6. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 가능하면 S13에서 `db_index` 실험을 진행하고 스크린샷(인덱스 없음·B+트리 각 1장)을 첨부한다. 실패한 검사는 그대로 보고한다.
- 커밋: `feat(F-SIM): db_index 화면 — 서고·B+트리 안내판·비교`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(페이지 묶음 200칸, 로그 스케일), 엔진에 고칠 점이 보이면 변경 요청.
