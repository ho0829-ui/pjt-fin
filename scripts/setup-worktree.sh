#!/usr/bin/env bash
# 새 worktree에서 1회 실행: 메인의 .env 복사 + worktree별 DB·Redis·포트 설정 + DB 생성
# 사용: scripts/setup-worktree.sh <메인-저장소-경로> <슬롯 1~9>
#   슬롯 N → 포트 +N*10, Redis DB N, Postgres DB campus_<worktree 이름>
#   인프라(postgres·redis·mailpit)는 메인에서 `docker compose up -d`로 머신당 1벌만 띄운다.
#   메인 체크아웃(슬롯 0)은 `.env.example`을 복사한 뒤 `DATABASE_URL`을 `campus_v2`로 맞추고
#   `docker exec campus-postgres createdb -U app campus_v2`로 DB를 만든다.
set -euo pipefail

MAIN_REPO="${1:?메인 저장소 경로를 입력하세요}"
SLOT="${2:?슬롯 번호(1~9)를 입력하세요. 0은 메인}"
case "$SLOT" in
  [1-9]) ;;
  *) echo "슬롯은 1~9 중 하나여야 합니다 (0은 메인 체크아웃 — .env의 DATABASE_URL을 campus_v2로 직접 설정)" >&2; exit 1 ;;
esac

# 하위 디렉토리(backend/ 등)에서 실행해도 항상 worktree 루트를 기준으로 동작한다.
WORKTREE_ROOT="$(git rev-parse --show-toplevel)"
cd "$WORKTREE_ROOT"

if [ ! -f "$MAIN_REPO/.env" ]; then
  echo "메인 저장소에 .env가 없습니다: $MAIN_REPO/.env (.env.example을 복사해 먼저 만드세요)" >&2
  exit 1
fi
if [ "$(cd "$MAIN_REPO" && pwd -P)" = "$(pwd -P)" ]; then
  echo "worktree 루트에서 실행하세요 (지금 위치가 메인 저장소입니다)" >&2
  exit 1
fi

# worktree 이름 → 소문자·숫자·_ 만 (Postgres DB 이름 규칙)
SLUG="$(basename "$PWD" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/_/g; s/^_+//; s/_+$//' | cut -c1-40)"
if [ -z "$SLUG" ]; then
  echo "worktree 폴더 이름으로 식별자를 만들 수 없습니다: $(basename "$PWD")" >&2
  exit 1
fi
OFFSET=$((SLOT * 10))
DB_NAME="campus_${SLUG}"

# 기존 .env가 있으면 백업(최근 3개만 유지)하고 기존 비밀키 값을 보존한다(값 출력 금지).
EXISTING_SECRET_KEY=""
EXISTING_INTERNAL_API_TOKEN=""
if [ -f .env ]; then
  BACKUP_FILE=".env.bak.$(date +%Y%m%d%H%M%S)"
  cp .env "$BACKUP_FILE"
  echo "기존 .env 백업: ${BACKUP_FILE}"
  EXISTING_SECRET_KEY="$(python3 - <<'PY'
from pathlib import Path
for line in Path(".env").read_text(encoding="utf-8").splitlines():
    if line.startswith("DJANGO_SECRET_KEY="):
        val = line.split("=", 1)[1].strip()
        if val:
            print(val)
        break
PY
)"
  EXISTING_INTERNAL_API_TOKEN="$(python3 - <<'PY'
from pathlib import Path
for line in Path(".env").read_text(encoding="utf-8").splitlines():
    if line.startswith("INTERNAL_API_TOKEN="):
        val = line.split("=", 1)[1].strip()
        if val:
            print(val)
        break
PY
)"
  # 최근 3개 백업 파일만 남기고 이전 백업은 정리한다.
  python3 - <<'PY'
from pathlib import Path
backups = sorted(Path(".").glob(".env.bak.*"), key=lambda p: p.name, reverse=True)
for old in backups[3:]:
    old.unlink(missing_ok=True)
PY
fi

cp "$MAIN_REPO/.env" .env

# 키가 있으면 값 교체, 없으면 맨 끝에 추가 (Python 치환으로 &, |, \ 등 특수문자에도 안전)
set_var() {
  python3 - "$1" "$2" <<'PY'
from pathlib import Path
import sys

key, value = sys.argv[1], sys.argv[2]
env_path = Path(".env")
lines = env_path.read_text(encoding="utf-8").splitlines()
prefix = f"{key}="
replaced = False
out: list[str] = []
for line in lines:
    if not replaced and line.startswith(prefix):
        out.append(f"{prefix}{value}")
        replaced = True
    else:
        out.append(line)
if not replaced:
    out.append(f"{prefix}{value}")
env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
}
port() { echo $(( $1 + OFFSET )); }

