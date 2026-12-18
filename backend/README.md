# CS Campus Backend (Django 5.2)

Python 3.11 + Django 5.2 + Django REST Framework + SimpleJWT + Argon2id + Channels(Daphne) + Celery + WhiteNoise 기반 백엔드입니다.

## 처음 실행

저장소 루트에 `.env`가 있어야 합니다.

- **메인 체크아웃(슬롯 0)**: `.env.example`을 복사해 `DATABASE_URL`을 `campus_v2`로 맞추고 DB를 먼저 생성합니다.
  ```bash
  docker exec campus-postgres createdb -U app campus_v2
  ```
- **worktree(슬롯 1~9)**: `scripts/setup-worktree.sh <메인 경로> <슬롯>` 실행(포트·DB·Redis·로컬 `DJANGO_SECRET_KEY` 자동 설정).

```bash
cd backend
uv sync --locked
uv run python manage.py migrate
```

개발 서버 실행 (`--access-log /dev/null`로 쿼리 문자열 평문 로그를 끄고 미들웨어 JSON 로그로 통일):

```bash
# HTTP + WebSocket (권장, ASGI + SIGTERM 드레이닝 503/1012 + slow consumer 4503)
uv run python -m config.daphne_server --access-log /dev/null -b 127.0.0.1 -p ${BACKEND_PORT:-8000} config.asgi:application

# 또는 일반 daphne / Django 개발 서버 (드레이닝·4503 없이 개발용)
uv run daphne --access-log /dev/null -b 127.0.0.1 -p ${BACKEND_PORT:-8000} config.asgi:application
uv run python manage.py runserver 127.0.0.1:${BACKEND_PORT:-8000}
```

- `config.daphne_server`는 Daphne `CommandLineInterface.server_class`를 확장해 SIGTERM 시 `/api/v1/health`·`/health/ready` 503, 새 WS 핸드셰이크 HTTP 503, 기존 WS 연결 분산 `1012 server_restart`, 연결이 모두 닫힌 뒤(또는 제한 시간 만료 뒤) Redis 인스턴스 키 정리(`RT_DRAIN_TIMEOUT_SEC`, 기본 10초)를 수행하며, Twisted `IPushProducer`로 전송 버퍼가 `RT_SEND_BUFFER_LIMIT_BYTES`(기본 65536B)를 5초 연속 초과한 slow consumer를 `4503`으로 정리합니다.
- 닫기 코드 `1009`·`1011`·`1012`는 `config.daphne_server` 실행기에서만 그대로 전달되고, 일반 `daphne`·`runserver`에서는 `1000`으로 닫힙니다. 드레이닝과 slow consumer `4503`은 실행기 전용입니다.
- 드레이닝 최악 소요 시간은 `RT_DRAIN_TIMEOUT_SEC` + 정리 훅 예산(최대 2초)이므로 컨테이너 정지 유예(`stop_grace_period` / ECS `stopTimeout`)는 `RT_DRAIN_TIMEOUT_SEC + 3초` 이상(기본 `15s`)으로 설정합니다. 드레이닝 중 두 번째 SIGTERM·Ctrl-C는 무시되고 드레이닝 창이 끝날 때까지 기다립니다.

정적 파일은 `whitenoise`가 서빙합니다(개발은 `WHITENOISE_USE_FINDERS=True`, Docker 이미지는 빌드 시 `collectstatic` 수행).

## Docker Compose (`full` 프로필)

메인 체크아웃에서 `campus_v2` DB를 생성한 뒤 실행합니다(`backend-migrate`가 마이그레이션을 먼저 완료합니다):

```bash
docker exec campus-postgres createdb -U app campus_v2
docker compose --profile full up --build
```

## 인증 · 메일 (F-AUTH, D58)

- Access JWT는 `djangorestframework-simplejwt`(HS256, `JWT_SECRET`, 기본 15분)만 사용하고, Refresh 세션은 Redis 기반 불투명 토큰(`HttpOnly` 쿠키 `refresh_token`, `Path=/api/v1/auth`, 10초 동시 refresh 유예, 유예 밖 재사용 시 전 세션 폐기)으로 관리합니다.
- Google OAuth는 Authorization Code + PKCE(S256) 서버 교환(`GET /api/v1/auth/google/start` → `POST /api/v1/auth/google`)을 사용하며 기존 로컬 계정에 자동 연결하지 않습니다(409 `EMAIL_TAKEN`).
- 메일은 Celery 작업 `accounts.send_email`을 `transaction.on_commit`으로 발행하며 로컬 기본 백엔드는 Mailpit(`SMTP_HOST=localhost`, `SMTP_PORT=1025`, 웹 UI `http://localhost:8025`)입니다.

