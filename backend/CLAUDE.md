저장소 루트 AGENTS.md를 먼저 읽는다.

# backend/ 에이전트 규칙

## 앱 경계
- 작업 지시서의 `[범위]`에 적힌 자기 담당 앱(`backend/apps/<앱>/`)만 수정한다.
- 모든 앱의 `urls.py`와 `routing.py`는 `config/urls.py`, `config/asgi.py`에 이미 연결되어 있으므로 각 앱 파일만 채운다.
- v1 디렉토리(`services/`, `packages/`, `apps/web/`)를 참고하더라도 import하거나 경로에 의존하지 않는다.

## 공용 영역 · 마이그레이션 🔒
- `backend/config/`, `backend/apps/common/`, `backend/pyproject.toml`, `backend/uv.lock`, `backend/requirements.txt`, `backend/Dockerfile`은 공용 영역이다.
- 공용 영역과 모든 Django 마이그레이션(`*/migrations/*.py`)은 **조장(A)의 작업 지시서가 `[범위]`로 명시할 때만** 수정·생성한다.
- 범위 밖 수정이 필요하면 직접 고치지 말고 완료 보고의 "변경 요청"에 남긴다.

## API · 공용 기반 규칙
- 성공 응답은 `EnvelopeJSONRenderer`가 `{"data": ..., "meta": {...}}`로 감싼다(204 본문 없음).
- 에러는 `apps.common.exceptions`의 공용 예외(`ApiError`, `ValidationFailed`, `Conflict`, `RateLimited` 등)를 사용하고 코드는 `ErrorCode`에 정의된 대문자 코드만 쓴다.
- 목록 API는 기본 `DomainCursorPagination`을 사용하고 뷰에 `pagination_domain_key`를 지정한다.
- KST 날짜 경계 계산은 반드시 `apps.common.time.service_date()` / `kst_now()`를 사용한다.
- 로그에 비밀값·토큰·비밀번호·이메일 원문을 남기지 않는다.

## 테스트 규칙
- 새 기능마다 `apps/<앱>/tests/`에 정상 경로뿐 아니라 권한(401·403)·검증 실패(400)·충돌(409) 테스트를 추가한다.
- 테스트 코드에 비밀처럼 보이는 리터럴을 쓰지 않는다(gitleaks 통과를 위해 `secrets.token_urlsafe()` 사용).
- 테스트 DB(`campus_test_*`)와 테스트 Redis DB(`10 + slot % 6`)만 사용하며 메인 DB `campus`와 `FLUSHDB`/`FLUSHALL`은 절대 금지한다.
- 완료 전 최소 검증: `ruff check .`, `ruff format --check .`, `makemigrations --check --dry-run`, `pytest`, `spectacular --validate --fail-on-warn`.
