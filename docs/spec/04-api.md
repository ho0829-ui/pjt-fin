# 04. API 명세 (v2)

> **API 계약 원천(D50)**: `drf-spectacular`가 생성하는 OpenAPI 3 스키마(`/api/schema/`, Swagger UI `/api/docs/`). 프론트 TypeScript 타입도 여기서 생성한다. v1 `docs/openapi/*.yaml`은 이식 참고용으로만 남기며, 실험 타입 JSON Schema(`docs/openapi/schemas/experiment-types/*.json`)는 계속 유지한다. v1 원본 명세는 [`docs/v1/spec/04-api.md`](../v1/spec/04-api.md)에 있다.

## 0. 공통 규칙
| 구분 | 경로 | 비고 |
|---|---|---|
| REST API (Django DRF) | `/api/v1/...` | 단일 진입점 (`accounts`~`control_room`, 조교·관리자 포함) |
| WebSocket (Django Channels) | `/ws/...` | `/ws/campus/`, `/ws/golden-bell/{event_id}/` |
| AI 프록시 (`ai-proxy/`, FastAPI) | **내부 전용 (외부 경로 없음)** | D47. Django·Celery만 내부 주소 + `X-Internal-Token` 호출 |

- **인증(v2)**: `dj-rest-auth` + `django-allauth` + `djangorestframework-simplejwt` 기반으로 전환한다. `Authorization: Bearer <access>` 방식을 기본으로 하며, Refresh 쿠키·회전·클레임 세부 규칙(D35·D39)은 **F-AUTH 구현에서 재확정**한다. role과 이메일 인증 여부는 매 요청 DB에서 확인하는 원칙을 유지한다.
- **로그인 선택 API**: 헤더가 없으면 비로그인. 헤더가 있는데 만료면 401 `AUTH_TOKEN_EXPIRED`, 잘못되었으면 401 `AUTH_REQUIRED` (프론트는 토큰 갱신 후 재요청).
- **게스트**: `guest_token` — 골든벨 `join`·`results`에만 `Authorization: Bearer <guest_token>`으로 보낸다. 값에 점(`.`)이 없으면 게스트 토큰으로 보고 Redis `guest:{token}`을 찾는다(없거나 만료면 401 `AUTH_REQUIRED`, D43·D44). WebSocket 접속은 `join`이 발급한 `ws_ticket`으로 한다.
  - 골든벨 밖 로그인 필수·선택 API에 게스트 토큰을 보내면 401 `AUTH_REQUIRED`(조교 API는 403 `GUEST_NOT_ALLOWED`, D43).
  - `results`(선택 인증)는 **만료·없는 게스트 토큰을 비인증으로 취급**한다(`me: null`, 200). access JWT가 만료·무효면 401.
- **표현·시간**: JSON `snake_case`, 시간 ISO 8601 UTC, ID 숫자, 콘텐츠는 slug.
- **서비스 날짜(D34·D50)**: "오늘의 복습", 일일 AI 한도처럼 날짜로 끊는 값은 KST 기준(`apps.common.time.service_date()`). "오늘의 복습"은 `next_review_at < 내일 0시(KST)`(D36).
- **성공 응답**: `{ "data": ..., "meta": { "next_cursor": "..." } }`
- **에러 응답 (D50)**: DRF 공통 예외 처리기가 아래 형식으로 통일한다.
```json
{ "error": { "code": "AUTH_TOKEN_EXPIRED", "message": "로그인이 만료되었어요.", "details": {}, "trace_id": "..." } }
```
| HTTP | code |
|---|---|
| 400 | `VALIDATION_FAILED` |
| 401 | `AUTH_REQUIRED`, `AUTH_TOKEN_EXPIRED`, `AUTH_INVALID_CREDENTIALS` |
| 403 | `FORBIDDEN`, `GUEST_NOT_ALLOWED`, `EMAIL_NOT_VERIFIED` |
| 404 | `NOT_FOUND` |
| 409 | `EMAIL_TAKEN`, `ALREADY_SUBMITTED`, `INVALID_STATE`(골든벨 `details.reason` 6종: `not_live` / `wrong_phase` / `not_closed` / `grading_pending`(`details.pending`) / `another_live` / `not_finalized`) |
| 423 | `ACCOUNT_LOCKED` |
| 429 | `RATE_LIMITED`, `AI_BUDGET_EXCEEDED` |
| 500 | `INTERNAL_ERROR` (내부 정보 미노출, 원인은 로그에만) |
| 503 | `AI_UNAVAILABLE` |

