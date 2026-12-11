# CS Campus Backend (Django 5.2)

Python 3.11 + Django 5.2 + Django REST Framework + Channels(Daphne) + Celery 기반 백엔드입니다.

## 처음 실행

저장소 루트에 `.env`가 있어야 합니다(메인 체크아웃은 `.env.example` 복사 후 `DATABASE_URL`을 `campus_v2`로 설정, worktree는 `scripts/setup-worktree.sh <메인 경로> <슬롯>` 실행).

```bash
cd backend
uv sync
uv run python manage.py migrate
```

개발 서버 실행:

```bash
# HTTP + WebSocket (권장, ASGI)
uv run daphne -b 127.0.0.1 -p ${BACKEND_PORT:-8000} config.asgi:application

# 또는 Django 개발 서버 (daphne가 INSTALLED_APPS 최상단에 있어 ASGI로 동작)
uv run python manage.py runserver 127.0.0.1:${BACKEND_PORT:-8000}
```

## Celery Worker · Beat

```bash
cd backend
uv run celery -A config worker -l info
uv run celery -A config beat -l info
```

## 테스트 · 린트 · 스키마 검증

```bash
cd backend
uv run ruff check .
uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
uv run pytest
uv run python manage.py spectacular --validate --fail-on-warn --file /tmp/openapi-schema.yml
```

- 테스트 설정(`config.settings.test`)은 테스트 DB를 `campus_test_<원래 DB 이름>`(최대 63자)으로 생성하고 종료 시 자동 삭제합니다.
- Redis 직접 호출 테스트는 `REDIS_TEST_URL`(미지정 시 `REDIS_URL`의 DB 번호를 `10 + (WORKTREE_SLOT % 6)`으로 치환)을 사용합니다.

## 앱 추가 규칙

`config/settings/base.py`, `config/urls.py`, `config/asgi.py`에는 13개 도메인 앱이 미리 등록되어 있습니다.

- 일반 기능 PR은 자기 담당 앱(`backend/apps/<앱>/`) 내부의 `urls.py`, `routing.py`, `views.py`, `serializers.py`, `services.py`, `tests/`만 수정합니다.
- 새 앱을 추가해야 하는 경우 공용 영역(`config/`) 변경이 필요하므로 조장(A)에게 변경 요청을 남깁니다.

## 의존성 추가 방법

1. `backend/pyproject.toml`에 의존성을 추가하고 `cd backend && uv sync`로 `uv.lock`을 갱신합니다.
2. 배포·제출용 `requirements.txt`를 재생성합니다(CI에서 일치 여부를 검사합니다):

```bash
cd backend
uv export --no-dev --no-hashes --format requirements-txt > requirements.txt
```

3. PR 설명과 완료 보고에 새 의존성을 추가한 이유를 적습니다.
