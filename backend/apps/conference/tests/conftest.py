from __future__ import annotations

import json
import secrets
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.accounts.tokens import issue_access_token
from apps.common.redis import delete_by_prefix
from apps.common.time import utc_now
from apps.labs.models import ExperimentType

SCHEMAS_DIR = (
    Path(__file__).resolve().parents[4] / "docs" / "openapi" / "schemas" / "experiment-types"
)


def load_experiment_type_schema(type_key: str) -> dict[str, Any]:
    path = SCHEMAS_DIR / f"{type_key}.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _clean_conference_redis_keys() -> Iterator[None]:
    prefix = settings.REDIS_KEY_PREFIX
    assert prefix.startswith("test:")
    delete_by_prefix(prefix)
    yield
    delete_by_prefix(prefix)


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def make_user(db: None) -> Callable[..., User]:
    counter = {"n": 0}

    def _make(
        nickname: str | None = None,
        *,
        verified: bool = True,
        role: UserRole | str = UserRole.USER,
        is_active: bool = True,
        deleted: bool = False,
    ) -> User:
        counter["n"] += 1
        n = counter["n"]
        user = User.objects.create_user(
            email=f"conf{n}@example.com",
            password=secrets.token_urlsafe(16),
            nickname=nickname or f"confuser{n}",
            email_verified_at=utc_now() if verified else None,
        )
        if role != UserRole.USER:
            User.objects.set_role(user, role)
        update_fields: list[str] = []
        if not is_active:
            user.is_active = False
            update_fields.append("is_active")
        if deleted:
            user.deleted_at = utc_now()
            update_fields.append("deleted_at")
        if update_fields:
            user.save(update_fields=[*update_fields, "updated_at"])
        return user

    return _make


@pytest.fixture
def make_experiment_type(db: None) -> Callable[..., ExperimentType]:
    def _make(
        type_key: str = "cpu_scheduler",
        *,
        name: str | None = None,
        schema: dict[str, Any] | None = None,
        use_repo_schema: bool = True,
    ) -> ExperimentType:
        resolved_schema = (
            schema
            if schema is not None
            else (load_experiment_type_schema(type_key) if use_repo_schema else {})
        )
        obj, _ = ExperimentType.objects.update_or_create(
            key=type_key,
            defaults={
                "name": name or type_key,
                "config_schema": resolved_schema,
            },
        )
        return obj

    return _make


def auth_headers(user: User) -> dict[str, str]:
    tok, _ = issue_access_token(user)
    return {"HTTP_AUTHORIZATION": f"Bearer {tok}"}


def guest_headers() -> dict[str, str]:
    return {"HTTP_AUTHORIZATION": f"Bearer {secrets.token_hex(24)}"}
