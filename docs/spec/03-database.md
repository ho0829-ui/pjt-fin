# 03. DB 스키마 (v2)

> 관계도(ERD)는 [`03-database-erd.md`](03-database-erd.md). v1 원본은 [`docs/v1/spec/03-database.md`](../v1/spec/03-database.md)에 보관되어 있다.

## 원칙
- PK: `BIGINT` identity (`BigAutoField`). 콘텐츠(연구동·실험·개념)는 `slug` 병행
- 모든 모델 `created_at`, `updated_at` (`timestamptz`, UTC — `apps.common.models.TimeStampedModel` 상속)
- **서비스 날짜 = KST** (D34·D50): "오늘"·일일 한도처럼 날짜로 끊는 값은 한국 시간 기준 날짜를 쓴다 (`apps.common.time.service_date()`). DB 저장 시각은 그대로 UTC(`TIME_ZONE = "UTC"`)
- 확장 데이터(실험 설정)는 `JSONField`(`JSONB`), 형식은 `experiment_types.config_schema`로 앱에서 검증
- PostgreSQL 16 = 오래 남는 기록 / Redis = 빠르게 변하고 사라지는 상태·Channels·Celery 브로커
- **마이그레이션(v2)**: 앱별 Django migrations (`backend/apps/<앱>/migrations/`). 🔒 공용 영역이므로 F-BASE 및 최재호(A)의 작업 지시서로만 생성·변경한다 (`AGENTS.md` §3)
- 확장: `vector`(`pgvector`), `pg_trgm` — 초기 마이그레이션에서 생성
- **실데이터 fixture (NF1303)**: `backend/fixtures/` (`concepts.json`, `concept_links.json`, `videos.json`, `questions.json`, `community.json`) → `python manage.py loaddata`로 적재

## Django 앱·모델 대응표 (v2, 13앱)
| 앱 (`backend/apps/`) | Django 모델 | 주요 테이블 | 비고 |
|---|---|---|---|
| `common` | *(추상 모델 `TimeStampedModel` 등)* | — | 공용 예외·페이지네이션·`service_date()`·캐시·권한 |
| `accounts` | `User`, **`Follow`**, **`InterestProfile`** | `users`, `follows`, `interest_profiles` | `AbstractUser` 확장(`username` 없음, `email` 로그인). Google 계정은 `django-allauth`의 `SocialAccount` |
| `campus` | `Building` | `buildings` | `kind = lab/facility`, `status = open/construction/planned` |
| `labs` | `ExperimentType`, `Experiment`, `Concept`, `ConceptPrerequisite`, `ExperimentConcept`, **`ConceptSource`**, **`Video`** | `experiment_types`, `experiments`, `concepts`, `concept_prerequisites`, `experiment_concepts`, `concept_sources`, `videos` | `ConceptSource` = 출처 URL·라이선스, `Video` = YouTube 강의 영상 |
| `quizzes` | `Question`, `QuestionConcept`, `QuizAttempt`, `ExperimentProgress` | `questions`, `question_concepts`, `quiz_attempts`, `experiment_progress` | `best_score`·`attempts`는 서버 계산 |
| `recommendations` | **`ItemSimilarity`**, **`RecommendationLog`** | `item_similarities`, `recommendation_logs` | F1301. Celery beat 1시간마다 유사도 갱신 |
| `assistant` | **`Conversation`**, `Message`, `RagChunk`, `SemanticCache` | `ta_conversations`, `ta_messages`, `rag_chunks`, `ta_semcache` | `RagChunk`·`SemanticCache`에 `pgvector` 필드 (`vector(1536)`) |
| `advisor` | `AgentRun`, `Assignment`, `ReviewSchedule` | `agent_runs`, `advisor_assignments`, `review_schedules` | Celery 비동기 실행 + SM-2 간격 반복 |
| `goldenbell` | `GbEvent`, `GbQuestion`, `GbParticipant`, `GbAnswer` | `gb_events`, `gb_questions`, `gb_participants`, `gb_answers` | 진행 중엔 Redis, 종료 후 Celery가 확정 저장 |
| `lounge` | `Post`, `Comment`, `PostLike`, `PostTag` | `posts`, `comments`, `post_likes`, `post_tags` | F1303. 대댓글(`parent_id`), 질문 답변 채택(`accepted_comment_id`) |
| `conference` | `Submission`, **`SubmissionLike`** | `conference_submissions`, `submission_likes` | F1303. 채택 시 `Post` 1:1 생성 |
| `library` | *(자체 모델 없음)* | — | `labs.Experiment`·`labs.Video`·`assistant.RagChunk` 조회 |
| `control_room` | *(자체 모델 없음)* | — | Redis 지표·캐시 스위치·Prometheus 조회 |

