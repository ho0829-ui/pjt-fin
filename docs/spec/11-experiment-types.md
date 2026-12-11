# 11. 실험 타입·설정 형식 (공용 계약)

> 시뮬레이터(B), 콘텐츠, 지도교수(A), 조교(A)가 함께 쓰는 데이터 형식이다 (D28).
> 이 문서는 사람이 읽는 요약이며, **진실의 원천은 `docs/openapi/schemas/experiment-types/<type_key>.json`** (JSON Schema)이다.
> 시뮬레이터를 구현하다 필드를 바꿔야 하면 변경 요청 → 최재호 승인 → JSON Schema와 이 문서를 같은 PR에서 수정한다.
> **(v2)**: 시뮬레이터 엔진(`engine.ts`)은 프레임워크와 무관한 **순수 TypeScript 함수**이므로, v1에서 작성한 엔진을 **Vue 3(`frontend/src/simulators/`)에서 그대로 재사용**한다.

## 쓰는 곳
| 사용처 | 방식 |
|---|---|
| 콘텐츠 머리말 `config` | 실험의 기본 설정. 콘텐츠 동기화(`sync_content`)가 JSON Schema로 검증 |
| 콘텐츠 머리말 `misconceptions[].config` | 기본 설정에 덮어쓸 부분만. 합친 결과를 JSON Schema로 검증 |
| `experiment_types.config_schema` | 콘텐츠 동기화가 JSON Schema 파일을 DB에 적재 |
| 프론트 시뮬레이터 (Vue 3) | `frontend/src/simulators/<type_key>/engine.ts` = `run(config) → 결과` 순수 TS 함수(화면 컴포넌트와 분리). `drf-spectacular`는 `JSONField`를 `any`로 내보내므로, 실험 `config` TS 타입은 `docs/openapi/schemas/experiment-types/*.json`에서 `json-schema-to-typescript`로 생성하는 것을 F-SHELL(B) 권장안으로 둔다(도입 시 PR 설명에 의존성 추가 이유 기재) |
| 지도교수 `build_simulator_config` | 만든 설정을 JSON Schema로 검증 후 `advisor_assignments.simulator_config`에 저장 |
| 학회장 제출물 `config` | `POST /api/v1/submissions`에서 JSON Schema로 검증 |
| 조교 요청 `simulator_state` | 아래 "상태" 형식 (라운지 "이 실험 질문하기" 첨부도 동일) |

## 공통 규칙
- 모든 필드는 기본값이 있다 (설정 일부만 줘도 동작)
- 시간은 정수 tick. 무작위 요소는 `seed`로 재현할 수 있게 한다
- `simulator_state` = `{ "type": "<type_key>", "config": {...}, "t": <현재 tick>, ...타입별 진행 상태 }` — JSON 직렬화 가능, 4KB 이내

## cpu_scheduler — CPU 스케줄링 (대표: os)
| 필드 | 타입 | 범위 | 기본값 | 설명 |
|---|---|---|---|---|
| `algorithm` | enum | `FCFS`, `SJF`, `SRTF`, `RR` | `FCFS` | `SJF` = 비선점, `SRTF` = 선점형 SJF |
| `quantum` | int | 1~10 | 2 | `RR`에서만 사용 |
| `context_switch` | int | 0~3 | 0 | 문맥 교환 1회에 드는 tick |
| `processes` | array | 1~8개 | 템플릿 참조 | `{ id: "P1", arrival: 0~50, burst: 1~30 }` |
- 결과: 간트 구간, 프로세스별 대기·반환 시간, 평균 대기 시간(`avg_wait`)·평균 반환 시간(`avg_turnaround`), 문맥 교환 횟수
- 상태: `t`, `ready_queue`, `running`, `remaining`, `gantt`
- 같은 시각에 새로 도착한 프로세스는 퀀텀이 끝난 프로세스보다 먼저 큐에 들어간다

