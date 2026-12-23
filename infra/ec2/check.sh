#!/usr/bin/env bash
# 배포 점검 (1분 안에 끝난다). 서버가 아니라 밖의 컴퓨터에서 돌린다.
#   infra/ec2/check.sh <주소>      예) infra/ec2/check.sh 203-0-113-10.sslip.io
#   CHECK_CACERT=<파일>            로컬 시험처럼 자체 인증서일 때 믿을 CA
#   CHECK_AI_MODE=mock             AI 모드가 live가 아니어야 할 때 (기본 live)
set -uo pipefail

target="${1:-}"
target="${target#https://}"
target="${target%%/*}"
if [ -z "$target" ]; then
  echo "사용법: infra/ec2/check.sh <주소>" >&2
  exit 2
fi
host="${target%%:*}"
base="https://$target"
want_mode="${CHECK_AI_MODE:-live}"
curl_opts=(--silent --max-time 15)
[ -z "${CHECK_CACERT:-}" ] || curl_opts+=(--cacert "$CHECK_CACERT")

tmp="$(mktemp -d)"
trap 'rm -r "$tmp"' EXIT
failed=0
ok() { printf '  정상  %s\n' "$1"; }
bad() {
  printf '  실패  %s\n' "$1"
  failed=$((failed + 1))
}
# get <이름> <경로>: 본문은 $tmp/이름, 헤더는 $tmp/이름.h, 상태 코드는 표준 출력
get() { curl "${curl_opts[@]}" -o "$tmp/$1" -D "$tmp/$1.h" -w '%{http_code}' "$base$2"; }
header() { tr -d '\r' <"$tmp/$1.h" | awk -F': ' -v n="$2" 'tolower($1) == n { v = $2 } END { print v }'; }

echo "점검: $base"

# 1. 인증서와 첫 화면
code="$(get index /)"
err=$?
if [ $err -eq 60 ]; then
  bad "인증서를 믿을 수 없습니다. web 로그를 보세요 (발급 전이거나 실패)"
  exit 1
elif [ $err -ne 0 ]; then
  bad "접속하지 못했습니다 (curl $err). 주소, 보안 그룹 443, web 컨테이너를 보세요"
  exit 1
fi
until_date="$(echo | openssl s_client -connect "$host:$([ "$host" = "$target" ] && echo 443 || echo "${target##*:}")" \
  -servername "$host" 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)"
ok "인증서 (만료 ${until_date:-확인 못 함})"
if [ "$code" = 200 ] && grep -q 'id="app"' "$tmp/index"; then ok "첫 화면 200"; else bad "첫 화면 ($code)"; fi
cache="$(header index cache-control)"
if [ "$cache" = "no-cache" ]; then ok "첫 화면은 캐시하지 않음"; else bad "첫 화면 Cache-Control: ${cache:-없음}"; fi

asset="$(grep -oE '/assets/[^"]+\.js' "$tmp/index" | head -n 1)"
code="$(get asset "${asset:-/assets/none.js}")"
cache="$(header asset cache-control)"
if [ "$code" = 200 ] && [[ "$cache" == *immutable* ]]; then
  ok "스크립트 200, 오래 캐시"
else
  bad "스크립트 ${asset:-찾지 못함} ($code, ${cache:-캐시 헤더 없음})"
fi

# 2. API
code="$(get ready /api/v1/health/ready)"
if [ "$code" = 200 ]; then ok "백엔드·DB·Redis 준비됨"; else bad "/api/v1/health/ready ($code)"; fi
code="$(get map /api/v1/campus/map)"
if [ "$code" = 200 ] && grep -q '"slug"' "$tmp/map"; then
  ok "캠퍼스 지도 API (건물 $(grep -o '"slug"' "$tmp/map" | wc -l | tr -d ' ')개)"
else
  bad "/api/v1/campus/map ($code). 자료가 없으면 restore.sh를 돌렸는지 보세요"
fi

# 3. 3D 모델
# 모델을 고치면 이름의 버전이 올라가므로 (campus-v2 → v3), 이 저장소에 있는 이름으로 확인한다.
model="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../frontend/public/models" 2>/dev/null &&
  ls campus-v*.glb 2>/dev/null | sort -V | tail -n 1)"
code="$(get glb "/models/${model:-campus.glb}")"
size="$(wc -c <"$tmp/glb" 2>/dev/null | tr -d ' ')"
cache="$(header glb cache-control)"
if [ "$code" = 200 ] && [ "${size:-0}" -gt 1000000 ] && [ "$(head -c 4 "$tmp/glb")" = "glTF" ]; then
  ok "캠퍼스 3D 모델 $model ($((size / 1024))KB)"
else
  bad "캠퍼스 3D 모델 ${model:-파일을 찾지 못함} ($code, ${size:-0}바이트). 배포한 것과 같은 커밋에서 돌렸는지 보세요"
fi
if [[ "$cache" =~ max-age=([0-9]+) ]] && [ "${BASH_REMATCH[1]}" -ge 86400 ]; then
  ok "3D 모델 캐시 ($cache)"
else
  bad "3D 모델 Cache-Control: ${cache:-없음}"
fi

# 4. 밖에서 보이면 안 되는 것
for path in /django-admin/ /django-admin/login/; do
  code="$(get admin "$path")"
  if [ "$code" = 404 ]; then ok "$path 404"; else bad "$path 가 열려 있습니다 ($code)"; fi
done
# telnet:// 는 연결만 해 본다. time_connect가 0이면 연결되지 않은 것이다.
for port in 5432 6379 8000 8001; do
  curl --silent --connect-timeout 4 --max-time 5 -o /dev/null -w '%{time_connect}' \
    "telnet://$host:$port" </dev/null >"$tmp/port.$port" 2>/dev/null &
done
wait
for port in 5432 6379 8000 8001; do
  if [[ "$(cat "$tmp/port.$port")" =~ ^0([.,]0+)?$ ]]; then
    ok "포트 $port 닫힘"
  else
    bad "포트 $port 이 밖에서 열려 있습니다"
  fi
done

# 5. AI 모드 (관제실 지표)
code="$(get metrics /api/v1/control-room/metrics)"
mode="$(grep -oE '"mode": ?"[a-z]+"' "$tmp/metrics" | grep -oE 'mock|live' | head -n 1)"
if [ "$code" = 200 ] && [ "$mode" = "$want_mode" ]; then
  ok "AI 모드 $mode"
else
  bad "AI 모드 ${mode:-알 수 없음} ($code), 기대한 값 $want_mode"
fi
workers="$(grep -oE '"celery_workers": ?[0-9]+' "$tmp/metrics" | grep -oE '[0-9]+$')"
if [ "${workers:-0}" -ge 1 ]; then ok "Celery 워커 ${workers}개"; else bad "Celery 워커가 보이지 않습니다"; fi

echo
if [ "$failed" -eq 0 ]; then
  echo "모두 정상입니다. (${SECONDS}초)"
else
  echo "실패 ${failed}개 (${SECONDS}초)"
  exit 1
fi