> **굵은 글씨** = v2에서 새로 추가하는 모델.

## 도메인 지도
```text
[사용자]   accounts.User ─ allauth SocialAccount, Follow, InterestProfile
[캠퍼스]   Building ─< Experiment >─ ExperimentType
[개념]     Concept ─< ConceptPrerequisite, ExperimentConcept, ConceptSource, Video
[퀴즈]     Question ─< QuestionConcept
[기록]     ExperimentProgress, QuizAttempt
[추천]     ItemSimilarity, RecommendationLog
[AI]       RagChunk, SemanticCache, Conversation ─< Message, AgentRun
[지도교수] Assignment, ReviewSchedule
[골든벨]   GbEvent ─< GbQuestion, GbParticipant ─< GbAnswer
[라운지]   Post ─< Comment, PostLike, PostTag
[학회장]   Submission ─< SubmissionLike
```

## 1. 사용자·인증 (`accounts`)
**`User` (`users`)** — Django `AbstractUser` 확장 (`username = None`, `USERNAME_FIELD = "email"`, `REQUIRED_FIELDS = ["nickname"]`)

| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | bigint PK | |
| email | varchar UNIQUE | 로그인 아이디(이메일). `django-allauth` 이메일 정책과 연계 |
| password | varchar | Django 비밀번호 해시(Argon2 권장, 소셜 전용은 unusable password) |
| email_verified_at | timestamptz NULL | NULL = 미인증(로그인·학습 기록 가능, AI 사용 불가 — D32) |
| nickname | varchar(20) UNIQUE | 연구원 프로필 경로(`/researchers/{nickname}`) 및 표시 이름 |
| role | varchar | `researcher` / `admin` (`is_staff`·`is_superuser`와 구분해 서비스 권한 판정) |
| last_login | timestamptz NULL | Django `AbstractUser` 기본 필드 |
| is_active | bool | 비활성/소프트 삭제 제어 |
| deleted_at | timestamptz NULL | 소프트 삭제 시각 |

- **Google 계정(v2)**: 별도 `oauth_accounts` 테이블 대신 `django-allauth`의 `SocialAccount`(및 `EmailAddress`)를 사용한다. 계정 연결 정책(D11: 별도 계정 유지 vs allauth 기본 설정)은 F-AUTH에서 최종 확정한다.

**`Follow` (`follows`, v2)**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | bigint PK | |
| follower_id | bigint FK → `users` | 팔로우하는 연구원 |
| following_id | bigint FK → `users` | 팔로우 대상 연구원 |
- `UNIQUE(follower_id, following_id)`, `CHECK(follower_id <> following_id)`
- 인덱스: `(follower_id, created_at DESC)`, `(following_id, created_at DESC)`

**`InterestProfile` (`interest_profiles`, v2)**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| user_id | bigint PK, FK → `users` | 1:1 프로필 (T7 관심사 문답 결과) |
| preferred_buildings | jsonb | 관심 연구동 slug 배열 (예: `["os", "network"]`) |
| goal | varchar | 학습 목표 (예: `interview`, `fundamentals`, `project`) |
| level | varchar | 자가 진단 수준 (예: `beginner`, `intermediate`, `advanced`) |
| weights | jsonb | 추천 초기 가중치 보정값 (F1301) |

## 2. 캠퍼스 구조 (`campus`, `labs`)
**`Building` (`buildings`)**: id, slug UNIQUE, kind(`lab`/`facility`), name, status(`open`/`construction`/`planned`), map_slot, theme NULL(lab), module_key NULL(facility), color, sort_order
- 원천: `content/_buildings.yaml` (값은 `01-scope.md`·`07-design-guide.md`). 콘텐츠 동기화가 slug로 갱신하고, 목록에서 빠져도 행은 지우지 않는다.

