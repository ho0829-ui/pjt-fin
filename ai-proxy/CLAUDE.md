저장소 루트 AGENTS.md를 먼저 읽는다.

# ai-proxy/ 에이전트 규칙 (D47 · D52 · D61)

소유: A 최재호 (F-TA). 내부 전용 FastAPI GMS 프록시다.

## 절대 경계
- **DB 접근 금지**: PostgreSQL에 연결하지 않는다. 모델·마이그레이션·ORM을 두지 않는다.
- **`user_id` 모름**: 사용자 인증·이메일 인증·분당 제한(`rl:ai_chat`)·사용자 일일 한도(`ai:usage`)·RAG 검색·의미 캐시·대화 저장은 모두 Django(`backend/apps/assistant/`) 책임이다.
- **`backend/` import 금지**: `ai-proxy/`는 독립 `uv` 프로젝트(Python 3.11)이며 `backend/` 코드를 import하지 않는다.
- **내부 전용 보호**: `/internal/*` 모든 경로는 `X-Internal-Token`(`INTERNAL_API_TOKEN`)을 상수 시간 바이트 비교(`hmac.compare_digest`)로 검증한다. `/health`만 무인증이며 비밀값을 노출하지 않는다.
- **비밀값·본문 로그 금지**: `LLM_API_KEY`, `INTERNAL_API_TOKEN`, `LLM_BASE_URL`, 프롬프트·응답 원문·임베딩 텍스트 원문을 로그·오류 응답·점검 출력에 남기지 않는다.
- **상류 오류·로그**: 상류(GMS) 오류는 `app.llm.classify_upstream_error`로 `details.reason` 코드(`auth`·`model_not_found`·`unsupported_parameter`·`timeout`·`upstream_error`)만 남긴다. 상류 메시지 원문·URL·모델명을 응답·로그·점검 출력에 넣지 않는다. `httpx`·`httpcore`·`openai` 로거는 URL·요청 본문을 찍으므로 `configure_logging`이 항상 WARNING 이상으로 묶는다.
- **GMS 호환**: 채팅은 `max_completion_tokens`(not `max_tokens`)와 `reasoning_effort`(`LLM_REASONING_EFFORT`, 기본 `none`)를 쓴다. 상류 파라미터 거부 폴백 상태는 `UpstreamCompat`(프로세스 단위)에 둔다.
- **Redis 키 규칙**: 모든 Redis 키는 `app.redis_store.rkey(*parts)`로만 만든다(Django `apps.common.redis.rkey`와 동일한 `REDIS_KEY_PREFIX` 규칙). `FLUSHDB`·`FLUSHALL` 금지.

## 검증
```bash
cd ai-proxy
uv sync --locked
uv run ruff check .
uv run ruff format --check .
diff -u requirements.txt <(uv export --locked --no-dev --no-hashes --format requirements-txt)
uv run pytest
```
