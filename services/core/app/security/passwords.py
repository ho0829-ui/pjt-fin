"""Argon2id password hashing and the password strength rule.

Parameters follow the OWASP Password Storage Cheat Sheet minimum for Argon2id
(m=19 MiB, t=2, p=1) to stay light on small Fargate tasks. Hashing runs in the
thread pool so it never blocks the event loop.
"""

import re
import secrets
from functools import lru_cache

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from starlette.concurrency import run_in_threadpool

PASSWORD_MIN_LEN = 8
PASSWORD_MAX_LEN = 128

ARGON2_TIME_COST = 2
ARGON2_MEMORY_COST_KIB = 19 * 1024
ARGON2_PARALLELISM = 1

_hasher = PasswordHasher(
    time_cost=ARGON2_TIME_COST,
    memory_cost=ARGON2_MEMORY_COST_KIB,
    parallelism=ARGON2_PARALLELISM,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

_HAS_LETTER = re.compile(r"[A-Za-z]")
_HAS_DIGIT = re.compile(r"[0-9]")


def check_password_strength(password: str) -> str:
    """Return the password unchanged or raise ValueError (-> 400 VALIDATION_FAILED)."""
    if not PASSWORD_MIN_LEN <= len(password) <= PASSWORD_MAX_LEN:
        raise ValueError(
            f"비밀번호는 {PASSWORD_MIN_LEN}~{PASSWORD_MAX_LEN}자여야 해요.",
        )
    if not _HAS_LETTER.search(password) or not _HAS_DIGIT.search(password):
        raise ValueError("비밀번호에는 영문과 숫자가 각각 1자 이상 있어야 해요.")
    return password


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """Hash of a random secret, verified when no account matches (equal timing)."""
    return _hasher.hash(secrets.token_urlsafe(16))


async def hash_password(password: str) -> str:
    return await run_in_threadpool(_hasher.hash, password)


def _verify_sync(password_hash: str | None, password: str) -> bool:
    target = password_hash if password_hash else _dummy_hash()
    try:
        _hasher.verify(target, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return password_hash is not None


async def verify_password(password_hash: str | None, password: str) -> bool:
    """Verify ``password``. With no hash, run a dummy verify so timing does not leak."""
    return await run_in_threadpool(_verify_sync, password_hash, password)


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


async def warm_up() -> None:
    """Pre-compute the dummy hash (first unknown-email login stays as fast as the rest)."""
    await run_in_threadpool(_dummy_hash)
