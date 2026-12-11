# services/worker — Worker 규칙

먼저 읽기: 루트 `CLAUDE.md`, `docs/spec/04-api.md#4`, `docs/spec/03-database.md`

## 소비자
| 스트림 | 처리 |
|---|---|
| `gb:{id}:answers` (그룹 `gb-grader`, `gb:active`의 회차) | `kind=answer`: **Redis 채점 먼저** — `SADD gb:{id}:graded:{seq}`가 1일 때만 → 정답(`gb:{id}:answer_key`, 없으면 DB)이면 `gb:{id}:correct:{seq}` 추가 + `gb:{id}:board` 점수 갱신(선택 비율 `dist`는 Realtime이 접수 때 센다). DB 저장은 따로: 500건/1초마다 `gb_answers` 일괄 INSERT (`ON CONFLICT DO NOTHING`) 후 XACK(DB 실패가 `graded`를 막지 않는다). 채점 못 하는 메시지는 DLQ + (`participant_id`·`seq`를 알면) `SADD gb:{id}:failed:{seq}`. `kind=end`: 자기 버퍼 flush·XACK → 그룹의 다른 pending·lag이 0일 때만(아니면 ACK 없이 잠시 뒤 재확인) 최종 점수(`(z + 10⁷ − 1) // 10⁷`)·누적 ms(`점수 × 10⁷ − z`)·순위·탈락 seq와 `gb_events.finalized_at`을 한 트랜잭션으로(멱등) → 회차 키 TTL 1일·`dlq:gb:{id}:answers` 7일 → `SREM gb:active` → end XACK |
| `events:attempt` (그룹 `advisor`) | AI Service `/internal/advisor/run {user_id, trigger: attempt, attempt_id}` 호출. 200(`completed`·`skipped`·`failed` 모두 — `failed`는 영구 실패) → ACK, 400·형식 오류 → 바로 DLQ, 403·503(일시 장애)·그 밖의 5xx·연결 실패 → 재시도 3회 후 DLQ. 주기적으로 `XTRIM MAXLEN ~ 100000` |
| `events:content` | 콘텐츠 파싱 → DB 반영 → 조정(reconcile)으로 바뀐 청크만 임베딩. 조정이 실패해도 메시지는 ACK하고 루프가 백오프·30분 주기로 다시 조정 (D41) |
| `events:views` | 조회수 주기 반영 |

일일 작업(KST 06:00): 지도교수 `trigger=schedule` 실행, `due_at`이 지난 `assigned` 과제 → `expired`. `events:content` 처리 결과는 `content:sync:last`에 덮어쓴다(A3)

## 규칙
- AI Service 호출은 `AI_SERVICE_URL`(내부 주소) + `X-Internal-Token` 헤더로만. 공개 도메인(CloudFront)을 거치지 않는다
- 모든 스트림은 소비자 그룹 사용, 처리 후 ACK
- 재시도 N회 후 실패 메시지는 `dlq:<스트림>`으로
- 처리는 **멱등**하게 (같은 메시지를 두 번 처리해도 결과 동일)
- DB 쓰기는 일괄 처리 우선
- 처리량·지연·대기 메시지 수를 Prometheus로 내보낸다
