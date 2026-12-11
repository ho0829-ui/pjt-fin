# CS Campus AI Proxy (FastAPI)

내부 전용 GMS(OpenAI 호환) 호출 대리 프록시입니다(D47 · D52 · D61).
DB에 접근하지 않으며 `user_id`를 알지 않습니다. 외부(ALB·CloudFront)에 노출하지 않고 Django·Celery만 `X-Internal-Token`으로 호출합니다.

## 로컬 실행

저장소 루트 `.env`를 자동으로 읽습니다(이미 설정된 환경 변수가 우선).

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
