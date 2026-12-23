#!/usr/bin/env bash
# 운영용 값 파일(.env.production)을 새로 만든다. 값은 화면에 보여 주지 않는다.
#   infra/ec2/make-env.sh --from <메인 .env> --site <주소> [--out <저장소 밖 경로>]
# GMS 접속 값만 메인 .env에서 가져오고, 서명 키·내부 토큰·DB 비밀번호는 새로 만든다.
set -euo pipefail
umask 077

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
from="" site="" out="$HOME/campus-deploy/.env.production"

usage() {
  sed -n '2,4p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
  exit 2
}
die() {
  echo "중단: $1" >&2
  exit 1
}

while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || usage
  case "$1" in
    --from) from="$2" ;;
    --site) site="$2" ;;
    --out) out="$2" ;;
    *) usage ;;
  esac
  shift 2
done
[ -n "$from" ] && [ -n "$site" ] || usage

[ -r "$from" ] || die "원본 .env를 읽을 수 없습니다: $from"
[[ "$site" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]] ||
  die "주소는 https://와 포트 없이 소문자 도메인만 적습니다."
if [[ "$site" =~ ^[0-9.]+$ ]]; then
  die "IP만으로는 인증서를 받을 수 없습니다. $(echo "$site" | tr . -).sslip.io 로 적으세요."
fi

out_dir="$(dirname "$out")"
mkdir -p "$out_dir"
out="$(cd "$out_dir" && pwd -P)/$(basename "$out")"
if git -C "$(dirname "$out")" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  die "git 저장소 안에는 만들지 않습니다: $out"
fi
# 덮어쓰면 DB 비밀번호가 바뀌어 이미 만든 DB에 접속하지 못한다.
[ ! -e "$out" ] || die "이미 있습니다. 덮어쓰지 않습니다: $out"

# 메인 .env에서 이름 하나를 읽는다. 앞뒤 따옴표와 CR은 뺀다.
read_value() {
  local line value
  line="$(grep -E "^$1=" "$from" | tail -n 1 || true)"
  value="${line#*=}"
  value="${value%$'\r'}"
  case "$value" in
    \"*\") value="${value#\"}" value="${value%\"}" ;;
    \'*\') value="${value#\'}" value="${value%\'}" ;;
  esac
  printf '%s' "$value"
}

copied=" LLM_BASE_URL LLM_API_KEY LLM_MODEL EMBED_MODEL EMBED_DIM LLM_REASONING_EFFORT LLM_REASONING_HEADROOM_TOKENS "
generated=" POSTGRES_PASSWORD DJANGO_SECRET_KEY JWT_SECRET INTERNAL_API_TOKEN "
optional=" GOOGLE_CLIENT_ID GOOGLE_CLIENT_SECRET "

tmp="$(mktemp "$out.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
missing=""
report=""

while IFS= read -r line || [ -n "$line" ]; do
  if [[ ! "$line" =~ ^([A-Z0-9_]+)=(.*)$ ]]; then
    printf '%s\n' "$line" >>"$tmp"
    continue
  fi
  name="${BASH_REMATCH[1]}"
  value="${BASH_REMATCH[2]}"
  how="기본값"
  if [ "$name" = "SITE_ADDRESS" ]; then
    value="$site" how="입력한 주소"
  elif [[ "$generated" == *" $name "* ]]; then
    value="$(openssl rand -hex 32)" how="새로 만듦"
  elif [[ "$copied" == *" $name "* ]]; then
    found="$(read_value "$name")"
    if [ -n "$found" ]; then value="$found" how="메인 .env에서"; fi
  fi
  case "$value" in
    *\'*) die "$name 에 작은따옴표가 있어 옮길 수 없습니다." ;;
  esac
  if [ -z "$value" ]; then
    how="비어 있음"
    if [[ "$optional" == *" $name "* ]]; then
      how="비어 있음 (선택)"
    else
      missing="$missing $name"
    fi
    printf '%s=\n' "$name" >>"$tmp"
  elif [[ "$value" =~ ^[A-Za-z0-9_./:@%+-]+$ ]]; then
    printf '%s=%s\n' "$name" "$value" >>"$tmp"
  else
    # 작은따옴표로 싸면 compose가 $ 같은 글자를 바꾸지 않는다.
    printf "%s='%s'\n" "$name" "$value" >>"$tmp"
  fi
  report="$report$(printf '  %-36s %s' "$name" "$how")"$'\n'
done <"$here/env.example"

printf '%s' "$report"
[ -z "$missing" ] || die "꼭 필요한 값이 비어 있습니다:$missing (파일을 만들지 않았습니다)"

chmod 600 "$tmp"
mv "$tmp" "$out"
trap - EXIT
echo "만들었습니다: $out ($(ls -l "$out" | cut -c1-10), git 저장소 밖)"
