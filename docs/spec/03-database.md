# 03. DB 스키마 (v2)

> 관계도(ERD)는 [`03-database-erd.md`](03-database-erd.md). v1 원본은 [`docs/v1/spec/03-database.md`](../v1/spec/03-database.md)에 보관되어 있다.

## 원칙 (D53)
- **논리/물리 테이블 이름**: 본문과 ERD의 테이블 이름(`users`, `buildings` 등)은 **논리 이름**이다. 물리 테이블 이름은 Django 기본 `<app>_<model>`(예: `accounts_user`)을 따른다.
- **PK**: 모든 테이블은 `BIGINT` 대리 키(`BigAutoField`)를 둔다. **복합 PK는 쓰지 않는다**(Django `CompositePrimaryKey`의 FK 대상 불가·admin/DRF 제약). 조합 유일성은 `UniqueConstraint`로 건다.
  - 예외 3건: `ta_conversations.id`는 `uuid`(SSE `meta` 외부 노출 식별자), `interest_profiles.user_id`는 `OneToOneField(primary_key=True)`, `experiment_types.key`는 문자열 자연 키 PK(JSON Schema 파일명과 1:1, `type_key` FK 대상).
- 콘텐츠(연구동·실험·개념)는 `slug`를 병행하며, fixture는 자연 키(`slug`)로 참조한다.
- 모든 모델 `created_at`, `updated_at` (`timestamptz`, UTC — `apps.common.models.TimeStampedModel` 상속).
- **서비스 날짜 = KST** (D34·D50): "오늘"·일일 한도처럼 날짜로 끊는 값은 한국 시간 기준 날짜를 쓴다(`apps.common.time.service_date()`). DB 저장 시각은 그대로 UTC(`TIME_ZONE = "UTC"`).
- 확장 데이터(실험 설정)는 `JSONField`(`JSONB`), 형식은 `experiment_types.config_schema`로 앱에서 검증한다.
- PostgreSQL 16 = 오래 남는 기록 / Redis = 빠르게 변하고 사라지는 상태·Channels·Celery 브로커.
- **마이그레이션(v2)**: 앱별 Django migrations (`backend/apps/<앱>/migrations/`). 🔒 공용 영역이므로 F-BASE 및 최재호(A)의 작업 지시서로만 생성·변경한다 (`AGENTS.md` §3).
- 확장: `vector`(`pgvector`), `pg_trgm` — 초기 마이그레이션에서 생성.
- **실데이터 fixture (NF1303)**: `backend/fixtures/` (`concepts.json`, `concept_links.json`, `videos.json`, `questions.json`, `community.json`) → `python manage.py loaddata`로 적재(`dumpdata --natural-foreign --natural-primary`).

## Django 앱·모델 대응표 (v2, 13앱 — D50·D53)
| 앱 (`backend/apps/`) | Django 모델 | 주요 테이블 | 담당 | 비고 |
|---|---|---|---|---|
| `common` | *(추상 모델 `TimeStampedModel` 등)* | — | 🔒 A | 공용 예외·페이지네이션·`service_date()`·캐시·권한 |
| `accounts` | `User`, **`SocialAccount`** | `users`, `accounts_socialaccount` | A | `AbstractUser` 확장(`username` 없음, `email` 로그인, `deleted_at`). Google 계정은 자체 `accounts.SocialAccount` (D58) |
| `campus` | `Building` | `buildings` | B | `kind = lab/facility`, `status = open/construction/planned` *(WS `consumers.py`는 A)* |
| `labs` | `ExperimentType`, `Experiment`, `Concept`, `ConceptPrerequisite`, `ExperimentConcept`, **`ConceptSource`**, **`Video`** | `experiment_types`, `experiments`, `concepts`, `concept_prerequisites`, `experiment_concepts`, `concept_sources`, `videos` | B | `Concept`에 `origin`·`building_id NULL`, `ConceptSource` = 출처·라이선스, `Video` = YouTube |
| `quizzes` | `Question`, `QuestionConcept`, `QuizAttempt`, `ExperimentProgress` | `questions`, `question_concepts`, `quiz_attempts`, `experiment_progress` | B | `best_score`·`attempts`는 서버 계산 |
| `recommendations` | **`InterestProfile`**, **`ItemSimilarity`**, **`RecommendationLog`** | `interest_profiles`, `item_similarities`, `recommendation_logs` | B | F1301. T7 관심사 문답 + Celery beat 1시간마다 유사도 갱신 |
| `assistant` | **`Conversation`**, `Message`, `RagChunk`, `SemanticCache` | `ta_conversations`, `ta_messages`, `rag_chunks`, `ta_semcache` | A | 벡터 모델은 `0002_vectors` 별도 마이그레이션. 콘텐츠 동기화·임베딩 명령/작업 포함(D53) |
| `advisor` | `AgentRun`, `Assignment`, `ReviewSchedule` | `agent_runs`, `advisor_assignments`, `review_schedules` | A | Celery 비동기 실행 + SM-2 간격 반복 |
| `goldenbell` | `GbEvent`, `GbQuestion`, `GbParticipant`, `GbAnswer` | `gb_events`, `gb_questions`, `gb_participants`, `gb_answers` | A | 진행 중엔 Redis 즉시 채점(D51), 종료 후 Celery 확정 저장 |
| `lounge` | `Post`, `Comment`, `PostLike`, `PostTag` | `posts`, `comments`, `post_likes`, `post_tags` | A | F1303. 대댓글(`parent_id`), 질문 답변 채택(`accepted_comment_id`) |
| `conference` | `Submission`, **`SubmissionLike`**, **`Follow`** | `conference_submissions`, `submission_likes`, `follows` | B | F1303. 학회장 공유·좋아요 + 연구원 프로필·팔로우(D53) |
| `library` | *(자체 모델 없음)* | — | A | `labs.Experiment`·`labs.Concept`·`labs.Video`·`assistant.RagChunk` 조회 |
| `control_room` | *(자체 모델 없음)* | — | A | Redis 지표·캐시 스위치·Prometheus 조회 (`gb_events` `status=live` 1행 읽기 포함) |