set_var WORKTREE_SLOT "$SLOT"
set_var PORT_OFFSET "$OFFSET"
set_var BACKEND_PORT "$(port 8000)"
set_var AI_PROXY_PORT "$(port 8001)"
set_var WEB_PORT "$(port 5173)"
set_var MOCK_PORT "$(port 4010)"
set_var DOMAIN "http://localhost:$(port 5173)"
set_var GOOGLE_REDIRECT_URI "http://localhost:$(port 5173)/auth/google/done"
set_var AI_PROXY_URL "http://localhost:$(port 8001)"

# 기존 worktree의 DJANGO_SECRET_KEY가 있으면 유지하고, 없고 메인 값도 비어 있으면 새로 생성한다.
if [ -n "$EXISTING_SECRET_KEY" ]; then
  set_var DJANGO_SECRET_KEY "$EXISTING_SECRET_KEY"
  unset EXISTING_SECRET_KEY
elif ! grep -qE '^DJANGO_SECRET_KEY=.+$' .env; then
  GENERATED_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')"
  set_var DJANGO_SECRET_KEY "$GENERATED_KEY"
  unset GENERATED_KEY
fi

# 기존 worktree의 INTERNAL_API_TOKEN이 있으면 유지하고, 없고 메인 값도 비어 있으면 새로 생성한다.
if [ -n "$EXISTING_INTERNAL_API_TOKEN" ]; then
  set_var INTERNAL_API_TOKEN "$EXISTING_INTERNAL_API_TOKEN"
  unset EXISTING_INTERNAL_API_TOKEN
elif ! grep -qE '^INTERNAL_API_TOKEN=.+$' .env; then
  GENERATED_INTERNAL_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  set_var INTERNAL_API_TOKEN "$GENERATED_INTERNAL_TOKEN"
  unset GENERATED_INTERNAL_TOKEN
fi

# DATABASE_URL / REDIS_URL이 없으면 기본값 추가 후 쿼리 문자열(?...)을 보존하며 안전하게 치환
python3 - "$DB_NAME" "$SLOT" <<'PY'
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
import sys

db_name, slot = sys.argv[1], sys.argv[2]
env_path = Path(".env")
lines = env_path.read_text(encoding="utf-8").splitlines()

has_db = False
has_redis = False
out: list[str] = []

for line in lines:
    if line.startswith("DATABASE_URL="):
        has_db = True
        raw = line.split("=", 1)[1].strip() or "postgres://app:app@localhost:5432/campus_v2"
        if raw.startswith("postgresql+asyncpg://"):
            raw = "postgres://" + raw.removeprefix("postgresql+asyncpg://")
        elif raw.startswith("postgresql+psycopg://"):
            raw = "postgres://" + raw.removeprefix("postgresql+psycopg://")
        elif raw.startswith("postgresql://"):
            raw = "postgres://" + raw.removeprefix("postgresql://")
        parsed = urlsplit(raw)
        updated = urlunsplit((parsed.scheme, parsed.netloc, f"/{db_name}", parsed.query, parsed.fragment))
        out.append(f"DATABASE_URL={updated}")
    elif line.startswith("REDIS_URL="):
        has_redis = True
        raw = line.split("=", 1)[1].strip() or "redis://localhost:6379/0"
        parsed = urlsplit(raw)
        updated = urlunsplit((parsed.scheme, parsed.netloc, f"/{slot}", parsed.query, parsed.fragment))
        out.append(f"REDIS_URL={updated}")
    else:
        out.append(line)

if not has_db:
    out.append(f"DATABASE_URL=postgres://app:app@localhost:5432/{db_name}")
if not has_redis:
    out.append(f"REDIS_URL=redis://localhost:6379/{slot}")

env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY

# DB 생성 (메인에서 띄운 campus-postgres 컨테이너 필요)
if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx campus-postgres; then
  if docker exec campus-postgres psql -U app -d postgres -tAc \
      "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'" | grep -q 1; then
    echo "DB 이미 있음: ${DB_NAME}"
  else
    docker exec campus-postgres createdb -U app "$DB_NAME"
    echo "DB 생성: ${DB_NAME}"
  fi
  echo "다음: cd backend && uv run python manage.py migrate"
else
  echo "⚠️  campus-postgres 컨테이너가 실행 중이 아닙니다. 메인에서 'docker compose up -d' 후 이 스크립트를 다시 실행하세요." >&2
fi

echo "완료: 슬롯 ${SLOT} · 포트 +${OFFSET} (backend $(port 8000), ai-proxy $(port 8001), web $(port 5173), mock $(port 4010)) · DB ${DB_NAME} · Redis DB ${SLOT}"
echo "메인 체크아웃(슬롯 0)은 DATABASE_URL의 DB 이름을 campus_v2로 유지하세요."
echo "Google 로그인은 메인(슬롯 0)에서만 테스트하세요 (리디렉션 URI가 포트까지 일치해야 함)."