**`ExperimentType` (`experiment_types`)**: key PK(`cpu_scheduler`, `url_journey`, `db_index`, `hash_table`, `cache_toggle`, `panel`), name, config_schema jsonb, version
- `config_schema` 원천: `docs/openapi/schemas/experiment-types/<key>.json` (사람용 요약: `11-experiment-types.md`). 콘텐츠 동기화가 적재.
- `version`: 처음 1, 스키마 내용이 바뀔 때마다 +1.

**`Experiment` (`experiments`)**
| 컬럼 | 설명 |
|---|---|
| id, slug UNIQUE | |
| building_id FK | `buildings` |
| type_key FK | `experiment_types` |
| title | |
| config jsonb | 시뮬레이터 기본 설정 |
| misconceptions jsonb | 오개념 목록 `[{id, text, config}]` — 지도교수가 참고. `config`는 기본 `config`에 덮어쓸 부분을 병합한 **전체 설정** |
| is_flagship bool | 대표 시뮬레이터 여부 |
| difficulty smallint | 1~3 |
| content text | 실험 설명 마크다운 본문 (`NOT NULL DEFAULT ''`, 콘텐츠 동기화가 머리말 제외 본문 적재 — D36) |
| sources jsonb | 머리말 `sources` 그대로 `[{title, url, license}]` (`NOT NULL DEFAULT '[]'`). RAG 청크·조교 답 출처 표기에 조인해 사용 |
| content_path | `content/os/cpu-scheduling.md` |
| content_hash | 파일 바이트 sha256. 변경 감지 → 바뀐 실험만 다시 쓰기·재임베딩 |
| status | `draft` / `published`. 파일이 사라지면 동기화가 `draft`로 강등(행·기록 유지) |
| sort_order | 머리말 `sort_order`(선택). 없으면 flagship = 1, 나머지 = 100 |

- 시설 실험도 같은 경로 규칙: `content/<건물 slug>/<slug>.md` (예: `content/control-room/<slug>.md`, `type: cache_toggle`).
- **콘텐츠 동기화(v2)**: Django 관리 명령(`python manage.py sync_content`) + Celery 작업. 전체를 파싱·검증해 오류가 하나라도 있으면 DB를 바꾸지 않고, 통과하면 한 트랜잭션에서 자연 키(slug, `experiment_types.key`, `questions (experiment_id, key)`)로 갱신해 행 id를 유지한다. 풀이 기록(`quiz_attempts`·`gb_questions`)이 있는 퀴즈를 파일에서 지우면 동기화 실패(전체 롤백), 기록이 없으면 삭제(D40).

## 3. 개념 그래프·실데이터 출처 (`labs`)
- **`Concept` (`concepts`)**: id, slug UNIQUE, name, summary text (`DEFAULT ''`, v2 실데이터 표준화), building_id FK
- **`ConceptPrerequisite` (`concept_prerequisites`)**: concept_id, prerequisite_id (`UNIQUE(concept_id, prerequisite_id)`)
- **`ExperimentConcept` (`experiment_concepts`)**: experiment_id, concept_id (`UNIQUE(experiment_id, concept_id)`)
- **`ConceptSource` (`concept_sources`, v2)**: id, concept_id FK → `concepts`, source_url varchar, license varchar(예: `CC BY-SA 4.0`), fetched_at timestamptz — NF1303 500개 이상 실데이터 출처·라이선스 저장
- **`Video` (`videos`, v2)**: id, concept_id FK → `concepts`, youtube_id varchar, title varchar, channel varchar, published_at timestamptz NULL, fetched_at timestamptz — YouTube Data API v3 수집 결과(F1302·F1316, 메타데이터만 저장하고 재생은 Vue 임베드)
- 원천:
  - 실험 연계 개념: `content/<building_slug>/_concepts.yaml` (slug, name, prerequisites)
  - 500개 이상 CS 개념·선후 관계·강의 영상: `python manage.py collect_concepts` / `collect_videos` 및 `backend/fixtures/` (`concepts.json`, `concept_links.json`, `videos.json`)
- 동기화: slug 전역 고유, 선행 순환 금지. 파일에서 빠진 개념은 참조가 없으면 삭제, 사용자 기록(`review_schedules`·`post_tags`)이나 `draft` 실험이 참조하면 행을 남기고 경고.

