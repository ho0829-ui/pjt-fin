# services/worker — Worker 규칙

먼저 읽기: 루트 `CLAUDE.md`, `docs/spec/04-api.md#4`, `docs/spec/03-database.md`

## 소비자
| 스트림 | 처리 |
|---|---|
| `gb:{id}:answers` | 채점 → 정답이면 `gb:{id}:correct:{seq}` 추가 + `gb:{id}:board` 점수 갱신, `gb:{id}:dist:{seq}` 선택지 인원 증가 → 일정 개수/시간마다 `gb_answers` 일괄 INSERT (`ON CONFLICT DO NOTHING`) |
| `events:attempt` | AI Service `/internal/advisor/run` 호출 |
| `events:content` | 콘텐츠 파싱 → DB 반영 → 조정(reconcile)으로 바뀐 청크만 임베딩. 조정이 실패해도 메시지는 ACK하고 루프가 백오프·30분 주기로 다시 조정 (D41) |
| `events:views` | 조회수 주기 반영 |

## 규칙
- AI Service 호출은 `AI_SERVICE_URL`(내부 주소) + `X-Internal-Token` 헤더로만. 공개 도메인(CloudFront)을 거치지 않는다
- 모든 스트림은 소비자 그룹 사용, 처리 후 ACK
- 재시도 N회 후 실패 메시지는 `dlq:<스트림>`으로
- 처리는 **멱등**하게 (같은 메시지를 두 번 처리해도 결과 동일)
- DB 쓰기는 일괄 처리 우선
- 처리량·지연·대기 메시지 수를 Prometheus로 내보낸다
