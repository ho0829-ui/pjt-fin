#!/usr/bin/env bash
# pg_dump -Fc 파일을 새 DB에 복원하고, 검색 자료(live 임베딩)가 그대로 맞는지 확인한다.
#   infra/ec2/restore.sh <덤프 파일>
# 이미 자료가 있는 DB면 아무것도 바꾸지 않고 멈춘다.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dc() { "$here/dc.sh" "$@"; }
step() { printf '\n[%s] %s\n' "$1" "$2"; }
die() {
  printf '\n중단: %s\n' "$1" >&2
  exit 1
}
sql() { dc exec -T postgres psql -U app -d campus -v ON_ERROR_STOP=1 -qAtc "$1" </dev/null; }

dump="${1:-}"
[ -n "$dump" ] && [ $# -eq 1 ] || die "사용법: infra/ec2/restore.sh <덤프 파일>"
[ -r "$dump" ] || die "덤프 파일을 읽을 수 없습니다: $dump"

step 1/6 "DB·Redis·AI 프록시 켜기"
dc up -d --wait --wait-timeout 120 postgres redis ai-proxy

step 2/6 "AI 모드와 덤프 확인"
# mock이면 아래 embed_content 확인이 live 검색 자료를 모두 "지워야 할 것"으로 본다.
mode="$(dc exec -T ai-proxy python -c \
  'import json,urllib.request as u; print(json.load(u.urlopen("http://127.0.0.1:8001/health", timeout=5))["llm_mode"])' \
  </dev/null)"
[ "$mode" = "live" ] || die "AI 프록시가 live가 아닙니다 (지금: $mode). .env.production의 LLM_MODE를 확인하세요."
dc exec -T postgres pg_restore --list <"$dump" >/dev/null || die "pg_dump -Fc 형식의 덤프가 아닙니다."
echo "AI 모드 live, 덤프 형식 정상"

step 3/6 "DB가 비어 있는지 확인"
tables="$(sql "select count(*) from pg_tables where schemaname = 'public'")"
clean=()
if [ "$tables" != "0" ]; then
  # migrate만 돈 DB는 표는 있어도 사용자·실험·개념이 없다. 하나라도 있으면 손대지 않는다.
  for table in accounts_user labs_experiment labs_concept; do
    exists="$(sql "select to_regclass('public.$table') is not null")"
    [ "$exists" = "t" ] || die "모르는 표가 있는 DB입니다 ($table 없음). 복원하지 않습니다."
    rows="$(sql "select count(*) from $table")"
    [ "$rows" = "0" ] || die "이미 자료가 있는 DB입니다 ($table ${rows}행). 복원하지 않습니다."
  done
  clean=(--clean --if-exists)
  echo "표만 있고 자료는 없습니다. 표를 덤프의 것으로 바꿉니다."
else
  echo "빈 DB입니다."
fi

step 4/6 "복원"
dc stop backend celery-worker celery-beat
# 한 번에 처리한다. 중간에 실패하면 아무것도 남지 않는다.
dc exec -T postgres pg_restore -U app -d campus --no-owner --no-privileges \
  --exit-on-error --single-transaction ${clean[@]+"${clean[@]}"} <"$dump" ||
  die "복원하지 못했습니다. DB는 복원 전 상태입니다."
sql "analyze"
echo "사용자 $(sql 'select count(*) from accounts_user') · 실험 $(sql 'select count(*) from labs_experiment') · 개념 $(sql 'select count(*) from labs_concept') · 영상 $(sql 'select count(*) from labs_video') · 검색 자료 $(sql 'select count(*) from assistant_ragchunk')"

step 5/6 "migrate, sync_content"
dc run --rm -T migrate </dev/null
dc run --rm -T migrate python manage.py sync_content </dev/null

step 6/6 "검색 자료 확인 (embed_content --dry-run, GMS 호출 없음)"
plan="$(dc run --rm -T migrate python manage.py embed_content --dry-run </dev/null)"
echo "$plan"
if ! grep -q ' created=0 deleted=0 ' <<<"$plan"; then
  die "검색 자료가 지금 콘텐츠와 다릅니다. 복원은 끝났습니다.
  차이가 몇 개뿐이면 아래 두 줄로 맞춥니다 (GMS 임베딩을 부릅니다).
    infra/ec2/dc.sh run --rm migrate python manage.py embed_content
    infra/ec2/dc.sh up -d
  created가 수백 개면 덤프를 만들 때와 임베딩 모델이 다른 것이니 EMBED_MODEL을 먼저 확인하세요."
fi

dc up -d
printf '\n복원이 끝났습니다. 이어서 infra/ec2/check.sh <주소>로 점검하세요.\n'