## 4. 퀴즈 (`quizzes`)
**`Question` (`questions`)**: id, experiment_id FK, key, kind(`predict`/`choice`/`ox`), body, choices jsonb, answer jsonb, hints jsonb(3단계), explanation, misconception NULL, source(`content`/`ai_generated`), verified bool, golden_bell_ok bool
- `key`: 콘텐츠 퀴즈의 `id` (예: `q1`). **UNIQUE(experiment_id, key)** → 콘텐츠를 다시 동기화해도 같은 행을 갱신하므로 `quiz_attempts` 기록이 유지된다. AI 생성 문제는 `ai-<uuid>`.
- `answer`: `predict`·`choice` = 선택지 문자열, `ox` = `true`/`false`.
- `misconception`: 틀리면 드러나는 오개념 id (`experiments.misconceptions[].id`).
- `verified`: 콘텐츠 퀴즈는 실험이 `published`면 true, `draft`면 false.

**`QuestionConcept` (`question_concepts`)**: question_id, concept_id (`UNIQUE(question_id, concept_id)`) — 콘텐츠 퀴즈는 머리말 `concepts`(선택, 실험 `concepts`의 부분집합), 없으면 실험 `concepts` 전부.

## 5. 학습 기록 (`quizzes`)
**`ExperimentProgress` (`experiment_progress`)**: user_id, experiment_id (`UNIQUE(user_id, experiment_id)`), status(`not_started`/`in_progress`/`completed`), best_score NULL, attempts, last_state jsonb(이어하기), last_visited_at
- `best_score`: 0~100 정수. `round(100 × 맞힌 적 있는 서로 다른 퀴즈 수 ÷ 그 실험의 퀴즈 수)`. 분자는 `quiz_attempts.context = experiment` 풀이만 센다. 퀴즈가 0개인 실험이거나 풀이 기록이 없으면 NULL (D36).
- `attempts`: 그 실험의 퀴즈 제출 횟수(`quiz_attempts.context = experiment`). 두 값 모두 서버가 계산한다.
- 상태는 뒤로 가지 않는다. `completed` 다음에 `in_progress`가 와도 `completed`를 유지한다. 행이 없으면 `not_started`로 본다.

**`QuizAttempt` (`quiz_attempts`)**: id, user_id FK, question_id FK, context(`experiment`/`review`/`advisor`), answer jsonb, is_correct, hint_level(0~3), elapsed_ms NULL, created_at
- `hint_level`은 클라이언트가 보낸 값(답하기 전에 본 최대 힌트 단계, D37). `elapsed_ms`는 미전송 시 NULL.
- 인덱스: `(user_id, created_at DESC)`, `(question_id, is_correct)`.
- 커지면 월별 파티셔닝 (ADR-12, 후순위).

## 6. 추천 (`recommendations`, v2 · F1301)
**`ItemSimilarity` (`item_similarities`)**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | bigint PK | |
| source_experiment_id | bigint FK → `experiments` | 기준 실험 |
| target_experiment_id | bigint FK → `experiments` | 추천 후보 실험 |
| score | float | 아이템 기반 코사인 유사도 (0~1) |
| computed_at | timestamptz | 마지막 계산 시각 |
- `UNIQUE(source_experiment_id, target_experiment_id)`, 인덱스 `(source_experiment_id, score DESC)`
- Celery beat가 1시간마다 `QuizAttempt`·`ExperimentProgress` 기반으로 재계산해 갱신한다.

**`RecommendationLog` (`recommendation_logs`)**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | bigint PK | |
| user_id | bigint FK NULL → `users` | 비로그인 콜드 스타트 추천은 NULL |
| experiment_id | bigint FK → `experiments` | 추천된 실험 |
| context | varchar | 노출 위치 (`result` / `home` / `post`) |
| source_experiment_id | bigint FK NULL → `experiments` | `context=result`일 때 직전 실험 |
| score | float | 4신호 가중합 최종 점수 |
| reason | text | 사용자에게 표시한 추천 이유 문구 |
| signals | jsonb | 신호별 점수 스냅샷 (`prereq`, `misconception`, `cf`, `follow`) |
| clicked_at | timestamptz NULL | 클릭 시 기록 (`POST /recommendations/{log_id}/clicks`) |
- 인덱스: `(user_id, created_at DESC)`, `(context, created_at DESC)`

