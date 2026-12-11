# 03-ERD. 테이블 관계도 (v2)

> [`03-database.md`](03-database.md)(v2, D46~D50 반영) 기준 ERD. 명세가 바뀌면 같은 PR에서 이 그림도 갱신한다.
> 모든 테이블에 `created_at`, `updated_at`(timestamptz, UTC)이 있지만 그림에서는 생략했다. Redis 키는 `03-database.md` 끝의 표를 본다.
> 제출용 README에는 `django-extensions graph_models`로 생성한 ERD 이미지도 함께 넣는다.

## 1. 전체 관계 (핵심 테이블 35개)
```mermaid
erDiagram
    users ||--o{ socialaccount_socialaccount : "allauth"
    users ||--o{ follows : "follower/following"
    users ||--o| interest_profiles : ""
    buildings ||--o{ experiments : ""
    experiment_types ||--o{ experiments : ""
    buildings ||--o{ concepts : ""
    concepts ||--o{ concept_prerequisites : ""
    concepts ||--o{ concept_sources : ""
    concepts ||--o{ videos : ""
    experiments ||--o{ experiment_concepts : ""
    concepts ||--o{ experiment_concepts : ""
    experiments ||--o{ questions : ""
    questions ||--o{ question_concepts : ""
    concepts ||--o{ question_concepts : ""
    users ||--o{ experiment_progress : ""
    experiments ||--o{ experiment_progress : ""
    users ||--o{ quiz_attempts : ""
    questions ||--o{ quiz_attempts : ""
    experiments ||--o{ item_similarities : "source/target"
    users |o--o{ recommendation_logs : ""
    experiments ||--o{ recommendation_logs : ""
    experiments |o--o{ rag_chunks : ""
    experiments ||--o{ ta_semcache : ""
    users ||--o{ ta_conversations : ""
    experiments |o--o{ ta_conversations : ""
    ta_conversations ||--o{ ta_messages : ""
    users ||--o{ ta_messages : ""
    users ||--o{ agent_runs : ""
    users ||--o{ advisor_assignments : ""
    experiments ||--o{ advisor_assignments : ""
    agent_runs |o--o{ advisor_assignments : ""
    users ||--o{ review_schedules : ""
    concepts ||--o{ review_schedules : ""
    gb_events ||--o{ gb_questions : ""
    questions ||--o{ gb_questions : ""
    gb_events ||--o{ gb_participants : ""
    users |o--o{ gb_participants : ""
    gb_participants ||--o{ gb_answers : ""
    users ||--o{ posts : ""
    posts ||--o{ comments : ""
    users ||--o{ comments : ""
    comments |o--o{ comments : ""
    posts ||--o{ post_likes : ""
    users ||--o{ post_likes : ""
    posts ||--o{ post_tags : ""
    concepts |o--o{ post_tags : ""
    experiments |o--o{ post_tags : ""
    users ||--o{ conference_submissions : ""
    experiment_types ||--o{ conference_submissions : ""
    posts |o--o| conference_submissions : ""
    conference_submissions ||--o{ submission_likes : ""
    users ||--o{ submission_likes : ""
```

