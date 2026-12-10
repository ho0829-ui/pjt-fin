# 03. DB 스키마

## 원칙
- PK: `BIGINT` identity. 콘텐츠(연구동·실험·개념)는 `slug` 병행
- 모든 테이블 `created_at`, `updated_at` (`timestamptz`, UTC)
- **서비스 날짜 = KST** (D34): "오늘"·일일 한도처럼 날짜로 끊는 값은 한국 시간 기준 날짜를 쓴다 (`packages/common`의 `service_date()`). 저장되는 시각은 그대로 UTC
- 확장 데이터(실험 설정)는 `JSONB`, 형식은 `experiment_types.config_schema`로 앱에서 검증
- PostgreSQL = 오래 남는 기록 / Redis = 빠르게 변하고 사라지는 상태
- 마이그레이션은 `packages/common`에서만, 최재호만 생성
- 확장: `vector`(pgvector), `pg_trgm` — 첫 마이그레이션에서 생성

## 도메인 지도
관계도(ERD)는 `03-database-erd.md`.
```
[사용자]   users ─ oauth_accounts
[캠퍼스]   buildings ─< experiments >─ experiment_types
[개념]     concepts ─< concept_prerequisites, experiment_concepts
[퀴즈]     questions ─< question_concepts
[기록]     experiment_progress, quiz_attempts
[AI]       rag_chunks, ta_semcache, ta_messages, agent_runs
[지도교수] advisor_assignments, review_schedules
[골든벨]   gb_events ─< gb_questions, gb_participants ─< gb_answers
[라운지]   posts ─< comments, post_likes, post_tags
[학회장]   conference_submissions
```

## 1. 사용자·인증
**users**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | bigint PK | |
| email | varchar NULL | 로컬 계정: 로그인 아이디. 구글 계정: 구글 이메일 |
| password_hash | varchar NULL | Argon2. 구글 전용 계정은 NULL |
| email_verified_at | timestamptz NULL | |
| nickname | varchar(20) | |
| role | varchar | `researcher` / `admin` |
| last_login_at | timestamptz NULL | 가입 직후에는 값 없음 |
| deleted_at | timestamptz NULL | 소프트 삭제 |

- 부분 UNIQUE: `UNIQUE (lower(email)) WHERE password_hash IS NOT NULL AND deleted_at IS NULL`
- 구글 계정과 로컬 계정은 같은 이메일이어도 별도 계정 (연결 안 함)

**oauth_accounts**: id, user_id FK, provider(`google`), provider_user_id, email — `UNIQUE(provider, provider_user_id)`

## 2. 캠퍼스 구조
**buildings**: id, slug UNIQUE, kind(`lab`/`facility`), name, status(`open`/`construction`/`planned`), map_slot, theme NULL(lab), module_key NULL(facility), color, sort_order
- 원천: `content/_buildings.yaml` (값은 `01-scope.md`·`07-design-guide.md`). 콘텐츠 동기화가 slug로 갱신하고, 목록에서 빠져도 행은 지우지 않는다

**experiment_types**: key PK(`cpu_scheduler`, `url_journey`, `db_index`, `hash_table`, `cache_toggle`, `panel`), name, config_schema jsonb, version
- `config_schema` 원천: `docs/openapi/schemas/experiment-types/<key>.json` (사람용 요약: `11-experiment-types.md`). 콘텐츠 동기화가 적재
- `name`: `11-experiment-types.md` 제목 (Worker 상수). `version`: 처음 1, 스키마 내용이 바뀔 때마다 +1

