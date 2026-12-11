# 03-ERD. 테이블 관계도

> `03-database.md`(2026-12-10 기준, D21~D36 반영)에서 그린 ERD. 명세가 바뀌면 같은 PR에서 이 그림도 고친다.
> 모든 테이블에 `created_at`, `updated_at`(timestamptz, UTC)이 있지만 그림에서는 생략했다. Redis 키는 `03-database.md` 끝의 표를 본다.
> GitHub에서 Mermaid 그림으로 보인다.

## 1. 전체 관계 (테이블 27개)
```mermaid
erDiagram
    users ||--o{ oauth_accounts : ""
    buildings ||--o{ experiments : ""
    experiment_types ||--o{ experiments : ""
    buildings ||--o{ concepts : ""
    concepts ||--o{ concept_prerequisites : ""
    experiments ||--o{ experiment_concepts : ""
    concepts ||--o{ experiment_concepts : ""
    experiments ||--o{ questions : ""
    questions ||--o{ question_concepts : ""
    concepts ||--o{ question_concepts : ""
    users ||--o{ experiment_progress : ""
    experiments ||--o{ experiment_progress : ""
    users ||--o{ quiz_attempts : ""
    questions ||--o{ quiz_attempts : ""
    experiments |o--o{ rag_chunks : ""
    experiments ||--o{ ta_semcache : ""
    users ||--o{ ta_messages : ""
    experiments |o--o{ ta_messages : ""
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
```

## 2. 사용자·캠퍼스·개념·퀴즈·학습 기록
```mermaid
erDiagram
    users ||--o{ oauth_accounts : "구글 로그인"
    users ||--o{ experiment_progress : "진행"
    users ||--o{ quiz_attempts : "풀이"
    buildings ||--o{ experiments : "연구동의 실험"
    experiment_types ||--o{ experiments : "설정 형식"
    buildings ||--o{ concepts : "소속"
    concepts ||--o{ concept_prerequisites : "concept_id"
    concepts ||--o{ concept_prerequisites : "prerequisite_id"
    experiments ||--o{ experiment_concepts : ""
    concepts ||--o{ experiment_concepts : ""
    experiments ||--o{ questions : "퀴즈"
    questions ||--o{ question_concepts : ""
    concepts ||--o{ question_concepts : ""
    experiments ||--o{ experiment_progress : ""
    questions ||--o{ quiz_attempts : ""

    users {
        bigint id PK
        varchar email "NULL, 로컬 계정은 lower(email) 부분 UNIQUE"
        varchar password_hash "NULL = 구글 전용"
        timestamptz email_verified_at "NULL = 미인증 (AI 사용 불가)"
        varchar nickname "20자"
        varchar role "researcher | admin"
        timestamptz last_login_at "NULL"
        timestamptz deleted_at "NULL = 활성"
    }
    oauth_accounts {
        bigint id PK
        bigint user_id FK
        varchar provider "google"
        varchar provider_user_id "UNIQUE(provider, provider_user_id)"
        varchar email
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
        jsonb sources "title, url, license (머리말), DEFAULT '[]'"
        varchar content_path
        varchar content_hash
        varchar status "draft | published"
        int sort_order
    }
    concepts {
        bigint id PK
        varchar slug "UNIQUE"
        varchar name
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
```

## 3. AI·지도교수
```mermaid
erDiagram
    experiments |o--o{ rag_chunks : "NULL = 외부 자료"
    experiments ||--o{ ta_semcache : ""
    users ||--o{ ta_messages : ""
    experiments |o--o{ ta_messages : "NULL = 단말기 질문"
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
        varchar source_url
        varchar license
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
    ta_messages {
        bigint id PK
        bigint user_id FK
        bigint experiment_id FK "NULL"
        uuid conversation_id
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
        bigint agent_run_id FK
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

## 4. 골든벨·라운지·학회장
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

    gb_events {
        bigint id PK
        varchar title
        timestamptz scheduled_at
        varchar status "scheduled | live | ended"
        jsonb settings "문제 수, 제한 시간"
    }
    gb_questions {
        bigint event_id PK, FK
        int seq PK
        bigint question_id FK "golden_bell_ok = true 인 문제"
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
```

## 읽는 법
| 기호 | 뜻 |
|---|---|
| `\|\|--o{` | 1 : 0..N (FK 필수) |
| `\|o--o{` | 0..1 : 0..N (FK가 NULL일 수 있음) |
| `\|o--o\|` | 0..1 : 0..1 |
| `PK, FK` | 복합 PK의 일부이면서 FK |
