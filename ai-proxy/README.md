# CS Campus AI Proxy (FastAPI)

내부 전용 GMS(OpenAI 호환) 호출 대리 프록시입니다(D47 · D52 · D61).
DB에 접근하지 않으며 `user_id`를 알지 않습니다. 외부(ALB·CloudFront)에 노출하지 않고 Django·Celery만 `X-Internal-Token`으로 호출합니다.

## 로컬 실행

저장소 루트 `.env`를 자동으로 읽습니다(이미 설정된 환경 변수가 우선). `ENV=test`(pytest)에서는 `.env`를 읽지 않으므로 테스트가 개발용 `LLM_*`·`EMBED_*` 값으로 실제 GMS를 부르지 않습니다.

```bash
cd ai-proxy
uv sync --locked
uv run uvicorn app.main:app --host 127.0.0.1 --port ${AI_PROXY_PORT:-8001} --no-access-log
```

## GMS 연결 점검 CLI

```bash
cd ai-proxy
uv run python -m app.check
uv run python -m app.check --json
```

- 5항목(`config`, `connection`, `chat`, `streaming`, `embedding`)을 점검하며 키·URL 값은 출력하지 않습니다.
- `LLM_MODE=mock`에서는 설정 점검을 건너뛰고 목업 클라이언트 응답을 표시합니다.
- 점검은 GMS를 최대 5번(`/models`·최소 채팅 폴백·채팅·스트림·임베딩) 호출하지만 일일 예산(`ai:budget`)에는 집계하지 않습니다(관리자 수동 점검, 의도). 전체 상한 45초.
- 실패 항목은 `reason`(`auth`·`model_not_found`·`unsupported_parameter`·`timeout`·`upstream_error`·`config_missing`·`dimension_mismatch`) 코드만 표시하고 상류 메시지 원문은 표시하지 않습니다.

## GMS 호환 (D61 보강)

| 항목 | 동작 |
|---|---|
| `/models` | GMS 미지원(500). 401·403이 아닌 실패면 최소 채팅 요청으로 연결을 판정 |
| 추론형 채팅 모델 | 점검 채팅·스트리밍 상한 256, `content`·내용 delta가 있어야 통과. `reasoning_tokens`는 응답·`done`·로그에 기록 |
| `LLM_REASONING_EFFORT` | 빈 값(생략)·`none`(기본)·`low`·`medium`·`high`·`xhigh`. 상류가 400(`param=reasoning_effort`)으로 거부하면 프로세스당 1회 로그 후 생략. `/internal/chat`의 `reasoning_effort`로 호출별 덮어쓰기 |
| `LLM_REASONING_HEADROOM_TOKENS` | 보내는 effort가 `none`이 아니면 `max_completion_tokens`·예산 예약에 더함(기본 1024, 0~8192) |
| 임베딩 | `text-embedding-3-large` + `dimensions=EMBED_DIM`(1536) |
| 상류 오류 | 표준·GMS 래핑 본문(`error.error.code`)을 읽어 `details.reason`만 남김 |
| `stream_options` | 상류가 `param=stream_options`로 거부할 때만 프로세스당 1회 생략(다른 400은 그대로 오류) |
| 상류 HTTP 클라이언트 | `AsyncOpenAI`를 프로세스(이벤트 루프)당 1개 공유해 연결을 재사용. 종료 시 lifespan이 닫음 |

## 타임아웃 · 끊김 · 정산

| 계층 | 값 |
|---|---|
| GMS 연결 / 읽기 | 5초 / 30초 |
| 재시도 | 첫 바이트 전 연결 오류·5xx 최대 2회. 비스트림 채팅 read timeout은 재시도하지 않음 |
| 비스트림 `/internal/chat`·`/internal/embed` 전체 | 40초(재시도 포함) |
| 스트림 첫 토큰 전체 | 25초(`create()` 재시도 + 첫 토큰 대기 20초) |
| `/internal/llm-check` 전체 | 45초 |
| Django `AI_PROXY_TIMEOUT_SEC` | 기본 50초(위 값보다 길어야 함) |

- 첫 토큰 전 클라이언트가 끊으면 대기를 멈추고 GMS 스트림을 닫은 뒤 입력 추정치만 정산합니다(응답 499, 로그 `result=disconnected`).
- 스트림 시작 후 끊기면 정리(상류 닫기·정산·로그)를 취소에서 보호한 채 끝까지 실행하고 입력+받은 출력만 정산합니다.
- 답변 전 실패는 상류 거부·연결 실패·5xx면 전액 환불, 타임아웃이면 입력 추정치를 정산합니다(상류가 이미 처리했을 수 있음).
- 처리되지 않은 예외는 `RequestContextMiddleware`가 500 `INTERNAL_ERROR` 엔벨로프로 바꾸고 예외 형식 이름만 로그에 남깁니다(traceback·원문 없음, `trace_id` = `X-Request-ID`).

## 엔드포인트

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| GET | `/health` | 없음 | `{status, llm_mode, internal_token_configured}` (비밀값 없음) |
| POST | `/internal/chat/stream` | `X-Internal-Token` | 조교 SSE 스트리밍(`meta` → `token`… → `done`, 중단 시 `error`) |
| POST | `/internal/chat` | `X-Internal-Token` | 지도교수 단일/도구 호출 채팅(`tools`·`tool_calls` 지원) |
| GET / POST | `/internal/embed` | `X-Internal-Token` | 현재 모델 조회 / 배치 임베딩(64개·4,000자·100,000자, `purpose=query`만 예산 적용) |
| GET | `/internal/llm-check` | `X-Internal-Token` | GMS 5항목 점검 |

## 테스트 · 린트 · 의존성 동기화

```bash
cd ai-proxy
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv export --locked --no-dev --no-hashes --format requirements-txt > requirements.txt
```