**experiments**
| 컬럼 | 설명 |
|---|---|
| id, slug UNIQUE | |
| building_id FK | |
| type_key FK | |
| title | |
| config jsonb | 시뮬레이터 기본 설정 |
| misconceptions jsonb | 오개념 목록 `[{id, text, config}]` — 지도교수가 참고 (콘텐츠 머리말). `config`는 기본 `config`에 머리말의 덮어쓸 부분을 병합한 **전체 설정** |
| is_flagship bool | |
| difficulty smallint | 1~3 |
| content text | 실험 설명 마크다운 본문 (`NOT NULL DEFAULT ''`, 콘텐츠 동기화가 `content/<연구동>/<slug>.md` 머리말을 뺀 본문 적재. Core `GET /experiments/{slug}`가 반환 — D36) |
| sources jsonb | 머리말 `sources` 그대로 `[{title, url, license}]` (`NOT NULL DEFAULT '[]'`, 콘텐츠 동기화가 적재). RAG 청크·조교 답의 출처 표기는 이 값을 `experiment_id`로 조인해 쓴다 (F-TA-2) |
| content_path | `content/os/cpu-scheduling.md` |
| content_hash | 파일 바이트 sha256. 변경 감지 → 바뀐 실험만 다시 씀·재임베딩 |
| status | `draft` / `published`. 파일이 사라지면 동기화가 `draft`로 내린다 (행·기록 유지) |
| sort_order | 머리말 `sort_order`(선택). 없으면 flagship = 1, 나머지 = 100 |

- 시설 실험도 같은 경로 규칙: `content/<건물 slug>/<slug>.md` (예: `content/control-room/<slug>.md`, `type: cache_toggle`)
- **콘텐츠 동기화** (`services/worker` `python -m app.content sync`, `events:content`): 전체를 파싱·검증해 오류가 하나라도 있으면 DB를 바꾸지 않고, 통과하면 한 트랜잭션에서 자연 키(slug, `experiment_types.key`, `questions (experiment_id, key)`)로 갱신해 행 id를 유지한다. 풀이 기록(`quiz_attempts`·`gb_questions`)이 있는 퀴즈를 파일에서 지우면 동기화 실패(전체 롤백), 기록이 없으면 삭제

## 3. 개념 그래프
- **concepts**: id, slug UNIQUE, name, building_id
- **concept_prerequisites**: concept_id, prerequisite_id (PK 조합)
- **experiment_concepts**: experiment_id, concept_id (PK 조합)
- 원천: `content/<building_slug>/_concepts.yaml` (slug, name, prerequisites). 연구동은 폴더로 정한다. 선행 개념은 다른 연구동 것도 slug로 참조 가능
- 동기화: slug 전역 고유, 선행 순환 금지. 파일에서 빠진 개념은 참조가 없으면 삭제, 사용자 기록(`review_schedules`·`post_tags`)이나 `draft`로 내린 실험이 참조하면 행을 남기고 경고

## 4. 퀴즈
**questions**: id, experiment_id FK, key, kind(`predict`/`choice`/`ox`), body, choices jsonb, answer jsonb, hints jsonb(3단계), explanation, misconception NULL, source(`content`/`ai_generated`), verified bool, golden_bell_ok bool
- `key`: 콘텐츠 퀴즈의 `id` (예: `q1`). **UNIQUE(experiment_id, key)** → 콘텐츠를 다시 동기화해도 같은 행을 갱신하므로 `quiz_attempts` 기록이 유지된다. AI 생성 문제는 `ai-<uuid>`
- `answer`: `predict`·`choice` = 선택지 문자열, `ox` = `true`/`false`
- `misconception`: 틀리면 드러나는 오개념 id (`experiments.misconceptions[].id`)
- `verified`: 콘텐츠 퀴즈는 실험이 `published`면 true, `draft`면 false (동기화가 설정)

**question_concepts** (PK: question_id, concept_id) — 콘텐츠 퀴즈는 머리말 퀴즈의 `concepts`(선택, 실험 `concepts`의 부분집합), 없으면 실험 `concepts` 전부

