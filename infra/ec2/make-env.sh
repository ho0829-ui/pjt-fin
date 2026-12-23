#!/usr/bin/env bash
# 운영용 값 파일(.env.production)을 새로 만든다. 값은 화면에 보여 주지 않는다.
#   infra/ec2/make-env.sh --from <메인 .env> --site <주소> [--keys <파일>] [--out <저장소 밖 경로>]
#   infra/ec2/make-env.sh --update <이미 만든 .env.production> --keys <파일>
# GMS 접속 값만 메인 .env에서 가져오고, 서명 키·내부 토큰·DB 비밀번호는 새로 만든다.
# --keys: 메일(MAIL_BACKEND, SMTP_*, MAIL_FROM)과 구글(GOOGLE_CLIENT_*) 값만 적은 파일 (KEY=값).
# --update: 이미 만든 파일에서 --keys에 적은 항목만 바꾼다. 나머지 줄은 그대로 둔다.
set -euo pipefail
umask 077

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
from="" site="" keys="" update="" out="$HOME/campus-deploy/.env.production"

usage() {
  sed -n '2,7p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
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
    --keys) keys="$2" ;;
    --update) update="$2" ;;
    *) usage ;;
  esac
  shift 2
done
# <파일>에서 이름 하나를 읽는다. 앞뒤 따옴표와 CR, 값 뒤의 빈칸은 뺀다.
read_value() {
  local line value
  line="$(grep -E "^$2=" "$1" | tail -n 1 || true)"
  value="${line#*=}"
  value="${value%$'\r'}"
  value="${value%"${value##*[![:space:]]}"}"
  case "$value" in
    \"*\") value="${value#\"}" value="${value%\"}" ;;
    \'*\') value="${value#\'}" value="${value%\'}" ;;
  esac
  printf '%s' "$value"
}

# <파일>에 KEY=값 한 줄을 더한다.
write_value() {
  case "$3" in
    *\'*) die "$2 에 작은따옴표가 있어 옮길 수 없습니다." ;;
  esac
  if [[ -z "$3" || "$3" =~ ^[A-Za-z0-9_./:@%+-]+$ ]]; then
    printf '%s=%s\n' "$2" "$3" >>"$1"
  else
    # 작은따옴표로 싸면 compose가 $ 같은 글자를 바꾸지 않는다.
    printf "%s='%s'\n" "$2" "$3" >>"$1"
  fi
}

keyed=" MAIL_BACKEND SMTP_HOST SMTP_PORT SMTP_USE_TLS SMTP_USER SMTP_PASSWORD MAIL_FROM GOOGLE_CLIENT_ID GOOGLE_CLIENT_SECRET "

# --keys 파일의 이름을 확인한다. 잘못 적은 줄에 비밀값이 있을 수 있어 내용은 보여 주지 않는다.
check_keys() {
  local line name unknown="" number=0
  [ -r "$keys" ] || die "--keys 파일을 읽을 수 없습니다: $keys"
  while IFS= read -r line || [ -n "$line" ]; do
    number=$((number + 1))
    [[ ! "$line" =~ ^[[:space:]]*(#.*)?$ ]] || continue
    [[ "$line" =~ ^([A-Z][A-Z0-9_]*)= ]] ||
      die "--keys 파일 ${number}번째 줄이 KEY=값 꼴이 아닙니다 (= 앞에 빈칸도 없어야 합니다)."
    name="${BASH_REMATCH[1]}"
    [[ "$keyed" == *" $name "* ]] || unknown="$unknown $name"
  done <"$keys"
  [ -z "$unknown" ] || die "--keys 파일에 받지 않는 이름이 있습니다:$unknown"
  if [ -n "$(key_value SMTP_PASSWORD)" ] && [ -z "$(key_value MAIL_BACKEND)" ]; then
    die "SMTP_PASSWORD가 있는데 MAIL_BACKEND가 없습니다. 메일을 보내려면 MAIL_BACKEND=smtp도 적으세요."
  fi
}

key_value() {
  local value bare
  value="$(read_value "$keys" "$1")"
  if [ "$1" = "SMTP_PASSWORD" ]; then
    # 구글은 앱 비밀번호 16자를 네 글자씩 띄워 보여 준다. 복사할 때 섞이는 특수 빈칸까지 뺀다.
    bare="${value//$'\xc2\xa0'/}"
    bare="${bare// /}"
    if [[ "$bare" =~ ^[a-z]{16}$ ]]; then value="$bare"; fi
  fi
  printf '%s' "$value"
}

# 메일·구글 값이 서로 맞는지 본다. 틀리면 서버가 안 뜨거나 메일이 조용히 실패한다.
check_result() {
  local name
  case "$(read_value "$1" MAIL_BACKEND)" in
    locmem) ;;
    smtp)
      for name in SMTP_HOST SMTP_USER SMTP_PASSWORD MAIL_FROM; do
        [ -n "$(read_value "$1" "$name")" ] || die "MAIL_BACKEND=smtp인데 $name 이 비어 있습니다."
      done
      ;;
    *) die "MAIL_BACKEND는 smtp나 locmem만 됩니다." ;;
  esac
  [[ "$(read_value "$1" SMTP_PORT)" =~ ^[0-9]+$ ]] || die "SMTP_PORT는 숫자여야 합니다."
  [ "$(read_value "$1" SMTP_PORT)" != "465" ] || die "SMTP_PORT 465는 지원하지 않습니다. 587을 쓰세요."
  [[ "$(read_value "$1" SMTP_USE_TLS)" =~ ^[01]$ ]] || die "SMTP_USE_TLS는 0이나 1이어야 합니다."
  local id secret
  id="$(read_value "$1" GOOGLE_CLIENT_ID)" secret="$(read_value "$1" GOOGLE_CLIENT_SECRET)"
  if [ "${id:+1}" != "${secret:+1}" ]; then
    die "GOOGLE_CLIENT_ID와 GOOGLE_CLIENT_SECRET은 둘 다 채우거나 둘 다 비워야 합니다."
  fi
}

if [ -n "$update" ]; then
  # 이미 만든 파일에서 --keys에 적은 항목만 바꾼다.
  [ -n "$keys" ] && [ -z "$from$site" ] || usage
  [ -f "$update" ] && [ -r "$update" ] || die "바꿀 파일을 읽을 수 없습니다: $update"
  check_keys
  tmp="$(mktemp "$update.XXXXXX")"
  trap 'rm -f "$tmp"' EXIT
  changed=" "
  while IFS= read -r line || [ -n "$line" ]; do
    name="${line%%=*}"
    if [[ "$line" == *=* && "$keyed" == *" $name "* ]] && [ -n "$(key_value "$name")" ]; then
      write_value "$tmp" "$name" "$(key_value "$name")"
      changed="$changed$name "
    else
      printf '%s\n' "$line" >>"$tmp"
    fi
  done <"$update"
  # 예전 양식으로 만든 파일이라 없는 항목은 끝에 더한다. 적지 않은 것은 기본값을 넣는다.
  for name in $keyed; do
    if ! grep -qE "^$name=" "$tmp"; then
      value="$(key_value "$name")"
      if [ -n "$value" ]; then changed="$changed$name "; else value="$(read_value "$here/env.example" "$name")"; fi
      write_value "$tmp" "$name" "$value"
    fi
  done
  check_result "$tmp"
  chmod 600 "$tmp"
  mv "$tmp" "$update"
  trap - EXIT
  echo "바꾼 항목:${changed% }"
  echo "나머지는 그대로입니다: $update"
  exit 0
fi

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
[ -z "$keys" ] || check_keys

copied=" LLM_BASE_URL LLM_API_KEY LLM_MODEL EMBED_MODEL EMBED_DIM LLM_REASONING_EFFORT LLM_REASONING_HEADROOM_TOKENS "
generated=" POSTGRES_PASSWORD DJANGO_SECRET_KEY JWT_SECRET INTERNAL_API_TOKEN "
optional=" ACME_EMAIL SMTP_USER SMTP_PASSWORD MAIL_FROM GOOGLE_CLIENT_ID GOOGLE_CLIENT_SECRET "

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
    found="$(read_value "$from" "$name")"
    if [ -n "$found" ]; then value="$found" how="메인 .env에서"; fi
  elif [ -n "$keys" ] && [[ "$keyed" == *" $name "* ]]; then
    found="$(key_value "$name")"
    if [ -n "$found" ]; then value="$found" how="--keys에서"; fi
  fi
  if [ -z "$value" ]; then
    how="비어 있음"
    if [[ "$optional" == *" $name "* ]]; then
      how="비어 있음 (선택)"
    else
      missing="$missing $name"
    fi
  fi
  write_value "$tmp" "$name" "$value"
  report="$report$(printf '  %-36s %s' "$name" "$how")"$'\n'
done <"$here/env.example"

printf '%s' "$report"
[ -z "$missing" ] || die "꼭 필요한 값이 비어 있습니다:$missing (파일을 만들지 않았습니다)"
check_result "$tmp"

chmod 600 "$tmp"
mv "$tmp" "$out"
trap - EXIT
echo "만들었습니다: $out ($(ls -l "$out" | cut -c1-10), git 저장소 밖)"
