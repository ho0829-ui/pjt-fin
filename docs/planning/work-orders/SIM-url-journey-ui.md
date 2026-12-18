# 작업 지시서 — 시뮬레이터 화면: URL을 치면 일어나는 일 (`url_journey`)

- 담당: B 최기영 · 기능 ID: F-SIM · 화면: S13 ③ 조작 단계(네트워크 연구동 대표 실험) · 요구사항: F1309
- 브랜치: `feat/F-SIM-url-journey-ui`
  - **선행 조건**: S13(`feat/S13-experiment-screen` — `SimulatorHost`, CPU 화면 패턴)이 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/11-experiment-types.md` url_journey, `docs/spec/07-design-guide.md` §3(패킷 캐릭터 비유), `docs/planning/work-orders/S13-experiment-screen.md` §5·§7·§9(상태 저장·조교 패널·CPU 화면 규칙 — 같은 규칙을 따른다), `frontend/src/simulators/url_journey/engine.ts`(결과 타입·규칙 주석)

## 1. 목표
"패킷 캐릭터가 미니 도시를 여행한다": DNS 안내소 → TCP 다리(악수 3번) → TLS 금고 → 서버 건물. 손실을 켜면 패킷이 떨어지고 재전송된다. 엔진 결과를 시간순으로 재생한다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/simulators/url_journey/ui/` | Vue 화면 컴포넌트 (엔진 `engine.ts`·`state.ts` **수정 금지**) |
| `frontend/src/simulators/SimulatorHost.vue` | `url_journey` 등록 한 줄 |
| 테스트 `*.test.ts` | |
- 범위 밖: 엔진·`config.generated.ts`, S13 뷰 파일, F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 화면
- **설정**(스키마 범위 그대로): URL 문자열(200자 이하), DNS 캐시, HTTPS, TLS 1.2/1.3(HTTPS일 때만), RTT 10~500ms, 패킷 손실 0~0.5, keep-alive, seed. 잘못된 값은 엔진 `validateConfig` 메시지로 안내 + 실행 비활성.
- **장면**(가로 지도형, 모바일은 세로): 클라이언트 집 → DNS 안내소 → 다리(TCP) → 금고(TLS) → 서버 건물. 엔진 `packets[]`를 `sent_ms`→`arrive_ms` 구간 동안 이동하는 빛나는 점(패킷 캐릭터, `label` 표시)으로 그린다. `lost=true`는 중간에 떨어지는 연출 + "손실", 뒤따르는 `retransmit=true` 패킷은 "재전송" 배지.
  - 생략된 단계(DNS 캐시 → DNS 없음, HTTP만 → TLS 없음)는 장소를 흐리게 + "건너뜀".
  - keep-alive면 두 번째 요청(`request=2`)이 TCP·TLS 없이 바로 서버로 가는 것을 보여 준다.
- **타임라인 막대**: `timeline[]`(단계별 `start_ms~end_ms`, 왕복 수, 재전송 수)를 가로 막대로, 현재 시각 커서.
- **결과**: 단계별 시간(`stage_ms`), 요청별 시간(`requests`), 재전송 횟수, 총 시간(`total_ms`). "비교: HTTPS 끄기 / TLS 1.2 / keep-alive 켜기" 버튼 → 바뀐 설정으로 `run` 결과를 옆에 나란히(총 시간 차이 강조).
- **재생 제어**: 실행 / 일시정지 / 한 단계(다음 패킷 이벤트로) / 초기화 / 속도 3단계. 시간 축은 ms를 화면 시간으로 축척(가장 긴 여행이 10초 안팎이 되게 — 축척 함수는 순수 함수).
- **상태**: 현재 재생 위치를 tick으로 보고 `toSimulatorState(result, t)`로 S13에 전달(저장·조교 패널). 복원 시 같은 위치로.

## 4. 접근성·스타일
- 키보드로 모든 조작, 이벤트마다 `aria-live="polite"` 짧은 문장("TCP 악수 2/3", "패킷 손실 — 재전송"), 손실·재전송은 글자로도 표시, `prefers-reduced-motion`이면 이동 애니메이션 없이 위치만 바꿈.
- 색은 네트워크 연구동 토큰(`--color-building-network`) 계열, `.vue`에 HEX·`rgb()` 금지. 캔버스 라이브러리 추가 금지(SVG + CSS).

## 5. 테스트 (Vitest)
1. 설정 검증·HTTPS 꺼지면 TLS 선택 비활성.
2. 축척 함수(최소·최대 RTT, 재전송 있을 때 길이).
3. 한 단계 버튼이 패킷 이벤트 순서대로 진행, 끝에서 결과 표시, 총 시간이 엔진 값과 같음.
4. DNS 캐시·HTTP만·keep-alive에서 장소 "건너뜀"·두 번째 요청 경로.
5. 손실 seed 고정 → 손실·재전송 배지 수가 엔진 `retransmissions`와 같음.
6. 비교 버튼 결과.
7. `toSimulatorState` 전달·복원, 4096바이트 이하.
8. reduced-motion.

## 6. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 가능하면 `pnpm dev`로 S13에서 `url_journey` 실험을 끝까지 진행하고 스크린샷(손실 켠 장면 포함)을 첨부한다. 실패한 검사는 그대로 보고한다.
- 커밋: `feat(F-SIM): url_journey 화면 — 패킷 여행·타임라인·비교`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(시간 축척, 비교 버튼 항목), 엔진에 고칠 점이 보이면 고치지 말고 변경 요청.
