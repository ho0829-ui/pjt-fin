from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import MinLengthValidator
from django.db import models


class UserRole(models.TextChoices):
    USER = "user", "User"
    ADMIN = "admin", "Admin"


class UserManager(BaseUserManager["User"]):
    """Custom manager using email as the unique login identifier."""

    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email: str | None) -> str:
        if not email:
            return ""
        return email.strip().lower()

    def _create_user(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,
    ) -> User:
        normalized_email = self.normalize_email(email)
        if not normalized_email:
            raise ValueError("이메일은 필수입니다.")

        nickname = extra_fields.get("nickname")
        if not isinstance(nickname, str) or not nickname.strip():
            raise ValueError("닉네임은 필수입니다.")
        extra_fields["nickname"] = nickname.strip()

        user = self.model(email=normalized_email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,
    ) -> User:
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        extra_fields.setdefault("role", UserRole.USER)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,
    ) -> User:
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", UserRole.ADMIN)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        if extra_fields.get("role") != UserRole.ADMIN:
            raise ValueError("Superuser must have role='admin'.")

        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    """Email-based custom User model without a username field."""

    username = None  # type: ignore[assignment]
    email = models.EmailField(unique=True)
    nickname = models.CharField(
        max_length=20,
        unique=True,
        validators=[MinLengthValidator(2)],
    )
    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.USER,
    )
    email_verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["nickname"]

    objects: UserManager = UserManager()  # type: ignore[assignment]

    class Meta:
        db_table = "accounts_user"
        ordering = ["-id"]

    def __str__(self) -> str:
        return self.email
