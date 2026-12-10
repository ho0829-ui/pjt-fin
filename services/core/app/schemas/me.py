"""Core API schemas module for the `me` domain (docs/ownership.md)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel

from app.security.nickname import check_nickname
from campus_common.models import User

Nickname = Annotated[str, AfterValidator(check_nickname)]


class Me(BaseModel):
    id: int
    email: str | None
    nickname: str
    role: Literal["researcher", "admin"]
    email_verified: bool
    auth_provider: Literal["local", "google"]
    created_at: datetime

    @classmethod
    def from_user(cls, user: User) -> "Me":
        return cls(
            id=user.id,
            email=user.email,
            nickname=user.nickname,
            role="admin" if user.role == "admin" else "researcher",
            email_verified=user.email_verified_at is not None,
            auth_provider="local" if user.password_hash is not None else "google",
            created_at=user.created_at,
        )


class MeResponse(BaseModel):
    data: Me


class UpdateMeRequest(BaseModel):
    nickname: Nickname
