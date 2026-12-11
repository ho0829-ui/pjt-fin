# services/realtime — Realtime 규칙

소유: A 최재호 (F-RT, F-GB).
먼저 읽기: 루트 `CLAUDE.md`, `docs/spec/04-api.md#3` (골든벨 진행 포함), `docs/spec/08-performance.md`

## 규칙
- 골든벨 접속은 `ws_ticket`(Core 발급, 30초·1회용)으로만. `GETDEL gb:ticket:{ticket}`으로 검증과 삭제를 한 번에 (캠퍼스 접속자는 공개, Origin 검사)
- 티켓의 역할이 `host`면 호스트 연결: 답안 불가, `host_stats` 전송
- 메시지 type은 04-api.md 목록만 사용. 새 type은 변경 요청으로
- 서버는 상태를 메모리에 두지 않는다 → 골든벨 상태는 Redis(`gb:{id}:*`). 여러 대로 늘려도 동작해야 함
- **타이머를 두지 않는다**: 단계 전환은 호스트 조작(Core 관리자 API)으로만 일어나고, 마감은 `deadline_ts`와 Redis `TIME` 비교로 판단(서버 시계로 판정하지 않는다. `server_ts`는 화면 카운트다운 보정용이라 서버 시각이어도 된다)
- 서버 간 방송은 Redis Pub/Sub (`gb:{id}:broadcast`). 메시지는 신호 `{kind, seq}`만이고, 받으면 `gb:{id}:state` 등에서 최신 값을 읽어 보낸다. `reveal` 때 이번 탈락자는 `HMGET gb:{id}:eliminated <자기 접속 참가자들>`의 값이 그 seq인 참가자. `eliminated`·`board`·`ended`·`state.me`는 같은 `participant_id`의 모든 연결에
- 캠퍼스 접속자 합계는 Pub/Sub 없이 서버마다 1초에 한 번 Redis에서 직접 더한다 (`presence:instances`의 최근 10초 서버들의 `presence:inst:{instance}` 합)
- 답안 검증은 Lua 하나로 원자적으로: phase=`question` → seq 일치 → 수신 시각(Lua 안의 Redis `TIME`) ≤ `deadline_ts` + `GB_ANSWER_GRACE_MS` → 생존자 → `0 ≤ answer < choice_count`(아니면 `invalid_answer`) → `HSETNX gb:{id}:answered:{seq}`(참가자 → `answer_id`) → `XADD gb:{id}:answers`(`latency_ms` = max(0, 수신 − 출제)) → `HINCRBY gb:{id}:dist:{seq}` → `ack`. 이미 낸 참가자가 같은 `answer_id`면 `ack`만 다시, 다르면 `rejected already_answered`. 거부는 연결을 닫지 않고 `rejected{reason}`(형식 오류만 4400). 채점은 Worker
- 골든벨 `ping` → `pong{server_ts}`. 시간을 담는 S→C 메시지는 `server_ts`(epoch ms)를 포함
- 접속·재연결 직후 `state`를 먼저 보낸다 (현재 단계·내 생존 여부·점수)
- 캠퍼스 접속자는 1초 단위로 묶어서 전송 (개별 이동 방송 금지)
- 접속자 수는 **서버별로 센다**: 1초마다 `presence:inst:{instance}`(TTL 10초)와 골든벨 `gb:{id}:stats:{instance}` `{online, answers_per_sec, p95_ms}`(TTL 10초, `gb:{id}:instances` 점수 = Redis `TIME`)를 갱신하고, 합계는 최근 10초 안에 갱신한 서버 것만 더한다(`online`·`answers_per_sec` 합, `p95_ms` 최댓값, `KEYS`·`SCAN` 금지) → 서버가 죽어도 숫자가 남지 않는다
- 클라이언트 `ping` 처리, 유휴 연결 정리, 종료 시 연결 드레이닝
- 연결 수·메시지 처리량·지연을 Prometheus로 내보낸다 (관제실·G7 호스트 화면용)
