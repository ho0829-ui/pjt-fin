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

cp "$MAIN_REPO/.env" .env

# 키가 있으면 값 교체, 없으면 맨 끝에 추가
set_var() {
  if grep -q "^$1=" .env; then
    sed -i.bak "s|^$1=.*|$1=$2|" .env
  else
    printf '%s=%s\n' "$1" "$2" >> .env
  fi
}
port() { echo $(( $1 + OFFSET )); }

set_var WORKTREE_SLOT "$SLOT"
set_var PORT_OFFSET "$OFFSET"
set_var BACKEND_PORT "$(port 8000)"
set_var AI_PROXY_PORT "$(port 8001)"
set_var WEB_PORT "$(port 5173)"
set_var DOMAIN "http://localhost:$(port 5173)"
set_var AI_PROXY_URL "http://localhost:$(port 8001)"
# v1 asyncpg/psycopg 스킴이 남아있으면 postgres://로 변환하고 DB 이름·Redis DB 번호를 슬롯에 맞게 교체
sed -i.bak -E 's#^DATABASE_URL=postgresql(\+[a-z0-9_]+)?://#DATABASE_URL=postgres://#' .env
sed -i.bak -E "s|^(DATABASE_URL=.*/)[^/?]*(\?.*)?$|\1${DB_NAME}\2|" .env
sed -i.bak -E "s|^(REDIS_URL=.*/)[0-9]+(\?.*)?$|\1${SLOT}\2|" .env
rm -f .env.bak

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

echo "완료: 슬롯 ${SLOT} · 포트 +${OFFSET} (backend $(port 8000), ai-proxy $(port 8001), web $(port 5173)) · DB ${DB_NAME} · Redis DB ${SLOT}"
echo "메인 체크아웃(슬롯 0)은 DATABASE_URL의 DB 이름을 campus_v2로 유지하세요."
echo "Google 로그인은 메인(슬롯 0)에서만 테스트하세요 (리디렉션 URI가 포트까지 일치해야 함)."
