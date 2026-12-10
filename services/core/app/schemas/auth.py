"""Core API schemas module for the `auth` domain (docs/ownership.md)."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.schemas.me import Me, Nickname
from app.security.passwords import PASSWORD_MAX_LEN, check_password_strength

EMAIL_MAX_LEN = 254
TOKEN_MAX_LEN = 256


def _normalize_email(value: str) -> str:
    return value.strip().lower()


Email = Annotated[EmailStr, Field(max_length=EMAIL_MAX_LEN), AfterValidator(_normalize_email)]
NewPassword = Annotated[str, AfterValidator(check_password_strength)]
OneTimeToken = Annotated[str, Field(min_length=1, max_length=TOKEN_MAX_LEN)]


# Requests
class SignupRequest(BaseModel):
    email: Email
    password: NewPassword
    nickname: Nickname


class LoginRequest(BaseModel):
    email: Email
    password: str = Field(min_length=1, max_length=PASSWORD_MAX_LEN)


class EmailRequest(BaseModel):
    email: Email


class VerifyEmailRequest(BaseModel):
    token: OneTimeToken


class ResetPasswordRequest(BaseModel):
    token: OneTimeToken
    new_password: NewPassword


class GuestRequest(BaseModel):
    nickname: Nickname


class TokenBatchRequest(BaseModel):
    count: int = Field(default=1, ge=1, le=1000)
    email_verified: bool = False
    ttl_minutes: int = Field(default=15, ge=1, le=180)


# Responses
class AuthSession(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int
    user: Me


class AuthSessionResponse(BaseModel):
    data: AuthSession


class VerifyEmailResult(BaseModel):
    user: Me


class VerifyEmailResponse(BaseModel):
    data: VerifyEmailResult


class Accepted(BaseModel):
    accepted: Literal[True] = True


class AcceptedResponse(BaseModel):
    data: Accepted


class PasswordResetResult(BaseModel):
    reset: Literal[True] = True


class PasswordResetResponse(BaseModel):
    data: PasswordResetResult


class GuestSession(BaseModel):
    guest_token: str
    guest_id: UUID
    nickname: str
    expires_at: datetime


class GuestSessionResponse(BaseModel):
    data: GuestSession


class TokenBatchItem(BaseModel):
    user_id: int
    access_token: str


class TokenBatch(BaseModel):
    expires_in: int
    tokens: list[TokenBatchItem]


class TokenBatchResponse(BaseModel):
    data: TokenBatch