## 2. 사용자·팔로우·관심사 (`accounts`) + 캠퍼스·개념·출처·영상 (`campus`, `labs`)
```mermaid
erDiagram
    users ||--o{ socialaccount_socialaccount : "Google 로그인 (allauth)"
    users ||--o{ follows : "follower_id"
    users ||--o{ follows : "following_id"
    users ||--o| interest_profiles : "T7 관심사"
    buildings ||--o{ experiments : "연구동의 실험"
    experiment_types ||--o{ experiments : "설정 형식"
    buildings ||--o{ concepts : "소속"
    concepts ||--o{ concept_prerequisites : "concept_id"
    concepts ||--o{ concept_prerequisites : "prerequisite_id"
    concepts ||--o{ concept_sources : "출처·라이선스"
    concepts ||--o{ videos : "강의 영상"
    experiments ||--o{ experiment_concepts : ""
    concepts ||--o{ experiment_concepts : ""

    users {
        bigint id PK
        varchar email "UNIQUE, 로그인 아이디"
        varchar password "Django 해시 (소셜 전용은 unusable)"
        timestamptz email_verified_at "NULL = 미인증 (AI 사용 불가)"
        varchar nickname "UNIQUE, 20자"
        varchar role "researcher | admin"
        timestamptz last_login "NULL"
        bool is_active
        timestamptz deleted_at "NULL = 활성"
    }
    socialaccount_socialaccount {
        bigint id PK
        bigint user_id FK
        varchar provider "google (django-allauth)"
        varchar uid "UNIQUE(provider, uid)"
        jsonb extra_data
    }
    follows {
        bigint id PK
        bigint follower_id FK "UNIQUE(follower_id, following_id)"
        bigint following_id FK
    }
    interest_profiles {
        bigint user_id PK, FK
        jsonb preferred_buildings "관심 연구동 slug 목록"
        varchar goal "interview | fundamentals | project"
        varchar level "beginner | intermediate | advanced"
        jsonb weights "초기 추천 가중치"
    }
    buildings {
        bigint id PK
        varchar slug "UNIQUE"
        varchar kind "lab | facility"
        varchar name
        varchar status "open | construction | planned"
        varchar map_slot
        varchar theme "NULL, lab"
        varchar module_key "NULL, facility"
        varchar color
        int sort_order
    }
    experiment_types {
        varchar key PK "cpu_scheduler, url_journey, db_index, hash_table, cache_toggle, panel"
        varchar name
        jsonb config_schema "원천: docs/openapi/schemas/experiment-types"
        int version
    }
    experiments {
        bigint id PK
        varchar slug "UNIQUE"
        bigint building_id FK
        varchar type_key FK
        varchar title
        jsonb config "기본 설정"
        jsonb misconceptions "id, text, config"
        bool is_flagship
        smallint difficulty "1~3"
        text content "마크다운 본문, NOT NULL DEFAULT ''"
        jsonb sources "title, url, license, DEFAULT '[]'"
        varchar content_path
        varchar content_hash
        varchar status "draft | published"
        int sort_order
    }
    concepts {
        bigint id PK
        varchar slug "UNIQUE"
        varchar name
        text summary "개념 요약 (실데이터 500+)"
        bigint building_id FK
    }
    concept_prerequisites {
        bigint concept_id PK, FK
        bigint prerequisite_id PK, FK
    }
    experiment_concepts {
        bigint experiment_id PK, FK
        bigint concept_id PK, FK
    }
    concept_sources {
        bigint id PK
        bigint concept_id FK
        varchar source_url
        varchar license "예: CC BY-SA 4.0"
        timestamptz fetched_at
    }
    videos {
        bigint id PK
        bigint concept_id FK
        varchar youtube_id
        varchar title
        varchar channel
        timestamptz published_at "NULL"
        timestamptz fetched_at
    }
```