> **굵은 글씨** = v2에서 새로 추가하는 모델.

## 도메인 지도
```text
[사용자]   accounts.User ─< accounts.SocialAccount
[캠퍼스]   Building ─< Experiment >─ ExperimentType
[개념]     Concept ─< ConceptPrerequisite, ExperimentConcept, ConceptSource, Video
[퀴즈]     Question ─< QuestionConcept
[기록]     ExperimentProgress, QuizAttempt
[추천]     InterestProfile, ItemSimilarity, RecommendationLog
[AI]       RagChunk, SemanticCache, Conversation ─< Message, AgentRun
[지도교수] Assignment, ReviewSchedule
[골든벨]   GbEvent ─< GbQuestion, GbParticipant ─< GbAnswer
[라운지]   Post ─< Comment, PostLike, PostTag
[학회·팔로우] Submission ─< SubmissionLike, Follow
```

## 1. 사용자·인증 (`accounts`)
**`User` (`users`)** — Django `AbstractUser` 확장 (`username = None`, `USERNAME_FIELD = "email"`, `REQUIRED_FIELDS = ["nickname"]`)

| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | bigint PK | |
| email | varchar UNIQUE NULL | 로그인 아이디(대소문자 무시 유일 `Lower(email)`, 소프트 삭제 시 NULL로 해제) |
| password | varchar | Django 비밀번호 해시(Argon2id 기본, 소셜 전용·탈퇴 계정은 unusable password) |
| email_verified_at | timestamptz NULL | NULL = 미인증(로그인·학습 기록·커뮤니티 가능, AI 사용 불가 — D32) |
| nickname | varchar(12) UNIQUE | NFKC·앞뒤 공백 제거 후 **2~12자** 한글·영문·숫자·`_`, **대소문자 무시 유일(`Lower(nickname)`)**, 제어·서식 문자(Unicode `Cc`·`Cf`) 거부(D55). 프로필 경로(`/researchers/{nickname}`)에 사용. **탈퇴 후에도 사칭 방지로 계속 예약**한다 |
| role | varchar | `user` / `admin`. `is_staff`는 `role`을 따르며(DB `CheckConstraint`), 슈퍼유저는 `role=admin`이다. API 권한 판정은 `role`만 쓴다 |
| last_login | timestamptz NULL | Django `AbstractUser` 기본 필드 |
| is_active | bool | 비활성/소프트 삭제 제어 |
| deleted_at | timestamptz NULL | 소프트 삭제 시각 (D58 `0002` 마이그레이션 추가) |

**`SocialAccount` (`accounts_socialaccount`, D58)** — 자체 OAuth 연결 테이블

| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | bigint PK | |
| provider | varchar(32) | `"google"` |
| uid | varchar(255) | 공급자 고유 식별자(Google `sub`). `UniqueConstraint(provider, uid)` |
| user_id | bigint FK | `users` (`ON DELETE CASCADE`) |
| email | varchar NULL | 공급자 이메일 스냅샷 |
| created_at | timestamptz | 연결 시각 |

- **Google 계정 정책 (D55 · D58)**: `django-allauth` 없이 자체 `accounts.SocialAccount`와 PKCE 서버 교환으로 처리하며 **자동 연결하지 않는다**:
  - Google 응답의 `email_verified=false`이면 계정 선점 방지를 위해 **로그인·가입 모두 `403 FORBIDDEN`으로 거부**한다(계정·`SocialAccount` 미생성).
  - 연결된 `SocialAccount`가 있으면 해당 활성 계정으로 로그인(`200`, 정지 계정 `is_active=False`는 링크를 유지한 채 `403 FORBIDDEN`).
  - 같은 이메일의 활성 로컬 계정이 이미 있으면 연결하지 않고 **409 `EMAIL_TAKEN`** 반환.
  - 둘 다 없으면 새 계정 생성(`201`, unusable password, `email_verified_at` 즉시 설정).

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
- **콘텐츠 동기화(v2, D53·D59)**: `assistant` 앱 관리 명령(`python manage.py sync_content`) + Celery 작업(`assistant.sync_and_embed_content`). 전체를 파싱·검증해 오류가 하나라도 있으면 DB를 바꾸지 않고, 통과하면 한 트랜잭션에서 자연 키(slug, `experiment_types.key`, `questions (experiment_id, key)`)로 갱신해 행 id를 유지한다(`source=content` 퀴즈만 생성·삭제, `ai_generated`는 건드리지 않음). 풀이 기록(`quiz_attempts`)이 있는 퀴즈를 파일에서 지우면 동기화 실패(전체 롤백), 기록이 없으면 삭제(D40; `gb_questions`는 스냅샷이므로 동기화에 영향 없음 — D59).

