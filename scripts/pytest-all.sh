#!/usr/bin/env bash
# Run pytest for packages/common and all 4 services in separate processes
# (each service keeps its own top-level `app/` package).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

TARGETS=(
  "packages/common"
  "services/core"
  "services/ai"
  "services/realtime"
  "services/worker"
)

FAILED=0
for target in "${TARGETS[@]}"; do
  echo "==> pytest: ${target}"
  if ! uv run --directory "${ROOT_DIR}/${target}" pytest "$@"; then
    FAILED=1
  fi
done

exit "${FAILED}"