## 3. 퀴즈·학습 기록 (`quizzes`) + 추천 (`recommendations`)
```mermaid
erDiagram
    experiments ||--o{ questions : "퀴즈"
    questions ||--o{ question_concepts : ""
    concepts ||--o{ question_concepts : ""
    users ||--o{ experiment_progress : "진행"
    experiments ||--o{ experiment_progress : ""
    users ||--o{ quiz_attempts : "풀이"
    questions ||--o{ quiz_attempts : ""
    experiments ||--o{ item_similarities : "source_experiment_id"
    experiments ||--o{ item_similarities : "target_experiment_id"
    users |o--o{ recommendation_logs : "NULL = 비로그인"
    experiments ||--o{ recommendation_logs : "추천 실험"

    questions {
        bigint id PK
        bigint experiment_id FK
        varchar key "UNIQUE(experiment_id, key)"
        varchar kind "predict | choice | ox"
        text body
        jsonb choices
        jsonb answer "선택지 문자열 또는 true/false"
        jsonb hints "3단계"
        text explanation
        varchar misconception "NULL, 오개념 id"
        varchar source "content | ai_generated"
        bool verified
        bool golden_bell_ok
    }
    question_concepts {
        bigint question_id PK, FK
        bigint concept_id PK, FK
    }
    experiment_progress {
        bigint user_id PK, FK
        bigint experiment_id PK, FK
        varchar status "not_started | in_progress | completed"
        int best_score "NULL, 0~100"
        int attempts
        jsonb last_state "NULL, 이어하기"
        timestamptz last_visited_at "NULL"
    }
    quiz_attempts {
        bigint id PK
        bigint user_id FK
        bigint question_id FK
        varchar context "experiment | review | advisor"
        jsonb answer
        bool is_correct
        smallint hint_level "0~3"
        int elapsed_ms "NULL"
    }
    item_similarities {
        bigint id PK
        bigint source_experiment_id FK "UNIQUE(source, target)"
        bigint target_experiment_id FK
        float score "코사인 유사도 0~1"
        timestamptz computed_at
    }
    recommendation_logs {
        bigint id PK
        bigint user_id FK "NULL"
        bigint experiment_id FK
        varchar context "result | home | post"
        bigint source_experiment_id FK "NULL"
        float score
        text reason
        jsonb signals "prereq, misconception, cf, follow"
        timestamptz clicked_at "NULL"
    }
```

## 4. AI·지도교수 (`assistant`, `advisor`)
```mermaid
erDiagram
    experiments |o--o{ rag_chunks : "NULL = 외부 자료"
    experiments ||--o{ ta_semcache : ""
    users ||--o{ ta_conversations : ""
    experiments |o--o{ ta_conversations : "NULL = 단말기 질문"
    ta_conversations ||--o{ ta_messages : ""
    users ||--o{ ta_messages : ""
    users ||--o{ agent_runs : ""
    users ||--o{ advisor_assignments : "과제"
    experiments ||--o{ advisor_assignments : ""
    agent_runs |o--o{ advisor_assignments : "만든 실행"
    users ||--o{ review_schedules : "복습"
    concepts ||--o{ review_schedules : ""

    rag_chunks {
        bigint id PK
        bigint experiment_id FK "NULL"
        varchar heading
        text content "GIN gin_trgm_ops"
        vector embedding "1536차원, HNSW cosine"
        varchar embed_model "mock = 목업 벡터"
        varchar source_url "NULL"
        varchar license "NULL"
        varchar content_hash
    }
    ta_semcache {
        bigint id PK
        bigint experiment_id FK
        smallint hint_level
        text question
        vector question_embedding "1536차원, HNSW cosine"
        text answer
        jsonb sources
        varchar embed_model
        int hit_count
        timestamptz expires_at "7일"
    }
    ta_conversations {
        uuid id PK
        bigint user_id FK
        bigint experiment_id FK "NULL"
    }
    ta_messages {
        bigint id PK
        uuid conversation_id FK
        bigint user_id FK
        bigint experiment_id FK "NULL"
        varchar role "user | assistant"
        text content
        smallint hint_level
        int tokens_in
        int tokens_out
        bool cache_hit
        int latency_ms
    }
    agent_runs {
        bigint id PK
        bigint user_id FK
        varchar trigger "attempt | golden_bell | schedule"
        jsonb steps "도구 호출 순서와 결과 요약"
        varchar status
        int tokens
    }
    advisor_assignments {
        bigint id PK
        bigint user_id FK
        bigint experiment_id FK
        varchar kind "misconception_lab | review"
        jsonb simulator_config "타입 스키마로 검증"
        varchar misconception_id "NULL"
        text misconception "NULL, 사용자에게 보여줄 설명"
        text reason
        varchar status "assigned | done | expired"
        timestamptz due_at
        bigint agent_run_id FK "NULL"
    }
    review_schedules {
        bigint user_id PK, FK
        bigint concept_id PK, FK
        timestamptz next_review_at "오늘 = KST 기준"
        int interval_days
        float ease
        int streak
    }
```