## 3. 개념 그래프·실데이터 출처 (`labs` — D53·D57)
- **`Concept` (`concepts`)**: id PK, slug UNIQUE, name, summary text (`DEFAULT ''`), building_id FK **NULL**(4개 연구동에 속하지 않는 일반 CS 개념 허용), **`origin`**(`content` | `collected`, DEFAULT `'content'`)
- **`ConceptPrerequisite` (`concept_prerequisites`)**: id PK, concept_id FK, prerequisite_id FK — `UniqueConstraint(concept_id, prerequisite_id)`
- **`ExperimentConcept` (`experiment_concepts`)**: id PK, experiment_id FK, concept_id FK — `UniqueConstraint(experiment_id, concept_id)`
- **`ConceptSource` (`concept_sources`, v2)**: id PK, concept_id FK → `concepts`, source_url varchar, license varchar(예: `CC BY-SA 4.0`), fetched_at timestamptz — NF1303 500개 이상 실데이터 출처·라이선스 저장
- **`Video` (`videos`, v2)**: id PK, concept_id FK → `concepts`, youtube_id varchar, title varchar, channel varchar, published_at timestamptz NULL, fetched_at timestamptz — YouTube Data API v3 수집 결과(실험 연계 개념 약 60~100개당 1개 필수, 나머지 선택 — D57. 메타데이터만 저장하고 재생은 Vue 임베드)
- **두 원천 충돌 방지 규칙 (D53)**:
  - 실험 연계 개념(`origin=content`): `content/<building_slug>/_concepts.yaml`에서 `assistant` 앱 `sync_content`가 관리한다.
  - 수집 개념(`origin=collected`): F-DATA 명령(`collect_concepts`)과 `backend/fixtures/` (`concepts.json`, `concept_links.json`, `videos.json`)만 쓴다.
  - 콘텐츠 동기화는 **`origin=content` 개념만 생성·삭제**한다(`collected` 개념은 삭제하지 않는다). 같은 `slug`가 양쪽에 있으면 행은 하나로 두고 `origin=content`가 우선한다(이름·선행 관계 갱신).
  - fixture는 PK 대신 **자연 키(`slug`)**로 참조한다(`Concept.natural_key()` · `ConceptManager.get_by_natural_key`, `dumpdata --natural-foreign --natural-primary`).
- 동기화 안전 규칙: slug 전역 고유, 선행 순환 금지. `origin=content` 중 파일에서 빠진 개념은 참조가 없으면 삭제하고, 사용자 기록(`review_schedules`·`post_tags`)이나 `draft` 실험이 참조하면 행을 남기고 경고한다.

## 4. 퀴즈 (`quizzes`)
**`Question` (`questions`)**: id PK, experiment_id FK, key, kind(`predict`/`choice`/`ox`), body, choices jsonb, answer jsonb, hints jsonb(3단계), explanation, misconception NULL, source(`content`/`ai_generated`), verified bool, golden_bell_ok bool
- `key`: 콘텐츠 퀴즈의 `id` (예: `q1`). `UniqueConstraint(experiment_id, key)` → 콘텐츠를 다시 동기화해도 같은 행을 갱신하므로 `quiz_attempts` 기록이 유지된다. AI 생성 문제는 `ai-<uuid>`.
- `answer`: `predict`·`choice` = 선택지 문자열, `ox` = `true`/`false`.
- `misconception`: 틀리면 드러나는 오개념 id (`experiments.misconceptions[].id`).
- `verified`: 콘텐츠 퀴즈는 실험이 `published`면 true, `draft`면 false.
- **퀴즈 fixture 규칙(N-4)**: `questions.json` fixture는 `source=ai_generated`(key `ai-<uuid>`, 사람 검수 후 `verified=true`, `golden_bell_ok`)만 담는다. 실험 예측 퀴즈(`source=content`)는 `content/**/*.md` 머리말로만 추가한다.

**`QuestionConcept` (`question_concepts`)**: id PK, question_id FK, concept_id FK — `UniqueConstraint(question_id, concept_id)`. 콘텐츠 퀴즈는 머리말 `concepts`(선택, 실험 `concepts`의 부분집합), 없으면 실험 `concepts` 전부.

## 5. 학습 기록 (`quizzes`)
**`ExperimentProgress` (`experiment_progress`)**: id PK, user_id FK, experiment_id FK (`UniqueConstraint(user_id, experiment_id)`), status(`not_started`/`in_progress`/`completed`), best_score NULL, attempts, last_state jsonb(이어하기), last_visited_at
- `best_score`: 0~100 정수. `round(100 × 맞힌 적 있는 서로 다른 퀴즈 수 ÷ 그 실험의 퀴즈 수)`. 분자는 `quiz_attempts.context = experiment` 풀이만 센다. 퀴즈가 0개인 실험이거나 풀이 기록이 없으면 NULL (D36).
- `attempts`: 그 실험의 퀴즈 제출 횟수(`quiz_attempts.context = experiment`). 두 값 모두 서버가 계산한다.
- 상태는 뒤로 가지 않는다. `completed` 다음에 `in_progress`가 와도 `completed`를 유지한다. 행이 없으면 `not_started`로 본다.

