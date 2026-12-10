#!/usr/bin/env bash
# 새 worktree에서 1회 실행: .env 복사 + worktree별 프로젝트 이름·포트 오프셋 설정
# 사용: scripts/setup-worktree.sh <메인-저장소-경로> <포트오프셋(예: 10)>
set -euo pipefail

MAIN_REPO="${1:?메인 저장소 경로를 입력하세요}"
OFFSET="${2:-0}"
NAME="campus-$(basename "$PWD")"

if [ ! -f "$MAIN_REPO/.env" ]; then
  echo "메인 저장소에 .env가 없습니다: $MAIN_REPO/.env" >&2
  exit 1
fi

cp "$MAIN_REPO/.env" .env
# 기존 값 교체 (macOS/Linux 호환)
sed -i.bak "s/^COMPOSE_PROJECT_NAME=.*/COMPOSE_PROJECT_NAME=${NAME}/" .env
sed -i.bak "s/^PORT_OFFSET=.*/PORT_OFFSET=${OFFSET}/" .env
rm -f .env.bak

echo "완료: COMPOSE_PROJECT_NAME=${NAME}, PORT_OFFSET=${OFFSET}"
echo "공용 DB·Redis를 메인에서 띄웠다면 이 worktree에서는 앱만 실행하세요."