## 골든벨 데모 · 확정 명령 (F-GB, D51 · D59)

```bash
cd backend
# DEBUG=1 로컬에서 데모 골든벨 회차 생성 (회차 ID 한 줄 출력; 운영/비디버그에서는 --force 필요)
uv run python manage.py gb_create_demo --questions 5 --time-limit-sec 15 --title "데모 골든벨"

# 캠퍼스 접속자 2대 서버·50명·SIGTERM 드레이닝 라이브 E2E 스모크
uv run python ../loadtest/smoke/campus_presence.py

# 미확정 종료 회차 수동 확정(멱등, 실패 카운터 초기화) — live 회차에는 --repair만 사용
uv run python manage.py gb_finalize <event_id>

# 고착된 live 회차 강제 종료 + 확정 복구 (END Lua + DB ended + 확정)
uv run python manage.py gb_finalize <event_id> --repair
```

- `gb_finalize`는 종료된 회차(`status=ended` 또는 Redis `phase=ended`)만 확정합니다. `live` 회차에는 `--repair`만 사용하세요(`scheduled` 등 시작 전 회차는 `--repair`도 거부됩니다).

- 서버 간 방송은 Channels Redis 그룹 `gb.{id}`를 사용하며, 미확정 종료 회차는 Celery Beat `goldenbell.refinalize_stale`(1분 주기)가 재발행합니다.
- `quizzes.Question` 모델(B 담당)이 준비되기 전까지 관리자 문제 풀·`question_ids` 생성은 `503 SERVICE_UNAVAILABLE`를 반환하며, 시연·E2E는 `gb_create_demo`를 사용합니다.

## Celery Worker · Beat

```bash
cd backend
uv run celery -A config worker -l info
uv run celery -A config beat -l info
```

- Celery 로그 레벨은 `-l` 옵션이 아니라 `LOG_LEVEL` 환경 변수로 조절합니다(`setup_logging` 수신기가 `settings.LOGGING`으로 로거를 통일합니다).
- Beat 스케줄 파일 기본 경로는 `/tmp/celerybeat-schedule-${WORKTREE_SLOT:-0}`이며 `CELERY_BEAT_SCHEDULE_FILENAME`으로 덮을 수 있습니다.

## 테스트 · 린트 · 스키마 · 배포 점검

```bash
cd backend
uv run ruff check .
uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
uv run pytest
uv run python manage.py spectacular --validate --fail-on-warn --file /tmp/openapi-schema.yml
```

- 테스트는 `pyproject.toml`의 `addopts = "--ds=config.settings.test"`로 항상 `config.settings.test`를 사용합니다.
- 테스트 DB는 `campus_test_<원래 DB 이름>`(최대 63자)으로 생성되고 종료 시 자동 삭제됩니다.
- Redis 테스트는 worktree 자기 슬롯 DB(`REDIS_URL`)에 실행별 키 접두사 `test:<slot>:<uuid8>:`을 사용하고 세션 종료 시 자기 접두사만 `SCAN`+`DEL`로 정리합니다.

## 운영 DB 확장 권한 참고 (`pgvector`)

`pgvector/pgvector:pg16`의 `vector.control`은 `trusted = true`가 아니므로, 운영/RDS에서는 마스터(`rds_superuser`) 계정으로 `CREATE EXTENSION IF NOT EXISTS vector;`와 `CREATE EXTENSION IF NOT EXISTS pg_trgm;`을 미리 생성해야 합니다. Django 마이그레이션(`common.0001_enable_pg_extensions`)은 `IF NOT EXISTS`를 사용해 안전하게 통과합니다.

## 앱 추가 규칙

`config/settings/base.py`의 `PROJECT_APPS`에 13개 도메인 앱이 한 곳에서 정의되며 `urls.py`·`asgi.py`가 이를 공유합니다.

- 일반 기능 PR은 자기 담당 앱(`backend/apps/<앱>/`) 내부만 수정합니다.
- 새 앱 추가 등 공용 영역(`config/`) 변경이 필요하면 조장(A)에게 변경 요청을 남깁니다.

## 의존성 추가 방법

1. `backend/pyproject.toml`에 의존성을 추가하고 `cd backend && uv sync`로 `uv.lock`을 갱신합니다.
2. 배포·제출용 `requirements.txt`를 재생성합니다(CI에서 `--locked`로 일치 여부를 검사합니다):

```bash
cd backend
uv export --locked --no-dev --no-hashes --format requirements-txt > requirements.txt
```

3. PR 설명과 완료 보고에 새 의존성을 추가한 이유를 적습니다.