**`QuizAttempt` (`quiz_attempts`)**: id PK, user_id FK, question_id FK, context(`experiment`/`review`/`advisor`), answer jsonb, is_correct, hint_level(0~3), elapsed_ms NULL, created_at
- `hint_level`은 클라이언트가 보낸 값(답하기 전에 본 최대 힌트 단계, D37). `elapsed_ms`는 미전송 시 NULL.
- 인덱스: `(user_id, created_at DESC)`, `(question_id, is_correct)`.
- 커지면 월별 파티셔닝 (ADR-12, 후순위).

## 6. 추천·관심사 (`recommendations`, v2 · F1301 · D53)
**`InterestProfile` (`interest_profiles`)**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| user_id | bigint PK, OneToOne FK → `users` | T7 관심사 문답 결과 (OneToOne PK 예외 — D53) |
| preferred_buildings | jsonb | 관심 연구동 slug 배열 (예: `["os", "network"]`) |
| goal | varchar | 학습 목표 (`interview` / `fundamentals` / `project`) |
| level | varchar | 자가 진단 수준 (`beginner` / `intermediate` / `advanced`) |
| weights | jsonb | 추천 초기 가중치 보정값(예: `{"building_boost": {"os": 1.2}, "signal_override": {...}}`) |

**`ItemSimilarity` (`item_similarities`)**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | bigint PK | |
| source_experiment_id | bigint FK → `experiments` | 기준 실험 |
| target_experiment_id | bigint FK → `experiments` | 추천 후보 실험 |
| score | float | 아이템 기반 코사인 유사도 (0~1) |
| computed_at | timestamptz | 마지막 계산 시각 |
- `UniqueConstraint(source_experiment_id, target_experiment_id)`, 인덱스 `(source_experiment_id, score DESC)`.
- Celery beat가 1시간마다 재계산하며, 기준 실험당 **상위 K개(기본 20개)**만 저장한다.

**`RecommendationLog` (`recommendation_logs`)**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | bigint PK | |
| user_id | bigint FK NULL → `users` | 비로그인 콜드 스타트 추천은 NULL |
| experiment_id | bigint FK → `experiments` | 추천된 실험 |
| context | varchar | 노출 위치 (`result` / `home` / `post`) |
| source_experiment_id | bigint FK NULL → `experiments` | `context=result`일 때 직전 실험 |
| rank | smallint | 추천 목록 내 노출 순위 (1부터, CTR 분석용) |
| score | float | 4신호 가중합 최종 점수 |
| reason | text | 사용자에게 표시한 추천 이유 문구 |
| signals | jsonb | 신호별 점수 스냅샷 (`prereq`, `misconception`, `cf`, `follow`) |
| clicked_at | timestamptz NULL | 클릭 시 기록 (`POST /recommendations/{log_id}/clicks`) |
- 인덱스: `(user_id, created_at DESC)`, `(context, created_at DESC)`.

## 7. AI (`assistant`)
> **벡터 모델(`RagChunk`, `SemanticCache`)은 `assistant`의 별도 마이그레이션(`0002_vectors`)으로 생성한다(D33)** — 임베딩 차원 결정이 F-BASE를 막지 않도록 한다. 기본 차원은 1536이며 GMS 임베딩 모델 확정 후 재확인한다(미결 2). pgvector HNSW는 `vector` 2,000차원 상한이므로 더 큰 모델은 `dimensions` 파라미터로 축소하거나 `halfvec`로 전환한다.

**`RagChunk` (`rag_chunks`)**: id PK, experiment_id FK NULL(개념 summary 청크), heading, content, embedding `vector(1536)`, embed_model(목업은 `mock`), source_url NULL, license NULL, content_hash
- 인덱스: `embedding` HNSW(cosine), `content` GIN(`gin_trgm_ops`), `(experiment_id)`.
- 행은 갱신하지 않고 지우고 새로 넣는다. 같은 `(content_hash, embed_model)` 행은 재임베딩하지 않는다.
- 실험 청크(`experiment_id NOT NULL`): **published 실험 청크만** 유지(draft 전환 시 삭제), `source_url`·`license`는 NULL(출처 = `experiments.sources`).
- 개념 summary 청크(`experiment_id NULL`): `collected` 개념 summary 1개 = 청크 1개, **도서관 하이브리드 검색에서만** 사용(조교 RAG는 실험 청크만 — D57).

