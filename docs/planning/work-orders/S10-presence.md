# 작업 지시서 — S10 지도 접속자 수·캐릭터 (WS `/ws/campus/`)

- 담당: B 최기영 · 화면 ID: **S10** · 기능 ID: F-MAP (실시간 계약은 A의 F-RT) · 요구사항: F1307
- 브랜치: `feat/S10-presence`
  - **선행 조건**: 팀장 F-RT PR(#37 — 캠퍼스 접속자 WS)과 S10(`feat/S10-campus-map`)이 `main`에 머지된 뒤 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/04-api.md` §3 "공통 (F-RT)"·"캠퍼스 접속자", `docs/spec/07-design-guide.md` §5(접속자 캐릭터 2D 오버레이·최대 표시 수·"1명 = N명"), `docs/spec/05-screens.md` 핵심 흐름 4(골든벨 때 캐릭터가 대강당으로)

## 1. 목표
지도에 건물별 접속자 수를 표시하고, 접속자를 작은 캐릭터로 도로를 따라 움직이게 한다. 사용자가 어느 건물에 있는지 서버에 알린다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/stores/presence.ts` | WS 연결·재접속·ping·`move` 전송·`counts` 보관 (B 공용 스토어) |
| `frontend/src/App.vue` | 앱 시작 시 presence 연결, 라우트 변화 → `move` (최소 수정) |
| `frontend/src/views/S10-campus-map/` | 핀 인원 배지, 캐릭터 오버레이, 도로 경로 상수 |
| 테스트 `*.test.ts` | |
- 범위 밖: 서버 consumer(A), F-SHELL `api/client.ts`, S13 뷰(실험의 건물은 라우트 정보로만 판단), `backend/`, `docs/`.

## 3. WS 연결 (`stores/presence.ts`)
- 주소: 같은 출처 `wss?://{location.host}/ws/campus/`(개발은 Vite 프록시). 인증 없음.
- 열리면 현재 위치로 `{"type":"move","building_slug":...}` 1회. 25초마다 `{"type":"ping"}`.
- 수신 `{"type":"presence","counts":{...},"total":n}` → 스토어 갱신. **5초 동안 아무 메시지도 없으면** 닫고 재접속.
- 재접속: 기본은 지수 백오프(1·2·4·8초, 최대 30초) + 무작위 지연(±20%). 닫기 코드별 규칙(v1 `docs/v1/spec/04-api.md` §3 "공통 (F-RT)" 표 — v2 `04-api.md`의 WS 절이 이 표에 위임한다):
  | 닫기 코드 | 동작 |
  |---|---|
  | `1012` | 0.5~3초 무작위 뒤 재접속 |
  | `4408` | 화면이 보일 때(`visibilitychange` 보임) 재접속 |
  | `1011`, `1006`(`4503` 포함) | 백오프 |
  | `4429` | 30초 이상 뒤 재접속 |
  | `1009`, `4400` | 재접속하지 않고 콘솔 경고 |
  - Origin 거절은 핸드셰이크 HTTP 403이라 브라우저에는 `1006`으로 보인다(`4403`은 골든벨 전용 — 여기서 다루지 않는다).
  - 일반 `daphne`·`runserver`(개발)에서는 `1009`·`1011`·`1012`가 `1000` + reason으로 온다 → `1000`이면 reason 문자열로 위 표의 코드를 판단한다.
  - `1000`인데 reason이 없거나 알아볼 수 없을 때, 그리고 표에 없는 코드는 기본 백오프로 재접속한다(단, 사용자가 페이지를 떠나며 직접 닫은 경우는 재접속하지 않는다).
- 탭이 숨겨지면(`visibilitychange`) 60초 뒤 연결을 닫고, 다시 보이면 연결.
- 보내는 메시지는 1KiB 이하 JSON 객체만, `move`는 위치가 바뀔 때만(같은 값 반복 금지) + 초당 1회 이하.

## 4. 위치 판단 (`App.vue`의 라우트 감시)
| 라우트 | `building_slug` |
|---|---|
| `/labs/:slug`, `/campus/enter/:slug` | `:slug` |
| `/experiments/:slug`(+result) | S12에서 들어왔으면 그 연구동(스토어에 마지막 연구동 기억), 모르면 `null` |
| `/control-room`·`/my-lab`·`/library*`·`/lounge*`·`/conference*` | `control-room`·`my-lab`·`library`·`lounge`·`conference` |
| `/golden-bell/:id` | `hall` |
| 그 밖(지도·단말기 포함) | `null`(건물 밖) |

## 5. 지도 표시
- 핀마다 인원 배지(`counts[slug]`, 0이면 숨김), 상단에 "지금 {total}명 접속 중"(실시간 점 `--color-live`).
- **캐릭터**: 2D 오버레이(SVG/CSS). 최대 40개 표시, 접속자가 더 많으면 캐릭터 1개 = N명(N = ceil(total/40))으로 묶고 범례 "캐릭터 1명 = N명".
  - 건물별 인원 비율대로 캐릭터를 배정해 그 건물 앞에 모아 두고, 인원이 바뀌면 도로 경로를 따라 다른 건물로 걸어간다(경로 = `roads.ts`의 `map_slot` 사이 경유점 % 좌표 — 조감도 도로에 맞춰 정함).
  - 골든벨이 `live`면 대강당(`hall`) 인원이 늘면서 캐릭터들이 대강당으로 이동하는 것이 보여야 한다(별도 연출 코드 없이 같은 규칙으로).
- `prefers-reduced-motion`이면 걷기 애니메이션 없이 인원 배지만.
- WS가 끊긴 동안은 배지·캐릭터를 흐리게 + "실시간 연결 중…".

## 6. 테스트 (Vitest — WebSocket은 가짜 클래스)
1. 연결 시 `move` 1회, 25초 ping, 5초 무수신 재접속, 백오프 순서·상한, 닫기 코드 표 전부(`1000`+reason 포함, `4403`은 규칙 없음).
2. 라우트 → `building_slug` 표 전체, 같은 값 반복 미전송, 초당 1회 제한.
3. 탭 숨김 60초 후 닫기·복귀 시 연결.
4. 인원 배지·total, 캐릭터 40개 상한·N명 묶기 계산(순수 함수), 건물 배정 비율.
5. `roads.ts` 경로가 모든 `map_slot` 쌍을 잇는지(그래프 연결성).
6. reduced-motion, 끊김 표시.

## 7. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 가능하면 백엔드(ASGI)와 함께 브라우저 탭 여러 개로 인원 변화·캐릭터 이동을 확인하고 짧은 녹화 또는 스크린샷 2장을 첨부한다. 실패한 검사는 그대로 보고한다.
- 커밋: `feat(S10): 접속자 WS 스토어·위치 전송`, `feat(S10): 지도 인원 배지·캐릭터 오버레이`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(캐릭터 40개·묶음 규칙, 실험 화면 위치 판단, 백오프·탭 숨김 규칙), 변경 요청((A) consumer의 `move` 허용 slug 목록 확인).