## 5. 골든벨·라운지·학회장 (`goldenbell`, `lounge`, `conference`)
```mermaid
erDiagram
    gb_events ||--o{ gb_questions : "문제 순서"
    questions ||--o{ gb_questions : ""
    gb_events ||--o{ gb_participants : "참가"
    users |o--o{ gb_participants : "NULL = 게스트"
    gb_participants ||--o{ gb_answers : "답안"
    users ||--o{ posts : ""
    posts ||--o{ comments : ""
    users ||--o{ comments : ""
    comments |o--o{ comments : "대댓글 parent_id"
    posts ||--o{ post_likes : ""
    users ||--o{ post_likes : ""
    posts ||--o{ post_tags : ""
    concepts |o--o{ post_tags : ""
    experiments |o--o{ post_tags : ""
    users ||--o{ conference_submissions : "제출"
    experiment_types ||--o{ conference_submissions : "설정 형식"
    posts |o--o| conference_submissions : "채택 시 토론 글"
    conference_submissions ||--o{ submission_likes : ""
    users ||--o{ submission_likes : ""

    gb_events {
        bigint id PK
        varchar title
        timestamptz scheduled_at
        varchar status "scheduled | live | ended"
        jsonb settings "time_limit_sec"
        timestamptz finalized_at "NULL, 최종 순위 확정 시각"
    }
    gb_questions {
        bigint event_id PK, FK
        int seq PK
        bigint question_id FK "golden_bell_ok = true"
    }
    gb_participants {
        bigint id PK
        bigint event_id FK
        bigint user_id FK "NULL, UNIQUE(event_id, user_id)"
        uuid guest_id "NULL, UNIQUE(event_id, guest_id)"
        varchar guest_nickname "NULL"
        int final_score
        bigint total_latency_ms "동점 처리"
        int final_rank
        int eliminated_at_seq "NULL = 생존"
    }
    gb_answers {
        bigint participant_id PK, FK
        int seq PK
        uuid answer_id
        jsonb answer
        bool is_correct
        int latency_ms
        timestamptz received_at
    }
    posts {
        bigint id PK
        bigint user_id FK
        varchar category "question | free | conference"
        varchar title
        text body
        jsonb simulator_state "NULL, 실험 질문 첨부"
        bigint accepted_comment_id FK "NULL, 채택 답변"
        int view_count "Redis에서 주기 반영"
        int like_count
        int comment_count
        timestamptz deleted_at "NULL"
    }
    comments {
        bigint id PK
        bigint post_id FK
        bigint user_id FK
        bigint parent_id FK "NULL"
        text body
        timestamptz deleted_at "NULL"
    }
    post_likes {
        bigint post_id PK, FK
        bigint user_id PK, FK
    }
    post_tags {
        bigint id PK
        bigint post_id FK
        bigint concept_id FK "NULL"
        bigint experiment_id FK "NULL"
    }
    conference_submissions {
        bigint id PK
        bigint user_id FK
        varchar title
        text abstract
        varchar type_key FK
        jsonb config "타입 스키마로 검증"
        varchar status "draft | reviewing | accepted | rejected"
        text review_note
        bigint post_id FK "NULL"
        int like_count
    }
    submission_likes {
        bigint submission_id PK, FK
        bigint user_id PK, FK
    }
```

## 읽는 법
| 기호 | 뜻 |
|---|---|
| `\|\|--o{` | 1 : 0..N (FK 필수) |
| `\|o--o{` | 0..1 : 0..N (FK가 NULL일 수 있음) |
| `\|o--o\|` | 0..1 : 0..1 |
| `PK, FK` | 복합 PK의 일부이면서 FK |
