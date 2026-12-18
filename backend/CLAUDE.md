저장소 루트 AGENTS.md를 먼저 읽는다.

# backend/ 에이전트 규칙

## 앱 경계
- 작업 지시서의 `[범위]`에 적힌 자기 담당 앱(`backend/apps/<앱>/`)만 수정한다.
- 모든 앱은 `config/settings/base.py`의 `PROJECT_APPS`에 등록돼 `config/urls.py`·`config/asgi.py`에 연결되어 있으므로 각 앱 파일만 채운다. 각 앱 `urls.py`의 `app_name`을 유지한다.
- v1 디렉토리(`services/`, `packages/`, `apps/web/`)를 참고하더라도 import하거나 경로에 의존하지 않는다.

## 공용 영역 · 마이그레이션 🔒
- `backend/config/`, `backend/apps/common/`, `backend/conftest.py`, `backend/pyproject.toml`, `backend/uv.lock`, `backend/requirements.txt`, `backend/Dockerfile`은 공용 영역이다.
- 공용 영역과 모든 Django 마이그레이션(`*/migrations/*.py`)은 **조장(A)의 작업 지시서가 `[범위]`로 명시할 때만** 수정·생성한다.
- `VectorField`, `trgm_ops`(`gin_trgm_ops`·`gist_trgm_ops`), `Trigram*`을 사용하는 마이그레이션은 반드시 `dependencies`에 `("common", "0001_enable_pg_extensions")`를 넣는다(`test_structure.py`가 강제한다). 운영/RDS에서는 마스터 계정이 `vector` 확장을 사전 생성한다.
- 범위 밖 수정이 필요하면 직접 고치지 말고 완료 보고의 "변경 요청"에 남긴다.