## 7. AI (`assistant`)
> `rag_chunks`, `ta_semcache`의 벡터 컬럼 차원은 기본 1536(D33)이며 GMS 임베딩 모델 확정 후 재확인한다(미결 2).

**`RagChunk` (`rag_chunks`)**: id, experiment_id FK NULL(외부 자료·개념 문서), heading, content, embedding `vector(1536)`, embed_model(목업은 `mock`), source_url NULL, license NULL, content_hash
- 인덱스: `embedding` HNSW(cosine), `content` GIN(`gin_trgm_ops`), `(experiment_id)`.
- 실험 청크는 Django 콘텐츠 임베딩 조정 작업만 쓴다(`06-ai.md` §1): `##` 절 단위(긴 절 1,200자 분할), `content_hash` = 임베딩 입력의 sha256. **published 실험의 청크만** 유지하고 draft가 되면 삭제한다.
- 실험 청크의 `source_url`·`license`는 NULL(출처 = `experiments.sources`). 두 컬럼은 `experiment_id`가 NULL인 외부 자료·개념 청크용이다.
- 같은 `(content_hash, embed_model)` 행은 재임베딩하지 않는다.

**`SemanticCache` (`ta_semcache`)**: id, experiment_id FK, hint_level, question, question_embedding `vector(1536)`, answer, sources jsonb, embed_model, hit_count, created_at, expires_at(7일)
- 인덱스: `question_embedding` HNSW(cosine), `(experiment_id, hint_level)`.
- 적중 조건: 같은 `experiment_id`·`hint_level`·`embed_model`, `expires_at > now()`, `created_at >= experiments.updated_at`, cosine 유사도 ≥ 0.95. 적중 시 `hit_count` + 1. 만료 행 주기 삭제는 Celery beat 작업.

**`Conversation` (`ta_conversations`, v2)**: id `uuid` PK, user_id FK → `users`, experiment_id FK NULL → `experiments`(단말기 T2에서 실험 밖 질문)
- 대화 1개 = 사용자 1명 + 실험 1개(첫 메시지의 `experiment_id`, 다른 실험으로 이어 쓰면 400 — D43).

**`Message` (`ta_messages`)**: id, conversation_id FK → `ta_conversations`, user_id FK, experiment_id FK NULL, role(`user`/`assistant`), content, hint_level, tokens_in, tokens_out, cache_hit, latency_ms, created_at
- 인덱스: `(conversation_id, created_at)`.
- `user` 행은 질문을 받을 때(토큰 0, `cache_hit=false`), `assistant` 행은 정상 완료 시 `sources`·`done` 전송 직전에 쓴다. 오류·도중 끊김이면 `assistant` 행이 없다.

## 8. 지도교수 (`advisor`)
**`AgentRun` (`agent_runs`)**: id, user_id FK, trigger(`attempt`/`golden_bell`/`schedule`), steps jsonb(도구 호출 순서·결과 요약), status, tokens, created_at

**`Assignment` (`advisor_assignments`)**: id, user_id FK, experiment_id FK, kind(`misconception_lab`/`review`), simulator_config jsonb, misconception_id NULL(`experiments.misconceptions[].id`), misconception text NULL, reason text, status(`assigned`/`done`/`expired`), due_at, agent_run_id FK NULL

**`ReviewSchedule` (`review_schedules`)**: user_id FK, concept_id FK (`UNIQUE(user_id, concept_id)`), next_review_at, interval_days, ease, streak
- 과제·복습 일정은 Django `advisor` Celery 작업이 기록한다(API는 조회 및 과제 완료 처리만). `simulator_config`는 `experiment_types.config_schema`로 검증한 전체 설정. 같은 `(user_id, experiment_id, misconception_id)`에 `assigned` 과제가 있으면 새로 만들지 않는다.
- `done` 시각은 `updated_at`. `expired`는 Celery beat 일일 작업이 `due_at`이 지난 `assigned`를 변경한다.
- `review_schedules` 갱신(SM-2)은 일일 실행 상한·AI 예산과 무관하게 풀이마다 수행한다(LLM 없음). 같은 `attempt_id`는 한 번만(Redis `advisor:reviewed:{attempt_id}`). 상한·예산·중복은 오답 분석·과제 배정에만 적용한다(D45).
- `cache_toggle` 실험에는 과제를 만들지 않는다.