**`SemanticCache` (`ta_semcache`)**: id PK, experiment_id FK, hint_level, question(공백 정리한 질문 원문), question_embedding `vector(1536)`, answer, sources jsonb(`[{experiment_slug, heading}]`), embed_model, hit_count, created_at, expires_at(7일)
- 인덱스: `question_embedding` HNSW(cosine), `(experiment_id, hint_level)`.
- 적중 조건: 같은 `experiment_id`·`hint_level`·`embed_model`, `expires_at > now()`, `created_at >= experiments.updated_at`, cosine 유사도 ≥ 0.95, 같은 질문(비교 규칙은 `06-ai.md` §4). 적중 시 `hit_count` + 1. 만료 행 주기 삭제는 Celery beat 작업.

**`Conversation` (`ta_conversations`, v2)**: id `uuid` PK(외부 노출 식별자 예외 — D53), user_id FK → `users`, experiment_id FK NULL → `experiments`(단말기 T2 실험 밖 질문)
- 인덱스: `(user_id, created_at DESC)`. 대화 1개 = 사용자 1명 + 실험 1개(다른 실험으로 이어 쓰면 400 — D43).

**`Message` (`ta_messages`)**: id PK, conversation_id FK → `ta_conversations`, user_id FK, experiment_id FK NULL, role(`user`/`assistant`), content, hint_level, tokens_in, tokens_out, cache_hit, latency_ms, created_at
- 인덱스: `(conversation_id, created_at)`.
- `user` 행은 질문을 받을 때(토큰 0, `cache_hit=false`), `assistant` 행은 정상 완료 시 `sources`·`done` 전송 직전에 쓴다. 오류·도중 끊김이면 `assistant` 행이 없다.

## 8. 지도교수 (`advisor`)
**`AgentRun` (`agent_runs`)**: id PK, user_id FK, trigger(`attempt`/`golden_bell`/`schedule`), steps jsonb(도구 호출 순서·결과 요약), status, tokens, created_at

**`Assignment` (`advisor_assignments`)**: id PK, user_id FK, experiment_id FK, kind(`misconception_lab`/`review`), simulator_config jsonb, misconception_id NULL(`experiments.misconceptions[].id`), misconception text NULL, reason text, status(`assigned`/`done`/`expired`), due_at, agent_run_id FK NULL

**`ReviewSchedule` (`review_schedules`)**: id PK, user_id FK, concept_id FK (`UniqueConstraint(user_id, concept_id)`), next_review_at, interval_days, ease, streak
- 과제·복습 일정은 Django `advisor` Celery 작업이 기록한다(API는 조회 및 `PATCH` 완료 처리만). `simulator_config`는 `experiment_types.config_schema`로 검증한 전체 설정. 같은 `(user_id, experiment_id, misconception_id)`에 `assigned` 과제가 있으면 새로 만들지 않는다.
- `done` 시각은 `updated_at`. `expired`는 Celery beat 일일 작업이 `due_at`이 지난 `assigned`를 변경한다.
- `review_schedules` 갱신(SM-2)은 일일 실행 상한·AI 예산과 무관하게 풀이마다 수행한다(LLM 없음). 같은 `attempt_id`는 한 번만(Redis `advisor:reviewed:{attempt_id}`). 상한·예산·중복은 오답 분석·과제 배정에만 적용한다(D45).
- `cache_toggle` 실험에는 과제를 만들지 않는다.

## 9. 골든벨 (`goldenbell` — D51)
- **`GbEvent` (`gb_events`)**: id PK, title, scheduled_at, status(`scheduled`/`live`/`ended`), settings jsonb(`{"time_limit_sec": n}`), finalized_at timestamptz NULL(최종 순위 확정 시각)
  - 부분 UNIQUE 인덱스 `WHERE status = 'live'` → 동시에 `live` 회차는 1개(위반 시 409 `another_live`). `end` 요청은 Lua 성공 직후 **같은 요청 안에서 DB `status = ended`를 저장**해 부분 UNIQUE를 즉시 해제한다.
- **`GbQuestion` (`gb_questions`, D59)**: id PK, event_id FK, seq (`UniqueConstraint(event_id, seq)`), `question_id` bigint NULL 인덱스*(B의 `quizzes.Question` 도입 후 `FK(on_delete=SET_NULL)` 후속 전환)*, 출제 시점 스냅샷(`experiment_slug`, `building_slug`, `kind`, `body`, `choices` jsonb, `answer` 정답 인덱스, `explanation`)
- **`GbParticipant` (`gb_participants`)**: id PK, event_id FK, `user_id` FK NULL(`on_delete=SET_NULL`, 하드 삭제 시 둘 다 NULL 허용 → `"탈퇴한 연구원"` 표시), guest_id uuid NULL, guest_nickname NULL, final_score, total_latency_ms, final_rank, eliminated_at_seq — `CHECK(NOT (user_id IS NOT NULL AND guest_id IS NOT NULL))`
  - 부분 UNIQUE: `(event_id, user_id) WHERE user_id IS NOT NULL`, `(event_id, guest_id) WHERE guest_id IS NOT NULL` → `join` 멱등.
- **`GbAnswer` (`gb_answers`)**: id PK, participant_id FK, seq (`UniqueConstraint(participant_id, seq)`), answer_id uuid, answer jsonb, is_correct, latency_ms, received_at — 진행 중엔 Redis(`gb:{id}:ans:{seq}`)에 즉시 채점과 함께 남기고, 종료 시 Celery `goldenbell.finalize_event`가 일괄 `INSERT ON CONFLICT DO NOTHING`으로 저장한다(D51).
  - `answer` = 선택지 인덱스(0부터, `ox`는 `["O","X"]`), `latency_ms = max(0, 수신 − 출제)`(둘 다 Redis `TIME`).