## API · 권한 · 공용 기반 규칙
- **끝 슬래시 없음 (D54)**: `APPEND_SLASH=False`다. 모든 REST 경로는 끝 슬래시 없이 작성하고 DRF 라우터는 `DefaultRouter(trailing_slash=False)`를 쓴다. WebSocket 경로(`/ws/health/` 등)는 끝 슬래시를 유지한다.
- **파서·CSRF (M1)**: DRF 전역 `DEFAULT_PARSER_CLASSES`는 `JSONParser`만 허용한다. 파일 업로드 등 `multipart/form-data`가 필요한 뷰만 뷰 단위로 `parser_classes`를 명시적으로 연다.
- **권한·인증 (D58)**: `DEFAULT_AUTHENTICATION_CLASSES`는 `apps.common.authentication.BearerAuthentication`(simplejwt `JWTAuthentication` 상속, 매 요청 DB에서 활성 사용자 조회)을 사용한다. 골든벨 게스트 허용 뷰는 `GuestTokenAuthentication`(필수) 또는 `OptionalGuestTokenAuthentication`(만료·없는 게스트 토큰을 비인증으로 처리, `results`용)을 사용하고, **반드시 `BearerAuthentication` 앞에 배치한다**(`[GuestTokenAuthentication, BearerAuthentication]`; 뒤에 두면 `BearerAuthentication`이 점 없는 토큰을 먼저 401로 거부한다). 게스트 인증 뷰에서 실사용자 판정은 `getattr(request.user, "is_guest", False)` 또는 `isinstance(request.user, User)`로 한다(`is_authenticated`는 게스트도 `True`). 조교 API(게스트 403 `GUEST_NOT_ALLOWED`)는 `AssistantBearerAuthentication`을 사용한다. 공용 권한 클래스(`apps.common.permissions.IsEmailVerified`, `IsAdminRole`, `IsAuthenticatedOrGuest`)를 재사용한다. API 권한 판정은 `user.role`만 쓴다(`is_staff`를 직접 보지 않는다). 역할 변경은 `User.objects.set_role(user, role)`을 사용한다. `User.save()`와 DB `CheckConstraint`가 `is_staff = (role == "admin")` 및 `is_superuser → role == "admin"`을 강제한다. `accounts.User`는 `bulk_create()`를 금지한다(시드·이관도 매니저 경유).
- **요청 제한·클라이언트 IP**: 공용 `apps.common.ratelimit.enforce_rate_limit()` / `enforce_ip_rate_limit()`과 `apps.common.client_ip.get_client_ip()`(`TRUSTED_PROXY_HOPS` 적용)을 사용한다.
- **정적·미디어 파일**: 정적 파일은 `whitenoise`로 서빙하며, 컨테이너 `/app/backend`는 root 소유 읽기 전용이므로 `MEDIA_ROOT`는 운영(F-INFRA)에서 S3로 전환한다.
- **성공 응답**: `EnvelopeJSONRenderer`가 모든 비어 있지 않은 2xx 응답을 `{"data": ..., "meta": {...}}`로 감싼다(204는 빈 본문). 커스텀 `meta`가 필요할 때만 `envelope_response()`를 사용한다.
- **에러 처리**: `apps.common.exceptions`의 공용 예외(`ApiError`, `ValidationFailed`, `AuthRequired`, `Forbidden`, `NotFound`, `Conflict`, `AccountLocked`, `RateLimited`, `ServiceUnavailable`)와 `ErrorCode` 대문자 코드만 쓴다.
- **페이지네이션**: 목록 API는 기본 `DomainCursorPagination`을 사용하고 뷰에 `pagination_domain_key`를 지정한다.
- **Redis 키 규칙**: 모든 앱 코드는 `apps.common.redis.get_redis()`(동기) 또는 `get_async_redis()`(Channels 비동기)로 연결을 재사용하고, **모든 Redis 키(Lua 스크립트의 `KEYS` 포함)를 반드시 `apps.common.redis.rkey(*parts)`로만 만든다.** 단, Lua 안에서 동적 키를 만들어야 할 때는 `rkey()`로 만든 접두사를 `ARGV`로 넘긴다(단일 Redis 전제, 예: 라운지 조회수 flush). `FLUSHDB`·`FLUSHALL` 금지.
- **모델 타임스탬프 (D62)**: 모든 신규 도메인 모델은 `apps.common.models.TimeStampedModel`(`created_at`, `updated_at`, UTC)을 상속한다(`03-database.md` §0). 추상 모델이므로 자체 마이그레이션은 없으며, 기존 `accounts`·`goldenbell` 모델은 그대로 유지한다.
- **공용 공개 GET 응답 캐시 (D54 · D62)**: D54 공개 GET allow-list 9개(`/campus/map`, `/buildings/{slug}`, `/experiments/{slug}`, `/experiments/{slug}/questions`, `/concepts`, `/concepts/{slug}`, `/concepts/{slug}/videos`, `/library/docs`, `/library/docs/{slug}`)는 `apps.common.cache`의 `@cached_public_get(scope, query_params=(...))` 또는 `cached_response(request, scope, builder, query_params=(...))`를 사용한다(Django `CACHES`·`django_redis` 직접 사용 금지). 키는 `rkey("cache", scope, hash)`이고 scope는 소문자로 시작한다(`campus`·`labs`·`library`). **`query_params`에 뷰가 실제로 읽는 쿼리 파라미터만 적는다**(예: `/concepts` → `("building_slug",)`, 없으면 생략). 목록에 없는 파라미터, **같은 파라미터의 반복**(`?building_slug=os&building_slug=os`), 128자를 넘는 값이 오면 캐시를 건너뛰고, 512KB를 넘는 본문과 2xx가 아닌 응답은 저장하지 않으며, `rkey("control", "cache_off")`가 있으면 읽기·쓰기를 모두 건너뛴다. 캐시하는 뷰는 **`authentication_classes = []` + `permission_classes = [AllowAny]`**로 두고 개인화 응답을 만들지 않는다(인증된 요청·게스트의 응답은 도구가 저장하지 않는다). 데코레이터는 **가장 안쪽**(APIView `get` 메서드 바로 위, 함수 뷰는 `@api_view` 아래)에 단다. 기본 TTL은 `settings.PUBLIC_CACHE_TTL_SEC`(60초)다. 데이터를 바꾸는 쪽은 커밋 뒤(`transaction.on_commit`) `invalidate(scope)` 또는 `invalidate()`를 부르며, 최대 TTL만큼 늦게 반영될 수 있다. **테스트에서는 루트 `backend/conftest.py`가 테스트마다 `cache:*`와 끄기 플래그(`control:cache_off`)를 비운다.** 따라서 앱 테스트는 끄기 플래그를 켜고(`get_redis().set(cache_off_key(), "1", ex=30)`) 정리하지 않아도 되며, `delete_by_prefix`를 직접 쓰지 않는다. 관제실 지표 테스트는 `metrics:*`를 실행 접두사 안에서 직접 정리한다(캐시 규칙의 예외).
- **WebSocket · 실시간 공통 (F-RT, D42 · D60)**: 모든 도메인 WS consumer는 `apps.common.ws.base.GuardedWebsocketConsumer`를 상속하고 닫기 코드는 `apps.common.ws.codes`만 사용한다. IP당 연결 상한(`RT_MAX_CONNECTIONS_PER_IP`), 인스턴스 ID(`ws_runtime.instance_id`), SIGTERM 드레이닝(`ws_runtime.drain()`)은 `apps.common.ws.runtime.ws_runtime`이 프로세스 단위로 공유한다(캠퍼스·골든벨 합산). 서버 실행은 SIGTERM 드레이닝(503/1012)과 slow consumer(4503)가 포함된 `python -m config.daphne_server`를 사용한다.
- **AI 프록시 클라이언트 · 가드 (F-TA-1, D47 · D52 · D61)**: GMS(OpenAI 호환) 호출은 Django/Celery에서 직접 하지 않고 `apps.assistant.proxy` (`get_embed_model`, `embed`, `chat`, `stream_chat`, `llm_check`)를 통해서만 내부 `ai-proxy/`로 보낸다(`X-Internal-Token`·`X-Request-ID` 자동 전달, 429→`AI_BUDGET_EXCEEDED`, 503·연결/타임아웃→`AI_UNAVAILABLE` 매핑). 가드는 `apps.assistant.guards`를 사용한다: 사용자 분당 제한(`enforce_ai_rpm`, `rl:ai_chat:{user_id}`), 사용자 일일 한도(`take_daily_question`·`refund_daily_question`·`used_today`, `ai:usage:{user_id}:{YYYYMMDD KST}`), 전체 일일 예산 조회(`is_budget_exceeded`, `ai:budget:{YYYYMMDD KST}` **읽기 전용** — 쓰기·정산은 `ai-proxy/` 전용). `LLM_MODE=live` 운영 설정에서는 `INTERNAL_API_TOKEN`이 필수이며, `REDIS_KEY_PREFIX`는 Django와 `ai-proxy/`가 반드시 같은 값을 쓴다.
- **Celery (D56)**: 작업 본문은 순수 서비스 함수로 작성하고 Celery 태스크는 얇은 래퍼로 둔다. DB 커밋 이후 발행은 `apps.common.tasks.publish_on_commit()`, 영구 실패 기록은 `apps.common.tasks.record_dlq()`를 사용한다. Celery 로그 레벨은 `-l`이 아니라 `LOG_LEVEL` 환경 변수로 조절한다.
- **시간·로그**: KST 날짜 경계는 `apps.common.time.service_date()` / `kst_now()`로만 계산한다. 로그에 비밀값·토큰·비밀번호·이메일 원문·쿼리 문자열을 남기지 않는다.

## 테스트 규칙
- 새 기능마다 `apps/<앱>/tests/`에 정상 경로뿐 아니라 권한(401·403)·검증 실패(400)·충돌(409) 테스트를 추가한다.
- 테스트 코드에 비밀처럼 보이는 리터럴을 쓰지 않는다(gitleaks 통과를 위해 `secrets.token_urlsafe()` 사용).
- 테스트 DB(`campus_test_*`)와 실행별 Redis 키 접두사(`settings.REDIS_KEY_PREFIX`)만 사용하며 메인 DB `campus`와 `FLUSHDB`/`FLUSHALL`은 절대 금지한다. 공용 응답 캐시(`cache:*`)와 끄기 플래그(`control:cache_off`)는 루트 `conftest.py`의 autouse fixture가 테스트마다 비우므로 앱 테스트가 따로 지우지 않는다(끄기 플래그를 켠 테스트도 정리 불필요).
- 완료 전 최소 검증: `ruff check .`, `ruff format --check .`, `makemigrations --check --dry-run`, `pytest`, `spectacular --validate --fail-on-warn`.
