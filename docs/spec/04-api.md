# 04. API 명세

> 진실의 원천은 `docs/openapi/*.yaml`. 이 문서는 사람이 읽는 요약이며, 바뀌면 둘 다 수정한다. 필드 이름·필수 여부·계산 정의는 openapi의 schema와 description을 본다.

## 0. 공통 규칙
| 서비스 | 경로 |
|---|---|
| Core API | `/api/v1/...` |
| AI Service | `/ai/v1/...` |
| Realtime | `/rt/v1/...` (WebSocket) |

- 인증: `Authorization: Bearer <access>` (15분). Refresh는 httpOnly·Secure·SameSite=Lax 쿠키, rotation
- Access 토큰 (D35): HS256만, 필수 클레임 `sub`(user id 문자열)·`exp`·`iat`·`type: "access"`, 시계 오차 허용 10초. role과 이메일 인증 여부는 토큰에 넣지 않고 매 요청 DB에서 읽는다
- 로그인 선택 API: 헤더가 없으면 비로그인. 헤더가 있는데 만료면 401 `AUTH_TOKEN_EXPIRED`, 잘못되었으면 401 `AUTH_REQUIRED` (프론트는 refresh 후 다시 요청)
- 게스트: `guest_token` — 골든벨 `join`·`results`에만 `Authorization: Bearer <guest_token>`으로 보낸다. 값에 점(`.`)이 없으면 게스트 토큰으로 보고 Redis `guest:{token}`을 찾는다(없거나 만료면 401 `AUTH_REQUIRED`) — AI 서비스의 게스트 판정(D43)과 같은 규칙, 새 헤더 없음. Realtime 접속은 `join`이 준 `ws_ticket`으로 한다
  - 골든벨 밖 Core 경로(로그인 필수·선택 API)에 게스트 토큰을 보내면 access 토큰으로 읽을 수 없으므로 401 `AUTH_REQUIRED`(현행 유지. AI 서비스는 403 `GUEST_NOT_ALLOWED`, D43)
  - `results`(선택 인증)는 **만료·없는 게스트 토큰을 비인증으로 취급**한다(`me: null`, 200). access JWT가 만료·무효면 401(refresh 흐름이 돌도록)