- `gb_participants`의 최종 집계(`final_score`, `total_latency_ms`, `final_rank`, `eliminated_at_seq`)와 `gb_events.finalized_at = COALESCE(finalized_at, now())`는 `finalize_event`가 한 트랜잭션으로 멱등 저장한다 → `status = ended` ∧ `finalized_at IS NOT NULL`이면 `/results` 열림(관전자도 0점 참가자로 포함, 참가자 0명도 확정). 발행·실행 실패로 미확정이 남으면 Celery Beat `goldenbell.refinalize_stale`(1분마다)가 `status=ended ∧ finalized_at IS NULL ∧ updated_at < now()−1분`인 회차에 `finalize_event`를 재발행하며(관리 명령 `gb_finalize <event_id>` 병행), 확정 재시도는 Beat가 보장한다(D56 보완).

## 10. 라운지 (`lounge` · F1303)
- **`Post` (`posts`)**: id PK, user_id FK, category(`question`/`free`/`conference`), title, body(원문 저장, 프론트 마크다운 렌더 후 DOMPurify 정화), simulator_state jsonb NULL(조교와 같은 검증: `type` 필수, 4KB, `11-experiment-types.md` 형식), accepted_comment_id FK NULL → `comments`(`on_delete=SET_NULL`, 같은 글 댓글만 400 검증, `category=question`만 409 검증), view_count, like_count, comment_count, deleted_at NULL
- **`PostTag` (`post_tags`)**: id PK, post_id FK, concept_id FK NULL, experiment_id FK NULL — `CHECK(concept_id IS NOT NULL OR experiment_id IS NOT NULL)` — **2단계(D63)**: `labs` 모델이 생긴 F-LAB 병합 뒤 추가한다. 1단계 `posts`·`comments`·`post_likes`는 `TimeStampedModel`(D62)이며 제목 100자·카테고리 CHECK·살아 있는 글 부분 인덱스(`category`, `user`)를 둔다.
- **`Comment` (`comments`)**: id PK, post_id FK, user_id FK, parent_id FK NULL(대댓글), body, deleted_at NULL
- **`PostLike` (`post_likes`)**: id PK, post_id FK, user_id FK (`UniqueConstraint(post_id, user_id)`)

## 11. 학회장·팔로우 (`conference` · F1303 · D53)
- **`Submission` (`conference_submissions`)**: id PK, user_id FK, title, abstract, type_key FK → `experiment_types`, config jsonb(타입 스키마로 검증), status(`draft`/`reviewing`/`accepted`/`rejected`), review_note, post_id FK NULL → `posts`(채택 시 라운지 토론 글 1:1 자동 생성), like_count
- **`SubmissionLike` (`submission_likes`, v2)**: id PK, submission_id FK → `conference_submissions`, user_id FK → `users` (`UniqueConstraint(submission_id, user_id)`)
- **`Follow` (`follows`, v2 — D53)**: id PK, follower_id FK → `users`, following_id FK → `users` — `UniqueConstraint(follower_id, following_id)`, `CHECK(follower_id <> following_id)`, 인덱스 `(follower_id, created_at DESC)`, `(following_id, created_at DESC)`

## Redis 키
- 서버 여러 대가 같이 세는 값(접속자 수·골든벨 통계)은 **서버별 키 + 짧은 TTL**로 둔다 (D34). 서버가 죽으면 그 서버 몫이 TTL로 사라져 숫자가 틀어지지 않는다.
- `{instance}` = Django ASGI(Daphne) 서버 인스턴스 ID (프로세스 시작 시 생성: `{hostname}-{pid}-{랜덤 8 hex}`).
- v2에서는 Redis가 Django Channels 채널 레이어(`prefix = "campus_<슬롯>"`)와 Celery 브로커/결과 키도 함께 사용한다.

