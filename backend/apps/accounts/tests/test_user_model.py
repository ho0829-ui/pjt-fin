from __future__ import annotations

import secrets

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from apps.accounts.models import User, UserRole


@pytest.mark.django_db
def test_create_user_normalizes_email_and_hashes_password() -> None:
    raw_password = secrets.token_urlsafe(16)
    user = User.objects.create_user(
        email="  Alice.Kim@Example.COM  ",
        password=raw_password,
        nickname="alice_kim",
    )

    assert user.email == "alice.kim@example.com"
    assert user.password != raw_password
    assert user.check_password(raw_password) is True
    assert user.role == UserRole.USER
    assert user.is_staff is False
    assert user.is_superuser is False
    assert user.email_verified_at is None
    assert user.created_at is not None
    assert user.updated_at is not None


@pytest.mark.django_db
def test_create_superuser_sets_admin_role_and_staff_flags() -> None:
    raw_password = secrets.token_urlsafe(16)
    admin_user = User.objects.create_superuser(
        email="Admin@Example.COM",
        password=raw_password,
        nickname="admin_user",
    )

    assert admin_user.email == "admin@example.com"
    assert admin_user.role == UserRole.ADMIN
    assert admin_user.is_staff is True
    assert admin_user.is_superuser is True
    assert admin_user.check_password(raw_password) is True


@pytest.mark.django_db
def test_user_nickname_must_be_unique() -> None:
    raw_password = secrets.token_urlsafe(16)
    User.objects.create_user(
        email="first@example.com",
        password=raw_password,
        nickname="shared_nick",
    )

    with pytest.raises(IntegrityError):
        User.objects.create_user(
            email="second@example.com",
            password=raw_password,
            nickname="shared_nick",
        )


def test_user_has_no_username_field() -> None:
    field_names = {field.name for field in User._meta.get_fields()}
    assert "username" not in field_names
    assert User.USERNAME_FIELD == "email"


@pytest.mark.django_db
def test_user_nickname_length_validation() -> None:
    raw_password = secrets.token_urlsafe(16)
    too_short = User(email="short@example.com", nickname="a")
    too_short.set_password(raw_password)
    with pytest.raises(ValidationError) as exc_info:
        too_short.full_clean()
    assert "nickname" in exc_info.value.message_dict
