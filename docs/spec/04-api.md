# 04. API 명세 (v2)

> **API 계약 원천(D50)**: `drf-spectacular`가 생성하는 OpenAPI 3 스키마(`/api/schema/`, Swagger UI `/api/docs/`). 프론트 TypeScript 타입도 여기서 생성한다. v1 `docs/openapi/*.yaml`은 이식 참고용으로만 남기며, 실험 타입 JSON Schema(`docs/openapi/schemas/experiment-types/*.json`)는 계속 유지한다. v1 원본 명세는 [`docs/v1/spec/04-api.md`](../v1/spec/04-api.md)에 있다.

## 0. 공통 규칙 (D50 · D54 · F-BASE PR #34 확정)
| 구분 | 경로 | 끝 슬래시 | 비고 |
|---|---|---|---|
| REST API (Django DRF) | `/api/v1/...` | **없음** (`APPEND_SLASH=False`, `DefaultRouter(trailing_slash=False)`, 모든 뷰를 명세 경로에 직접 매핑) | 단일 진입점 (`accounts`~`control_room`, 조교·관리자 포함) |
| WebSocket (Django Channels) | `/ws/...` | **있음** (`/ws/campus/`, `/ws/golden-bell/{event_id}/`) | Channels 관례 유지 |
| AI 프록시 (`ai-proxy/`, FastAPI) | **내부 전용 (외부 경로 없음)** | — | D47·D52. Django·Celery만 내부 주소 + `X-Internal-Token` 호출 |

- **인증(v2 · D58)**: `djangorestframework-simplejwt`(Access JWT 전용, HS256, `JWT_SECRET`, 15분) + 자체 DRF 뷰 + Redis 불투명 refresh 세션(`refresh_token` HttpOnly 쿠키) 기반. `Authorization: Bearer <access>` 방식을 기본으로 하며, role과 이메일 인증 여부는 매 요청 DB에서 확인한다. 인증이 필요한 경로에 비로그인 요청이 오면 `401 AUTH_REQUIRED`와 함께 응답 헤더 `WWW-Authenticate: Bearer`를 반환한다(F-BASE 확정).
- **로그인 선택 API**: 헤더가 없으면 비로그인. 헤더가 있는데 만료면 401 `AUTH_TOKEN_EXPIRED`, 잘못되었으면 401 `AUTH_REQUIRED`(프론트는 토큰 갱신 후 재요청). **`/me/*` 경로는 모두 로그인 필수**로 통일한다(D54).
- **게스트**: `guest_token` — 골든벨 `join`·`results`에만 `Authorization: Bearer <guest_token>`으로 보낸다. 값에 점(`.`)이 없으면 게스트 토큰으로 보고 Redis `guest:{token}`을 찾는다(없거나 만료면 401 `AUTH_REQUIRED`, D43·D44). WebSocket 접속은 `join`이 발급한 `ws_ticket`으로 한다.
  - 골든벨 밖 로그인 필수·선택 API에 게스트 토큰을 보내면 401 `AUTH_REQUIRED`(조교 API는 403 `GUEST_NOT_ALLOWED`, D43).
  - `results`(선택 인증)는 **만료·없는 게스트 토큰을 비인증으로 취급**한다(`me: null`, 200). access JWT가 만료·무효면 401.
- **표현·시간·요청 형식**: JSON `snake_case`, 시간 ISO 8601 UTC, ID 숫자, 콘텐츠는 slug. 요청 본문은 JSON(`application/json`)만 허용하며 그 외 `Content-Type`은 `415 VALIDATION_FAILED`를 반환한다(파일 업로드 등 multipart가 필요한 뷰만 개별 예외).
- **서비스 날짜(D34·D50)**: "오늘의 복습", 일일 AI 한도처럼 날짜로 끊는 값은 KST 기준(`apps.common.time.service_date()`). "오늘의 복습"은 `next_review_at < 내일 0시(KST)`(D36).
- **성공 응답 및 상태 코드 (D54 · F-BASE)**:
  - 형식: `{ "data": ..., "meta": {} }` — **`meta`는 항상 객체**다(목록이 아니면 `{}`, 커서 목록은 `{"next_cursor": "..."}`, 마지막 페이지는 `"next_cursor": null`). `204`는 본문 없음.
  - 상태 코드: `200` 조회·수정, `201` 생성(`Location` 선택), `202` 비동기 접수(`/auth/*/resend`, `/auth/password/reset`, `/admin/content/sync`), `204` 삭제·본문 없음.
  - 멱등 생성(좋아요·팔로우 재요청)은 `200`, 취소(`DELETE`)는 `204`.
- **에러 응답 (D50 · F-BASE)**: DRF 공통 예외 처리기가 아래 형식으로 통일한다.
```json
{ "error": { "code": "AUTH_TOKEN_EXPIRED", "message": "로그인이 만료되었어요.", "details": {}, "trace_id": "tr_..." } }
```
  - **검증 실패 `details`(v2 변경)**: DRF 필드 매핑 형식 `{"field": ["메시지"]}`를 사용한다(중첩은 dict, 필드 밖 오류는 `non_field_errors`). v1의 `details.errors[]`(`loc`/`msg`) 형식에서 바뀌었으므로 프론트(B)는 DRF 형식을 파싱한다. 요청 본문 크기 초과·의심 요청도 `400 VALIDATION_FAILED`로 반환한다(F-BASE 확정).

| HTTP | code |
|---|---|
| 400 | `VALIDATION_FAILED` (입력 검증 실패, 요청 본문 크기 초과·의심 요청 포함) |
| 401 | `AUTH_REQUIRED` (비로그인 시 `WWW-Authenticate: Bearer` 헤더 포함), `AUTH_TOKEN_EXPIRED`, `AUTH_INVALID_CREDENTIALS` |
| 403 | `FORBIDDEN`, `GUEST_NOT_ALLOWED`, `EMAIL_NOT_VERIFIED` |
| 404 | `NOT_FOUND` |
| 405 | `VALIDATION_FAILED` (허용하지 않은 Method — v1 코드 유지) |
| 409 | `EMAIL_TAKEN`, `NICKNAME_TAKEN`, `ALREADY_SUBMITTED`, `INVALID_STATE`(골든벨 `details.reason` 5종: `not_live` / `wrong_phase` / `not_closed` / `another_live` / `not_finalized` — D51) |
| 415 | `VALIDATION_FAILED` (지원하지 않는 `Content-Type` — 기본 JSON 전용) |
| 423 | `ACCOUNT_LOCKED` |
| 429 | `RATE_LIMITED`, `AI_BUDGET_EXCEEDED` |
| 500 | `INTERNAL_ERROR` (내부 정보 미노출, 원인은 로그에만) |
| 503 | `SERVICE_UNAVAILABLE` (DB·Redis 등 의존성 준비 실패), `AI_UNAVAILABLE` (AI 프록시 장애 전용) |

- **RESTful Method 제한 및 예외 (F1304 · D54)**:
  - 조회 `GET`, 생성 `POST`, 전체 교체 `PUT`, 부분 수정 `PATCH`, 삭제 `DELETE`. DRF `ViewSet`의 `http_method_names`로 허용 Method를 명시 제한한다.
  - **RESTful 예외 (상태 전이 컨트롤러 리소스)**: `/golden-bell/events/{id}/join`, `/admin/golden-bell/events/{id}/{start|next|reveal|end}`는 서버 상태 기계 전이이므로 리소스 생성·수정으로 표현하지 않는다. 잘못된 상태 전이는 `409 INVALID_STATE`를 반환한다.
- **페이지네이션·커서 (F-BASE)**:
  - 커서 (`?cursor=&limit=`, limit 기본 20·최대 100). `next_cursor`는 **URL-safe base64 불투명 토큰**이며(마지막 페이지는 `"next_cursor": null`), 형식이 틀리거나 조작된 커서는 `400 VALIDATION_FAILED`를 반환한다.
  - 예외(커서 없음): 상한이 정해진 짧은 목록 `/library/search`(기본 10·최대 20), `/golden-bell/events`(최대 20), `/advisor/reviews/today`(최대 100 + `total`), `/recommendations`(기본 6·최대 10), 및 T4 전체 개념 그래프 `/concepts`(D62).
  - 목록 응답은 도메인 키로 감싼다: `{ "data": { "attempts": [...] }, "meta": { "next_cursor": "..." } }`.