| 키 | 자료구조 | TTL | 용도 |
|---|---|---|---|
| `auth:refresh:{sid}` | Hash | 14일 (회전마다 연장) | **(D58)** 불투명 refresh 토큰 `{sid}.{secret}` 세션(`user_id`, `secret_hash`(SHA-256), `prev_secret_hash`, `prev_hashes`(최근 이전 해시 3개), `rotated_at`). Lua 원자 회전, 10초 동시 refresh 유예, 유예 밖 재사용 시 전 세션 폐기 |
| `auth:sessions:{user_id}` | Set | 14일 | 사용자의 활성 refresh `sid` 목록 → 비밀번호 재설정·탈퇴·재사용 탐지 시 전부 폐기 |
| `auth:google:state:{state}` | String | 10분, 1회용 | **(D58)** Google OAuth PKCE `code_verifier` (`GETDEL` 1회 소비, `oauth_state` 쿠키와 함께 검증) |
| `auth:fail:{sha256(email)[:32]}` | Counter | 15분 | 로그인 실패 5회 → 15분 423 잠금 (없는 이메일에도 동일, D55) |
| `guest:{token}` | Hash | 3시간 | 게스트 세션 (`guest_id`, `nickname`, `created_at`) |
| `rl:{scope}:{id}` | Counter | 1분 | 요청 수 제한(고정 창, 모두 Django 관리). `id` = 클라이언트 IP, 이메일 SHA-256 앞 32자, 또는 `user_id`. scope: `login`, `signup`, `verify_resend`·`verify_resend_email`, `password_forgot`·`password_forgot_email`, `password_reset`, `guest`, `google_start`, `google_callback`, `ai_chat`(`user_id`, `AI_USER_RPM` — D52), `quiz_anon`(D37), `recommend_anon`(비로그인 추천 IP당 분당 30회 — D62), `community_write`(`user_id`, 분당 10회 — L-9) |
| `ai:budget:{date}` | Counter | 2일 | 일일 AI 예산(`ai-proxy` 쓰기·정산, Django는 **읽기 전용** — D47·D52·D61). `date` = 서비스 날짜(KST, `YYYYMMDD`), Django `rkey()`와 동일한 `REDIS_KEY_PREFIX` 규칙. 조교(채팅 입력+출력+질문 임베딩 `purpose=query`) + 도서관 검색 질문 임베딩 + 지도교수 LLM 토큰 합계(콘텐츠 임베딩 `purpose=content` 제외). Lua 예약(INCRBY) → 실제 값 보정, 실패 시 환불. 값 ≥ `AI_DAILY_BUDGET_TOKENS`이면 거부 (`06-ai.md` §4) |
| `ai:usage:{user}:{date}` | Counter | 2일 | 사용자별 AI 질문 수(Django `assistant` 관리, KST 날짜). 질문 시 +1(캐시 적중 포함), 한도 초과 시 되돌리고 거부, 프록시 `AI_BUDGET_EXCEEDED`·장애 시 −1(D52). `/me/ai-usage`의 `used_today` |
| `cache:{scope}:{hash}` (`cache:*`) | String | `PUBLIC_CACHE_TTL_SEC`(기본 60초) 또는 서비스별 | Django 공개 GET 응답 캐시(`apps.common.cache`, `get_redis()`+`rkey()`, Django 캐시 프레임워크 미사용 — D54·D62, 관제실 캐시 끄기 allow-list **9개**). `scope`는 소문자로 시작(`campus`·`labs`·`library`), `hash` = SHA-256(경로 + 뷰가 허용한 쿼리 파라미터만 정렬). Django `CACHES` 키는 `dj:` 접두사라 겹치지 않음 |
| `gb:{id}:state` | Hash | 이벤트 종료 후 1일 | `phase`(`waiting`/`question`/`reveal`/`ended`, `closed`는 계산), `seq`, `scored_seq`(점수 반영 완료 seq), `question_count`, `time_limit_ms`, `opened_ts`·`deadline_ts`(epoch ms, **Redis `TIME`**), `choice_count`, `starts_at`, `question`, `reveal`. `next`·`reveal`·`end`는 Lua CAS로만 변경 |
| `gb:{id}:answer_key` | Hash | 〃 | seq → 정답 인덱스 (`start`가 생성, 답안 Lua 즉시 채점용, 플레이어 비노출 — D51) |
| `gb:{id}:alive` | Set | 〃 | 생존 참가자 (`waiting`에 join한 참가자로 시작, 정답 공개 Lua에서 탈락자 제거) |
| `gb:{id}:answered:{seq}` | Hash | 〃 | 답안 제출자 → `answer_id`. `HSETNX` 0이면 중복(같은 `answer_id`면 `ack` 재전송, 다르면 거부) |
| `gb:{id}:ans:{seq}` | Hash | 〃 | **(D51)** `participant_id → JSON {answer, is_correct, latency_ms, answer_id, received_at}`. 답안 Lua가 즉시 채점과 함께 기록, `reveal`/`end` Lua 점수 반영 및 `finalize_event` `gb_answers` 일괄 INSERT에 사용 |
| `gb:{id}:correct:{seq}` | Set | 〃 | 정답자 (**답안 Lua가 즉시 추가**, `reveal`/`end` Lua가 `board` 점수 반영·탈락 계산에 사용 — D51·D59) |
| `gb:{id}:dist:{seq}` | Hash | 〃 | 선택지 인덱스(`0 ≤ i < choice_count`) → 인원 (실시간 선택 비율) |
| `gb:{id}:board` | Sorted Set | 〃 | 실시간 순위. 점수 `z = 맞힌 개수 × 10⁷ − 누적 응답 ms`(맞힌 답만, **`reveal`/`end` Lua가 `scored_seq` 가드로 1회 `ZINCRBY` — 공개 전 정답 노출 차단, D51·D59**). 모든 참가자 join 시 0 등록(`ZADD NX`). 순위 = `1 + ZCOUNT (z +inf`. 역산: `final_score = (z + 10⁷ − 1) // 10⁷`, `total_latency_ms = final_score × 10⁷ − z` |
| `gb:ticket:{ticket}` | String | 30초, 1회용 | `ws_ticket` → JSON `{event_id, participant_id(호스트 null), role(player/host)}`. `GETDEL` 소비 |
| `gb:{id}:eliminated` | Hash | 이벤트 종료 후 1일 | 참가자 → 탈락한 seq (정답 공개 Lua가 기록) |
| `gb:{id}:nick` | Hash | 〃 | 참가자 → 닉네임 (`join` 시 저장, `board` 표시용) |
| `gb:{id}:stats:{instance}` | Hash | 10초 (1초마다 갱신) | 서버별 `{online, answers_per_sec, p95_ms}`. 합산: `online`·`answers_per_sec` = 합, `p95_ms` = 최댓값 → `host_stats`·관제실 |
| `gb:{id}:instances` | Sorted Set | 이벤트 종료 후 1일 | 해당 회차 ASGI 서버 목록, 점수 = 마지막 갱신 Redis `TIME` ms. 최근 10초 이내 서버만 합산(`KEYS`·`SCAN` 금지) |
| *(종료 정리)* | — | — | `finalize_event`(실패 시 Beat `refinalize_stale` / 관리 명령 `gb_finalize`) 확정 뒤 TTL 1일: `gb:{id}:` + `state`·`answer_key`·`alive`·`board`·`eliminated`·`nick`·`instances` 및 seq별 `answered`·`ans`·`correct`·`dist` |
| `rl:gb_join:u:{user_id}`, `rl:gb_join:g:{guest_id}`, `rl:library_search:{ip}` | Counter | 1분 | 골든벨 join 주체당 30회(IP 아님), 도서관 검색 IP당 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`(기본 30) |
| `advisor:runs:{user}:{date}` | Counter | 2일 | 사용자별 하루 지도교수 과제 단계 실행 수(`ADVISOR_USER_DAILY_RUNS`, 기본 20, KST). 복습 갱신은 미포함 |
| `advisor:reviewed:{attempt_id}` | String | 2일 | 해당 풀이의 복습 간격 반영 완료 표시 → 재시도에도 1회만 실행 |
| `control:metrics`, `control:metrics_gen` | String / Counter | 5초 / — | **(D64)** 관제실 지표 5초 공유 사본(JSON)과 세대 번호. 캐시 토글이 사본·직전 사본을 지우고 세대를 올리며, 폴링은 계산 전 세대와 같을 때만 Lua로 저장 |
| `control:metrics_stale` | String | 30초 | **(D64)** 관제실 지표 직전 사본(JSON). `control:metrics` 만료 시 잠금을 못 얻은 동시 폴링에 즉시 반환(캐시 토글 시 삭제) |
| `control:metrics_lock` | String | 2초 (`NX PX 2000`) | **(D64)** 관제실 지표 단일 재계산 잠금. 획득자만 재계산하고 완료 시 토큰 비교 Lua로 해제 |
| `metrics:http:{window}`, `metrics:inst:{window}`, `metrics:cache:{window}` | Hash / Set / Hash | 180초 | **(D64)** 10초 창(`window` = epoch초를 10으로 내림) 요청 지표: `n`·`e5xx`·지연 히스토그램 `le:{ms}`, 요청을 처리한 프로세스 id(제외 `/api/` 경로도 `SADD`, `n`은 미증가), 공개 캐시 `hit`·`miss`·`bypass`. 관제실이 최근 완료된 창 6개를 합산 |
| `control:cache_off` | String | `duration_sec`(10~120초) | 존재하면 공개 GET **9개** 응답 캐시 읽기·쓰기 모두 우회(키 작성은 `CONTROL_ROOM_DEMO=1`일 때만 F-CTRL이 허용, 캐시 도구는 키 존재만 확인 — D62). TTL 만료 시 자동 복구 |
| `content:sync:last` | Hash | — | 마지막 콘텐츠 동기화 결과 → A3. 9필드 고정(`message_id`=Celery task id, `status`, `finished_at`, `only`, `force`, `requested_by`, `total_changes`, `warnings`, `errors`, 모두 문자열 — D56) |
| `presence:inst:{instance}` | Hash | 10초 (1초마다 Lua 교체) | 서버별 `{building_slug: 인원, _total: 캠퍼스 전체 연결 수}`. 인원 0인 건물은 제외. 연결 0이 되거나 SIGTERM 드레이닝 완료(연결 종료 또는 제한 시간 만료) 시 삭제(D42·D60) |
| `presence:instances` | Sorted Set | — | ASGI 서버 목록, 점수 = 마지막 갱신 시각(Redis `TIME` ms). 매 틱 Lua가 10초 초과 오래된 항목 정리(`ZREMRANGEBYSCORE`), 최근 10초 이내만 합산(서버 비정상 종료 뒤 다른 서버 집계에서 사라지기까지 최대 약 11초, 이동 반영 약 2초). 연결 0 또는 드레이닝 완료 시 `ZREM` |
| `views:post:{id}`, `views:dirty` | Counter / Set | — | 조회수 증가 시 `INCR views:post:{id}` + `SADD views:dirty {id}`. Celery beat가 `SPOP`으로 꺼내 DB 반영(`KEYS`·`SCAN` 금지) |
| `dlq:{task}` | List | 7일 | **(D56)** 재시도 3회 초과 실패 Celery 작업 기록(인자·오류 요약·시각) |