## 5. 학습 기록
**experiment_progress** (PK: user_id, experiment_id): status(`not_started`/`in_progress`/`completed`), best_score NULL, attempts, last_state jsonb(이어하기), last_visited_at
- `best_score`: 0~100 정수. `round(100 × 맞힌 적 있는 서로 다른 퀴즈 수 ÷ 그 실험의 퀴즈 수)`. 분자는 `quiz_attempts.context = experiment` 풀이만 센다. 퀴즈가 0개인 실험이거나 그 실험의 퀴즈를 푼 적이 없으면 NULL (D36)
- `attempts`: 그 실험의 퀴즈 제출 횟수(`quiz_attempts.context = experiment`). 두 값 모두 서버가 계산한다
- 상태는 뒤로 가지 않는다. `completed` 다음에 `in_progress`가 와도 `completed`를 유지한다. 행이 없으면 `not_started`로 본다

**quiz_attempts**: id, user_id, question_id, context(`experiment`/`review`/`advisor`), answer jsonb, is_correct, hint_level(0~3), elapsed_ms NULL, created_at
- `hint_level`은 클라이언트가 보낸 값(답하기 전에 본 최대 힌트 단계). `elapsed_ms`는 클라이언트가 보내지 않으면 NULL
- 인덱스: `(user_id, created_at DESC)`, `(question_id, is_correct)`
- 커지면 월별 파티셔닝 (ADR-12, 후순위)

## 6. AI
> `rag_chunks`, `ta_semcache`는 초기 마이그레이션과 분리한다 (임베딩 결정이 다른 작업을 막지 않도록).

**rag_chunks**: id, experiment_id NULL(외부 자료), heading, content, embedding `vector(1536)`, embed_model(어떤 모델로 만든 벡터인지, 목업은 `mock`), source_url, license, content_hash
- 인덱스: embedding HNSW(cosine), content GIN(`gin_trgm_ops`), (experiment_id)
- 실험 청크는 Worker 청크 조정만 쓴다 (`06-ai.md` §1): `##` 절 단위(긴 절은 1,200자 이하로 나눔), `heading` = 절 제목, `content` = 절 본문, `content_hash` = 임베딩 입력(`제목 — 절 제목` + 본문)의 sha256. **published 실험의 청크만** 있고 draft가 되면 지운다
- 실험 청크의 `source_url`·`license`는 NULL (출처 = `experiments.sources`). 두 칸은 `experiment_id`가 NULL인 외부 자료 청크용
- 행은 갱신하지 않고 지우고 새로 넣는다. 같은 `(content_hash, embed_model)` 행은 다시 임베딩하지 않는다
- 차원 1536 고정 (D33). pgvector HNSW는 `vector` 2,000차원까지라 더 큰 모델은 `dimensions` 파라미터로 줄이거나 `halfvec`로 바꾼다

**ta_semcache** (의미 기반 캐시): id, experiment_id, hint_level, question, question_embedding `vector(1536)`, answer, sources jsonb, embed_model, hit_count, created_at, expires_at(7일)
- 인덱스: question_embedding HNSW(cosine), (experiment_id, hint_level)
- `question` = 공백을 정리한 질문(임베딩한 글자 그대로), `sources` = SSE `sources`와 같은 `[{experiment_slug, heading}]`, `embed_model` = 질문 임베딩 모델(다르면 적중하지 않음)
- 적중 조건: 같은 experiment_id·hint_level·embed_model, `expires_at > now()`, `created_at >= experiments.updated_at`(실험이 바뀌면 무효), cosine 유사도 ≥ 0.95. 적중하면 `hit_count` + 1
- 쓰는 조건·저장 시점은 `06-ai.md` §4. 만료 행은 조회에서 거르기만 한다(주기 삭제는 Worker 작업)

**ta_messages**: id, user_id, experiment_id NULL(단말기 T2에서 실험 밖 질문), conversation_id uuid, role(`user`/`assistant`), content, hint_level, tokens_in, tokens_out, cache_hit, latency_ms, created_at
- 인덱스: (conversation_id, created_at) — 대화 조회·이력 (마이그레이션 0006)
- 대화 1개 = 사용자 1명 + 실험 1개(첫 메시지의 experiment_id). user 행은 질문을 받을 때(토큰 0, cache_hit false), assistant 행은 끝까지 답했을 때 `tokens_in`·`tokens_out`(캐시 적중은 0)·`latency_ms`(요청 시작~완료)·`cache_hit`과 함께 쓴다. 오류·끊김이면 assistant 행이 없다