- **요청 수 제한 헤더**: `X-RateLimit-Remaining`, `Retry-After`.
- **추적 ID (F-BASE)**:
  - 응답 헤더는 **`X-Request-ID`** 다(v1 `X-Trace-Id` 대체).
  - `trace_id`는 항상 서버가 생성(`tr_<hex>`)하며, 응답 헤더 `X-Request-ID`와 에러 본문 `trace_id`는 같은 값이다.
  - 클라이언트가 보낸 `X-Request-ID`는 응답 헤더·`trace_id`에는 쓰지 않고 로그의 `client_request_id`로만 남긴다.
- **비로그인 허용 API**:
  - **완전 공개·응답 캐시 allow-list 9개 (D36 · D54)**: `/campus/map`, `/buildings/{slug}`, `/experiments/{slug}`, `/experiments/{slug}/questions`, `/concepts`, `/concepts/{slug}`, `/concepts/{slug}/videos`, `/library/docs`, `/library/docs/{slug}`
  - 공개(캐시 없음/짧은 캐시): `/golden-bell/events`, `/golden-bell/events/{id}`, `/library/search`(IP당 분당 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`, 기본 30), `/control-room/metrics`(5초 캐시), `/researchers/{nickname}`, `/posts`(목록·상세·댓글 조회), `/submissions`(채택 목록·상세 조회)
  - 로그인 선택 API: 퀴즈 채점·힌트(비로그인 저장 안 함, IP당 분당 `QUIZ_ANON_RATE_LIMIT_PER_MIN` 기본 30 — D37), `GET /recommendations`(비로그인은 인기·입문 콜드 스타트, IP당 분당 30회 `rl:recommend_anon` — D54·D62), `/golden-bell/events/{id}/results`(`me`), `POST /recommendations/{log_id}/clicks`(비로그인 로그일 때만)
- **이메일 미인증 계정**: 로그인·학습 기록·커뮤니티 가능. **AI(조교·지도교수)만 이메일 인증 필요** → 403 `EMAIL_NOT_VERIFIED` (D32).

## 1. REST API (`/api/v1`)

### 인증 (`accounts` — D55 · D58)
> `django-allauth`·`dj-rest-auth` 없이 자체 DRF 뷰를 끝 슬래시 없는 명세 경로에 직접 매핑한다(D54·D58).
> - **토큰·세션(D58)**:
>   - **Access JWT**: `djangorestframework-simplejwt`(HS256, `JWT_SECRET`, 기본 15분 `JWT_ACCESS_TTL_MIN`). `AuthSession` 본문에는 refresh를 포함하지 않는다.
>   - **Refresh 세션**: 불투명 토큰 `{sid}.{secret}`. 서버는 secret의 SHA-256만 Redis `auth:refresh:{sid}`(Hash)에, 사용자 활성 목록은 `auth:sessions:{user_id}`(Set, 14일 슬라이딩)에 저장한다. Lua로 원자 회전하며 **10초 동시 refresh 유예** 안 재사용은 새 access만 발급, 유예 밖 재사용은 탈취로 보고 해당 사용자의 모든 세션을 폐기한 뒤 `401 AUTH_REQUIRED`를 반환한다. 로그아웃·로그인·회원가입 때 함께 온 이전 토큰(최근 3개)은 재사용으로 보지 않고 그 세션 하나만 폐기한다.
>   - **쿠키·Origin**: HttpOnly 쿠키 `refresh_token`(`Path=/api/v1/auth`, `SameSite=Lax`, prod만 `Secure`). `POST /auth/token/refresh`·`/auth/logout`은 `Origin` 헤더를 `DOMAIN` + `CORS_ALLOWED_ORIGINS`와 비교하며 없거나 목록 밖이면 `403 FORBIDDEN`. `POST /auth/login`·`/auth/signup`·`/auth/google` 및 `GET /auth/google/start`는 `Origin`이 있으면 허용 목록을 검사하며 목록 밖이면 `403 FORBIDDEN`. refresh 실패 응답에는 요청에 쿠키가 있었을 때만 쿠키 삭제 `Set-Cookie`를 포함한다(쿠키 없이 보낸 요청의 늦은 401이 그사이 로그인한 새 쿠키를 지우지 않게).
>   - **메일 토큰·발송**: 이메일 인증(`EmailVerificationTokenGenerator`, 24시간, 1회용)과 비밀번호 재설정(Django 기본 생성기, 1시간)은 `{uidb64}.{token}` 서명 토큰을 `?token=` 링크(`{DOMAIN}/auth/verify-email?token=`, `{DOMAIN}/auth/password?token=`)로 보내며, Celery 작업 `accounts.send_email`·`accounts.dispatch_auth_email`(resend·reset)을 `transaction.on_commit`으로 발행한다(D56).
> - **F-AUTH 필수 유지 보안 규칙**: 쿠키 refresh에 `Origin` 검사, 로그인 이메일별 5회 실패 시 15분 `423 ACCOUNT_LOCKED`, IP·이메일 요청 수 제한(`03-database.md` `rl:*`), 계정 존재 여부를 드러내지 않는 `202` 응답, 비밀번호 재설정 시 기존 refresh 세션 전부 폐기·잠금 해제.
> - **입력·응답·프록시 규칙(v1 계승)**:
>   - `AuthSession` = `{access_token, token_type:"Bearer", expires_in, user: Me}`, `Me` = `{id, email, nickname, role, email_verified, auth_provider("local"|"google"), created_at}`.
>   - 이메일: **ASCII만 허용**(비 ASCII는 `400 VALIDATION_FAILED`). 비밀번호: **8~128자, 영문·숫자 각 1자 이상**(Argon2id 기본). 닉네임: **NFKC 정규화·앞뒤 공백 제거 후 2~12자** 한글·영문·숫자·`_`, **대소문자 무시 유일(`Lower(nickname)`)**, **제어·서식 문자(Unicode `Cc`·`Cf`) 거부**(예약어·욕설 금지). 중복 시 `POST /auth/signup`과 `PATCH /me` 모두 **`409 NICKNAME_TAKEN`**을 반환한다.
>   - 클라이언트 IP: `TRUSTED_PROXY_HOPS`(운영 2 = CloudFront → ALB)만큼 `X-Forwarded-For` 오른쪽에서 읽는다.

| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| POST | `/auth/signup` | 이메일·비밀번호·닉네임 가입 → `201 AuthSession` + `refresh_token` 쿠키 + 인증 메일. 이메일 중복 `409 EMAIL_TAKEN`, 닉네임 중복 `409 NICKNAME_TAKEN`. IP당 1분 20회 | 공개 |
| POST | `/auth/login` | 이메일·비밀번호 로그인 → `200 AuthSession` + `refresh_token` 쿠키. 미인증 계정도 로그인 가능. 이메일별 5회 실패 시 15분 `423 ACCOUNT_LOCKED`. IP당 1분 30회 | 공개 |
| POST | `/auth/logout` | 세션/refresh 폐기·쿠키 삭제 → `204` (`Origin` 검사, 멱등). 최근 교체된 토큰(최대 3개)이 와도 유예와 상관없이 그 세션을 폐기하고, 모르는 값은 무시한다. Redis 등 의존성 장애 시 `503`(쿠키 유지, 재시도 가능) | 쿠키 |
| POST | `/auth/token/refresh` | Access 토큰 갱신·Refresh 회전 → `200 AuthSession` (`Origin` 검사, 10초 유예, 유예 밖 재사용 전 세션 폐기, 쿠키를 보냈는데 실패하면 쿠키 삭제) | 쿠키 |
| POST | `/auth/verify-email` | 이메일 인증 완료 (`{token}` 1회용) → `200 {user}` | 공개 |
| POST | `/auth/verify-email/resend` | 인증 메일 재발송 → 항상 `202` (계정 존재 여부 무관). IP당 1분 5회 + 주소당 1분 1회 | 공개 |
| POST | `/auth/password/reset` | 비밀번호 재설정 메일 요청 → 항상 `202` (계정 존재 여부 무관). IP당 1분 5회 + 주소당 1분 1회 | 공개 |
| POST | `/auth/password/reset/confirm` | 재설정 토큰 + 새 비밀번호 적용 → `200 {reset: true}`, 기존 refresh 전부 폐기·잠금 해제. IP당 1분 10회 | 공개 |
| GET | `/auth/google/start` | **(D58)** PKCE Google 인가 URL 발급 → `200 {authorize_url}` + `oauth_state` HttpOnly 쿠키(`Path=/api/v1/auth/google`) + Redis `auth:google:state:{state}` 10분 1회용. 미설정 시 `503 SERVICE_UNAVAILABLE`. IP당 1분 20회 | 공개 |
| POST | `/auth/google` | **(D58)** `{code, state}` → `oauth_state` 쿠키 일치·Redis `GETDEL` 확인 후 서버 토큰 교환(PKCE `code_verifier`)·userinfo 조회 → `200 AuthSession`(기존 연결) / `201 AuthSession`(신규) + `refresh_token` 쿠키. **`email_verified=false`이면 `403 FORBIDDEN` 거부**(계정·`SocialAccount` 미생성). **자동 연결 안 함**: 같은 이메일의 로컬 계정이 있으면 **`409 EMAIL_TAKEN`**(D55). 미설정 시 `503 SERVICE_UNAVAILABLE`. IP당 1분 20회 | 공개 |
| POST | `/auth/guest` | `{nickname}` → `201 {guest_token, guest_id, nickname, expires_at}` (3시간). IP당 1분 `GUEST_RATE_LIMIT_PER_MIN`(기본 60) | 공개 |
| POST | `/auth/test-token` | `{count≤1000, email_verified, ttl_minutes≤180}` → 부하 테스트용 access 대량 발급 + `X-Internal-Token` | **테스트 환경 전용(`AUTH_TEST_TOKEN_ENABLED=1`), 운영 미등록** |

### 내 정보 (`accounts`) · 내 연구실 (`quizzes`, `conference`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET / PATCH / DELETE | `/me` | 내 정보 조회(`Me`) · 닉네임 수정(NFKC·2~12자·`Lower(nickname)` 유일·`Cc`/`Cf` 거부, 중복 시 `409 NICKNAME_TAKEN`, D55) · 소프트 삭제(`204`, `email=NULL`·소셜 연결 삭제·refresh 전부 폐기, **닉네임은 사칭 방지로 계속 예약**) | 로그인 |
| GET | `/me/lab` | 내 연구실 요약: 진척도(`overall`, `buildings`), 최근 실험·약점 개념(각 최대 5), `due_reviews_count`(KST 오늘의 복습 수 — D36), 내 게시글·팔로우 수 | 로그인 |
| GET | `/me/progress` | 실험별 진행 상태 목록(`last_state` 제외), `?building_slug=` | 로그인 |
| GET | `/me/attempts` | 풀이 기록(커서), `?experiment_slug=&is_correct=` | 로그인 |
| GET | `/me/submissions` | 내 학회 제출물 목록(커서, `reviewing`/`accepted`/`rejected`, `review_note` 포함) | 로그인 |

### 캠퍼스·실험·퀴즈 (`campus`, `labs`, `quizzes`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/campus/map` | 연구동·시설 목록, 상태, 부지, 색 | 완전 공개·캐시 |
| GET | `/buildings/{slug}` | 연구동 상세 + 실험 목록 | 완전 공개·캐시 |
| GET | `/experiments/{slug}` | 타입, 기본 config, 본문(`experiments.content`), 개념. `status=published`만, 그 외 404 (D38) | 완전 공개·캐시 |
| GET | `/experiments/{slug}/progress` | 이어하기용 내 진행 상태(`last_state` 포함). 기록 없으면 200 `not_started` | 로그인 |
| PUT | `/experiments/{slug}/progress` | `status`(`in_progress`·`completed`) + `last_state` 저장. 상태 후퇴 금지, `best_score`·`attempts`는 서버 계산 | 로그인 |
| GET | `/experiments/{slug}/questions` | 예측 퀴즈(정답 제외). `source=content`·published 실험만 (D38) | 완전 공개·캐시 |
| POST | `/questions/{id}/attempts` | `{answer, context, hint_level, elapsed_ms}` → 채점 + 정답 + 해설. 로그인 시 저장 후 `transaction.on_commit`으로 지도교수 Celery 작업 발행(이메일 인증 사용자만) / 비로그인은 저장 안 함(IP당 분당 30회, D37) | 로그인 선택 |
| GET | `/questions/{id}/hints/{level}` | 힌트 1~3 (`has_next`). 열람 기록 별도 저장 없음(D37) | 로그인 선택 |
| GET | `/concepts` | 전체 개념 그래프(T4 노선도, 500+ 개념, `prerequisite_slugs`, `?building_slug=`) | 완전 공개·캐시 |
| GET | `/concepts/{slug}` | 개념 요약·출처·선행/후속 개념·관련 실험 | 완전 공개·캐시 |
| GET | `/concepts/{slug}/videos` | **(v2 · F1302/F1316)** 개념별 관련 YouTube 강의 영상 목록(제목·채널·`youtube_id`) | 완전 공개·캐시 |

### 실험 추천·관심사 (`recommendations` · v2 · F1301 · D53·D54)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| PUT | `/me/interests` | T7 관심사 문답 3문항 저장 → `InterestProfile` 갱신 (`200`) | 로그인 |
| GET | `/recommendations` | `?context=result\|home\|post&experiment={slug}&post={id}&limit=` (`limit` 기본 **6**·최대 **10**). 다음 실험 추천 목록 + 추천 이유 문구 + `log_id` + `rank`. 로그인 시 4신호(선수 개념 0.35 · 오개념 0.30 · 협업 필터링 0.20 · 팔로우 0.15) 개인화, 완료 실험 제외·다양성 보정. 비로그인·신규 사용자는 관심사/입문/인기 콜드 스타트(비로그인 IP당 분당 30회 `rl:recommend_anon` — D62) | 로그인 선택 |
| POST | `/recommendations/{log_id}/clicks` | 추천 클릭 시각 기록(`RecommendationLog.clicked_at`). 로그의 `user_id`가 있으면 본인만(아니면 404), `user_id`가 NULL이면 로그인 선택. 이미 클릭했으면 `200` 멱등 | 조건부 (본인 / NULL 시 선택) |

### AI 조교 (`assistant` · v2 통합 `/api/v1`)
> 브라우저 → Django(SSE: 권한·이메일 인증·분당 제한·일일 한도·RAG·의미 캐시·대화 저장) → 내부 `ai-proxy/`(예산·목업·GMS) → GMS (D47·D52).

| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| POST | `/ta/chat` | 조교 질문, **SSE 스트리밍**. 분당 제한(`rl:ai_chat:{user}`)·일일 한도(`ai:usage`)·RAG 검색·의미 캐시·대화 저장은 Django, LLM 스트리밍·일일 토큰 예산은 `ai-proxy` | 로그인 + 이메일 인증 |
| GET | `/ta/conversations/{id}` | 본인 대화 기록 최근 200개(메시지별 `cache_hit`, 토큰·지연 미노출). 남의 대화·없는 id 404 | 로그인 (게스트 403) |
| GET | `/me/ai-usage` | 오늘 사용량(`used_today`)·일일 한도(`daily_limit` = `AI_USER_DAILY_LIMIT`, 기본 30, KST)·남은 횟수(`remaining`)·`ai_mode`(`mock`/`live`)·`budget_exceeded`·`unlimited`(활성 관리자면 `true`: 하루 질문 수와 전체 예산으로 막지 않고 `remaining`은 항상 1 이상)(이메일 미인증 로그인 사용자도 조회 200, 게스트 403 `GUEST_NOT_ALLOWED`, 비로그인 401 — D61) | 로그인 (게스트 403) |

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
| PATCH | `/advisor/assignments/{id}` | **(D54)** `{ "status": "done" }` — `assigned`·`expired` → `done`(이미 `done`이면 `200` 멱등, 허용 외 값은 400) | 로그인 |
| GET | `/advisor/reviews/today` | 오늘 복습할 개념(KST `next_review_at < 내일 0시(KST)` — D36). `next_review_at` 순 최대 100 + `total`. 개념별 관련 실험(최대 3)·복습 문제(최대 3, `context=review`) | 로그인 |
- 조회는 이메일 미인증 계정도 200(과제·복습 없음). 지도교수 실행(Celery 작업)만 이메일 인증 사용자에게 동작(D32·D45).

### 도서관 (`library`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/library/search?q=&building_slug=&limit=` | 하이브리드 검색(Django `assistant` 검색 모듈 직접 호출 — published 실험 청크 + `collected` 개념 summary 청크 대상, 질문 임베딩만 `ai-proxy` 호출 — D57). `q` 1~100자, `limit` 기본 10·최대 20. `mode` = `hybrid`/`keyword`(목업·임베딩 실패·예산 초과 시 `keyword`). IP당 1분 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`(기본 30) | 공개 |
| GET | `/library/docs` | 문서 색인: 건물별 published 실험 목록(S21) | 완전 공개·캐시 |
| GET | `/library/docs/{slug}` | 문서 = published 실험 읽기 화면(본문·출처·개념·관련 강의 영상). draft·없는 slug 404 | 완전 공개·캐시 |

- **`/library/search` 응답**: `{query, mode, results[]}`(커서 없음, 순위 순). `query`는 공백을 정리한 검색어. 결과 항목은 `{kind, title, building_slug|null, heading|null, snippet, score, doc_slug|null, concept_slug|null, source_url|null, license|null}`이며 모든 키가 항상 있다.
  - `kind=doc`: published 실험 문서의 한 절. `title`은 실험 제목, `heading`은 절 제목, `doc_slug`는 `/library/docs/{slug}`의 slug. `concept_slug`·`source_url`·`license`는 null. 한 문서의 절은 순위가 높은 것부터 최대 2개만 준다. 그래서 결과가 `limit`보다 적을 수 있다.
  - `kind=concept`: 위키백과 개념 요약. `title`은 개념 이름, `concept_slug`는 `/concepts/{slug}`의 slug. `source_url`·`license`가 **항상 있고 화면에 표시해야 한다**(CC BY-SA). 둘 중 하나라도 없는 개념은 결과에서 뺀다. `heading`·`doc_slug`는 null.
  - `snippet`은 200자 이하 한 줄 글자다(마크다운 기호 제거, HTML 아님). 검색어가 뒤쪽에 있으면 그 둘레를 보여 주고 잘린 쪽에 `…`를 붙인다. `score`는 같은 검색 안의 RRF 점수로 백분율이 아니다.
  - `building_slug`는 건물에 속한 실험·개념만 남긴다. 모르는 slug는 빈 결과(200), 빈 값·잘못된 형식·반복은 400.
  - 요청 제한은 로그인 여부와 무관하게 IP 기준이며 검증·임베딩보다 먼저 센다(400도 1회). 응답은 `X-RateLimit-Remaining`·`Cache-Control: no-store`, 초과는 429 + `Retry-After`.
- **`/library/docs` 응답**: `{buildings: [{slug, name, color, docs: [{slug, title, type_key, difficulty, is_flagship}]}]}`. published 실험이 있는 건물만 `sort_order`, `slug` 순, 문서도 `sort_order`, `slug` 순.
- **`/library/docs/{slug}` 응답**: `{slug, title, building_slug, building_name, type_key, difficulty, content, sources[{title, url, license|null}], concepts[{id, slug, name}], videos[{youtube_id, title, channel, published_at|null}], updated_at}`. `content`는 마크다운 원문. `videos`는 연결된 개념의 영상을 중복 없이 최대 6개. 시뮬레이터 설정·오개념·퀴즈는 넣지 않는다.
- 실험을 draft로 되돌리면 검색에서는 바로 빠진다. 문서 두 API는 관리자 화면·`sync_content`로 바꾸면 커밋 직후 캐시를 비우고, DB를 직접 바꾼 경우나 그 순간 만들던 응답은 최대 `PUBLIC_CACHE_TTL_SEC`(기본 60초) 뒤에 사라진다.

### 라운지 (`lounge` · v2 · F1303 · D54)
> 글·댓글 작성은 사용자당 분당 10회(`rl:community_write:{user_id}`) 제한. 본문은 원문 저장, 프론트는 마크다운 렌더 후 DOMPurify로 정화한다.
> **(D63)** 쓰기는 이메일 인증 사용자만. 사용자가 고를 수 있는 `category`는 `question`·`free`(학회 글은 서버가 생성). `?tag=`는 `PostTag`(F-LAB 뒤) 전까지 400. 목록 항목 `{id, category, title, excerpt(120자), author{nickname}|null, like_count, comment_count, view_count, has_simulator_state, is_answered, created_at}`(도메인 키 `posts`), 상세는 `body`·`simulator_state`·`accepted_comment_id`·`liked_by_me`(비로그인 null)·`is_mine`·`updated_at` 추가. 댓글 목록은 오래된 순(도메인 키 `comments`), 삭제됐지만 답글이 있는 댓글은 `is_deleted: true`·빈 본문. 좋아요 응답 `{liked, like_count}`.

| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET / POST | `/posts` | 게시글 목록(커서, `?category=&tag=&q=&author={nickname\|me}` — D54) / 작성(`201`, `simulator_state` 첨부 시 4KB·11번 형식 검증) | 조회 공개, 쓰기 로그인 |
| GET / PATCH / DELETE | `/posts/{id}` | 게시글 상세(조회수는 Redis `views:post:{id}` 증가 + `views:dirty` 등록) / 수정(`200`) / 소프트 삭제(`204`, 단 학회 토론 글 `category=conference`은 작성자도 삭제 불가 `403 FORBIDDEN`) | 조회 공개, 변경 작성자 |
| GET / POST | `/posts/{id}/comments` | 댓글·대댓글 목록 / 작성(`201`, `parent_id` 선택) | 조회 공개, 쓰기 로그인 |
| PATCH / DELETE | `/comments/{id}` | 댓글 수정(`200`) / 소프트 삭제(`204`) | 작성자 |
| POST / DELETE | `/posts/{id}/like` | 게시글 좋아요(최초 `201`, 재요청 `200` 멱등) / 취소(`204`) | 로그인 |
| PUT / DELETE | `/posts/{id}/accepted-comment` | **(D54)** 질문 글(`category=question`, 아니면 409) 답변 채택·변경(`{comment_id}` → `200`, 같은 글 댓글 아니면 400) / 채택 취소(`204`) | 글 작성자 |

### 학회장·연구원 프로필·팔로우 (`conference` · v2 · F1303 · D53·D54)
> 제출물 작성은 사용자당 분당 10회(`rl:community_write:{user_id}`) 제한.

| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET / POST | `/submissions` | 채택된 학회 제출물 갤러리 목록(커서) / 새 실험 설정 제출(`201`, `{title, abstract, type_key, config}` 스키마 검증 → `reviewing`) | 조회 공개, 쓰기 로그인 |
| GET / PATCH / DELETE | `/submissions/{id}` | 상세(미채택 제출물은 작성자·admin만 조회, 그 외 404) / 수정·삭제(`reviewing`·`rejected` 상태만 허용, 수정 시 `reviewing`으로 전환, 그 외 상태는 `409`) | 조회 조건부, 변경 작성자 |
| POST / DELETE | `/submissions/{id}/like` | 제출물 좋아요(최초 `201`, 재요청 `200` 멱등) / 취소(`204`) | 로그인 |
| GET | `/researchers/{nickname}` | 연구원 공개 프로필(진행도 요약, 작성 글은 `GET /posts?author={nickname}` 연계, 채택 제출물, 팔로워/팔로잉 수, 내 팔로우 여부) | 공개 |
| POST / DELETE | `/researchers/{nickname}/follow` | 팔로우(자기 자신 400, 최초 `201`·재요청 `200` 멱등) / 언팔로우(`204`) | 로그인 |
| GET | `/me/following` | 내가 팔로우하는 연구원 목록(커서) | 로그인 |
| GET | `/me/followers` | 나를 팔로우하는 연구원 목록(커서) | 로그인 |

### 골든벨 (`goldenbell` — D51)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/golden-bell/events` | 예정·진행 중 회차(`scheduled`·`live`). `live` 먼저 → `scheduled_at` 순, 최대 20 | 공개 |
| GET | `/golden-bell/events/{id}` | 회차 정보 + `join_url`(= `DOMAIN/golden-bell/{id}`). `ended` 포함 | 공개 |
| POST | `/golden-bell/events/{id}/join` | 참가 등록 → `ws_ticket`(30초, 1회용) + `ws_path`(`/ws/golden-bell/{id}/?ticket=...`). `live`일 때만(아니면 409 `not_live`), **멱등**(재연결 시 재호출), `waiting` 첫 참가만 생존자·이후 관전자. admin `{"mode":"host"}` → 호스트 티켓(아니면 403). 처음 참가 Redis 초기화는 Lua 하나. 주체당 1분 30회(`rl:gb_join:u:`·`g:`). 참가자 상한 없음(위험 메모) | 로그인 또는 게스트 |
| GET | `/golden-bell/events/{id}/results` | 최종 순위(커서, 도메인 키 `rankings`, 관전자도 0점 포함) + `me`. `status=ended` ∧ `finalized_at IS NOT NULL`일 때만 200(참가자 0명도 확정), 아니면 409 `not_finalized`. 만료 게스트 토큰은 비인증(`me: null`) | 공개 (선택 인증) |

### 관제실 (`control_room`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/control-room/metrics` | 요약 지표(S24): ASGI·Celery 서버 수, 요청 수·p95·5xx, 접속자(캠퍼스·골든벨), 캐시 상태·적중률, AI 모드·오늘 토큰, 작업 대기·DLQ. 5초 캐시. Prometheus 미연결 시 `source=redis_only` | 공개 |
| PUT | `/control-room/cache` | `{cache_enabled, duration_sec 10~120(기본 30)}` → 공개 GET 응답 캐시 끄기(Redis `control:cache_off`). 검사 순서: 인증(401) → admin(403) → `CONTROL_ROOM_DEMO=1`(아니면 403 `demo_only`). 변경 시 `metrics` 캐시도 삭제 | admin + 시연 환경 |
- **(D64)** `metrics` 응답: `{generated_at, source:"redis_only", servers{asgi, celery_workers}, traffic{window_sec:60, requests, rps, p95_ms, error_rate}, realtime{campus_online, golden_bell_online}, cache{enabled, disabled_until, hit_rate, toggle_available}, ai{mode, tokens_today, budget_tokens}, queues{pending, dlq{task:n}, dlq_total}|null, golden_bell{live_event_id, online, answers_per_sec, servers}}` — 읽지 못한 값은 null. `p95_ms`는 히스토그램 구간 상한값이며 10000ms 초과 구간(`le:inf`)에 걸리면 하한값 `10000`을 반환한다. `error_rate`는 `requests` 중 5xx 비율이며, 응답 전에 클라이언트가 끊은 요청은 접근 로그에 499로 남기고 `requests`에만 센다(5xx와 `p95_ms`에는 넣지 않는다). `cache` 응답: `{enabled, disabled_until, changed_at}`. `cache_enabled`는 JSON boolean만(문자열·숫자 400).
- `control:cache_off` 대상(D45·D54 allow-list **9개**): `/campus/map`, `/buildings/{slug}`, `/experiments/{slug}`, `/experiments/{slug}/questions`, `/concepts`, `/concepts/{slug}`, `/concepts/{slug}/videos`, `/library/docs`, `/library/docs/{slug}`.

### 관리자 (`role=admin`)
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET / POST | `/admin/golden-bell/events` | 회차 목록(커서) / 회차 생성(`201`, `{title, scheduled_at, time_limit_sec 5~60(기본 15), question_ids 1~30}`). `golden_bell_ok`·`verified` 문제 스냅샷 저장. `quizzes.Question` 준비 전에는 `503 SERVICE_UNAVAILABLE`(데모·시연은 `python manage.py gb_create_demo` — D59) |
| GET | `/admin/golden-bell/events/{id}` | 문제 스냅샷·정답 + 진행 상태 |
| GET | `/admin/golden-bell/questions` | 골든벨 출제 가능 문제 풀(커서, `?building_slug=`). `quizzes.Question` 준비 전에는 `503 SERVICE_UNAVAILABLE`(D59) |
| POST | `/admin/golden-bell/events/{id}/start` | `scheduled` → `live`·`waiting`, `gb:{id}:answer_key` 준비. 동시 `live` 1개 DB 부분 UNIQUE 보장(위반 409 `another_live`) |
| POST | `/admin/golden-bell/events/{id}/next` | `waiting`·`reveal` → `question`(seq+1, 출제·마감 = Redis `TIME`, Lua CAS) |
| POST | `/admin/golden-bell/events/{id}/reveal` | **(D51)** 즉시 판정 Lua(`question` ∧ Redis `TIME` > 마감 + `GB_ANSWER_GRACE_MS` → `reveal` + 탈락 처리). 409 사유: `not_live`·`wrong_phase`·`not_closed` |
| POST | `/admin/golden-bell/events/{id}/end` | **(D51)** `waiting`·`question`·`reveal` → `ended`(Lua CAS) 직후 **같은 요청 안에서 DB `gb_events.status=ended`를 저장**(부분 UNIQUE 해제)하고 `goldenbell.finalize_event` Celery 작업을 발행한다. `question`에서 종료 시(안전밸브) 공개·탈락 없이 이미 채점된 정답을 `board` 점수에 1회 반영(`scored_seq`). 예외: Redis는 `ended`이거나 상태가 없는데 DB가 `live`인 고착 상태면 재요청 시 DB `ended` 저장·확정 발행을 복구하고 200 반환 |
| GET | `/admin/submissions` | **(D54)** 검수 목록 조회(커서, `?status=reviewing\|accepted\|rejected`, A2) |
| PATCH | `/admin/submissions/{id}` | **(D54)** `{status: "accepted"\|"rejected", review_note}` — `reviewing` 상태가 아니면 `409 INVALID_STATE`. `accepted` 시 라운지 토론 글 1:1 자동 생성 |
| GET / POST | `/admin/content/sync` | 동기화 상태 조회(A3: 대기 수·최근 실패·`content:sync:last`) / 수동 실행(`{only?, force?}` → `assistant.sync_and_embed_content` Celery 작업 → `202 {message_id}`) |
| GET | `/admin/ai/check` | GMS 5항목 연결 점검(A4 — Django → `ai-proxy` `GET /internal/llm-check`: 설정·연결·채팅·스트리밍·임베딩 차원, 비밀값·URL 비노출, 프록시 불가 시 503 `AI_UNAVAILABLE` — D61) |

- 골든벨 진행 API(`start`·`next`·`reveal`·`end`)는 같은 요청을 다시 보내도 `409 INVALID_STATE`(멱등 아님). 미확정 회차의 확정 재시도는 Celery Beat `goldenbell.refinalize_stale`와 관리 명령 `gb_finalize <event_id>`가 보장한다(D51).

## 2. AI 프록시 내부 API (`ai-proxy/`, 외부 경로 없음 — D47·D52·D61)
`ai-proxy/`는 FastAPI로 구현하는 내부 전용 프록시다. DB에 접근하지 않으며 `user_id`를 알지 않는다. GMS(OpenAI 호환) 호출·목업·일일 토큰 예산(`ai:budget:{YYYYMMDD}` KST, TTL 2일, Django `rkey`와 동일 접두사) 예약·정산·모델 설정·타임아웃/재시도만 담당한다(사용자별 분당 제한은 Django — D52).
- **내부 인증**: `/internal/*`는 `X-Internal-Token`(`INTERNAL_API_TOKEN`)을 상수 시간 비교한다(없거나 틀리면 403 `FORBIDDEN`; `INTERNAL_API_TOKEN`이 비어 있으면 `ENV=prod`는 기동 거부, 개발은 모든 `/internal/*` 403 + 기동 경고 1회). `/health`는 토큰 없이 공개한다.
- **응답·오류 형식**: 성공 응답은 평평한 JSON 객체(또는 SSE)다. 오류 응답은 Django와 동일한 `{"error": {"code", "message", "details", "trace_id"}}` + `X-Request-ID`(수신 값 유지, 없으면 서버 생성 `tr_<hex>`).
  - `400 VALIDATION_FAILED`: 본문 형식·입력 상한 초과
  - `403 FORBIDDEN`: 내부 토큰 누락·불일치
  - `429 AI_BUDGET_EXCEEDED`: 일일 전체 토큰 예산 초과(스트림 시작 전)
  - `503 AI_UNAVAILABLE`: live 설정 누락·GMS 장애·타임아웃·임베딩 차원 불일치. `details.reason`(코드만, 상류 메시지 원문·URL·모델명·비밀값 비노출):
    - `config_missing`: live 필수 설정 없음
    - `auth`: 상류 401·403
    - `model_not_found`: 상류 `error.code=model_not_found`(GMS 래핑 `error.error.code` 포함)
    - `unsupported_parameter`: 상류 `unsupported_parameter`·`unsupported_value`
    - `timeout`: 연결·첫 토큰·읽기 시간 초과
    - `upstream_error`: 그 밖의 상류 오류(연결 실패, 5xx 등)
    - `dimension_mismatch`: 임베딩 벡터 길이 ≠ `EMBED_DIM`(+`expected_dimensions`, `actual_dimensions`)
- **추론 모델(D61 보강)**: 채팅·스트림 요청에 `LLM_REASONING_EFFORT`(기본 `none`)를 `reasoning_effort`로 보낸다(빈 값이면 생략, 상류 400 거부 시 프로세스당 1회 로그 후 생략). 실제로 보내는 effort가 `none`이 아니면 `max_completion_tokens = max_tokens + LLM_REASONING_HEADROOM_TOKENS`이고 예산 예약도 이를 포함한다(완료 시 실사용 정산). `reasoning_tokens`는 상류 `usage.completion_tokens_details.reasoning_tokens`(없으면 0)이며 `tokens_out`에 이미 포함된다.

| 메서드 | 내부 경로 | 호출자 | 요청 / 응답 계약 |
|---|---|---|---|
| POST | `/internal/chat/stream` | Django `assistant` | 요청 `{messages: [{role, content}], max_tokens, temperature?, mock_reply?, budget_exempt?}`(`budget_exempt`: 기본 `false`. Django가 활성 관리자 요청일 때만 `true`로 보낸다. 전체 예산이 차도 거절하지 않고 토큰은 그대로 더한다. 공개 API 입력에서 오지 않는다). 응답 `text/event-stream`: `meta {model, ai_mode}` → `token {text}`… → `done {tokens_in, tokens_out, model, first_token_ms, latency_ms, reasoning_tokens}` (스트림 중 장애 시 `error {code: "AI_UNAVAILABLE", message}` 1건 후 종료). Django 연결 끊김 시 GMS 요청·스트림을 즉시 닫는다: 첫 토큰 전이면 첫 청크 대기를 연결 상태 확인(0.1초 간격)과 경합시켜 취소하고 입력 추정치로 정산, 첫 토큰 후면 상위 스트림을 닫고 입력 추정치 + 받은 출력으로 정산(정리·정산·`result=disconnected` 로그는 취소에서 보호되어 항상 실행). 첫 토큰 전 예산 정산: 상류 거부·연결 실패·5xx는 전액 환불, 타임아웃은 입력 추정치 유지. 일일 예산 예약·정산 및 목업 4종(`ok`/`slow`/`error`/`budget_exceeded`) 처리 |
| POST | `/internal/chat` | Celery `advisor` | 요청 `{messages, max_tokens, temperature?, tools?, tool_choice?, response_format?, reasoning_effort?, budget_exempt?}` → `{content, tool_calls, tokens_in, tokens_out, model, latency_ms, reasoning_tokens}`. `tools` OpenAI 형식 그대로 전달, `reasoning_effort`(`none`\|`low`\|`medium`\|`high`\|`xhigh`, 생략 시 `LLM_REASONING_EFFORT`)로 지도교수가 호출별 덮어쓰기(목업은 무시), 일일 예산 예약·정산 포함 |
| GET | `/internal/embed` | Django `assistant`·`library` / Celery | `{model, dim, ai_mode}` (목업 모드 모델명 `mock` — D36) |
| POST | `/internal/embed` | Django `assistant`·`library` / Celery | 요청 `{texts: string[], purpose: "content" \| "query", budget_exempt?}` (상한 64개·각 4,000자·합계 100,000자, 초과 400) → `{vectors, model, dim, tokens}`. `purpose=content`는 예산 제외, `purpose=query`만 예산 검사·예약·정산. live 차원 불일치 시 503 `AI_UNAVAILABLE`(`details.reason=dimension_mismatch`, `expected_dimensions`, `actual_dimensions`) |
| GET | `/internal/llm-check` | Django `admin/ai/check` | `{ok, ai_mode, checked_at, checks: [{name, ok, latency_ms, detail, skipped, expected_dimensions, actual_dimensions, reasoning_tokens, reason}]}` — GMS 5항목(`config`·`connection`·`chat`·`streaming`·`embedding`) 점검, 비밀값·URL 비노출 |
| GET | `/health` | 내부 헬스체크 | `{status: "ok", llm_mode, internal_token_configured}` (토큰 불필요, 비밀값 없음) |

## 3. 실시간 WebSocket (`/ws/`, Django Channels)
> **세부 계약 위임(M-14)**: 아래 요약에 생략된 세부 필드(`state.me`, `rejected` 사유 상세), 접속 직후 메시지 순서(`state → question → reveal → board → ended`), `board` 전송 시점, 같은 참가자의 다중 연결 전달, 닫기 코드별 재접속 백오프 표, 캠퍼스 `building_slug` 정규식(`[a-z0-9][a-z0-9-]{0,63}`)·없는 slug 처리는 [`docs/v1/spec/04-api.md`](../v1/spec/04-api.md) §3을 경로만 `/ws/`로 바꿔 **그대로 따른다**(단, 골든벨 채점·`host_stats`는 D51이 우선).

### 공통 (F-RT · D42 · D60)
- 메시지는 JSON 텍스트 프레임 하나에 평평하게: `{"type": "...", ...필드}` (캠퍼스·골든벨 동일).
- 수신 제한: 1KiB(UTF-8 1024바이트) 이하 텍스트, JSON 객체(`NaN`/`Infinity` 거부), 허용된 `type`만.
- 핸드셰이크: 브라우저 `Origin`이 `DOMAIN` + `CORS_ALLOWED_ORIGINS` 목록과 일치해야 함(아니면 HTTP 403). 알 수 없는 WS 경로는 핸드셰이크 403으로 거절한다. 드레이닝 중인 서버는 `/api/v1/health`·`/api/v1/health/ready` 모두 503 `SERVICE_UNAVAILABLE`, 새 WS 핸드셰이크는 `config.daphne_server` 실행기에서 HTTP 503(`ConnectionDeny(503)`)으로 거절한다(드레이닝은 실행기 전용이며 일반 `daphne`·`runserver`에서는 수행되지 않는다).
- 종료 드레이닝: `config.daphne_server`에서 SIGTERM 시 최대 `RT_DRAIN_TIMEOUT_SEC`(기본 10초, 0~60) 동안 캠퍼스·골든벨 기존 연결을 앞쪽 절반 창에 분산해 `1012 server_restart`로 닫고, 연결이 모두 닫힌 뒤 또는 제한 시간 만료 뒤 서버별 Redis 인스턴스 키(`presence:*`, `gb:*:stats`/`instances`)를 정리한다(정리 훅 예산 최대 2초 포함 최악 `RT_DRAIN_TIMEOUT_SEC + 2초`이므로 컨테이너 정지 유예 `stop_grace_period`·ECS `stopTimeout`은 `RT_DRAIN_TIMEOUT_SEC + 3초` 이상으로 설정).
- 연결 상한: 서버(ASGI 인스턴스)마다 클라이언트 IP당 `RT_MAX_CONNECTIONS_PER_IP`개(기본 200, `0` = 무제한, **캠퍼스·골든벨 합산**, `TRUSTED_PROXY_HOPS` 반영) → 초과 시 `4429 too_many_connections`.
- 수신 빈도: 연결당 버스트 10개, 이후 초당 2개 → 초과 시 `4429 rate_limited`. 유휴 타임아웃: 75초 무수신 → `4408 idle_timeout`(클라이언트는 25초마다 `ping`).
- slow consumer: `config.daphne_server`가 Twisted `IPushProducer` + `transport.bufferSize`로 전송 버퍼가 `RT_SEND_BUFFER_LIMIT_BYTES`(기본 65536, 4096~4194304)를 **5초 연속 초과**하면 `4503 slow_consumer` 닫기를 시도하고 짧은 유예 뒤 소켓을 중단해 앱 자원(IP 슬롯·레지스트리·그룹)을 정리한다(`4503`은 쌓인 전송 데이터 뒤에 붙어 대개 클라이언트에 `1006`으로 보이므로 클라이언트는 `1006` 백오프 규칙을 따른다).
- 닫기 코드: `1000`(`event_ended`), `1009`(`message_too_big`), `1011`(`internal_error`), `1012`(`server_restart`), `4400`(`bad_message`), `4401`(`invalid_ticket`), `4403`(`forbidden`), `4408`(`idle_timeout`), `4429`(`rate_limited`/`too_many_connections`), `4503`(`slow_consumer`). `1009`·`1011`·`1012`는 `config.daphne_server` 실행기에서만 그대로 전달되고, 일반 `daphne`·`runserver`에서는 `1000`으로 닫힌다.

### 골든벨 `wss://<domain>/ws/golden-bell/{event_id}/?ticket=<ws_ticket>`
- 접속: `POST /api/v1/golden-bell/events/{id}/join`이 반환한 `ws_path`. 티켓은 `GETDEL gb:ticket:{ticket}` 1회 소비(30초).
- 시각: WS `*_ts`는 **epoch ms 정수**. 모든 진행 판정 시각(`opened_ts`, `deadline_ts`, 답안 수신, `reveal` 마감 판정)은 **Redis `TIME`** 하나만 사용한다(D45).
- 답·정답·분포는 `choices` 인덱스(0부터, `ox`는 `["O","X"]`).

| 방향 | type | 필드 (`type` 옆에 평평하게) |
|---|---|---|
| C→S | `answer` | `seq`, `answer`(선택지 인덱스), `answer_id`(UUID), `client_ts`(선택, 로그용) |
| C→S | `ping` | 없음(25초마다) → 서버가 `pong` 응답 |
| S→C | `state` | `event_id`, `phase`, `seq`, `question_count`, `deadline_ts`, `answer_grace_ms`, `server_ts`, `starts_at`, `online`, `alive`, `role`(`player`/`host`), `me` — 접속·재연결 직후 최초 전송 |
| S→C | `question` | `seq`, `question_count`, `kind`, `body`, `choices`, `time_limit_ms`, `deadline_ts`, `server_ts` |
| S→C | `ack` | `answer_id`, `seq` (접수 + 즉시 채점 완료 — D51) |
| S→C | `rejected` | `answer_id`, `seq`, `reason`: `closed` / `stale_seq` / `eliminated` / `already_answered` / `invalid_answer` / `not_player` (연결 유지) |
| S→C | `reveal` | `seq`, `answer`, `explanation`, `distribution`, `answered`, `correct`, `eliminated`, `alive` |
| S→C | `eliminated` | `seq` (탈락한 본인의 모든 연결) |
| S→C | `board` | `top`(최대 10), `participants`, `me` |
| S→C | `ended` | `rank`, `score`, `participants` → 직후 1000 `event_ended`로 닫음 |
| S→C | `host_stats` | (호스트만, 1초마다) `seq`, `answered`, `alive`, `online`, `distribution`, `answers_per_sec`, `servers`, `p95_ms` *(D51: 즉시 채점으로 유실 항목 제거)* |
| S→C | `pong` | `server_ts` |

- 재접속: 항상 `join`을 재호출해 새 티켓으로 연결 → `state`로 재동기화. `ping` 후 10초 내 `pong` 미수신 시 재접속.

### 골든벨 진행 규칙 (D31 · D44 · D45 · D51)
**상태(phase)**: `waiting` → `question` → `closed`(계산) → `reveal` → (`question` …) → `ended`

| 항목 | 규칙 |
|---|---|
| 진행 주체 | 호스트 수동 진행(`start`/`next`/`reveal`/`end`). 상태 변경 후 Channels 그룹 `gb.{id}`로 신호(`{"type": "gb.signal", "kind", "seq"}`)만 보내고, 각 ASGI 서버가 Redis에서 최신 값을 읽어 전송(원시 Pub/Sub 미사용 — D59) |
| 원자성 | `next`·`reveal`·`end`는 **Redis Lua CAS** 하나(겹친 둘째 요청 409). 동시 `live` 1개는 DB 부분 UNIQUE 인덱스(`WHERE status='live'`) |
| 마감·유예 | 타이머가 아닌 **Redis `TIME`(ms)** 비교. 수신 ≤ `deadline_ts + GB_ANSWER_GRACE_MS`(기본 500, 0~5000) 접수 |
| 답안 접수·즉시 채점 (D51) | Consumer가 **Lua 하나로 원자 실행**: `phase=question` → `seq` 일치 → `TIME ≤ 마감+유예` → 생존자 → `0 ≤ answer < choice_count` → `HSETNX answered:{seq}` → `gb:{id}:answer_key` 비교해 정답이면 **`SADD correct:{seq}`** → `HINCRBY dist:{seq}` → `HSET gb:{id}:ans:{seq}`(선택지·`is_correct`·`latency_ms`·`answer_id`·`received_at`) → `ack`. 점수(`ZINCRBY board`)는 공개 전 정답 노출을 막기 위해 `reveal`/`end` Lua에서 반영(D59 보완). 같은 `answer_id` 재전송 시 `ack` 재응답 |
| 정답 공개 (D51) | 별도 채점 대기 없이 **Lua 하나**로 `question` ∧ `TIME > 마감+유예` 판정 후 `correct:{seq}`의 `ans:{seq}.latency_ms`로 `ZINCRBY board (10⁷ − latency_ms)`를 1회 반영(`scored_seq`)하고 즉시 `phase=reveal` 전환 및 탈락(`alive − correct:{seq}`) 계산. 409 사유는 `not_live`·`wrong_phase`·`not_closed`만 존재 |
| 점수·순위 | `board` 점수 `z = 맞힌 수 × 10⁷ − 누적 응답 ms`. 순위 = `1 + ZCOUNT (z +inf`. 역산: `final_score = (z + 10⁷ − 1) // 10⁷`, `total_latency_ms = final_score × 10⁷ − z`. `question`·`closed` 단계의 `board`·`state.me.score`·`rank`는 직전 공개 기준(D59 보완). 관전자도 0점으로 포함 |
| 종료·확정 (D51) | `end` 요청이 Lua로 `phase=ended` 전환(`question` 단계 종료 시 `scored_seq` 가드로 미반영 정답 점수 1회 반영) 직후 **같은 요청 안에서 DB `gb_events.status=ended`를 저장**(부분 UNIQUE 해제)하고 Celery `goldenbell.finalize_event` 발행 → `finalize_event`가 Redis `gb:{id}:ans:{seq}`에서 `gb_answers` 일괄 `INSERT ON CONFLICT DO NOTHING`, `gb_participants` 최종 점수·누적 시간·경쟁 순위·`eliminated_at_seq`와 `gb_events.finalized_at = COALESCE(finalized_at, now())`를 멱등 저장 → `/results` 열림(참가자 0명도 확정) → 회차 키 TTL 1일. 발행·실행 실패 또는 DB `live` 고착 시 Celery Beat `goldenbell.refinalize_stale`(1분마다)가 `finalize_event`를 재발행하며(관리 명령 `gb_finalize <event_id>` 병행), 확정 재시도는 Beat가 보장한다(D56 보완) |

### 캠퍼스 접속자 `wss://<domain>/ws/campus/`
| 방향 | type | 필드 |
|---|---|---|
| C→S | `move` | `building_slug` — 건물 slug 또는 `null`(건물 밖) |
| C→S | `ping` | 없음 (25초 주기, 응답 없음, 75초 유휴 종료) |
| S→C | `presence` | `counts: {os: 34, ...}`, `total` — 접속 직후 1회 + 1초마다 전송 |
- **인증 없음(공개)**: 비로그인도 지도를 본다(D13). 접속 직후 마지막 집계(없으면 현재 서버 로컬 집계)를 1회 즉시 전송하고, 이후 1초마다 전송한다. 5초 무수신 시 재접속.
- `building_slug`: `move` 메시지에 필수(`null` 허용). 정규식 `[a-z0-9][a-z0-9-]{0,63}`에 맞지 않거나 문자열/`null`이 아니면 `4400 bad_message`. 형식은 맞지만 건물 목록에 없으면 건물 밖(`null`)으로 세고 연결 유지. 목록은 `campus.Building` 모델(미존재 또는 0행 시 `CAMPUS_BUILDINGS_YAML`, 기본 `content/_buildings.yaml` — D60·D62)에서 읽으며, 첫 로드 실패 시 5초 간격 재시도, 성공 뒤 60초마다 갱신한다.
- 집계: 각 ASGI 서버가 연결이 있는 동안 1초마다 Lua로 `presence:inst:{instance}`(`{slug: n, _total: N}`, TTL 10초)를 교체하고 `presence:instances`(점수 = Redis `TIME` ms)를 갱신·오래된 항목 정리 후 최근 10초 내 서버 값을 파이프라인 합산한다(인원 0인 건물 제외, `KEYS`·`SCAN` 금지, 모든 키 `rkey()`). 서버 비정상 종료 뒤 다른 서버 집계에서 사라지기까지 최대 약 11초, 이동 반영 약 2초. 연결이 0이 되거나 드레이닝 종료(연결이 모두 닫힌 뒤 또는 제한 시간 만료 뒤) 시 자기 키를 삭제하고 루프를 멈춘다. Redis 장애·지연 시에도 연결을 유지하고 1초마다 마지막 스냅샷(없으면 로컬 집계)을 전송한다(D42).

## 4. 비동기 작업 (v2: Celery + Beat — D51·D56)
> **Celery 신뢰성 공통 규칙 (D56)**:
> - 모든 작업: `acks_late=True`, `task_reject_on_worker_lost=True`, 브로커 `visibility_timeout` ≥ 최장 작업 시간.
> - 재시도·DLQ: 일시 장애(503·네트워크·DB 일시 오류)만 지수 백오프로 최대 3회 재시도하고, 최종 실패는 Redis `dlq:<task>` 목록(TTL 7일)에 기록한다.
> - 발행: DB 변경 뒤 작업 발행은 **`transaction.on_commit`** 에서 수행한다. 발행 실패(Redis 오류)는 로그만 남기고 API 응답은 성공한다 *(단, 골든벨 확정 재시도는 Beat `goldenbell.refinalize_stale`가 보장 — D51)*.
> - 구조: 작업 본문은 **"서비스 함수 + 얇은 Celery 래퍼"**로 분리한다(미결 1에서 Django 관리 명령 소비자로 전환하기 쉽게).
> - `content:sync:last.message_id` = Celery task id.

| 작업 (Celery Task) | 앱 (담당) | 트리거 | 인자·규칙 |
|---|---|---|---|
| `goldenbell.finalize_event` | `goldenbell` (A) | `POST /admin/golden-bell/events/{id}/end` (DB `status=ended` 저장 후 `on_commit`) | **(D51)** 인자: `event_id`. Redis `gb:{id}:ans:{seq}` → `gb_answers` 일괄 `INSERT ON CONFLICT DO NOTHING`, 최종 점수·누적 시간·경쟁 순위·`eliminated_at_seq`·`finalized_at = COALESCE(finalized_at, now())` 멱등 저장 → 회차 키 TTL 1일. 수동 실행: `python manage.py gb_finalize <event_id>` |
| `goldenbell.refinalize_stale` | `goldenbell` (A) | **Celery Beat (1분마다)** | **(D51)** `status=ended ∧ finalized_at IS NULL ∧ updated_at < now()−1분`인 회차에 `goldenbell.finalize_event` 재발행(멱등). 확정 재시도 보장(D56 발행 실패 규칙 보완) |
| `advisor.run_for_attempt` | `advisor` (A) | `POST /questions/{id}/attempts` `on_commit` (이메일 인증 사용자만) | **(D62)** 인자: `attempt_id` 하나(작업이 DB에서 시도·사용자·문항·정답 여부를 읽는다). 순서(D45): (1) 미인증·탈퇴 건너뜀 → (2) **SM-2 복습 간격 갱신 무조건 실행**(Redis `advisor:reviewed:{attempt_id}`로 1회 보장) → (3) 오답 시 `ADVISOR_USER_DAILY_RUNS`·`ai:budget`·중복(`assigned`) 검사 후 과제 배정. 일시 장애만 재시도, 영구 실패는 `agent_runs`에 `failed` 기록 후 종료 |
| `assistant.sync_and_embed_content` | `assistant` (A) | CI / `POST /admin/content/sync` | **(D53)** 인자: `only`, `force`, `ref`, `requested_by`. 단일 트랜잭션 자연 키 갱신(`origin=content` 개념만 관리) → 커밋 후 RAG 청크 조정(실험 청크 + `collected` 개념 summary 청크, 세션 advisory lock, `ai-proxy` `/internal/embed` 호출). 결과 보고서 9필드를 Redis `content:sync:last`에 기록 |
| `lounge.flush_view_counts` | `lounge` (A) | Celery Beat (주기) | Redis `views:dirty`에서 `SPOP`으로 `post_id`를 꺼내 `views:post:{id}`를 `posts.view_count`에 반영(`KEYS`·`SCAN` 금지 — L-7) |
| `recommendations.recompute_similarities` | `recommendations` (B) | Celery Beat (1시간마다) | `QuizAttempt`·`ExperimentProgress` 기반 아이템 코사인 유사도 계산 → 기준 실험당 상위 K개(20) `ItemSimilarity` 갱신 (F1301) |
| `advisor.daily_maintenance` | `advisor` (A) | Celery Beat (매일 KST 자정) | 기한 지난 `assigned` 과제 `expired` 처리, 만료된 `ta_semcache` 행 정리 |
| `labs.collect_external_data` | `labs` (B) | 관리 명령 / Beat (주 1회 선택) | `collect_concepts`(MediaWiki)·`collect_videos`(YouTube, 실험 연계 개념 우선 — D57) 주기 갱신 |