- JSON `snake_case`, 시간 ISO 8601 UTC, ID 숫자, 콘텐츠는 slug
- 날짜로 끊는 값("오늘의 복습", 일일 AI 한도)은 서비스 날짜(KST) 기준 (D34). "오늘의 복습"은 `next_review_at < 내일 0시(KST)` (D36)
- 성공: `{ "data": ..., "meta": { "next_cursor": "..." } }`
- 에러:
```json
{ "error": { "code": "AUTH_TOKEN_EXPIRED", "message": "로그인이 만료되었어요.", "details": {}, "trace_id": "..." } }
```
| HTTP | code |
|---|---|
| 400 | `VALIDATION_FAILED` |
| 401 | `AUTH_REQUIRED`, `AUTH_TOKEN_EXPIRED`, `AUTH_INVALID_CREDENTIALS` |
| 403 | `FORBIDDEN`, `GUEST_NOT_ALLOWED`, `EMAIL_NOT_VERIFIED` |
| 404 | `NOT_FOUND` |
| 409 | `EMAIL_TAKEN`, `ALREADY_SUBMITTED`, `INVALID_STATE`(골든벨. `details.reason`: `not_live` 회차가 live 아님(join·진행 API) / `wrong_phase` 그 단계에서 할 수 없음·마지막 문제 뒤 `next`·겹친 둘째 요청 / `not_closed` 마감 + 유예 전 `reveal` / `grading_pending` 채점 대기 남음(`details.pending`) / `another_live` 다른 live 회차(`start`) / `not_finalized` 최종 확정 전 `results`) |
| 423 | `ACCOUNT_LOCKED` |
| 429 | `RATE_LIMITED`, `AI_BUDGET_EXCEEDED` |
| 500 | `INTERNAL_ERROR` (처리되지 않은 예외. 응답에 내부 정보 없음, 원인은 로그에만) |
| 503 | `AI_UNAVAILABLE` |
- 지원하지 않는 메서드는 405, code는 `VALIDATION_FAILED`
- 페이지네이션: 커서 (`?cursor=&limit=`, limit 기본 20·최대 100). 예외(상한이 정해진 짧은 목록, 커서 없음): `/library/search`(limit 기본 10·최대 20), `/golden-bell/events`(최대 20), `/advisor/reviews/today`(최대 100 + `total`)
- 목록 응답은 도메인 키로 감싼다: `{ "data": { "attempts": [...] }, "meta": { "next_cursor": "..." } }` (`progress`, `attempts`, `concepts` 등)
- 요청 수 제한 헤더: `X-RateLimit-Remaining`, `Retry-After`
- 모든 요청·로그에 `trace_id`
- 비로그인 허용 API: 공개 조회 6개(`/campus/map`, `/buildings/{slug}`, `/experiments/{slug}`, `/experiments/{slug}/questions`, `/concepts`, `/concepts/{slug}` — 완전 공개, 인증 없음·CDN 캐시, D36)와 로그인 선택 API(퀴즈 채점·힌트 — 비로그인은 기록 저장 안 함, IP당 1분 30회 제한(`QUIZ_ANON_RATE_LIMIT_PER_MIN`)) — D13, D32, D36, D37. 시설 공개 API: `/golden-bell/events`, `/golden-bell/events/{id}`, `/golden-bell/events/{id}/results`(선택 인증: `me`), `/library/search`(IP당 1분 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`회, 기본 30), `/library/docs`, `/library/docs/{slug}`(CDN 캐시), `/control-room/metrics`(5초 캐시)
- 이메일 미인증 계정: 로그인과 학습 기록 저장은 가능. **AI(조교·지도교수)만 이메일 인증 필요** → 403 `EMAIL_NOT_VERIFIED` (D32)

## 1. Core API (`/api/v1`)
### 인증
성공 응답 `AuthSession` = `{access_token, token_type:"Bearer", expires_in, user: Me}`, `Me` = `{id, email, nickname, role, email_verified, auth_provider(local/google), created_at}`. 메일 링크의 1회용 토큰은 URL fragment(`#token=`)에 담는다.

| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| POST | `/auth/signup` | 이메일·비밀번호·닉네임 가입 → `201 AuthSession` + refresh 쿠키(자동 로그인, 미인증) + 인증 메일. 같은 이메일의 로컬 계정이 있으면 409 `EMAIL_TAKEN`. IP당 1분 20회 | 공개 |
| POST | `/auth/verify-email` | `{token}` → `200 {user}`. 1회용. 무효·만료·사용됨은 400 `VALIDATION_FAILED`(loc `token`, type `token_invalid`) | 공개 |
| POST | `/auth/verify-email/resend` | `{email}` → 항상 `202 {accepted:true}`, 인증되지 않은 로컬 계정에만 응답 뒤 발송. 계정 존재·인증 여부와 무관하게 같은 응답. IP당 1분 5회 + 같은 주소 1분 1회 | 공개 |
| POST | `/auth/login` | → `200 AuthSession` + refresh 쿠키. 미인증 계정도 로그인 가능 (`user.email_verified`). 없는 계정·틀린 비밀번호는 같은 401 `AUTH_INVALID_CREDENTIALS`. 이메일별 5회 실패 → 15분 423 `ACCOUNT_LOCKED`(`Retry-After`). IP당 1분 30회 | 공개 |
| GET | `/auth/google/start` | PKCE(S256)·state 생성, `oauth_state` 쿠키 설정 후 구글로 302. IP당 1분 20회 | 공개 |
| GET | `/auth/google/callback` | state 쿠키·Redis 확인(1회용) → refresh 쿠키**만** 설정하고 프론트 `/auth/google/done`(S06)으로 302. URL에 토큰을 넣지 않는다. 실패는 `/auth/google/done?error=AUTH_REQUIRED`. **구글이 `email_verified=true`를 준 경우 인증된 것으로 처리**. 로컬 계정과 연결하지 않음. IP당 1분 20회 | 공개 |
| POST | `/auth/refresh` | → `200 AuthSession` + 회전된 refresh 쿠키. `Origin`이 서비스 출처와 달라 403 `FORBIDDEN`, 쿠키 무효·폐기는 401 `AUTH_REQUIRED`(쿠키 삭제). 회전된 토큰 재사용 = 세션 전체 폐기 (동시 refresh는 10초 유예: access만, 쿠키 유지) | 쿠키 |
| POST | `/auth/logout` | refresh 세션 폐기 + 쿠키 삭제 → 204. Bearer 불필요(쿠키 + `Origin` 검사), 쿠키가 없거나 무효여도 204 | 쿠키 |
| POST | `/auth/password/forgot` | `{email}` → 항상 `202`, 로컬 계정에만 재설정 메일(30분·1회용) (계정 존재 여부와 무관하게 같은 응답). IP당 1분 5회 + 같은 주소 1분 1회 | 공개 |
| POST | `/auth/password/reset` | `{token, new_password}` → `200 {reset:true}`. 모든 refresh 세션 폐기·잠금 해제·이메일 인증 처리. 비밀번호 규칙 위반이면 토큰을 소비하지 않음. IP당 1분 10회 | 공개 |
| POST | `/auth/guest` | `{nickname}` → `201 {guest_token, guest_id, nickname, expires_at}` (3시간). IP당 1분 `GUEST_RATE_LIMIT_PER_MIN`회(기본 60, 0 = 제한 없음) | 공개 |
| POST | `/auth/test-token` | `{count≤1000, email_verified, ttl_minutes≤180}` → 부하 테스트용 access 대량 발급 + `X-Internal-Token` | **테스트 환경 전용, 운영에서 라우트 미등록** |

- 비밀번호: 8~128자, 영문·숫자 각 1자 이상, Argon2id(m=19MiB, t=2, p=1). 닉네임: NFKC·앞뒤 공백 제거 후 2~12자 한글·영문·숫자·`_`, 예약어·욕설 금지
- refresh 쿠키: `refresh_token`, HttpOnly, SameSite=Lax, `Path=/api/v1/auth`, 14일(회전마다 연장), `DOMAIN`이 https면 Secure
- 클라이언트 IP: `TRUSTED_PROXY_HOPS`(운영 2 = CloudFront → ALB)만큼 `X-Forwarded-For` 오른쪽에서 읽는다. ALB는 CloudFront 경유 요청만 받아야 한다

### 내 정보 / 내 연구실
| GET | `/me` → `Me` | PATCH `/me` `{nickname}` → `Me` | DELETE `/me` → 204 (소프트 삭제: 이메일·비밀번호 해시 NULL, 구글 연결 삭제, refresh 세션 전부 폐기) |
|---|---|---|---|

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/me/lab` | 진척도(`overall`, `buildings`), 최근 실험·약점 개념(각 최대 5), 지도교수 요약(`due_reviews_count` = 오늘의 복습 대상 개념 수, `next_review_at < 내일 0시(KST)`, D36). 로그인 |
| GET | `/me/progress` | 실험별 진행 상태 가벼운 목록 (`last_state` 없음), `?building_slug=`. 로그인 |
| GET | `/me/attempts` | 풀이 기록 (커서), `?experiment_slug=&is_correct=`. 로그인 |
| GET | `/me/submissions` | 내 학회 제출물 목록 (커서, limit 기본 20·최대 100, 도메인 키 `data.submissions`, `status`: `reviewing`/`accepted`/`rejected`, `review_note` 포함). 로그인 |

### 캠퍼스·실험
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/campus/map` | 연구동·시설 목록, 상태, 부지, 색. 완전 공개(인증 없음·개인화 없음·CDN 캐시, D36) |
| GET | `/buildings/{slug}` | 연구동 상세 + 실험 목록. 완전 공개(인증 없음·개인화 없음·CDN 캐시, D36) |
| GET | `/experiments/{slug}` | 타입, 기본 config, 콘텐츠(`experiments.content`), 개념. `status=published` 실험만, 그 외(draft·없는 slug)는 404 `NOT_FOUND` (D38). 완전 공개(인증 없음·개인화 없음·CDN 캐시, D36) |
| GET | `/experiments/{slug}/progress` | 이어하기용 내 진행 상태 (`last_state` 포함). 기록이 없으면 200 `status: not_started`. 로그인 |
| PUT | `/experiments/{slug}/progress` | `status`(`in_progress`·`completed`만) + `last_state` 저장. 상태는 뒤로 가지 않는다(`completed`면 유지하고 `last_state`·`last_visited_at`만 갱신). `best_score`·`attempts`는 서버가 계산 (03-database §5). 로그인 |
| GET | `/experiments/{slug}/questions` | 예측 퀴즈 (정답 제외). `source=content` 문제만(AI가 만든 문제는 지도교수 과제로만 제공), published 실험만·그 외 404 (D38). 완전 공개(인증 없음·개인화 없음·CDN 캐시, D36) |
| POST | `/questions/{id}/attempts` | `{answer, context, hint_level, elapsed_ms}` (`context`: `experiment`/`review`/`advisor`, 기본 `experiment`) → 채점 결과 + 정답(`correct_answer`) + 해설 (맞혔든 틀렸든 항상). `hint_level`은 답하기 전에 본 최대 힌트 단계(0~3). 로그인 선택 — 로그인: 저장 후 `events:attempt` 발행(이메일 인증 사용자만 — 지도교수가 AI이므로) / 비로그인: 저장 없이 결과만 |
| GET | `/questions/{id}/hints/{level}` | 힌트 1~3 (`has_next`). 로그인 선택 — 열람 기록은 따로 저장하지 않고 채점 제출의 `hint_level`로 남긴다 (D37) |
| GET | `/concepts` | 전체 개념 그래프 (T4 노선도). 개념마다 `prerequisite_slugs`, `?building_slug=`. 완전 공개(인증 없음·개인화 없음·CDN 캐시, D36) |
| GET | `/concepts/{slug}` | 개념 + 선행 개념 + 후속 개념(`next_concepts`) + 관련 실험. 완전 공개(인증 없음·개인화 없음·CDN 캐시, D36) |

### 지도교수
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/advisor/assignments` | 내 과제 목록 (커서, 최신순, 도메인 키 `assignments`, `?status=assigned/done/expired`) | 로그인 |
| GET | `/advisor/assignments/{id}` | 상세 + `simulator_config`(`type_key`별 실험 타입 스키마의 전체 설정) + 확인 문제 `questions`(`verified = true`·published 실험의 문제만, 최대 5, 정답 제외, 풀이는 `context=advisor`). 남의 과제·없는 id는 404 | 로그인 |
| POST | `/advisor/assignments/{id}/complete` | 본문 없음. `assigned`·`expired` → `done`(마감이 지나도 인정), 이미 `done`이면 그대로 200 (멱등) | 로그인 |
| GET | `/advisor/reviews/today` | 오늘 복습할 개념 (KST 날짜 기준, `next_review_at < 내일 0시(KST)`, `/me/lab`의 `due_reviews_count`와 같은 기준 — D36). `next_review_at` 순 최대 100 + `total`. 개념마다 관련 실험(최대 3)·복습 문제(최대 3, 풀이는 `context=review`) | 로그인 |
- 조회는 AI 호출이 아니므로 이메일 미인증 계정도 200(과제·복습이 없을 뿐). 지도교수 실행만 이메일 인증 사용자에게 일어난다(D32)
- Core는 과제·복습 일정을 읽기만 한다(완료 처리만 예외). 쓰는 곳은 AI `/internal/advisor/run`과 Worker 일일 작업(`due_at`이 지난 `assigned` → `expired`)뿐
- `simulator_config`는 AI가 저장 전에 `experiment_types.config_schema`로 검증한 **전체 설정**(`misconceptions[].config`와 같은 규칙). S13 `?assignment={id}`는 실험 기본 `config` 대신 이 값으로 연다. 완료 시각은 `updated_at`

### 도서관
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/library/search?q=&building_slug=&limit=` | 하이브리드 검색: Core → AI 내부 `/ai/v1/internal/search`(조교와 같은 검색 모듈, D43). `q` 1~100자, `limit` 기본 10·최대 20(커서 없음). 결과 = 실험 본문의 절 `{doc_slug, title, building_slug, heading, snippet, score}`. `mode` = `hybrid` / `keyword`(목업·질문 임베딩 실패·전체 AI 예산 초과면 trigram만 — 오류 아님). AI 서비스에 닿지 못하면 503 `AI_UNAVAILABLE`. IP당 1분 `LIBRARY_SEARCH_RATE_LIMIT_PER_MIN`회(기본 30) | 공개 |
| GET | `/library/docs` | 문서 색인: 건물별 published 실험 목록 (S21 첫 화면) | 공개·CDN 캐시 |
| GET | `/library/docs/{slug}` | 문서 = published 실험의 읽기 화면(slug = 실험 slug): 본문·출처(`experiments.sources`)·개념. draft·없는 slug는 404. 문서 테이블은 따로 없다 | 공개·CDN 캐시 |

### 라운지
| 메서드 | 경로 |
|---|---|
| GET / POST | `/lounge/posts` (`?category=&tag=&cursor=`) |
| GET / PATCH / DELETE | `/lounge/posts/{id}` (조회수는 Redis) |
| POST / DELETE | `/lounge/posts/{id}/like` |
| GET / POST | `/lounge/posts/{id}/comments` |
| DELETE | `/lounge/comments/{id}` |

### 학회장
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/conference/submissions` | 채택 목록 |
| POST | `/conference/submissions` | `{title, abstract, type_key, config}` → AI 1차 검수 |
| GET | `/conference/submissions/{id}` | 상세 (시뮬레이터로 불러오기) |

### 골든벨
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/golden-bell/events` | 예정·진행 중 회차(`scheduled`·`live`). `live` 먼저 → `scheduled_at` 순, 최대 20 | 공개 |
| GET | `/golden-bell/events/{id}` | 회차 정보 + 입장 링크 `join_url`(= `DOMAIN/golden-bell/{id}`, QR). `ended` 포함 | 공개 |
| POST | `/golden-bell/events/{id}/join` | 참가 등록 → `ws_ticket`(30초, 1회용) + `ws_path`. 회차가 `live`(start 이후)일 때만, 아니면 409 `INVALID_STATE`. **멱등**: 같은 사용자·게스트는 같은 참가자이고, 재연결할 때도 다시 호출해 새 티켓을 받는다(생존·점수 유지). `phase=waiting`에 처음 들어온 사람만 생존자, 첫 문제 뒤에 처음 들어오면 관전자. admin이 `{"mode":"host"}`로 호출하면 호스트 티켓(아니면 403) — G7은 `start` 뒤에 부른다. 처음 참가의 Redis 초기화(phase 확인 → `SADD alive` → `ZADD NX board 0` → `HSET nick`)는 Lua 하나. 주체당 1분 30회(`rl:gb_join:u:{user_id}`·`rl:gb_join:g:{guest_id}`), 참가자 상한 없음 | 로그인 또는 게스트(`Bearer <guest_token>`) |
| GET | `/golden-bell/events/{id}/results` | 최종 순위(커서, 순위순, 도메인 키 `rankings`, 관전자도 0점 참가자로 포함) + `me`. `status = ended` ∧ `finalized_at IS NOT NULL`일 때만 200(참가자 0명도 확정됨), 아니면 409 `INVALID_STATE`(`reason=not_finalized`). 만료·없는 게스트 토큰은 비인증(`me: null`) | 공개 (선택 인증 → `me`) |

### 관제실
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/control-room/metrics` | 요약 지표(S24): 서비스별 서버 수, Core 요청 수·p95·5xx 비율, 접속자(캠퍼스·골든벨), 캐시 상태·적중률, AI 모드·오늘 토큰, 스트림 대기·DLQ. 5초 캐시(`Cache-Control: public, max-age=5`). Prometheus에 닿지 못하면 그 값은 null(`source=redis_only`). 스트림 대기는 `lag`이 null·스트림 없음이면 0. `ai.mode`·`ai.budget_tokens`는 Core의 `LLM_MODE`·`AI_DAILY_BUDGET_TOKENS` — 운영에서 두 값을 Core·AI 태스크에 같이 넣는다(F-INFRA) | 공개 |
| POST | `/control-room/cache-toggle` | `{cache_enabled, duration_sec 10~120(기본 30)}` → Core 공개 조회의 응답 캐시를 끔(Redis `control:cache_off`, TTL 뒤 자동 복구, 그동안 `Cache-Control: no-store`). 끄고 켤 때 `metrics` 서버 캐시도 지운다. 검사 순서: 인증(401) → admin(403 `FORBIDDEN`) → 시연 환경(`CONTROL_ROOM_DEMO=1`, 기본 0. 아니면 403 `FORBIDDEN` `reason=demo_only`) | admin + 시연 환경 |
- `control:cache_off` 대상 = Core가 응답 캐시(`cache:*`)를 두는 공개 GET 전부: `/campus/map`, `/buildings/{slug}`, `/experiments/{slug}`, `/experiments/{slug}/questions`, `/concepts`, `/concepts/{slug}`, `/library/docs`, `/library/docs/{slug}`. `/control-room/metrics`는 대상이 아니고 스위치를 바꿀 때 지운다

### 관리자 (`role=admin`)
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/admin/golden-bell/events` | 회차 전체 목록 (커서, `?status=`) |
| POST | `/admin/golden-bell/events` | 회차 생성 + 문제 선택 `{title, scheduled_at, time_limit_sec(5~60, 기본 15), question_ids(1~30개, 출제 순서)}` → 201. 문제는 `golden_bell_ok`·`verified`·`choice`/`predict`/`ox`만. 수정·삭제 없음 |
| GET | `/admin/golden-bell/events/{id}` | 문제·정답 + 진행 상태(`live`) |
| GET | `/admin/golden-bell/questions` | 골든벨에 낼 수 있는 문제 풀(정답 포함, 커서, `?building_slug=`) |
| POST | `/admin/golden-bell/events/{id}/start` | 회차 시작: `scheduled`만 → `live`, `phase=waiting`(대기실·join 열림), `gb:{id}:answer_key` 준비. 동시에 `live` 1개는 DB 부분 UNIQUE 인덱스(`WHERE status = 'live'`, 마이그레이션 0007)로 보장 → 위반이면 409 `another_live` |
| POST | `/admin/golden-bell/events/{id}/next` | 다음 문제 공개: `waiting`·`reveal`이고 남은 문제가 있을 때만 → `phase=question`, 출제 = Redis `TIME`, 마감 = 출제 + 제한 시간 |
| POST | `/admin/golden-bell/events/{id}/reveal` | 정답 공개: 채점 대기(`answered` − `graded` − `failed`)가 0이 될 때까지 최대 3초 폴링 → 최종 판정 Lua(`question` ∧ Redis `TIME` > 마감 + `GB_ANSWER_GRACE_MS` ∧ 대기 0 → `reveal` + 탈락 처리). 마감 전 409 `not_closed`, 대기 남음 409 `grading_pending`(호스트가 다시 누름) |
| POST | `/admin/golden-bell/events/{id}/end` | 종료: `waiting`·`question`·`reveal` → `ended`. `question`에서 끝내면(안전밸브) 그 문제는 공개·탈락 없이 끝나고 이미 채점된 정답은 점수에 들어간다. `kind=end`는 같은 Lua에서 넣는다 → Worker 확정 저장 |
| GET / PATCH | `/admin/conference/submissions/{id}` | 승인·거절 (F-CONF 여유 시 기능, 아직 계약 없음) |
| GET | `/admin/content/sync` | 동기화 상태(A3): 대기 수, 최근 실패(`dlq:events:content` 10건), 마지막 결과(`content:sync:last`) |
| POST | `/admin/content/sync` | 콘텐츠 파이프라인 수동 실행 `{only?, force?}` → `events:content`(`type=sync`, `requested_by=admin`) → 202 `{message_id}` |
- 골든벨 진행 API(`start`·`next`·`reveal`·`end`)는 바뀐 진행 상태(`phase`, `seq`, `deadline_at`, `alive` …)를 돌려준다. 잘못된 순서는 모두 409 `INVALID_STATE`(`details.reason`), 같은 요청을 다시 보내도 409(멱등 아님). `next`·`reveal`·`end`의 검사와 변경은 Redis Lua CAS 하나 → 두 요청이 겹치면 둘째는 409. 규칙은 §3 골든벨 진행

## 2. AI Service (`/ai/v1`)
| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| POST | `/ta/chat` | 조교 질문, **SSE** | 로그인 + 이메일 인증 (게스트·비로그인·미인증 불가) |
| GET | `/ta/conversations/{id}` | 대화 기록 (메시지별 `cache_hit`. 토큰 수·지연 시간은 내려주지 않음) | 로그인 |
| GET | `/me/usage` | 오늘 사용량(`used_today`)·일일 한도(`daily_limit` = `AI_USER_DAILY_LIMIT`, 기본 30, KST 날짜 기준 — D36)·남은 횟수(`remaining`)·`ai_mode`(`mock`/`live`)·`budget_exceeded` | 로그인 |
| GET | `/health` | 서비스 상태 + `llm_mode` (비밀값 없음, ALB 헬스체크) | 공개 |
| GET | `/admin/llm-check` | GMS 연결 점검: 설정·연결·채팅·스트리밍·임베딩 차원 (06-ai.md §0). 항목마다 `{ok, detail, latency_ms}` | admin |
| POST | `/internal/advisor/run` | 지도교수 실행 `{user_id, trigger, attempt_id?, event_id?}`. `trigger`: `attempt`(`events:attempt`)/`golden_bell`(값만, 아직 보내지 않음)/`schedule`(Worker 일일 작업). 과제·복습 일정을 쓰는 유일한 곳이고, 과제 `simulator_config`는 실험 타입 스키마로 검증한 전체 설정. 같은 (사용자, 실험, 오개념)에 `assigned` 과제가 있으면 새로 만들지 않는다. `trigger=attempt` 순서: (1) 미인증·탈퇴 → `skipped not_verified` (2) **복습 간격 갱신은 상한·예산과 무관하게 항상**(같은 `attempt_id`는 한 번만) (3) 오답 분석·과제 배정에만 `ADVISOR_USER_DAILY_RUNS`(기본 20, KST)·`ai:budget`(지도교수 LLM 토큰)·중복 검사. 과제 단계를 건너뛰면 200 `status=skipped` + `reason`(`not_verified`·`daily_limit`·`budget_exceeded`·`duplicate`·`nothing_to_do`)이고 `reviews_updated`는 실제 갱신 수. 일시 장애(LLM·DB)는 503, `200 status=failed`는 영구 실패(설정 검증이 폴백까지 실패·루프 소진)에만. `attempt_id` 없는 `trigger=attempt`는 400. `cache_toggle` 과제는 만들지 않음 | 내부(Worker) |
| POST | `/internal/search` | 하이브리드 청크 검색 `{text, building_slug?, limit≤20}` → `{mode: hybrid/keyword, embed_model, hits}` (도서관, F-LIB). 질문 임베딩 토큰은 `ai:budget`, 임베딩 불가·예산 초과면 trigram만(`keyword`) | 내부(Core) |
| GET | `/internal/embed` | 현재 임베딩 모델 `{model, dim, ai_mode}` (LLM 호출 없음. 목업 `model: mock`) | 내부(Worker) |
| POST | `/internal/embed` | 콘텐츠 청크 임베딩 `{texts}` → `{model, dim, embeddings, tokens}` (입력 순서 유지). 64개·각 4,000자·합계 100,000자 넘으면 400 `VALIDATION_FAILED`, 임베딩 서버 장애·차원 불일치는 503 `AI_UNAVAILABLE`. 일일 AI 예산과 무관 (06-ai.md §1, F-TA-2) | 내부(Worker) |
| POST | `/internal/moderate` | 학회 제출물 검수. 요청은 `{submission_id}`만(같은 DB에서 읽음) → `decision`: `accepted`/`rejected`. AI를 쓸 수 없으면 503 `AI_UNAVAILABLE`이고 제출물은 `reviewing`으로 남음 | 내부 |

- **내부 API** (`/ai/v1/internal/*`): `X-Internal-Token` 헤더 필수(없거나 틀리면 403 `FORBIDDEN`), 외부(CloudFront)에서는 경로 자체가 차단된다. 호출은 내부 주소로만 (02-architecture.md 서비스 간 통신). 호출하는 쪽은 Worker(임베딩·지도교수)와 Core(도서관 검색)

요청:
```json
{ "experiment_slug": "cpu-scheduling", "conversation_id": null,
  "message": "왜 RR이 SJF보다 느려?", "hint_level": 1,
  "simulator_state": { "type": "cpu_scheduler", "t": 7,
    "config": { "algorithm": "RR", "quantum": 2,
                "processes": [{ "id": "P1", "arrival": 0, "burst": 14 }, { "id": "P2", "arrival": 1, "burst": 3 }] } } }
```
- `simulator_state`는 `11-experiment-types.md` 형식 `{type, config, t, ...}` (panel은 `t` 대신 `step`). `type` 필수, 4KB 이내 — 서버가 검증한다
SSE:
```
event: meta    data: {"conversation_id":"...","cache_hit":false}
event: token   data: {"text":"..."}
event: sources data: [{"experiment_slug":"cpu-scheduling","heading":"RR과 문맥 교환"}]
event: done    data: {"tokens_in":812,"tokens_out":164}
event: error   data: {"code":"AI_BUDGET_EXCEEDED","fallback_hint":"..."}
```

## 3. Realtime (`/rt/v1`, WebSocket)
### 공통 (F-RT)
- 메시지는 JSON 텍스트 프레임 하나에 평평하게: `{"type": "...", ...필드}` (예: `{"type":"move","building_slug":"os"}`). 아래 표의 payload 필드는 `type` 옆에 그대로 놓는다. 골든벨도 같은 규칙
- 수신 메시지: 1KiB 이하 텍스트, JSON 객체, `type`은 그 경로 표의 C→S type만. 모르는 추가 필드는 무시
- 핸드셰이크: 브라우저 `Origin`이 `DOMAIN`의 origin과 같아야 한다(없거나 다르면 HTTP 403). 종료 중인 서버는 HTTP 503. 브라우저에는 둘 다 닫기 코드 1006으로 보인다
- 연결 상한: 서버(인스턴스)마다 클라이언트 IP당 `RT_MAX_CONNECTIONS_PER_IP`개(기본 200, `0` = 제한 없음. 부하 테스트용). IP는 `TRUSTED_PROXY_HOPS` 규칙(§0)
- 수신 빈도: 연결마다 최대 10개 연속, 이후 초당 2개
- 유휴: 75초 동안 아무 메시지도 받지 못하면 서버가 닫는다 → 클라이언트는 25초마다 `ping`
- 닫기 코드

| 코드 | reason | 언제 | 클라이언트 |
|---|---|---|---|
| 1009 | `message_too_big` | 수신 메시지 1KiB 초과 | 버그. 자동 재접속 안 함 |
| 1011 | `internal_error` | 서버 처리 오류 | 백오프 후 재접속 |
| 1012 | `server_restart` | 서버 종료(드레이닝) | 0.5~3초 무작위 지연 후 재접속 (다른 서버로 붙는다) |
| 4400 | `bad_message` | JSON 아님, 허용하지 않는 type, 잘못된 필드, 바이너리 프레임 | 버그. 자동 재접속 안 함 |
| 4401 | `invalid_ticket` | 골든벨: 티켓 없음·만료·사용됨 | 바로 `join`으로 새 티켓 |
| 4403 | `forbidden` | 골든벨: 다른 회차의 티켓 | 버그. 자동 재접속 안 함 |
| 4408 | `idle_timeout` | 75초 동안 수신 없음 | 화면이 보일 때 재접속 |
| 4429 | `rate_limited` / `too_many_connections` | 수신 빈도 초과 / IP당 연결 상한 | 30초 이상 지나 재접속 |
| 4503 | `slow_consumer` | 클라이언트가 읽지 않아 송신 대기열(32개)이 참, 또는 한 번 보내는 데 5초 초과 | 바로 재접속 |
- 서버 종료 순서: SIGTERM → 새 연결 HTTP 503 → 기존 연결에 1012를 2초에 나눠 보냄 → 최대 8초 대기 → 그 서버의 접속자 집계 키 삭제 → 종료

### 골든벨 `wss://<domain>/rt/v1/golden-bell/{event_id}?ticket=<ws_ticket>`
- 접속: Core `join`이 준 `ws_path`. 티켓은 `GETDEL gb:ticket:{ticket}`으로 검증과 삭제를 한 번에 한다(30초, 1회용). §3 공통 규칙(Origin, IP당 연결 상한, 수신 1KiB·빈도, 유휴 75초, 종료 드레이닝)을 그대로 쓴다
- 시각: WS의 `*_ts`는 **epoch ms 정수**. 진행 판정에 쓰는 시각(`opened_ts`·`deadline_ts`, 답안 수신 시각, `reveal` 마감 판정)은 모두 **Redis `TIME`** 하나다(서버 간 시계 차이 없음). 시간을 담는 메시지의 `server_ts`는 그 메시지를 보내는 Realtime 서버의 시각이어도 된다 — 클라이언트가 자기 시계와의 차이를 보정해 카운트다운을 그리는 데만 쓰고 판정에는 쓰지 않는다. (HTTP API는 ISO 8601)
- 답·정답·선택 비율은 `choices` 배열의 **인덱스(0부터)**. `ox` 문제는 `choices = ["O", "X"]`(0 = 참)

| 방향 | type | 필드 (`type` 옆에 평평하게) |
|---|---|---|
| C→S | `answer` | `seq`, `answer`(선택지 인덱스), `answer_id`(UUID — 재전송 판별), `client_ts`(선택, 로그용 — 순위에 쓰지 않음) |
| C→S | `ping` | 없음. 25초마다. 서버가 `pong`으로 답한다 |
| S→C | `state` | `event_id`, `phase`, `seq`, `question_count`, `deadline_ts`(첫 문제 전·종료 후 null, `reveal` 단계는 직전 문제 값), `answer_grace_ms`, `server_ts`, `starts_at`(= `gb_events.scheduled_at`, ms), `online`, `alive`, `role`(`player`/`host`), `me`: `{participant_id, nickname, alive, score, answered}`(`answered` = 지금 문제에 냈는지. 호스트는 `me: null`) — 접속·재연결 직후 항상 먼저 보냄 |
| S→C | `question` | `seq`, `question_count`, `kind`, `body`, `choices`, `time_limit_ms`, `deadline_ts`, `server_ts` (정답 없음, 마감은 서버 시각) |
| S→C | `ack` | `answer_id`, `seq` — 접수됨(채점은 Worker가 나중에) |
| S→C | `rejected` | `answer_id`, `seq`, `reason`: `closed`(마감 + 유예 지남·문제 공개 중이 아님) / `stale_seq`(지금 문제가 아님) / `eliminated`(탈락·관전자) / `already_answered`(다른 `answer_id`로 이미 냄) / `invalid_answer`(`0 ≤ answer < choice_count`가 아님) / `not_player`(호스트). 연결은 유지한다. 형식 오류(필드 누락·타입 틀림)만 4400 |
| S→C | `reveal` | `seq`, `answer`(정답 인덱스), `explanation`, `distribution`(선택지별 인원, `choices` 순서 배열), `answered`, `correct`, `eliminated`(이번에 탈락한 수), `alive` |
| S→C | `eliminated` | `seq` — 이번 문제에서 탈락한 본인에게만(그 참가자의 모든 연결). 이후 관전 |
| S→C | `board` | `top`(최대 10, `{rank, nickname, score}`), `participants`, `me`: `{rank, score}`(호스트는 null) |
| S→C | `ended` | `rank`, `score`(호스트는 null), `participants` — 보낸 뒤 서버가 1000 `event_ended`로 닫는다 |
| S→C | `host_stats` | (호스트만, 1초마다) `seq`, `answered`, `alive`, `online`(서버별 합), `distribution`(실시간 선택 비율), `answers_per_sec`(서버별 합), `servers`(최근 10초 안에 갱신한 Realtime 서버 수), `p95_ms`(답안 수신 → `ack`, 서버별 p95의 최댓값), `lost`(공개한 문제들의 채점 실패 `failed:{seq}` 합) |
| S→C | `pong` | `server_ts` |
- 접속 직후 순서: `state` → (단계가 `question`·`closed`·`reveal`이면) 지금 문제의 `question` → (`reveal`이면) `reveal` → (`seq ≥ 1`이면) `board` → (`ended`면) `ended` 후 닫음
- `board`는 플레이어에게 정답 공개 직후·접속 직후, 호스트에게 1초마다 보낸다
- 서버별 집계: Realtime 서버마다 1초에 한 번 `gb:{id}:stats:{instance}` Hash `{online, answers_per_sec, p95_ms}`(TTL 10초)를 쓰고 `gb:{id}:instances` Sorted Set(점수 = Redis `TIME` ms)을 갱신한다. 합산은 최근 10초 안의 서버만: `online`·`answers_per_sec` = 합, `p95_ms` = 최댓값, `servers` = 서버 수. `KEYS`·`SCAN`은 쓰지 않는다. `alive` = `SCARD gb:{id}:alive`
- 같은 참가자의 연결이 여러 개여도 끊지 않는다(답안은 문제당 1회만 받으므로). `eliminated`·`board`·`ended`·`state.me`는 같은 `participant_id`의 **모든** 연결에 보낸다
- 닫기 코드: §3 공통 표 + 골든벨 전용 4401 `invalid_ticket`·4403 `forbidden`, 그리고 1000 `event_ended`(`ended`를 보낸 뒤. 재접속 안 함, G6은 `/results`)
- 재접속: 항상 `join`을 다시 불러 새 티켓 → 접속 → `state`로 재동기화(생존·점수 유지)
  - 1006·1011·4503: 0.5 → 1 → 2 → 4 → 최대 8초(±50% 지터) 백오프 / 1012: 0.5~3초 무작위 / 4401: 바로 / 4429: 30초 이상 / 4400·1009·4403·1000: 재접속 안 함
  - `ping` 뒤 10초 안에 `pong`이 없으면 끊긴 것으로 보고 재접속한다(플레이어는 1초 주기 메시지가 없어 캠퍼스의 "5초 무수신" 규칙을 쓰지 않는다)

### 골든벨 진행 (D31 + 계약 2차)
**상태(phase)**: `waiting` → `question` → `closed` → `reveal` → (`question` …) → `ended`

| 항목 | 규칙 |
|---|---|
| 진행 주체 | **호스트가 수동으로 진행**한다. G7의 버튼 = 관리자 API(`start`/`next`/`reveal`/`end`). Core가 `gb:{id}:state`를 바꾸고 `gb:{id}:broadcast`로 신호만 보낸다 → 모든 Realtime 서버가 Redis에서 최신 값을 읽어 자기 접속자에게 전달(§4 `gb:{id}:broadcast`) |
| 상태 전이 | `start`: `scheduled` → `live`·`waiting` / `next`: `waiting`·`reveal`이고 남은 문제가 있을 때 → `question`(seq + 1, 출제 = Redis `TIME`, 마감 = 출제 + 제한 시간) / `reveal`: `question`이고 마감 + 유예가 지났고 채점 대기 0일 때 → `reveal` / `end`: `waiting`·`question`·`reveal` → `ended`. 그 밖은 409 `INVALID_STATE` |
| 동시성 | `next`·`reveal`·`end`의 상태 검사와 변경은 Redis Lua CAS 하나(조건이 어긋나면 아무것도 바꾸지 않고 409, 겹친 둘째 요청도 409). `start`의 "동시에 `live` 1개"는 DB 부분 UNIQUE 인덱스(`gb_events` `WHERE status = 'live'`, 마이그레이션 0007) → 위반이면 409 `another_live`. `end`의 `XADD kind=end`도 같은 Lua 안 → 스트림에서 모든 답안 뒤에 온다 |
| 마감·시계 | 타이머가 아니라 **Redis `TIME`(ms) 비교** — `opened_ts`·`deadline_ts`(`next`), 답안 수신 시각(답안 Lua), `reveal` 마감 판정이 모두 같은 시계. 화면 카운트다운은 `deadline_ts` 기준이고, 답안은 수신 시각 ≤ `deadline_ts` + `GB_ANSWER_GRACE_MS`(기본 500, 0~5000, 0 = 유예 없음)까지 받는다(마지막 순간에 누른 답의 네트워크 지연 보정). `closed`는 phase=`question`이면서 시각 > `deadline_ts`일 때 계산한다(Realtime 서버 메모리에 타이머를 두지 않는다 → 서버가 죽어도 진행 상태는 Redis에 남는다) |
| 참가 | `live`일 때만 `join`. `waiting`에 처음 들어온 사람만 생존자(`gb:{id}:alive`), 첫 문제 뒤에 처음 들어오면 관전자(점수 0, 답안 불가). 처음 참가의 Redis 초기화(phase 확인 → `SADD alive` → `ZADD NX board 0` → `HSET nick`)는 Lua 하나. 모든 참가자(관전자 포함)는 `board`에 0점으로 들어가고 `rankings`·`participant_count`에 포함된다. 참가자 상한은 두지 않는다(게스트를 계속 새로 만들면 막을 수 없다 — 위험 메모) |
| 선택지·정답 | `ox` → `choices = ["O","X"]`, 정답 참 → 0, 거짓 → 1 / `choice`·`predict` → 정답 = `choices.index(answer)`. Core가 `start` 때 `gb:{id}:answer_key`(seq → 정답 인덱스)를 만들고 Worker는 여기서 읽는다(없으면 DB `gb_questions JOIN questions`). 플레이어에게 보내지 않는다. `next` 때 `state.choice_count` = 선택지 수 |
| 답안 접수 | Realtime이 Lua 하나로 원자적으로: phase=`question` → seq 일치 → 수신 시각(Redis `TIME`) ≤ 마감 + 유예 → 생존자 → `0 ≤ answer < choice_count`(아니면 `invalid_answer`) → `HSETNX gb:{id}:answered:{seq}`(참가자 → `answer_id`) → `XADD gb:{id}:answers` → `HINCRBY gb:{id}:dist:{seq}` → `ack`. 이미 낸 참가자가 같은 `answer_id`로 다시 보내면 `ack`만 다시, 다른 `answer_id`면 `rejected already_answered`. 답안 Lua와 `reveal` 판정 Lua는 같은 `TIME`으로 phase·마감을 보고 Redis가 스크립트를 하나씩 실행하므로, `ack`를 받은 정답이 탈락하는 경쟁이 없다 |
| 채점 | Worker (§4). 유예 구간에 들어온 답도 정상 채점한다. 응답 시간 `latency_ms` = max(0, 수신 − 출제) |
| 정답 공개 | 채점 대기(`HLEN answered:{seq}` − `SCARD graded:{seq}` − `SCARD failed:{seq}`)가 0이 될 때까지 최대 3초 폴링한 뒤, 최종 판정(phase = `question` ∧ `TIME` > 마감 + 유예 ∧ 대기 0)과 phase 전환·탈락 계산을 **Lua 하나**로 원자 실행한다. 대기가 남으면 공개하지 않고 409 `grading_pending` → 호스트가 다시 누른다(일부만 채점된 채로 탈락시키지 않는다). 공개하면 `alive` − `correct:{seq}` = 탈락(오답·미응답·채점 실패), `gb:{id}:eliminated`에 그 seq를 남긴다. `reveal` 단계의 `deadline_ts`는 직전 문제 값 그대로 |
| 점수·순위 | 점수 = 맞힌 개수. 누적 응답 시간 = 맞힌 답의 `latency_ms` 합. 순위 = 1 + (나보다 점수가 높거나, 같은 점수에 누적 시간이 짧은 사람 수) → 둘 다 같으면 같은 순위(1, 2, 2, 4). `board` 점수 z = 맞힌 수 × 10⁷ − 누적 ms이므로 순위 = 1 + `ZCOUNT board (z +inf`. 역산(z ≥ 0): `final_score = ceil(z / 10⁷)` = `(z + 10⁷ − 1) // 10⁷`(정수 연산), `total_latency_ms = final_score × 10⁷ − z`. 누적 ms는 최대 30문제 × (60초 + 5초) < 10⁷이라 섞이지 않는다(그래서 `GB_ANSWER_GRACE_MS` ≤ 5000) |
| 탈락자 | `eliminated` 수신 후 관전 (문제·정답 공개·순위표는 계속 받고 답안은 `rejected eliminated`). 패자부활은 여유 시 |
| 호스트 | admin의 호스트 티켓으로 접속. 답안 불가, `board`·`host_stats`(전체 선택 비율 포함)를 1초마다 받는다 |
| 종료 | `end` → Core가 Lua 하나로 `phase=ended` + `gb:{id}:answers`에 `kind=end` → `ended` 신호 → Worker가 앞선 답안을 모두 처리한 뒤 최종 점수·순위·탈락 seq와 `gb_events.finalized_at`을 한 트랜잭션으로 저장 → `/results` 열림 → 회차 키 TTL 1일(목록은 03-database.md) |
| 서버 장애 | 클라이언트는 자동 재연결(`join` → 새 티켓) → `state`로 복구. 진행 상태는 전부 Redis |

### 캠퍼스 접속자 `wss://<domain>/rt/v1/campus`
| 방향 | type | payload |
|---|---|---|
| C→S | `move` | `{building_slug}` — 건물 slug 또는 `null`(건물 밖). 필드 필수 |
| C→S | `ping` | 없음. 응답 없음. 권장 주기 25초 (유휴 75초) |
| S→C | `presence` | `{counts: {os: 34, ...}, total}` — 1초마다 전송 |
- **인증 없음(공개)**: 비로그인도 지도를 본다(D13). 티켓이 필요 없고, 주고받는 것은 익명 숫자뿐. 남용은 §3 공통의 Origin·IP당 연결 상한·수신 빈도·크기 제한으로 막는다
- `building_slug`: 형식 `[a-z0-9][a-z0-9-]{0,63}`이 아니거나 문자열·`null`이 아니면 4400. 형식은 맞는데 DB `buildings`에 없는 slug는 `null`로 센다(연결 유지. 서버는 건물 목록을 60초마다 다시 읽는다)
- `presence`
  - `counts`: 인원이 1명 이상인 건물만. 없는 건물은 0
  - `total`: 캠퍼스 WS에 연결된 전체 인원(건물 밖 포함). 모든 서버의 합
  - 접속 직후 마지막 집계를 바로 한 번 보내고, 그 뒤 1초마다 보낸다(바뀌지 않아도 보냄)
  - `move`는 다음 1초 집계에 반영된다 (개별 이동은 방송하지 않음)
- 재접속: 클라이언트는 5초 동안 아무 메시지도 받지 못하면 연결이 끊긴 것으로 보고 다시 연결한다. 닫기 코드별 동작은 §3 공통 표
- 집계: 서버마다 1초에 한 번 자기 인원을 `presence:inst:{instance}`에 쓰고, 최근 10초 안에 갱신한 서버들의 값을 Redis에서 직접 더한다(Pub/Sub·리더 없음, 03-database.md Redis 키)

## 4. 내부 이벤트 (Redis Streams)
| 스트림 | 발행 → 소비 | 소비자 그룹 | 용도 |
|---|---|---|---|
| `gb:{id}:answers` | Realtime(답안)·Core(`end`) → Worker | `gb-grader` | 채점, 순위 갱신, 일괄 저장 |
| `events:attempt` | Core → Worker | `advisor` | 지도교수 분석 트리거 |
| `events:content` | CI·관리자(`/admin/content/sync`) → Worker | `content-sync` | 콘텐츠 반영 + 재임베딩 |
| `events:views` | Core → Worker | — | 조회수 주기 반영 (라운지, 아직 계약 없음) |
- 소비자 그룹 사용, 실패 메시지는 재시도 후 `dlq:*`로. 필드는 모두 문자열
- `events:attempt` 메시지 (Core `POST /questions/{id}/attempts`)
  - `attempt_id`, `user_id`, `question_id`, `is_correct`(`1`/`0`), `context`(`experiment`/`review`/`advisor`) — 모두 필수. `type` 필드는 없다
  - 발행: `quiz_attempts`를 커밋한 뒤, 이메일 인증 사용자만(D32). 발행 실패(Redis 오류)는 로그만 남기고 채점 응답은 성공(기록은 이미 저장됨)
  - 소비자 그룹 `advisor`: Worker가 메시지마다 AI `POST /ai/v1/internal/advisor/run {user_id, trigger: "attempt", attempt_id}`를 부른다. 200(`completed`·`skipped`·`failed` 모두) → ACK — `failed`는 영구 실패라 다시 해도 같고 `agent_runs`에 남는다. 400·필드 누락·형식 오류 → 바로 `dlq:events:attempt`. 403·503(일시 장애: LLM·DB)·그 밖의 5xx·연결 실패·시간 초과 → pending으로 두고 다음 처리(XAUTOCLAIM, 60초 유휴)에서 재시도, 3회 재시도 후 DLQ (`events:content`와 같은 규칙)
  - 순서는 보장하지 않는다. 같은 메시지를 두 번 처리해도 AI가 중복 과제를 만들지 않는다(같은 사용자·실험·오개념의 `assigned` 과제가 있으면 건너뜀)
  - 길이: Worker가 주기적으로 `XTRIM events:attempt MAXLEN ~ 100000`
  - 부하 테스트(`quiz.js`)는 `email_verified=false` 토큰을 써서 지도교수 실행을 만들지 않는다
- `gb:{id}:answers` 메시지
  - `kind=answer`(Realtime 답안 Lua): `participant_id`, `seq`, `answer`(선택지 인덱스), `answer_id`, `latency_ms`(max(0, 수신 − 출제), 둘 다 Redis `TIME`), `received_at`(epoch ms, Redis `TIME`), `instance`
  - `kind=end`(Core `end` Lua): 다른 필드 없음. 같은 Lua에서 `phase=ended`로 바꾸므로 그 회차의 모든 답안 뒤에 온다
  - 소비자 그룹 `gb-grader`는 Core가 `start` 때 만든다(`XGROUP CREATE … $ MKSTREAM`). Worker는 `gb:active`(진행·정리 중인 회차 ID Set)에 있는 회차의 스트림을 읽는다
  - 채점(Lua, Redis 먼저): `SADD gb:{id}:graded:{seq}`가 1일 때만 → 정답(`gb:{id}:answer_key`의 그 seq, 없으면 DB `gb_questions JOIN questions`)이면 `SADD correct:{seq}` + `ZINCRBY board (10⁷ − latency_ms)`. 이미 채점한 답이면 아무것도 하지 않는다 → 같은 메시지를 두 번 처리해도 결과가 같다
  - 저장(따로): 채점한 메시지를 버퍼에 모아 `gb_answers`를 500건 또는 1초마다 일괄 `INSERT … ON CONFLICT DO NOTHING` 한 뒤 XACK. DB 실패는 `graded`를 막지 않는다(채점은 이미 Redis에 반영 → `reveal`이 기다리지 않음). DB 오류는 pending으로 두고 재시도, 3회 후 DLQ
  - 채점 자체를 못 하는 메시지(형식 오류 등)는 바로 `dlq:gb:{id}:answers`로 보내고, `participant_id`·`seq`를 읽을 수 있으면 `SADD gb:{id}:failed:{seq}` → 채점 대기 = `HLEN answered:{seq}` − `SCARD graded:{seq}` − `SCARD failed:{seq}`, G7 `host_stats.lost` = 공개한 문제들의 `failed` 합
  - `kind=end` (Worker 여러 대여도 안전하게):
    1. 자기 버퍼를 먼저 flush·XACK한다
    2. 그 회차 그룹의 다른 pending(`XPENDING`, 이 `kind=end` 제외)과 `lag`이 모두 0일 때만(= 앞선 답안이 모두 채점·저장된 뒤) 다음으로 간다. 아니면 ACK하지 않고 짧게(1초) 뒤 다시 확인한다
    3. 최종 저장 한 트랜잭션: `board`의 z로 `final_score = (z + 10⁷ − 1) // 10⁷`, `total_latency_ms = final_score × 10⁷ − z`, 경쟁 순위 `final_rank`, `gb:{id}:eliminated`로 `eliminated_at_seq`(관전자·끝까지 생존은 null)를 `gb_participants`에 쓰고 `gb_events.finalized_at`(+ `status = ended`)을 기록 → `/results` 열림. 다시 실행해도 같은 값으로 덮어쓴다(멱등)
    4. 회차 키에 TTL 1일(03-database.md 목록), `dlq:gb:{id}:answers`는 TTL 7일 → `SREM gb:active {id}` → `kind=end` XACK
- `gb:{id}:broadcast` (Pub/Sub, Core → 모든 Realtime 서버) — 내부 계약
  - 메시지 = JSON `{"kind": "state"|"question"|"reveal"|"ended", "seq": n}`만. 값은 싣지 않는다
  - 받은 서버는 `gb:{id}:state`(와 필요한 키: `board`·`nick`·`eliminated`·`dist`)에서 **최신 값**을 읽어 자기 접속자에게 보낸다 → 방송이 유실·중복·역순이어도 Redis가 원천이다
  - `reveal`: 이번 탈락자 = `HMGET gb:{id}:eliminated <자기 서버 접속 참가자들>`의 값이 그 seq인 참가자 → `eliminated`. 이어서 `board`
  - `eliminated`·`board`·`ended`·`state.me`는 같은 `participant_id`의 **모든** 연결에 보낸다
- `events:content` 메시지: `type=sync`(필수), `only`(건물 slug, 선택), `force`(`0`/`1`, 선택), `ref`(git sha, 로그용), `requested_by`(`ci`·`admin`, 로그용)
  - 소비자 그룹 `content-sync`. 검증 실패·충돌·잘못된 메시지는 바로 `dlq:events:content`로, 그 밖의 오류는 3회 재시도 후 DLQ
  - 동기화가 커밋되면 Worker가 이어서 RAG 청크 조정을 한다(06-ai.md §1). 조정 실패는 메시지 결과를 바꾸지 않는다(ACK, DLQ 아님) — Worker 루프가 백오프·30분 주기로 다시 조정
  - 결과 보고서가 있는 처리(`ok`·`invalid`·`conflict`, 바뀐 수·경고·오류 수)만 Worker가 Redis `content:sync:last`에 덮어쓴다(필드·인코딩은 03-database.md) → A3 `GET /admin/content/sync`. 보고서가 없는 실패(형식 오류·재시도 초과)는 `dlq:events:content`(→ `recent_failures`)에만
  - 대기 수(A3 `pending`, 관제실 `queues[].pending`) = 그룹의 lag + pending. `XINFO GROUPS`의 `lag`이 null이거나 스트림·그룹이 없으면 0
  - 관리자 요청(`POST /admin/content/sync`)은 `ref` 없이 `requested_by=admin`
