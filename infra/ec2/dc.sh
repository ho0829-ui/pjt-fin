#!/usr/bin/env bash
# 운영 스택용 docker compose 짧은 명령. 예) infra/ec2/dc.sh ps
#   CAMPUS_ENV_FILE  값 파일 (기본 ~/campus/.env.production, 저장소 밖)
#   CAMPUS_PROJECT   프로젝트 이름 (기본 campus-prod)
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export CAMPUS_ENV_FILE="${CAMPUS_ENV_FILE:-$HOME/campus/.env.production}"

if [ ! -r "$CAMPUS_ENV_FILE" ]; then
  echo "값 파일을 읽을 수 없습니다: $CAMPUS_ENV_FILE" >&2
  echo "infra/ec2/make-env.sh로 만들거나 CAMPUS_ENV_FILE로 위치를 알려 주세요." >&2
  exit 1
fi

# DB와 인증서가 든 볼륨을 실수로 지우지 않게 막는다.
if [ "${1:-}" = "down" ]; then
  for arg in "$@"; do
    case "$arg" in
      -v | --volumes | --volumes=true)
        echo "down $arg 는 DB와 인증서를 지웁니다. 이 스크립트로는 하지 않습니다." >&2
        exit 1
        ;;
    esac
  done
fi

exec docker compose \
  --project-name "${CAMPUS_PROJECT:-campus-prod}" \
  --env-file "$CAMPUS_ENV_FILE" \
  --file "$here/compose.yml" \
  "$@"