**agent_runs**: id, user_id, trigger(`attempt`/`golden_bell`/`schedule`), steps jsonb(도구 호출 순서·결과 요약), status, tokens, created_at

## 7. 지도교수
**advisor_assignments**: id, user_id, experiment_id, kind(`misconception_lab`/`review`), simulator_config jsonb, misconception_id NULL(`experiments.misconceptions[].id`), misconception text NULL(사용자에게 보여줄 설명, 오개념 과제가 아니면 NULL), reason text, status(`assigned`/`done`/`expired`), due_at, agent_run_id FK
**review_schedules** (PK: user_id, concept_id): next_review_at, interval_days, ease, streak
- 과제·복습 일정은 AI `/internal/advisor/run`만 쓴다(Core는 읽기, 과제 완료만 예외). `simulator_config`는 실험 타입 스키마로 검증한 전체 설정. 같은 (user_id, experiment_id, misconception_id)에 `assigned` 과제가 있으면 새로 만들지 않는다
- `done` 시각은 `updated_at`(완료 컬럼 없음). `expired`는 Worker 일일 작업이 `due_at`이 지난 `assigned`를 바꾼다
- `review_schedules` 갱신은 일일 실행 상한·AI 예산과 무관하게 풀이마다 한다(LLM 없음). 같은 `attempt_id`는 한 번만(Redis `advisor:reviewed:{attempt_id}`). 상한·예산·중복은 오답 분석·과제 배정에만 (04-api.md §2)
- 과제는 `cache_toggle`을 뺀 5개 실험 타입에만 생긴다(`cache_toggle`은 퀴즈가 없다)

## 8. 골든벨
- **gb_events**: id, title, scheduled_at, status(`scheduled`/`live`/`ended`), settings jsonb(`{"time_limit_sec": n}`. 문제 수는 `gb_questions` 행 수), finalized_at timestamptz NULL(최종 순위 확정 시각 — **0007에서 추가**)
  - 부분 UNIQUE 인덱스 `WHERE status = 'live'`(**0007에서 추가**) → 동시에 `live`인 회차는 1개(`start`가 겹쳐도 하나만 성공, 위반 = 409 `another_live`)
- **gb_questions**: event_id, seq, question_id (PK: event_id, seq)
- **gb_participants**: id, event_id, user_id NULL, guest_id uuid NULL, guest_nickname NULL, final_score, total_latency_ms, final_rank, eliminated_at_seq — CHECK(user_id 또는 guest_id 중 하나)
  - 부분 UNIQUE: `(event_id, user_id) WHERE user_id IS NOT NULL`, `(event_id, guest_id) WHERE guest_id IS NOT NULL` → join이 멱등 (재연결해도 같은 참가자)
- **gb_answers** (PK: participant_id, seq): answer_id uuid, answer jsonb, is_correct, latency_ms, received_at — 진행 중엔 Redis, Worker가 일괄 저장 (`ON CONFLICT DO NOTHING` → 같은 메시지를 두 번 처리해도 결과 동일)
  - `answer` = 선택지 인덱스(0부터, `ox`는 `["O","X"]`), `latency_ms` = max(0, 수신 − 출제)(둘 다 Redis `TIME`, 04-api.md §3)
- `gb_participants`의 `final_score`(맞힌 개수)·`total_latency_ms`(맞힌 답의 응답 시간 합)·`final_rank`(경쟁 순위)·`eliminated_at_seq`는 회차 종료 때 Worker가 `gb_events.finalized_at`과 한 트랜잭션으로 쓴다(다시 실행해도 같은 값) → `status = ended` ∧ `finalized_at IS NOT NULL`이면 `/golden-bell/events/{id}/results`가 열린다(참가자 0명도). 관전자도 0점 참가자로 순위에 들어간다

