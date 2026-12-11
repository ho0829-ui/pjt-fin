from __future__ import annotations

import unicodedata
from typing import Any

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import MinLengthValidator
from django.db import models
from django.db.models import Q, Value
from django.db.models.functions import Length, Lower
from django.db.models.lookups import GreaterThanOrEqual

from apps.common.exceptions import ValidationFailed

NICKNAME_MIN_LENGTH = 2
NICKNAME_MAX_LENGTH = 12


def normalize_nickname(raw: Any) -> str:
    """Apply NFKC + strip, reject Cc/Cf chars, and enforce 2..12 character length (D55, N17)."""
    if not isinstance(raw, str):
        raise ValidationFailed(
            details={
                "nickname": [f"닉네임은 {NICKNAME_MIN_LENGTH}~{NICKNAME_MAX_LENGTH}자여야 해요."]
            }
        )
    nfkc = unicodedata.normalize("NFKC", raw)
    if any(unicodedata.category(ch) in {"Cc", "Cf"} for ch in nfkc):
        raise ValidationFailed(
            details={"nickname": ["닉네임에 제어 문자나 서식 문자를 사용할 수 없어요."]}
        )
    normalized = nfkc.strip()
    if not (NICKNAME_MIN_LENGTH <= len(normalized) <= NICKNAME_MAX_LENGTH):
        raise ValidationFailed(
            details={
                "nickname": [f"닉네임은 {NICKNAME_MIN_LENGTH}~{NICKNAME_MAX_LENGTH}자여야 해요."]
            }
        )
    return normalized


class UserRole(models.TextChoices):
    USER = "user", "User"
    ADMIN = "admin", "Admin"


class UserManager(BaseUserManager["User"]):
    """Custom manager using case-insensitive email as the unique login identifier."""

    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email: str | None) -> str:
        if not email:
            return ""
        return email.strip().lower()

    def get_by_natural_key(self, username: str | None) -> User:
        normalized = self.normalize_email(username)
        return self.alias(_lower_email=Lower("email")).get(
            _lower_email=normalized,
            is_active=True,
            deleted_at__isnull=True,
        )

    def _create_user(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,
    ) -> User:
        normalized_email = self.normalize_email(email)
        if not normalized_email:
            raise ValueError("이메일은 필수입니다.")

        extra_fields["nickname"] = normalize_nickname(extra_fields.get("nickname"))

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
        if extra_fields.get("is_superuser") is True:
            raise ValueError("Superuser must be created via create_superuser().")
        extra_fields.setdefault("is_superuser", False)
        extra_fields.setdefault("role", UserRole.USER)
        extra_fields["is_staff"] = extra_fields["role"] == UserRole.ADMIN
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

    def set_role(self, user: User, role: UserRole | str) -> User:
        """Update user role while keeping is_staff and is_superuser consistent (N19)."""
        try:
            resolved_role = UserRole(role) if not isinstance(role, UserRole) else role
        except ValueError as exc:
            raise ValidationFailed(details={"role": ["유효하지 않은 역할이에요."]}) from exc

        user.role = resolved_role
        user.is_staff = resolved_role == UserRole.ADMIN
        if resolved_role != UserRole.ADMIN:
            user.is_superuser = False
        user.save(update_fields=["role", "is_staff", "is_superuser", "updated_at"])
        return user


class User(AbstractUser):
    """Email-based custom User model without a username field."""

    username = None  # type: ignore[assignment]
    email = models.EmailField(unique=True, null=True, blank=True)
    nickname = models.CharField(
        max_length=NICKNAME_MAX_LENGTH,
        unique=True,
        validators=[MinLengthValidator(NICKNAME_MIN_LENGTH)],
    )
    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.USER,
    )
    email_verified_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["nickname"]

    objects: UserManager = UserManager()  # type: ignore[assignment]

    class Meta:
        db_table = "accounts_user"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                name="accounts_user_email_ci_uniq",
            ),
            models.UniqueConstraint(
                Lower("nickname"),
                name="accounts_user_nickname_ci_uniq",
            ),
            models.CheckConstraint(
                condition=GreaterThanOrEqual(Length("nickname"), Value(NICKNAME_MIN_LENGTH)),
                name="accounts_user_nickname_min_len",
            ),
            models.CheckConstraint(
                condition=(
                    Q(role=UserRole.ADMIN, is_staff=True)
                    | (~Q(role=UserRole.ADMIN) & Q(is_staff=False))
                ),
                name="accounts_user_staff_matches_role",
                violation_error_message=(
                    "관리자(admin) 역할과 스태프(is_staff) 상태가 일치해야 해요."
                ),
            ),
            models.CheckConstraint(
                condition=Q(is_superuser=False) | Q(role=UserRole.ADMIN),
                name="accounts_user_superuser_requires_admin",
                violation_error_message="슈퍼유저(is_superuser)는 관리자(admin) 역할이어야 해요.",
            ),
        ]

    def clean(self) -> None:
        super().clean()
        if self.email is not None:
            self.email = type(self).objects.normalize_email(self.email)
        try:
            self.nickname = normalize_nickname(self.nickname)
        except ValidationFailed as exc:
            raise DjangoValidationError(exc.details) from exc

    def save(self, *args: Any, **kwargs: Any) -> None:
        update_fields = kwargs.get("update_fields")
        if self.email is not None:
            self.email = type(self).objects.normalize_email(self.email)
        if update_fields is None or "nickname" in update_fields:
            self.nickname = normalize_nickname(self.nickname)
        self.is_staff = self.role == UserRole.ADMIN
        if update_fields is not None:
            fields = set(update_fields)
            if "role" in fields:
                fields.add("is_staff")
                kwargs["update_fields"] = list(fields)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.email or f"deleted-user-{self.pk}"


class SocialAccount(models.Model):
    """External OAuth account linked to a User (D58: Google login without auto-linking)."""

    provider = models.CharField(max_length=32)
    uid = models.CharField(max_length=255)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="social_accounts",
    )
    email = models.EmailField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounts_socialaccount"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "uid"],
                name="accounts_socialaccount_provider_uid_uniq",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.provider}:{self.uid}"