## 9. 골든벨 (`goldenbell`)
- **`GbEvent` (`gb_events`)**: id, title, scheduled_at, status(`scheduled`/`live`/`ended`), settings jsonb(`{"time_limit_sec": n}`), finalized_at timestamptz NULL(최종 순위 확정 시각)
  - 부분 UNIQUE 인덱스 `WHERE status = 'live'` → 동시에 `live` 회차는 1개(위반 시 409 `another_live`).
- **`GbQuestion` (`gb_questions`)**: event_id FK, seq, question_id FK (`UNIQUE(event_id, seq)`)
- **`GbParticipant` (`gb_participants`)**: id, event_id FK, user_id FK NULL, guest_id uuid NULL, guest_nickname NULL, final_score, total_latency_ms, final_rank, eliminated_at_seq — `CHECK((user_id IS NOT NULL) <> (guest_id IS NOT NULL))`
  - 부분 UNIQUE: `(event_id, user_id) WHERE user_id IS NOT NULL`, `(event_id, guest_id) WHERE guest_id IS NOT NULL` → `join` 멱등.
- **`GbAnswer` (`gb_answers`)**: participant_id FK, seq (`UNIQUE(participant_id, seq)`), answer_id uuid, answer jsonb, is_correct, latency_ms, received_at — 진행 중엔 Redis, Celery 작업이 일괄 저장(`ON CONFLICT DO NOTHING` → 재처리 멱등).
  - `answer` = 선택지 인덱스(0부터, `ox`는 `["O","X"]`), `latency_ms = max(0, 수신 − 출제)`(둘 다 Redis `TIME`).
- `gb_participants`의 최종 집계(`final_score`, `total_latency_ms`, `final_rank`, `eliminated_at_seq`)는 종료 시 Celery가 `gb_events.finalized_at`과 한 트랜잭션으로 저장한다 → `status = ended` ∧ `finalized_at IS NOT NULL`이면 `/results` 열림(관전자도 0점 참가자로 포함).

## 10. 라운지 (`lounge` · F1303)
- **`Post` (`posts`)**: id, user_id FK, category(`question`/`free`/`conference`), title, body, simulator_state jsonb NULL(v2: "이 실험 질문하기" 시 첨부), accepted_comment_id FK NULL → `comments`(v2: 질문 글 답변 채택), view_count, like_count, comment_count, deleted_at NULL
- **`PostTag` (`post_tags`)**: id, post_id FK, concept_id FK NULL, experiment_id FK NULL — `CHECK(concept_id IS NOT NULL OR experiment_id IS NOT NULL)`
- **`Comment` (`comments`)**: id, post_id FK, user_id FK, parent_id FK NULL(대댓글), body, deleted_at NULL
- **`PostLike` (`post_likes`)**: post_id FK, user_id FK (`UNIQUE(post_id, user_id)`)

## 11. 학회장 (`conference` · F1303)
- **`Submission` (`conference_submissions`)**: id, user_id FK, title, abstract, type_key FK → `experiment_types`, config jsonb(타입 스키마로 검증), status(`draft`/`reviewing`/`accepted`/`rejected`), review_note, post_id FK NULL → `posts`(채택 시 라운지 토론 글 1:1 자동 생성), like_count
- **`SubmissionLike` (`submission_likes`, v2)**: submission_id FK → `conference_submissions`, user_id FK → `users` (`UNIQUE(submission_id, user_id)`)

## Redis 키
- 서버 여러 대가 같이 세는 값(접속자 수·골든벨 통계)은 **서버별 키 + 짧은 TTL**로 둔다 (D34). 서버가 죽으면 그 서버 몫이 TTL로 사라져 숫자가 틀어지지 않는다.
- `{instance}` = Django ASGI(Daphne) 서버 인스턴스 ID (프로세스 시작 시 생성: `asgi-<랜덤 12 hex>`).
- v2에서는 Redis가 Django Channels 채널 레이어(`asgi:*`)와 Celery 브로커/결과 키도 함께 사용한다.