## 9. 라운지
- **posts**: id, user_id, category(`question`/`free`/`conference`), title, body, view_count, like_count, comment_count, deleted_at
- **post_tags**: id, post_id, concept_id NULL, experiment_id NULL — CHECK(concept_id 또는 experiment_id 중 하나)
- **comments**: id, post_id, user_id, parent_id NULL(대댓글), body, deleted_at
- **post_likes**: post_id, user_id (PK)

## 10. 학회장
**conference_submissions**: id, user_id, title, abstract, type_key FK, config jsonb(타입 스키마로 검증), status(`draft`/`reviewing`/`accepted`/`rejected`), review_note, post_id FK NULL(채택 시 라운지 토론 글 자동 생성), like_count

## Redis 키
- 서버 여러 대가 같이 세는 값(접속자 수)은 **서버별 키 + 짧은 TTL**로 둔다 (D34). 서버가 죽으면 그 서버 몫이 TTL로 사라져 숫자가 틀어지지 않는다
- `{instance}` = Realtime 서버 인스턴스 ID (프로세스가 시작할 때마다 새로 만든다: `rt-<랜덤 12 hex>`. 재시작한 서버는 이전 항목을 이어 쓰지 않고, 이전 항목은 TTL로 사라진다)

| 키 | 자료구조 | TTL | 용도 |
|---|---|---|---|
| `auth:refresh:{sid}` | Hash | 14일 (회전마다 연장) | 로그인 1회 = refresh 세션 1개. `user_id`, `jti`(현재), `prev_jti`, `rotated_at`. 회전은 Lua로 원자적으로. 현재 `jti`도, 10초 안의 직전 `jti`도 아니면 재사용 → 세션 삭제 |
| `auth:sessions:{user_id}` | Set | 14일 | 사용자의 refresh 세션 `sid` 목록 → 비밀번호 재설정·탈퇴 때 전부 폐기 |
| `auth:verify:{sha256(token)}` | String | 24시간, 1회용 | 이메일 인증 (`user_id`). 키에는 토큰의 SHA-256만 둔다 (Redis가 유출돼도 링크를 쓸 수 없음) |
| `auth:reset:{sha256(token)}` | String | 30분, 1회용 | 비밀번호 재설정 (`user_id`). 〃 |
| `auth:oauth:{state}` | String | 10분, 1회용 | Google 로그인 `state` → PKCE `code_verifier`. `GETDEL`로 소비 |
| `auth:fail:{email}` | Counter | 15분 | 로그인 실패 5회 → 잠금 (없는 이메일에도 동일) |
| `guest:{token}` | Hash | 3시간 | 게스트 세션 (`guest_id`, `nickname`, `created_at`) |
| `rl:{scope}:{id}` | Counter | 1분 | 요청 수 제한 (고정 창). `id` = 클라이언트 IP 또는 이메일 SHA-256 앞 32자. scope: `login`, `signup`, `verify_resend`·`verify_resend_email`, `password_forgot`·`password_forgot_email`, `password_reset`, `guest`, `google_start`, `google_callback`, `ai_chat`(id = user_id, `AI_USER_RPM`), (퀴즈 채점 D37) |
| `ai:budget:{date}` | Counter | 2일 | 일일 AI 예산. `date` = 서비스 날짜(KST, `YYYYMMDD`) → 자정(KST)에 초기화. 값 = 조교 토큰(채팅 입력 + 출력 + 질문 임베딩) + 도서관 검색 질문 임베딩 + 지도교수 LLM 토큰의 합계(D44). 요청 시작에 예상치를 예약(INCRBY)하고 끝나면 실제 값으로 보정, 실패는 환불. 값 ≥ `AI_DAILY_BUDGET_TOKENS`이면 거부 (`06-ai.md` §4) |
| `ai:usage:{user}:{date}` | Counter | 2일 | 사용자별 AI 질문 수 (날짜 기준 동일). 질문을 받을 때 +1(캐시 적중 포함), 한도를 넘으면 되돌리고 거부, 답을 못 주면(LLM 장애·예산 초과) −1. `/me/usage`의 `used_today` |
| `cache:*` | String | 서비스별 | API 응답 캐시 |
| `gb:{id}:state` | Hash | 이벤트 종료 후 1일 | `phase`(`waiting`/`question`/`reveal`/`ended`, `closed`는 계산), `seq`, `question_count`, `time_limit_ms`, `opened_ts`(출제)·`deadline_ts`(마감) — epoch ms, **Redis `TIME`**, `choice_count`(지금 문제 선택지 수 — 답안 Lua의 범위 검사), `starts_at`, `question`(지금 문제 JSON, 정답 없음), `reveal`(공개한 정답 JSON) — 진행 상태의 유일한 원천. 재접속 복구도 여기서. `next`·`reveal`·`end`는 Lua CAS로만 바꾼다 |
| `gb:{id}:answer_key` | Hash | 〃 | seq → 정답 인덱스 (Core `start`가 만듦, Worker 채점용. 플레이어에게 보내지 않음) |
| `gb:{id}:alive` | Set | 〃 | 생존 참가자 (`waiting`에 join한 참가자로 시작, 정답 공개 때 탈락자 제거) |
| `gb:{id}:answered:{seq}` | Hash | 〃 | 답안 제출자 → `answer_id`. `HSETNX`가 0이면 이미 냄 → 같은 `answer_id`면 `ack` 다시, 다르면 거부 |
| `gb:{id}:correct:{seq}` | Set | 〃 | 정답자 (Worker가 채점하며 추가) |
| `gb:{id}:dist:{seq}` | Hash | 〃 | 선택지 인덱스(0 ≤ i < `choice_count`) → 인원 (실시간 선택 비율) |
| `gb:{id}:board` | Sorted Set | 〃 | 실시간 순위. 점수 z = 맞힌 개수 × 10⁷ − 누적 응답 ms(맞힌 답만). 모든 참가자를 join 때 0으로 넣는다(`ZADD NX`). 순위 = 1 + `ZCOUNT (z +inf`. 역산: `final_score = (z + 10⁷ − 1) // 10⁷`, `total_latency_ms = final_score × 10⁷ − z` |
| `gb:{id}:answers` | Stream | 〃 | 답안 큐 (`kind=answer`·`kind=end`, 소비자 그룹 `gb-grader`, 04-api.md §4) |
| `gb:{id}:broadcast` | Pub/Sub 채널 | — | 서버 간 신호 `{"kind": "state"\|"question"\|"reveal"\|"ended", "seq": n}`만. 받은 서버가 Redis에서 최신 값을 읽어 보낸다 (04-api.md §4) |
| `gb:ticket:{ticket}` | String | 30초, 1회용 | `ws_ticket` → JSON `{event_id, participant_id(호스트는 null), role(player/host)}`. `GETDEL`로 소비 |
| `gb:{id}:graded:{seq}` | Set | 이벤트 종료 후 1일 | 채점한 참가자 (Worker, Redis 채점 — DB 저장과 별개). `SADD`가 1일 때만 점수 반영 → 재처리 무해. 채점 대기 = `HLEN answered:{seq}` − `SCARD graded:{seq}` − `SCARD failed:{seq}` |
| `gb:{id}:failed:{seq}` | Set | 〃 | 채점하지 못하고 DLQ로 보낸 답의 참가자 (Worker). 채점 대기에서 빼서 `reveal`을 막지 않는다. `host_stats.lost` = 공개한 문제들의 합 |
| `gb:{id}:eliminated` | Hash | 〃 | 참가자 → 탈락한 seq (정답 공개 때 Core) |
| `gb:{id}:nick` | Hash | 〃 | 참가자 → 닉네임 (join 때, `board` 표시용) |
| `gb:{id}:stats:{instance}` | Hash | 10초 (1초마다 갱신) | 서버별 `{online, answers_per_sec, p95_ms}` (Realtime). 합산: `online`·`answers_per_sec` = 합, `p95_ms` = 최댓값 → `host_stats`·관제실 |
| `gb:{id}:instances` | Sorted Set | 이벤트 종료 후 1일 | 그 회차의 Realtime 서버 목록, 점수 = 마지막 갱신 Redis `TIME` ms. 최근 10초 안의 서버만 합산(`KEYS`·`SCAN` 없음), 오래된 항목은 갱신할 때 지운다. `servers` = 그 수 |
| `gb:active` | Set | — | Worker가 답안 스트림을 읽을 회차 ID (Core `start`가 추가, Worker가 확정 저장·TTL 설정 뒤 제거) |
| (종료 정리) | — | — | 확정 뒤 Worker가 TTL 1일: `gb:{id}:` + `state`·`answer_key`·`alive`·`board`·`answers`·`eliminated`·`nick`·`instances`와 seq(1..문제 수)별 `answered`·`correct`·`dist`·`graded`·`failed`. `dlq:gb:{id}:answers`는 TTL 7일 |
| `rl:gb_join:u:{user_id}`, `rl:gb_join:g:{guest_id}`, `rl:library_search:{ip}` | Counter | 1분 | `rl:{scope}:{id}`와 같은 고정 창. 골든벨 join은 사용자·게스트 id당 30회(IP 아님, 접두사로 둘을 나눔), 도서관 검색은 IP당 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`(기본 30) |
| `advisor:runs:{user}:{date}` | Counter | 2일 | 사용자별 하루 지도교수 과제 단계 실행 수 (`ADVISOR_USER_DAILY_RUNS`, 기본 20, KST 날짜). 오답 분석·과제 배정을 시작할 때만 +1(복습 갱신은 세지 않음) |
| `advisor:reviewed:{attempt_id}` | String | 2일 | 그 풀이의 복습 간격을 이미 반영함 (AI, 갱신 커밋 뒤 SET) → Worker 재시도에도 한 번만 |
| `control:cache_off` | String | `duration_sec`(10~120초) | 있으면 Core 공개 조회 응답 캐시를 건너뜀(관제실 캐시 끄기, `CONTROL_ROOM_DEMO=1`일 때만). TTL이 끝나면 다시 켜짐 |
| `content:sync:last` | Hash | — | Worker가 마지막으로 처리한 `events:content` 결과 → A3. 필드 9개 고정: `message_id`, `status`(`ok`/`invalid`/`conflict`), `finished_at`(ISO 8601), `only`, `force`, `requested_by`, `total_changes`, `warnings`, `errors`. 값은 모두 문자열: 정수는 10진 문자열, `force`는 `"1"`/`"0"`, 없는 값(`only`·`requested_by`)은 `""` → Core가 읽을 때 null. 보고서가 있는 결과만 쓴다(그 밖의 실패는 `dlq:events:content`에만) |
| `presence:inst:{instance}` | Hash | 10초 (1초마다 갱신) | 서버별 `{building_slug: 인원, _total: 그 서버의 캠퍼스 연결 수(건물 밖 포함)}`. 인원 0인 건물은 넣지 않는다. 1초마다 통째로 바꿔 쓴다 |
| `presence:instances` | Sorted Set | — | 서버 목록, 점수 = 마지막 갱신 시각(Redis `TIME` ms — 서버 간 시계 차이 없음). 최근 10초 안에 갱신한 서버의 해시만 합산하고, 그보다 오래된 항목은 갱신할 때 지운다. 정상 종료하는 서버는 자기 항목과 해시를 바로 지운다 |
| `views:post:{id}` | Counter | — | 조회수 (Worker가 주기 반영) |