## url_journey — URL을 치면 일어나는 일 (대표: network)
| 필드 | 타입 | 범위 | 기본값 | 설명 |
|---|---|---|---|---|
| `url` | string | — | `https://campus.example/lab` | 표시용 |
| `dns_cached` | bool | — | false | true면 DNS 단계 생략 |
| `https` | bool | — | true | false면 TLS 단계 생략 |
| `tls_version` | enum | `1.2`, `1.3` | `1.3` | 핸드셰이크 왕복 수 (1.2: 2 RTT, 1.3: 1 RTT) |
| `rtt_ms` | int | 10~500 | 50 | 왕복 지연 |
| `packet_loss` | number | 0~0.5 | 0 | 손실 확률 → 재전송 |
| `keep_alive` | bool | — | false | 두 번째 요청에서 연결 재사용 |
| `seed` | int | — | 1 | 손실 재현 |
- 결과: 단계별 타임라인(DNS → TCP → TLS → HTTP), 단계별 소요 시간, 재전송 횟수, 총 시간(`total_ms`)
- 상태: `t`, `stage`, `packets`

## db_index — 인덱스 실험 (대표: db)
| 필드 | 타입 | 범위 | 기본값 | 설명 |
|---|---|---|---|---|
| `rows` | int | 1,000~1,000,000 | 100,000 | 테이블 행 수 |
| `index` | enum | `none`, `btree` | `none` | |
| `query` | enum | `point`, `range` | `point` | `WHERE id = ?` / `BETWEEN` |
| `selectivity` | number | 0.0001~1 | 0.01 | `range`에서 결과 비율 |
| `fanout` | int | 4~200 | 100 | B+트리 노드당 자식 수 |
| `rows_per_page` | int | 10~200 | 100 | 페이지당 행 수 |
- 결과: 읽은 페이지 수(`pages_read`), 트리 높이, 상대 소요 시간
- 상태: `t`, `visited_pages`, `path`

## hash_table — 해시 테이블 실험 (대표: ds)
| 필드 | 타입 | 범위 | 기본값 | 설명 |
|---|---|---|---|---|
| `capacity` | int | 4~64 | 8 | 사물함(버킷) 수 |
| `hash` | enum | `mod`, `multiplicative`, `bad` | `mod` | `bad` = 항상 같은 칸 (충돌 체험) |
| `collision` | enum | `chaining`, `linear_probing` | `chaining` | |
| `max_load_factor` | number | 0.5~1.0 | 0.75 | 넘으면 2배로 리해시 |
| `keys` | array | 0~64개 (int 또는 string) | `[12, 7, 33, 21, 5]` | 초기 삽입 |
- 결과: 버킷 상태, 충돌 횟수(`collisions`), 평균 탐색 길이(`avg_probe`), 리해시 횟수
- 상태: `t`, `buckets`, `pending_keys`

## cache_toggle — 캐시 끄기 (관제실)
| 필드 | 타입 | 범위 | 기본값 | 설명 |
|---|---|---|---|---|
| `target` | enum | `campus_map`, `experiment` | `experiment` | 시연할 API |
| `cache_enabled` | bool | — | true | |
| `duration_sec` | int | 10~120 | 30 | 시연 길이 |
- 실행은 `PUT /api/v1/control-room/cache` (A). 학습 콘텐츠가 아니므로 퀴즈가 없다

## panel — 일반 실험 (연구동당 5개, 총 20개)
시뮬레이터 없이 **설명 + 단계 카드 + 퀴즈**로 진행한다. 데이터만 바꿔 재사용한다.
| 필드 | 타입 | 범위 | 기본값 | 설명 |
|---|---|---|---|---|
| `steps` | array | 1~8개 | — | `{ title, body(markdown), image?(경로), caption? }` |
- 학습 흐름 ①~④ 중 ③ 조작 = 단계 카드 넘기기
- 상태: `step` (현재 카드 번호)

## 콘텐츠 정답 검증 (D29)
대표 시뮬레이터의 `predict` 퀴즈에는 `verify` 블록을 넣을 수 있다. CI의 `scripts/verify-content`(B)가 순수 TS 시뮬레이터 엔진으로 계산해 `answer`와 비교하고, 다르면 실패한다. AI가 쓴 초안 24개가 계산 실수를 반복하지 않게 하기 위해서다.

```yaml
verify:
  metric: avg_wait          # 엔진 결과의 지표 이름
  pick: min                 # min | max — 이 지표가 가장 작은(큰) 선택지가 정답
  variants:                 # 선택지 문구 → 기본 config에 덮어쓸 부분
    RR: { algorithm: RR, quantum: 2 }
    SJF: { algorithm: SJF }
  tie: "같다"               # 값이 같을 때 정답이 되는 선택지 (선택)
```