| 키 | 자료구조 | TTL | 용도 |
|---|---|---|---|
| `auth:refresh:{sid}` | Hash | 14일 (회전마다 연장) | *(v1 규칙 참고, v2 simplejwt/dj-rest-auth 세부 세션 키는 F-AUTH에서 확정)* |
| `auth:sessions:{user_id}` | Set | 14일 | 사용자의 활성 refresh 세션 목록 → 비밀번호 재설정·탈퇴 시 폐기 *(F-AUTH 확정)* |
| `auth:verify:{sha256(token)}` | String | 24시간, 1회용 | 이메일 인증 토큰 *(allauth 또는 Redis 1회용 키, F-AUTH 확정)* |
| `auth:reset:{sha256(token)}` | String | 30분, 1회용 | 비밀번호 재설정 토큰 *(F-AUTH 확정)* |
| `auth:oauth:{state}` | String | 10분, 1회용 | Google OAuth `state` *(allauth 세션/Redis, F-AUTH 확정)* |
| `auth:fail:{email}` | Counter | 15분 | 로그인 실패 5회 → 잠금 (없는 이메일에도 동일) |
| `guest:{token}` | Hash | 3시간 | 게스트 세션 (`guest_id`, `nickname`, `created_at`) |
| `rl:{scope}:{id}` | Counter | 1분 | 요청 수 제한(고정 창). `id` = 클라이언트 IP 또는 이메일 SHA-256 앞 32자 또는 `user_id`. scope: `login`, `signup`, `verify_resend`·`verify_resend_email`, `password_forgot`·`password_forgot_email`, `password_reset`, `guest`, `google_start`, `google_callback`, `ai_chat`(`AI_USER_RPM`, `ai-proxy`), `quiz_anon`(D37) |
| `ai:budget:{date}` | Counter | 2일 | 일일 AI 예산(`ai-proxy` 관리, D47). `date` = 서비스 날짜(KST, `YYYYMMDD`). 조교(채팅 입력+출력+질문 임베딩) + 도서관 검색 질문 임베딩 + 지도교수 LLM 토큰 합계. 예약(INCRBY) → 실제 값 보정, 실패 시 환불. 값 ≥ `AI_DAILY_BUDGET_TOKENS`이면 거부 (`06-ai.md` §4) |
| `ai:usage:{user}:{date}` | Counter | 2일 | 사용자별 AI 질문 수(Django `assistant` 관리, KST 날짜). 질문 시 +1(캐시 적중 포함), 한도 초과 시 되돌리고 거부, LLM 장애·예산 초과 시 −1. `/me/ai-usage`의 `used_today` |
| `cache:*` | String | 서비스별 | Django 공개 GET 응답 캐시 (관제실 캐시 끄기 대상 8개) |
| `gb:{id}:state` | Hash | 이벤트 종료 후 1일 | `phase`(`waiting`/`question`/`reveal`/`ended`, `closed`는 계산), `seq`, `question_count`, `time_limit_ms`, `opened_ts`·`deadline_ts`(epoch ms, **Redis `TIME`**), `choice_count`, `starts_at`, `question`, `reveal`. `next`·`reveal`·`end`는 Lua CAS로만 변경 |
| `gb:{id}:answer_key` | Hash | 〃 | seq → 정답 인덱스 (`start`가 생성, 채점용, 플레이어 비노출) |
| `gb:{id}:alive` | Set | 〃 | 생존 참가자 (`waiting`에 join한 참가자로 시작, 정답 공개 시 탈락자 제거) |
| `gb:{id}:answered:{seq}` | Hash | 〃 | 답안 제출자 → `answer_id`. `HSETNX` 0이면 중복(같은 `answer_id`면 `ack` 재전송, 다르면 거부) |
| `gb:{id}:correct:{seq}` | Set | 〃 | 정답자 (채점 작업이 추가) |
| `gb:{id}:dist:{seq}` | Hash | 〃 | 선택지 인덱스(`0 ≤ i < choice_count`) → 인원 (실시간 선택 비율) |
| `gb:{id}:board` | Sorted Set | 〃 | 실시간 순위. 점수 `z = 맞힌 개수 × 10⁷ − 누적 응답 ms`(맞힌 답만). 모든 참가자 join 시 0 등록(`ZADD NX`). 순위 = `1 + ZCOUNT (z +inf`. 역산: `final_score = (z + 10⁷ − 1) // 10⁷`, `total_latency_ms = final_score × 10⁷ − z` |
| `gb:{id}:answers` | Stream/큐 | 〃 | 답안 채점 큐 (v2: Celery 작업 또는 Streams 소비자 — `04-api.md` §4) |
| `gb:{id}:broadcast` | Pub/Sub 채널 / Channels 그룹 | — | 서버 간 신호 `{"kind": "state"\|"question"\|"reveal"\|"ended", "seq": n}`만 전달. 수신 서버가 Redis에서 최신 값을 읽어 전송 |
| `gb:ticket:{ticket}` | String | 30초, 1회용 | `ws_ticket` → JSON `{event_id, participant_id(호스트 null), role(player/host)}`. `GETDEL` 소비 |
| `gb:{id}:graded:{seq}` | Set | 이벤트 종료 후 1일 | 채점 완료 참가자(Redis 채점). `SADD` 1일 때만 점수 반영 → 재처리 멱등. 채점 대기 = `HLEN answered:{seq}` − `SCARD graded:{seq}` − `SCARD failed:{seq}` |
| `gb:{id}:failed:{seq}` | Set | 〃 | 채점 실패(DLQ) 참가자. 채점 대기에서 제외해 `reveal` 교착 방지. `host_stats.lost` = 공개한 문제들의 합 |
| `gb:{id}:eliminated` | Hash | 〃 | 참가자 → 탈락한 seq (정답 공개 시 기록) |
| `gb:{id}:nick` | Hash | 〃 | 참가자 → 닉네임 (`join` 시 저장, `board` 표시용) |
| `gb:{id}:stats:{instance}` | Hash | 10초 (1초마다 갱신) | 서버별 `{online, answers_per_sec, p95_ms}`. 합산: `online`·`answers_per_sec` = 합, `p95_ms` = 최댓값 → `host_stats`·관제실 |
| `gb:{id}:instances` | Sorted Set | 이벤트 종료 후 1일 | 해당 회차 ASGI 서버 목록, 점수 = 마지막 갱신 Redis `TIME` ms. 최근 10초 이내 서버만 합산(`KEYS`·`SCAN` 금지) |
| `gb:active` | Set | — | 진행·정리 중인 회차 ID (`start` 추가, 확정 저장·TTL 설정 후 제거) |
| *(종료 정리)* | — | — | 확정 뒤 TTL 1일: `gb:{id}:` + `state`·`answer_key`·`alive`·`board`·`answers`·`eliminated`·`nick`·`instances` 및 seq별 `answered`·`correct`·`dist`·`graded`·`failed`. `dlq:gb:{id}:answers`는 TTL 7일 |
| `rl:gb_join:u:{user_id}`, `rl:gb_join:g:{guest_id}`, `rl:library_search:{ip}` | Counter | 1분 | 골든벨 join 주체당 30회(IP 아님), 도서관 검색 IP당 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`(기본 30) |
| `advisor:runs:{user}:{date}` | Counter | 2일 | 사용자별 하루 지도교수 과제 단계 실행 수(`ADVISOR_USER_DAILY_RUNS`, 기본 20, KST). 복습 갱신은 미포함 |
| `advisor:reviewed:{attempt_id}` | String | 2일 | 해당 풀이의 복습 간격 반영 완료 표시 → 재시도에도 1회만 실행 |
| `control:cache_off` | String | `duration_sec`(10~120초) | 존재하면 공개 GET 8개 응답 캐시 우회(`CONTROL_ROOM_DEMO=1`일 때만). TTL 만료 시 자동 복구 |
| `content:sync:last` | Hash | — | 마지막 콘텐츠 동기화 결과 → A3. 9필드 고정(`message_id`, `status`, `finished_at`, `only`, `force`, `requested_by`, `total_changes`, `warnings`, `errors`, 모두 문자열) |
| `presence:inst:{instance}` | Hash | 10초 (1초마다 갱신) | 서버별 `{building_slug: 인원, _total: 캠퍼스 전체 연결 수}`. 인원 0인 건물은 제외 |
| `presence:instances` | Sorted Set | — | ASGI 서버 목록, 점수 = 마지막 갱신 시각(Redis `TIME` ms). 최근 10초 이내만 합산, 정상 종료 시 즉시 삭제 |
| `views:post:{id}` | Counter | — | 라운지 게시글 조회수 (Celery beat 주기 반영) |