- **RESTful Method 제한 (F1304)**: 조회 GET, 생성 POST, 부분 수정 PATCH, 전체 교체 PUT, 삭제 DELETE. DRF `ViewSet`의 `http_method_names`로 허용 Method를 제한하며, 미허용 메서드는 405(`code: "VALIDATION_FAILED"`).
- **페이지네이션**: 커서 (`?cursor=&limit=`, limit 기본 20·최대 100). 예외(상한이 정해진 짧은 목록, 커서 없음): `/library/search`(기본 10·최대 20), `/golden-bell/events`(최대 20), `/advisor/reviews/today`(최대 100 + `total`), `/me/recommendations`(기본 3~6).
- **목록 응답**: 도메인 키로 감싼다 — `{ "data": { "attempts": [...] }, "meta": { "next_cursor": "..." } }`.
- **요청 수 제한 헤더**: `X-RateLimit-Remaining`, `Retry-After`.
- **추적**: 모든 요청·로그에 `trace_id`.
- **비로그인 허용 API**:
  - 완전 공개(인증 없음·CDN/응답 캐시, D36): `/campus/map`, `/buildings/{slug}`, `/experiments/{slug}`, `/experiments/{slug}/questions`, `/concepts`, `/concepts/{slug}`, `/library/docs`, `/library/docs/{slug}`, `/concepts/{slug}/videos`
  - 공개(캐시 없음/짧은 캐시): `/golden-bell/events`, `/golden-bell/events/{id}`, `/library/search`(IP당 분당 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`, 기본 30), `/control-room/metrics`(5초 캐시), `/researchers/{nickname}`, `/posts`(목록·상세·댓글 조회), `/submissions`(목록·상세 조회)
  - 로그인 선택 API: 퀴즈 채점·힌트(비로그인은 저장 안 함, IP당 분당 `QUIZ_ANON_RATE_LIMIT_PER_MIN` 기본 30 — D37), `/me/recommendations`(비로그인은 인기·입문 콜드 스타트), `/golden-bell/events/{id}/results`(`me`)
- **이메일 미인증 계정**: 로그인·학습 기록·커뮤니티 가능. **AI(조교·지도교수)만 이메일 인증 필요** → 403 `EMAIL_NOT_VERIFIED` (D32).

## 1. REST API (`/api/v1`)

### 인증 (`accounts`)
> `dj-rest-auth` + `django-allauth` + `djangorestframework-simplejwt` 기반 (v2). 토큰 회전·쿠키·이메일 토큰 세부 사양(D35·D39)과 최종 URL 경로는 F-AUTH에서 확정한다.

| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| POST | `/auth/signup` | 이메일·비밀번호·닉네임 가입 + 인증 메일. 같은 이메일 중복 409 `EMAIL_TAKEN`. IP당 1분 20회 | 공개 |
| POST | `/auth/login` | 이메일·비밀번호 로그인 → 토큰 발급. 미인증 계정도 로그인 가능. 이메일별 5회 실패 시 15분 423 `ACCOUNT_LOCKED`. IP당 1분 30회 | 공개 |
| POST | `/auth/logout` | 세션/토큰 폐기 → 204 | 인증/쿠키 |
| POST | `/auth/token/refresh` | Access 토큰 갱신·Refresh 회전 *(v1: `/auth/refresh`)* | 쿠키/토큰 |
| POST | `/auth/verify-email` | 이메일 인증 완료 (1회용 토큰) | 공개 |
| POST | `/auth/verify-email/resend` | 인증 메일 재발송 → 항상 `202` (계정 존재 여부 무관). IP당 1분 5회 + 주소당 1분 1회 | 공개 |
| POST | `/auth/password/reset` | 비밀번호 재설정 메일 요청 → 항상 `202` *(v1: `/auth/password/forgot`)* | 공개 |
| POST | `/auth/password/reset/confirm` | 재설정 토큰 + 새 비밀번호 적용 → 기존 세션 폐기 *(v1: `/auth/password/reset`)* | 공개 |
| POST | `/auth/google` | Google OAuth 로그인 (`django-allauth`, `email_verified=true`일 때 인증 처리) *(리디렉션 방식 start/callback 병행 여부는 F-AUTH 확정)* | 공개 |
| POST | `/auth/guest` | `{nickname}` → `201 {guest_token, guest_id, nickname, expires_at}` (3시간). IP당 1분 `GUEST_RATE_LIMIT_PER_MIN`(기본 60) | 공개 |
| POST | `/auth/test-token` | `{count≤1000, email_verified, ttl_minutes≤180}` → 부하 테스트용 access 대량 발급 + `X-Internal-Token` | **테스트 환경 전용, 운영 미등록** |

### 내 정보·관심사·프로필·팔로우 (`accounts`, `quizzes`, `conference`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET / PATCH / DELETE | `/me` | 내 정보 조회·닉네임 수정·소프트 삭제(204) | 로그인 |
| PUT | `/me/interests` | **(v2 · F1301)** T7 관심사 문답 3문항 저장 → `InterestProfile` 갱신 | 로그인 |
| GET | `/me/lab` | 내 연구실 요약: 진척도(`overall`, `buildings`), 최근 실험·약점 개념(각 최대 5), `due_reviews_count`(KST 오늘의 복습 수 — D36), 내 게시글·팔로우 수 | 로그인 |
| GET | `/me/progress` | 실험별 진행 상태 목록(`last_state` 제외), `?building_slug=` | 로그인 |
| GET | `/me/attempts` | 풀이 기록(커서), `?experiment_slug=&is_correct=` | 로그인 |
| GET | `/me/submissions` | 내 학회 제출물 목록(커서, `reviewing`/`accepted`/`rejected`, `review_note` 포함) | 로그인 |
| GET | `/researchers/{nickname}` | **(v2 · F1303)** 연구원 공개 프로필(진행도 요약, 작성 글, 채택 제출물, 팔로워/팔로잉 수, 내 팔로우 여부) | 공개 |
| POST / DELETE | `/researchers/{nickname}/follow` | **(v2 · F1303)** 팔로우 / 언팔로우 (자기 자신 팔로우 400, 멱등 처리) | 로그인 |
| GET | `/me/following` | **(v2 · F1303)** 내가 팔로우하는 연구원 목록(커서) | 로그인 |
| GET | `/me/followers` | **(v2 · F1303)** 나를 팔로우하는 연구원 목록(커서) | 로그인 |

### 캠퍼스·실험·퀴즈 (`campus`, `labs`, `quizzes`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/campus/map` | 연구동·시설 목록, 상태, 부지, 색 | 완전 공개·캐시 |
| GET | `/buildings/{slug}` | 연구동 상세 + 실험 목록 | 완전 공개·캐시 |
| GET | `/experiments/{slug}` | 타입, 기본 config, 본문(`experiments.content`), 개념. `status=published`만, 그 외 404 (D38) | 완전 공개·캐시 |
| GET | `/experiments/{slug}/progress` | 이어하기용 내 진행 상태(`last_state` 포함). 기록 없으면 200 `not_started` | 로그인 |
| PUT | `/experiments/{slug}/progress` | `status`(`in_progress`·`completed`) + `last_state` 저장. 상태 후퇴 금지, `best_score`·`attempts`는 서버 계산 | 로그인 |
| GET | `/experiments/{slug}/questions` | 예측 퀴즈(정답 제외). `source=content`·published 실험만 (D38) | 완전 공개·캐시 |
| POST | `/questions/{id}/attempts` | `{answer, context, hint_level, elapsed_ms}` → 채점 + 정답 + 해설. 로그인 시 저장 후 지도교수 Celery 작업 발행(이메일 인증 사용자만) / 비로그인은 저장 안 함(IP당 분당 30회, D37) | 로그인 선택 |
| GET | `/questions/{id}/hints/{level}` | 힌트 1~3 (`has_next`). 열람 기록 별도 저장 없음(D37) | 로그인 선택 |
| GET | `/concepts` | 전체 개념 그래프(T4 노선도, 500+ 개념, `prerequisite_slugs`, `?building_slug=`) | 완전 공개·캐시 |
| GET | `/concepts/{slug}` | 개념 요약·출처·선행/후속 개념·관련 실험 | 완전 공개·캐시 |
| GET | `/concepts/{slug}/videos` | **(v2 · F1302/F1316)** 개념별 관련 YouTube 강의 영상 목록(제목·채널·`youtube_id`) | 완전 공개·캐시 |

### 실험 추천 (`recommendations` · v2 · F1301)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/me/recommendations` | `?context=result\|home\|post&experiment={slug}&limit=` — 다음 실험 추천 목록 + 추천 이유 문구 + `log_id`. 4신호(선수 개념 0.35 · 오개념 0.30 · 협업 필터링 0.20 · 팔로우 0.15) 가중합, 완료 실험 제외·다양성 보정. 비로그인·신규 사용자는 관심사(`InterestProfile`)/입문/인기 기반 콜드 스타트 | 로그인 선택 |
| POST | `/recommendations/{log_id}/clicks` | 추천 카드 클릭 시각 기록(`RecommendationLog.clicked_at`) | 로그인 |

### AI 조교 (`assistant` · v2 통합 `/api/v1`)
> v1의 `/ai/v1/...` 경로를 `/api/v1/...`로 통합한다. 브라우저 → Django(SSE, RAG·캐시·권한·저장) → 내부 `ai-proxy/` → GMS (D47).

| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| POST | `/ta/chat` | 조교 질문, **SSE 스트리밍**. RAG 검색·의미 캐시·대화 저장은 Django, LLM 스트리밍·예산·RPM은 `ai-proxy` | 로그인 + 이메일 인증 |
| GET | `/ta/conversations/{id}` | 본인 대화 기록 최근 200개(메시지별 `cache_hit`, 토큰·지연 미노출). 남의 대화·없는 id 404 | 로그인 (게스트 403) |
| GET | `/me/ai-usage` | 오늘 사용량(`used_today`)·일일 한도(`daily_limit` = `AI_USER_DAILY_LIMIT`, 기본 30, KST)·남은 횟수(`remaining`)·`ai_mode`(`mock`/`live`)·`budget_exceeded` *(v1: `/ai/v1/me/usage`)* | 로그인 (게스트 403) |

요청 (`POST /api/v1/ta/chat`):
```json
{ "experiment_slug": "cpu-scheduling", "conversation_id": null,
  "message": "왜 RR이 SJF보다 느려?", "hint_level": 1,
  "simulator_state": { "type": "cpu_scheduler", "t": 7,
    "config": { "algorithm": "RR", "quantum": 2,
                "processes": [{ "id": "P1", "arrival": 0, "burst": 14 }, { "id": "P2", "arrival": 1, "burst": 3 }] } } }
```
- `simulator_state`는 `11-experiment-types.md` 형식 `{type, config, t, ...}`(panel은 `step`), `type` 필수, 4KB 이내.
SSE 이벤트(v1 규칙 유지):
```text
event: meta    data: {"conversation_id":"...","cache_hit":false}
event: token   data: {"text":"..."}
event: sources data: [{"experiment_slug":"cpu-scheduling","heading":"RR과 문맥 교환"}]
event: done    data: {"tokens_in":812,"tokens_out":164}
event: error   data: {"code":"AI_BUDGET_EXCEEDED","fallback_hint":"..."}
```

### 지도교수 (`advisor`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/advisor/assignments` | 내 과제 목록(커서, 최신순, 도메인 키 `assignments`, `?status=assigned\|done\|expired`) | 로그인 |
| GET | `/advisor/assignments/{id}` | 상세 + `simulator_config`(실험 타입 스키마 전체 설정) + 확인 문제 `questions`(`verified=true`·published만, 최대 5, `context=advisor`). 남의 과제·없는 id 404 | 로그인 |
| POST | `/advisor/assignments/{id}/complete` | `assigned`·`expired` → `done`(이미 `done`이면 200 멱등) | 로그인 |
| GET | `/advisor/reviews/today` | 오늘 복습할 개념(KST `next_review_at < 내일 0시(KST)` — D36). `next_review_at` 순 최대 100 + `total`. 개념별 관련 실험(최대 3)·복습 문제(최대 3, `context=review`) | 로그인 |
- 조회는 이메일 미인증 계정도 200(과제·복습 없음). 지도교수 실행(Celery 작업)만 이메일 인증 사용자에게 동작(D32·D45).

### 도서관 (`library`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/library/search?q=&building_slug=&limit=` | 하이브리드 검색(Django `assistant` 검색 모듈 직접 호출 — 벡터 + pg_trgm RRF, 질문 임베딩만 `ai-proxy` 호출). `q` 1~100자, `limit` 기본 10·최대 20. `mode` = `hybrid`/`keyword`(목업·임베딩 실패·예산 초과 시 `keyword`). IP당 1분 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`(기본 30) | 공개 |
| GET | `/library/docs` | 문서 색인: 건물별 published 실험 목록(S21) | 완전 공개·캐시 |
| GET | `/library/docs/{slug}` | 문서 = published 실험 읽기 화면(본문·출처·개념·관련 강의 영상). draft·없는 slug 404 | 완전 공개·캐시 |

### 라운지 (`lounge` · v2 · F1303)
> v1 초안(`/lounge/posts`)에서 RESTful 리소스 중심 경로(`/posts`, `/comments`)로 정리했다.

| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET / POST | `/posts` | 게시글 목록(커서, `?category=&tag=&q=`) / 작성(`simulator_state` 첨부 가능) | 조회 공개, 쓰기 로그인 |
| GET / PATCH / DELETE | `/posts/{id}` | 게시글 상세(조회수는 Redis `views:post:{id}` 증가) / 수정 / 소프트 삭제 | 조회 공개, 변경 작성자 |
| GET / POST | `/posts/{id}/comments` | 댓글·대댓글 목록 / 작성(`parent_id` 선택) | 조회 공개, 쓰기 로그인 |
| PATCH / DELETE | `/comments/{id}` | 댓글 수정 / 소프트 삭제 | 작성자 |
| POST / DELETE | `/posts/{id}/like` | 게시글 좋아요 / 취소(멱등) | 로그인 |
| POST | `/posts/{id}/accept/{comment_id}` | **(v2)** 질문 글(`category=question`) 답변 채택 (`posts.accepted_comment_id` 설정) | 글 작성자 |

### 학회장 (`conference` · v2 · F1303)
> v1 초안(`/conference/submissions`)에서 `/submissions`로 정리했다.

| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET / POST | `/submissions` | 채택된 학회 제출물 갤러리 목록(커서) / 새 실험 설정 제출(`{title, abstract, type_key, config}` 스키마 검증 → `reviewing`) | 조회 공개, 쓰기 로그인 |
| GET / PATCH / DELETE | `/submissions/{id}` | 제출물 상세(S28 바로 실행용 `config` 포함) / 수정 / 삭제 | 조회 공개, 변경 작성자 |
| POST / DELETE | `/submissions/{id}/like` | **(v2)** 제출물 좋아요 / 취소(멱등) | 로그인 |

### 골든벨 (`goldenbell`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/golden-bell/events` | 예정·진행 중 회차(`scheduled`·`live`). `live` 먼저 → `scheduled_at` 순, 최대 20 | 공개 |
| GET | `/golden-bell/events/{id}` | 회차 정보 + `join_url`(= `DOMAIN/golden-bell/{id}`). `ended` 포함 | 공개 |
| POST | `/golden-bell/events/{id}/join` | 참가 등록 → `ws_ticket`(30초, 1회용) + `ws_path`(`/ws/golden-bell/{id}/?ticket=...`). `live`일 때만(아니면 409 `INVALID_STATE`), **멱등**(재연결 시 재호출), `waiting` 첫 참가만 생존자·이후 관전자. admin `{"mode":"host"}` → 호스트 티켓(아니면 403). 처음 참가 Redis 초기화는 Lua 하나. 주체당 1분 30회(`rl:gb_join:u:`·`g:`) | 로그인 또는 게스트 |
| GET | `/golden-bell/events/{id}/results` | 최종 순위(커서, 도메인 키 `rankings`, 관전자도 0점 포함) + `me`. `status=ended` ∧ `finalized_at IS NOT NULL`일 때만 200(아니면 409 `not_finalized`). 만료 게스트 토큰은 비인증(`me: null`) | 공개 (선택 인증) |

### 관제실 (`control_room`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/control-room/metrics` | 요약 지표(S24): ASGI·Celery 서버 수, 요청 수·p95·5xx, 접속자(캠퍼스·골든벨), 캐시 상태·적중률, AI 모드·오늘 토큰, 작업 대기·DLQ. 5초 캐시. Prometheus 미연결 시 `source=redis_only` | 공개 |
| PUT | `/control-room/cache` | `{cache_enabled, duration_sec 10~120(기본 30)}` → 공개 GET 응답 캐시 끄기(Redis `control:cache_off`). 검사 순서: 인증(401) → admin(403) → `CONTROL_ROOM_DEMO=1`(아니면 403 `demo_only`). 변경 시 `metrics` 캐시도 삭제 *(v1: `POST /control-room/cache-toggle`)* | admin + 시연 환경 |
- `control:cache_off` 대상(D45 allow-list 유지): 응답 캐시를 두는 공개 GET 8개(`/campus/map`, `/buildings/{slug}`, `/experiments/{slug}`, `/experiments/{slug}/questions`, `/concepts`, `/concepts/{slug}`, `/library/docs`, `/library/docs/{slug}`).

### 관리자 (`role=admin`)
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET / POST | `/admin/golden-bell/events` | 회차 목록(커서) / 회차 생성(`{title, scheduled_at, time_limit_sec 5~60(기본 15), question_ids 1~30}`). `golden_bell_ok`·`verified` 문제만 |
| GET | `/admin/golden-bell/events/{id}` | 문제·정답 + 진행 상태 |
| GET | `/admin/golden-bell/questions` | 골든벨 출제 가능 문제 풀(커서, `?building_slug=`) |
| POST | `/admin/golden-bell/events/{id}/start` | `scheduled` → `live`·`waiting`, `gb:{id}:answer_key` 준비. 동시 `live` 1개 DB 부분 UNIQUE 보장(위반 409 `another_live`) |
| POST | `/admin/golden-bell/events/{id}/next` | `waiting`·`reveal` → `question`(seq+1, 출제·마감 = Redis `TIME`, Lua CAS) |
| POST | `/admin/golden-bell/events/{id}/reveal` | 채점 대기 0까지 최대 3초 폴링 → 최종 판정·탈락 Lua(마감 전 409 `not_closed`, 대기 남음 409 `grading_pending`) |
| POST | `/admin/golden-bell/events/{id}/end` | `waiting`·`question`·`reveal` → `ended` + 종료 작업 발행(Lua CAS). `question`에서 종료 시 안전밸브 |
| POST / PATCH | `/admin/submissions/{id}/review` | 학회 제출물 검수 승인·거절(`accepted` 시 라운지 토론 글 자동 생성) *(v1: `PATCH /admin/conference/submissions/{id}`)* |
| GET / POST | `/admin/content/sync` | 동기화 상태 조회(A3: 대기 수·최근 실패·`content:sync:last`) / 수동 실행(`{only?, force?}` → Celery 작업 → 202) |
| GET | `/admin/ai/check` | GMS 연결 점검(A4 — Django → `ai-proxy` 점검 호출: 설정·연결·채팅·스트리밍·임베딩 차원) *(v1: `/ai/v1/admin/llm-check`)* |

## 2. AI 프록시 내부 API (`ai-proxy/`, 외부 경로 없음 — D47)
`ai-proxy/`는 FastAPI로 구현하는 내부 전용 프록시다. DB에 접근하지 않고 GMS(OpenAI 호환) 호출·목업·일일 토큰 예산(`ai:budget:{date}`)·사용자별 분당 제한(`rl:ai_chat:{user}`)·타임아웃/재시도만 담당한다. 모든 엔드포인트는 `X-Internal-Token`(`INTERNAL_API_TOKEN`)을 검증한다(틀리면 403 `FORBIDDEN`).

| 메서드 | 내부 경로 (안) | 호출자 | 역할 |
|---|---|---|---|
| POST | `/internal/chat/stream` | Django `assistant` | 조교 채팅 스트리밍(SSE) 대리. 분당 제한·일일 예산 예약/정산·목업 시나리오 처리 |
| POST | `/internal/chat` | Celery `advisor` | 지도교수 에이전트 단일/도구 호출용 채팅 대리. 일일 예산 포함 |
| GET / POST | `/internal/embed` | Django `assistant`·`library` / Celery | 현재 임베딩 모델 조회(`{model, dim, ai_mode}`) 및 배치 임베딩(64개·각 4,000자·합계 100,000자, 초과 400). 콘텐츠 임베딩은 일일 예산 제외, 질문 임베딩은 예산 포함 |
| GET | `/internal/llm-check` | Django `admin/ai/check` | GMS 5항목 점검(설정·연결·채팅·스트리밍·임베딩 차원) |
| GET | `/health` | 내부 헬스체크 | 프록시 상태 + `llm_mode` (비밀값 없음) |

> v1의 `/ai/v1/internal/advisor/run`, `/ai/v1/internal/search`, `/ai/v1/internal/moderate`는 v2에서 모두 **Django 내부 서비스 모듈 및 Celery 작업**으로 흡수되어 HTTP 내부 호출이 필요 없다.

## 3. 실시간 WebSocket (`/ws/`, Django Channels)
### 공통 (F-RT · D42)
- 메시지는 JSON 텍스트 프레임 하나에 평평하게: `{"type": "...", ...필드}` (캠퍼스·골든벨 동일).
- 수신 제한: 1KiB 이하 텍스트, JSON 객체, 허용된 `type`만.
- 핸드셰이크: 브라우저 `Origin`이 `DOMAIN` origin과 일치해야 함(아니면 HTTP 403). 종료 중인 서버는 HTTP 503.
- 연결 상한: 서버(ASGI 인스턴스)마다 클라이언트 IP당 `RT_MAX_CONNECTIONS_PER_IP`개(기본 200, `0` = 무제한).
- 수신 빈도: 연결당 버스트 10개, 이후 초당 2개.
- 유휴 타임아웃: 75초 무수신 시 서버가 닫음 → 클라이언트는 25초마다 `ping`.
- 닫기 코드(v1 유지): `1000`(`event_ended`), `1009`(`message_too_big`), `1011`(`internal_error`), `1012`(`server_restart`), `4400`(`bad_message`), `4401`(`invalid_ticket`), `4403`(`forbidden`), `4408`(`idle_timeout`), `4429`(`rate_limited`/`too_many_connections`), `4503`(`slow_consumer`).
- 서버 종료 순서: SIGTERM → 새 연결 503 → 기존 연결에 1012 분산 전송(2초) → 최대 8초 대기 → 자기 접속자 집계 키 삭제 → 종료.

### 골든벨 `wss://<domain>/ws/golden-bell/{event_id}/?ticket=<ws_ticket>`
- 접속: `POST /api/v1/golden-bell/events/{id}/join`이 반환한 `ws_path`. 티켓은 `GETDEL gb:ticket:{ticket}` 1회 소비(30초).
- 시각: WS `*_ts`는 **epoch ms 정수**. 모든 진행 판정 시각(`opened_ts`, `deadline_ts`, 답안 수신, `reveal` 마감 판정)은 **Redis `TIME`** 하나만 사용한다(D45). `server_ts`는 카운트다운 보정 표시용.
- 답·정답·분포는 `choices` 인덱스(0부터, `ox`는 `["O","X"]`).

| 방향 | type | 필드 (`type` 옆에 평평하게) |
|---|---|---|
| C→S | `answer` | `seq`, `answer`(선택지 인덱스), `answer_id`(UUID), `client_ts`(선택, 로그용) |
| C→S | `ping` | 없음(25초마다) → 서버가 `pong` 응답 |
| S→C | `state` | `event_id`, `phase`, `seq`, `question_count`, `deadline_ts`, `answer_grace_ms`, `server_ts`, `starts_at`, `online`, `alive`, `role`(`player`/`host`), `me` — 접속·재연결 직후 최초 전송 |
| S→C | `question` | `seq`, `question_count`, `kind`, `body`, `choices`, `time_limit_ms`, `deadline_ts`, `server_ts` |
| S→C | `ack` | `answer_id`, `seq` |
| S→C | `rejected` | `answer_id`, `seq`, `reason`: `closed` / `stale_seq` / `eliminated` / `already_answered` / `invalid_answer` / `not_player` (연결 유지) |
| S→C | `reveal` | `seq`, `answer`, `explanation`, `distribution`, `answered`, `correct`, `eliminated`, `alive` |
| S→C | `eliminated` | `seq` (탈락한 본인의 모든 연결) |
| S→C | `board` | `top`(최대 10), `participants`, `me` |
| S→C | `ended` | `rank`, `score`, `participants` → 직후 1000 `event_ended`로 닫음 |
| S→C | `host_stats` | (호스트만, 1초마다) `seq`, `answered`, `alive`, `online`, `distribution`, `answers_per_sec`, `servers`, `p95_ms`, `lost` |
| S→C | `pong` | `server_ts` |

- 재접속: 항상 `join`을 재호출해 새 티켓으로 연결 → `state`로 재동기화. `ping` 후 10초 내 `pong` 미수신 시 재접속.

### 골든벨 진행 규칙 (D31 · D44 · D45 유지)
**상태(phase)**: `waiting` → `question` → `closed`(계산) → `reveal` → (`question` …) → `ended`

| 항목 | 규칙 |
|---|---|
| 진행 주체 | 호스트 수동 진행(`start`/`next`/`reveal`/`end`). 상태 변경 후 Channels 그룹/Redis 신호(`{"kind", "seq"}`)만 보내고, 각 ASGI 서버가 Redis에서 최신 값을 읽어 전송 |
| 원자성 | `next`·`reveal`·`end`는 **Redis Lua CAS** 하나(겹친 둘째 요청 409). 동시 `live` 1개는 DB 부분 UNIQUE 인덱스(`WHERE status='live'`) |
| 마감·유예 | 타이머가 아닌 **Redis `TIME`(ms)** 비교. 수신 ≤ `deadline_ts + GB_ANSWER_GRACE_MS`(기본 500, 0~5000) 접수 |
| 답안 접수 | Consumer가 Lua 하나로 원자 실행: `phase=question` → `seq` 일치 → `TIME ≤ 마감+유예` → 생존자 → `0 ≤ answer < choice_count` → `HSETNX answered:{seq}` → 채점 작업 발행 → `HINCRBY dist:{seq}` → `ack`. 같은 `answer_id` 재전송 시 `ack` 재응답 |
| 정답 공개 | 채점 대기(`HLEN answered − SCARD graded − SCARD failed`) 0까지 최대 3초 폴링 → 판정·phase 전환·탈락 계산을 **Lua 하나**로 원자 실행. 대기 남으면 409 `grading_pending` |
| 점수·순위 | `board` 점수 `z = 맞힌 수 × 10⁷ − 누적 응답 ms`. 순위 = `1 + ZCOUNT (z +inf`. 역산: `final_score = (z + 10⁷ − 1) // 10⁷`, `total_latency_ms = final_score × 10⁷ − z`. 관전자도 0점으로 포함 |
| 종료·확정 | `end` Lua에서 `phase=ended` + 종료 작업 발행 → 채점·DB 일괄 저장 완료 후 `gb_participants` 최종 순위와 `gb_events.finalized_at`을 한 트랜잭션에 멱등 저장 → `/results` 열림 → 회차 키 TTL 1일 |

### 캠퍼스 접속자 `wss://<domain>/ws/campus/`
| 방향 | type | 필드 |
|---|---|---|
| C→S | `move` | `building_slug` — 건물 slug 또는 `null`(건물 밖) |
| C→S | `ping` | 없음 (25초 주기, 응답 없음, 75초 유휴 종료) |
| S→C | `presence` | `counts: {os: 34, ...}`, `total` — 접속 직후 1회 + 1초마다 전송 |
- **인증 없음(공개)**: 비로그인도 지도를 본다(D13). 5초 무수신 시 재접속.
- 집계: 각 ASGI 서버가 1초마다 `presence:inst:{instance}`(TTL 10초)와 `presence:instances`(점수 = Redis `TIME` ms)를 갱신하고, 최근 10초 내 서버 값을 직접 합산한다(D42).

## 4. 비동기 작업 (v2: Celery + Beat, v1 Redis Streams 대체)
> v1의 Redis Streams + 자체 Worker는 v2에서 **Celery 작업 + Celery Beat**로 대체한다(D50). *(미결 1: 강사 확인에서 Celery 불가 시 Django 관리 명령 + Redis Streams 소비자로 전환)*
> v1에서 설계한 이벤트 필드·멱등 키·재시도·실패(DLQ/failed) 규칙은 그대로 Celery 작업 인자와 실행 규칙으로 이어받는다.

| 작업 (Celery Task) | 트리거 | 이어받는 인자·규칙 (v1 이벤트 대응) |
|---|---|---|
| `goldenbell.grade_answer` / `finalize_event` | 골든벨 답안 접수 / `end` | v1 `gb:{id}:answers` 대응. 인자: `event_id`, `participant_id`, `seq`, `answer`, `answer_id`, `latency_ms`, `received_at`, `instance`. **Redis 채점 먼저**(`SADD graded:{seq}` 1일 때만 `correct`·`board` 반영 → 멱등), DB `gb_answers` 일괄 `INSERT ON CONFLICT DO NOTHING`, 채점 불가 시 `SADD failed:{seq}` + 실패 로그(DLQ)로 `reveal` 교착 방지. 종료 시 앞선 답안 완료 확인 후 `finalized_at`·최종 순위 한 트랜잭션 멱등 저장 + 키 TTL 1일 |
| `advisor.run_for_attempt` | `POST /questions/{id}/attempts` 커밋 후 (이메일 인증 사용자만) | v1 `events:attempt` 대응. 인자: `attempt_id`, `user_id`, `question_id`, `is_correct`, `context`. 순서(D45): (1) 미인증·탈퇴 건너뜀 → (2) **SM-2 복습 간격 갱신 무조건 실행**(Redis `advisor:reviewed:{attempt_id}`로 1회 보장) → (3) 오답 시 `ADVISOR_USER_DAILY_RUNS`·`ai:budget`·중복(`assigned`) 검사 후 과제 배정. 일시 장애(503/네트워크)만 재시도(최대 3회), 영구 실패는 `agent_runs`에 `failed` 기록 후 종료 |
| `labs.sync_and_embed_content` | CI / `POST /admin/content/sync` | v1 `events:content` 대응. 인자: `only`, `force`, `ref`, `requested_by`. 단일 트랜잭션 자연 키 갱신 → 커밋 후 RAG 청크 조정(세션 advisory lock, `ai-proxy` `/internal/embed` 호출). 결과 보고서 9필드를 Redis `content:sync:last`에 기록 |
| `lounge.flush_view_counts` | Celery Beat (주기) | v1 `events:views` 대응. Redis `views:post:{id}`를 `posts.view_count`에 주기 반영 |
| `recommendations.recompute_similarities` | **Celery Beat (1시간마다, v2)** | `QuizAttempt`·`ExperimentProgress` 기반 아이템 코사인 유사도 계산 → `ItemSimilarity` 갱신 (F1301) |
| `advisor.daily_maintenance` | **Celery Beat (매일 KST 자정, v2)** | 기한 지난 `assigned` 과제 `expired` 처리, 만료된 `ta_semcache` 행 정리 |
| `labs.collect_external_data` | 관리 명령 / Beat (주 1회 선택, v2) | `collect_concepts`(MediaWiki)·`collect_videos`(YouTube) 주기 갱신 |
