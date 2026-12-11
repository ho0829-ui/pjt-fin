from __future__ import annotations

import re
import unicodedata
from typing import Any

from apps.accounts.models import NICKNAME_MAX_LENGTH, NICKNAME_MIN_LENGTH

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128

_NICKNAME_ALLOWED_RE = re.compile(r"^[0-9A-Za-z_가-힣]+$")
_HAS_LETTER_RE = re.compile(r"[A-Za-z]")
_HAS_DIGIT_RE = re.compile(r"[0-9]")

RESERVED_NICKNAMES = frozenset(
    {
        "admin",
        "administrator",
        "root",
        "system",
        "staff",
        "관리자",
        "운영자",
        "운영진",
        "운영팀",
        "시스템",
        "조교",
        "지도교수",
        "교수",
        "교수님",
        "cs캠퍼스",
    }
)

BLOCKED_SUBSTRINGS = (
    "시발",
    "씨발",
    "ㅅㅂ",
    "병신",
    "개새끼",
    "좆",
    "니미",
    "fuck",
    "shit",
    "bitch",
)


def validate_nickname(raw: Any) -> str:
    """Validate and return normalized nickname or raise ValueError."""
    if not isinstance(raw, str):
        raise ValueError(f"닉네임은 {NICKNAME_MIN_LENGTH}~{NICKNAME_MAX_LENGTH}자여야 해요.")

    nfkc = unicodedata.normalize("NFKC", raw)
    if any(unicodedata.category(ch) in {"Cc", "Cf"} for ch in nfkc):
        raise ValueError("닉네임에 제어 문자나 서식 문자를 사용할 수 없어요.")

    nickname = nfkc.strip()
    if not (NICKNAME_MIN_LENGTH <= len(nickname) <= NICKNAME_MAX_LENGTH):
        raise ValueError(f"닉네임은 {NICKNAME_MIN_LENGTH}~{NICKNAME_MAX_LENGTH}자여야 해요.")

    if not _NICKNAME_ALLOWED_RE.fullmatch(nickname):
        raise ValueError("닉네임은 한글, 영문, 숫자, _만 쓸 수 있어요.")

    lowered = nickname.lower()
    if lowered.strip("_0123456789") in RESERVED_NICKNAMES:
        raise ValueError("쓸 수 없는 닉네임이에요.")

    squashed = lowered.replace("_", "")
    if any(word in squashed for word in BLOCKED_SUBSTRINGS):
        raise ValueError("쓸 수 없는 닉네임이에요.")

    return nickname


def validate_ascii_email(raw: Any) -> str:
    """Reject non-ASCII email addresses (IDN/fullwidth/soft-hyphen homoglyphs, L3)."""
    if not isinstance(raw, str):
        raise ValueError("올바른 이메일 주소를 입력해 주세요.")
    cleaned = raw.strip()
    if not cleaned or not cleaned.isascii():
        raise ValueError("올바른 이메일 주소를 입력해 주세요.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError("올바른 이메일 주소를 입력해 주세요.")
    return cleaned


def validate_password_strength(password: Any) -> str:
    """Validate password strength (8~128 chars, >=1 ASCII letter and >=1 ASCII digit)."""
    if not isinstance(password, str):
        raise ValueError(f"비밀번호는 {PASSWORD_MIN_LENGTH}~{PASSWORD_MAX_LENGTH}자여야 해요.")
    if not (PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH):
        raise ValueError(f"비밀번호는 {PASSWORD_MIN_LENGTH}~{PASSWORD_MAX_LENGTH}자여야 해요.")
    if not _HAS_LETTER_RE.search(password) or not _HAS_DIGIT_RE.search(password):
        raise ValueError("비밀번호에는 영문과 숫자가 각각 1자 이상 있어야 해요.")
    return password
