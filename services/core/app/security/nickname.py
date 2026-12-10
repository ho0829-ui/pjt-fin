"""Nickname rule shared by signup, PATCH /me and guest tokens.

NFKC + strip, 2~12 characters of Hangul syllables, ASCII letters, digits and ``_``.
Reserved names (staff / AI roles) and a small profanity list are rejected.
"""

import re
import unicodedata

NICKNAME_MIN_LEN = 2
NICKNAME_MAX_LEN = 12

_ALLOWED = re.compile(r"^[0-9A-Za-z_가-힣]+$")

# Exact match after lowercasing and trimming leading/trailing digits and "_".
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

# Substring match after lowercasing and removing "_" (kept short on purpose).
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


def normalize_nickname(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip()


def check_nickname(value: str) -> str:
    """Return the normalized nickname or raise ValueError (-> 400 VALIDATION_FAILED)."""
    nickname = normalize_nickname(value)
    if not NICKNAME_MIN_LEN <= len(nickname) <= NICKNAME_MAX_LEN:
        raise ValueError(f"닉네임은 {NICKNAME_MIN_LEN}~{NICKNAME_MAX_LEN}자여야 해요.")
    if not _ALLOWED.fullmatch(nickname):
        raise ValueError("닉네임은 한글, 영문, 숫자, _만 쓸 수 있어요.")
    lowered = nickname.lower()
    if lowered.strip("_0123456789") in RESERVED_NICKNAMES:
        raise ValueError("쓸 수 없는 닉네임이에요.")
    squashed = lowered.replace("_", "")
    if any(word in squashed for word in BLOCKED_SUBSTRINGS):
        raise ValueError("쓸 수 없는 닉네임이에요.")
    return nickname
