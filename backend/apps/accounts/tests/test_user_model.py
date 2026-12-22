from __future__ import annotations

import secrets

import pytest
from django.contrib.auth import authenticate
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models.functions import Lower

from apps.accounts.admin import UserAdmin
from apps.accounts.models import User, UserRole
from apps.common.exceptions import ValidationFailed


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
def test_email_case_insensitive_uniqueness_login_and_index_plan() -> None:
    raw_password = secrets.token_urlsafe(16)
    user = User.objects.create_user(
        email="Mixed.Case@Example.com",
        password=raw_password,
        nickname="mixedcase",
    )
    assert user.email == "mixed.case@example.com"

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            User.objects.create(
                email="MIXED.CASE@EXAMPLE.COM",
                nickname="mixedcase2",
            )

    # DB-level functional unique index blocks even direct SQL bypass.
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO accounts_user (
                        password, is_superuser, first_name, last_name,
                        is_staff, is_active, date_joined, email, nickname,
                        role, created_at, updated_at
                    ) VALUES (
                        '', false, '', '', false, true, NOW(),
                        'MIXED.CASE@Example.COM', 'rawbypass', 'user', NOW(), NOW()
                    )
                    """
                )

    authed = authenticate(email="MIXED.CASE@example.com", password=raw_password)
    assert authed is not None
    assert authed.id == user.id

    # Verify natural-key lookup uses the functional Lower(email) index (N6).
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL enable_seqscan = off")
        # Drop the default `-id` ordering, as the real `.get()` lookup does. With it, the planner
        # may walk the primary key instead once autovacuum has recorded a near-empty table.
        qs = (
            User.objects.alias(_lower_email=Lower("email"))
            .filter(_lower_email="mixed.case@example.com")
            .order_by()
        )
        plan = qs.explain()
    assert "accounts_user_email_ci_uniq" in plan


@pytest.mark.django_db
def test_create_superuser_sets_admin_role_and_enforces_invariants() -> None:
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

    with pytest.raises(ValueError, match="create_superuser"):
        User.objects.create_user(
            email="sneaky@example.com",
            password=raw_password,
            nickname="sneakyusr",
            is_superuser=True,
        )

    with pytest.raises(ValueError, match="is_staff"):
        User.objects.create_superuser(
            email="bad1@example.com",
            password=raw_password,
            nickname="badadmin1",
            is_staff=False,
        )

    with pytest.raises(ValueError, match="role"):
        User.objects.create_superuser(
            email="bad2@example.com",
            password=raw_password,
            nickname="badadmin2",
            role=UserRole.USER,
        )


@pytest.mark.django_db
def test_role_and_is_staff_single_source_of_truth_and_db_constraints() -> None:
    raw_password = secrets.token_urlsafe(16)

    promoted = User.objects.create_user(
        email="roleadmin@example.com",
        password=raw_password,
        nickname="roleadmin",
        role=UserRole.ADMIN,
    )
    assert promoted.is_staff is True

    forced_user = User.objects.create_user(
        email="roleuser@example.com",
        password=raw_password,
        nickname="roleuser",
        role=UserRole.USER,
        is_staff=True,
    )
    assert forced_user.is_staff is False

    # DB CheckConstraints block QuerySet.update() bypasses (N7).
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            User.objects.filter(pk=forced_user.pk).update(role=UserRole.ADMIN)

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            User.objects.filter(pk=forced_user.pk).update(is_superuser=True)

    forced_user.role = UserRole.ADMIN
    forced_user.save(update_fields=["role"])
    forced_user.refresh_from_db()
    assert forced_user.is_staff is True

    assert "is_staff" in UserAdmin.readonly_fields

    # set_role() promotes/demotes cleanly, clearing is_superuser on demotion (N19).
    su = User.objects.create_superuser(
        email="demote_me@example.com",
        password=raw_password,
        nickname="demoteme",
    )
    User.objects.set_role(su, UserRole.USER)
    su.refresh_from_db()
    assert su.role == UserRole.USER
    assert su.is_staff is False
    assert su.is_superuser is False

    User.objects.set_role(su, UserRole.ADMIN)
    su.refresh_from_db()
    assert su.role == UserRole.ADMIN
    assert su.is_staff is True
    assert su.is_superuser is False

    with pytest.raises(ValidationFailed):
        User.objects.set_role(su, "not_a_role")

    constraints_by_name = {c.name: c for c in User._meta.constraints}
    assert (
        "관리자" in constraints_by_name["accounts_user_staff_matches_role"].violation_error_message
    )
    assert (
        "슈퍼유저"
        in constraints_by_name["accounts_user_superuser_requires_admin"].violation_error_message
    )


@pytest.mark.django_db
def test_user_nickname_case_insensitive_uniqueness() -> None:
    raw_password = secrets.token_urlsafe(16)
    User.objects.create_user(
        email="first@example.com",
        password=raw_password,
        nickname="Kim",
    )

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            User.objects.create_user(
                email="second@example.com",
                password=raw_password,
                nickname="kim",
            )


def test_user_has_no_username_field() -> None:
    field_names = {field.name for field in User._meta.get_fields()}
    assert "username" not in field_names
    assert User.USERNAME_FIELD == "email"


@pytest.mark.django_db
def test_user_nickname_nfkc_and_length_boundaries_d55_and_non_manager_paths() -> None:
    raw_password = secrets.token_urlsafe(16)

    # 1 char & 13 chars rejected by manager (ValidationFailed)
    with pytest.raises(ValidationFailed):
        User.objects.create_user(email="n1@example.com", password=raw_password, nickname="a")

    with pytest.raises(ValidationFailed):
        User.objects.create_user(email="n13@example.com", password=raw_password, nickname="a" * 13)

    # Non-manager objects.create() / save() also raise ValidationFailed, never 500 DataError (N8)
    with pytest.raises(ValidationFailed):
        User.objects.create(email="create13@example.com", nickname="a" * 13)

    with pytest.raises(ValidationFailed):
        User.objects.create(email="create1@example.com", nickname="a")

    # 2 chars and 12 chars accepted; NFKC + strip applied
    u2 = User.objects.create_user(
        email="n2@example.com",
        password=raw_password,
        nickname="  ＡＢ  ",
    )
    assert u2.nickname == "AB"

    u12 = User.objects.create_user(
        email="n12@example.com",
        password=raw_password,
        nickname="a" * 12,
    )
    assert len(u12.nickname) == 12

    u12.nickname = "b" * 13
    with pytest.raises(ValidationFailed):
        u12.save()

    # full_clean validates MinLengthValidator(2)
    too_short = User(email="short@example.com", nickname="a")
    too_short.set_password(raw_password)
    with pytest.raises(ValidationError) as exc_info:
        too_short.full_clean()
    assert "nickname" in exc_info.value.message_dict

    # DB CheckConstraint rejects 1-char bypass via direct SQL
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO accounts_user (
                        password, is_superuser, first_name, last_name,
                        is_staff, is_active, date_joined, email, nickname,
                        role, created_at, updated_at
                    ) VALUES (
                        '', false, '', '', false, true, NOW(),
                        'shortdb@example.com', 'x', 'user', NOW(), NOW()
                    )
                    """
                )


@pytest.mark.django_db
@pytest.mark.parametrize("bad_nickname", ["ab\tcd", "ab\ncd", "ab\x00cd", "ab\u200bcd"])
def test_user_nickname_rejects_control_and_format_characters_n17(bad_nickname: str) -> None:
    raw_password = secrets.token_urlsafe(16)
    with pytest.raises(ValidationFailed):
        User.objects.create_user(
            email="ctrl@example.com",
            password=raw_password,
            nickname=bad_nickname,
        )
