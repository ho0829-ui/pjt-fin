from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.conftest import run_alembic

from campus_common import (
    create_app,
    get_current_user,
    get_current_user_optional,
    get_session,
    get_settings,
    require_admin,
    require_internal_token,
    require_verified_user,
)
from campus_common.db import create_engine
from campus_common.models import User

TEST_JWT_SECRET = "test-only-hs256-secret-key-32bytes!!"


def _make_token(
    sub: str,
    *,
    token_type: str | None = "access",
    exp_delta_sec: int = 300,
    include_iat: bool = True,
    secret: str = TEST_JWT_SECRET,
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "sub": sub,
        "exp": int((now + timedelta(seconds=exp_delta_sec)).timestamp()),
    }
    if include_iat:
        payload["iat"] = int(now.timestamp())
    if token_type is not None:
        payload["type"] = token_type
    return jwt.encode(payload, secret, algorithm="HS256")


def _build_auth_app(session_factory: async_sessionmaker[AsyncSession]):
    app = create_app("auth-test", health_path="/health")

    async def override_session():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session

    @app.get("/optional")
    async def optional_route(user: User | None = Depends(get_current_user_optional)):
        return {"user_id": user.id if user else None}

    @app.get("/required")
    async def required_route(user: User = Depends(get_current_user)):
        return {"user_id": user.id}

    @app.get("/verified")
    async def verified_route(user: User = Depends(require_verified_user)):
        return {"user_id": user.id}

    @app.get("/admin")
    async def admin_route(user: User = Depends(require_admin)):
        return {"user_id": user.id}

    @app.get("/internal")
    async def internal_route(_: None = Depends(require_internal_token)):
        return {"ok": True}

    return app


async def test_auth_dependencies_all_branches(
    temp_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    up = run_alembic(temp_database_url, "upgrade", "head")
    assert up.returncode == 0, up.stderr

    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    get_settings.cache_clear()

    engine = create_engine(temp_database_url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with session_factory() as session:
            unverified = User(
                email="unverified@example.com",
                password_hash="h",
                nickname="unverified",
                role="researcher",
            )
            verified = User(
                email="verified@example.com",
                password_hash="h",
                nickname="verified",
                role="researcher",
                email_verified_at=datetime.now(UTC),
            )
            admin = User(
                email="admin@example.com",
                password_hash="h",
                nickname="admin",
                role="admin",
                email_verified_at=datetime.now(UTC),
            )
            deleted = User(
                email="deleted@example.com",
                password_hash="h",
                nickname="deleted",
                role="researcher",
                deleted_at=datetime.now(UTC),
            )
            session.add_all([unverified, verified, admin, deleted])
            await session.commit()
            for u in (unverified, verified, admin, deleted):
                await session.refresh(u)

        app = _build_auth_app(session_factory)
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Optional auth without header -> None; with valid token -> User;
            #    empty / non-Bearer header -> 401 AUTH_REQUIRED
            r = await client.get("/optional")
            assert r.status_code == 200
            assert r.json() == {"user_id": None}

            r = await client.get("/optional", headers={"Authorization": ""})
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "AUTH_REQUIRED"

            r = await client.get("/optional", headers={"Authorization": "Basic dXNlcjpwYXNz"})
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "AUTH_REQUIRED"

            valid_opt_tok = _make_token(str(verified.id))
            r = await client.get("/optional", headers={"Authorization": f"Bearer {valid_opt_tok}"})
            assert r.status_code == 200
            assert r.json() == {"user_id": verified.id}

            # 2. Required auth without header -> 401 AUTH_REQUIRED
            r = await client.get("/required")
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "AUTH_REQUIRED"

            # 3. Optional auth with expired token -> 401 AUTH_TOKEN_EXPIRED
            expired = _make_token(str(verified.id), exp_delta_sec=-60)
            r = await client.get("/optional", headers={"Authorization": f"Bearer {expired}"})
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "AUTH_TOKEN_EXPIRED"

            # 4. Wrong token type ("refresh") -> 401 AUTH_REQUIRED
            refresh_tok = _make_token(str(verified.id), token_type="refresh")
            r = await client.get("/required", headers={"Authorization": f"Bearer {refresh_tok}"})
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "AUTH_REQUIRED"

            # 5. Missing required claim (iat) -> 401 AUTH_REQUIRED
            no_iat = _make_token(str(verified.id), include_iat=False)
            r = await client.get("/required", headers={"Authorization": f"Bearer {no_iat}"})
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "AUTH_REQUIRED"

            # 6. Soft-deleted user -> 401 AUTH_REQUIRED
            deleted_tok = _make_token(str(deleted.id))
            r = await client.get("/required", headers={"Authorization": f"Bearer {deleted_tok}"})
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "AUTH_REQUIRED"

            # 7. Unverified user: /required passes, /verified -> 403 EMAIL_NOT_VERIFIED
            unverified_tok = _make_token(str(unverified.id))
            r = await client.get("/required", headers={"Authorization": f"Bearer {unverified_tok}"})
            assert r.status_code == 200
            assert r.json() == {"user_id": unverified.id}

            r = await client.get("/verified", headers={"Authorization": f"Bearer {unverified_tok}"})
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"

            # 8. Verified researcher: /verified passes, /admin -> 403 FORBIDDEN
            verified_tok = _make_token(str(verified.id))
            r = await client.get("/verified", headers={"Authorization": f"Bearer {verified_tok}"})
            assert r.status_code == 200

            r = await client.get("/admin", headers={"Authorization": f"Bearer {verified_tok}"})
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "FORBIDDEN"

            # 9. Admin user: /admin passes
            admin_tok = _make_token(str(admin.id))
            r = await client.get("/admin", headers={"Authorization": f"Bearer {admin_tok}"})
            assert r.status_code == 200
            assert r.json() == {"user_id": admin.id}

            # 9b. Algorithm pinning (alg=none, HS384 rejected)
            now = datetime.now(UTC)
            none_tok = jwt.encode(
                {
                    "sub": str(verified.id),
                    "type": "access",
                    "iat": int(now.timestamp()),
                    "exp": int((now + timedelta(seconds=300)).timestamp()),
                },
                "",
                algorithm="none",
            )
            r = await client.get("/required", headers={"Authorization": f"Bearer {none_tok}"})
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "AUTH_REQUIRED"

            hs384_tok = jwt.encode(
                {
                    "sub": str(verified.id),
                    "type": "access",
                    "iat": int(now.timestamp()),
                    "exp": int((now + timedelta(seconds=300)).timestamp()),
                },
                TEST_JWT_SECRET + "extra-padding-for-hs384-min-length!",
                algorithm="HS384",
            )
            r = await client.get("/required", headers={"Authorization": f"Bearer {hs384_tok}"})
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "AUTH_REQUIRED"

            # 9c. Invalid/edge sub values (non-ASCII digit, zero, negative, int64 overflow) -> 401
            for bad_sub in ("²", "0", "-1", "abc", str(1 << 63)):
                bad_tok = _make_token(bad_sub)
                r = await client.get("/required", headers={"Authorization": f"Bearer {bad_tok}"})
                assert r.status_code == 401, f"sub={bad_sub!r} returned {r.status_code}"
                assert r.json()["error"]["code"] == "AUTH_REQUIRED"

            # 9d. Leeway boundary (<=10s allowed, >10s expired)
            within_leeway = _make_token(str(verified.id), exp_delta_sec=-5)
            r = await client.get("/required", headers={"Authorization": f"Bearer {within_leeway}"})
            assert r.status_code == 200
            assert r.json() == {"user_id": verified.id}

            past_leeway = _make_token(str(verified.id), exp_delta_sec=-15)
            r = await client.get("/required", headers={"Authorization": f"Bearer {past_leeway}"})
            assert r.status_code == 401
            assert r.json()["error"]["code"] == "AUTH_TOKEN_EXPIRED"

            # 10. JWT_SECRET missing -> 500 INTERNAL_ERROR without leaking config details
            monkeypatch.setenv("JWT_SECRET", "")
            get_settings.cache_clear()
            r = await client.get("/required", headers={"Authorization": f"Bearer {admin_tok}"})
            assert r.status_code == 500
            assert r.json()["error"]["code"] == "INTERNAL_ERROR"
            assert "JWT_SECRET" not in r.text
    finally:
        get_settings.cache_clear()
        await engine.dispose()


async def test_internal_token_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app("internal-test", health_path="/health")

    @app.get("/internal")
    async def internal_route(_: None = Depends(require_internal_token)):
        return {"ok": True}

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Configured token empty -> always 403 even if header sent
            monkeypatch.setenv("INTERNAL_API_TOKEN", "")
            get_settings.cache_clear()
            r = await client.get("/internal")
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "FORBIDDEN"

            r = await client.get("/internal", headers={"X-Internal-Token": "anything"})
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "FORBIDDEN"

            # 2. Configured token set: wrong or missing header -> 403
            monkeypatch.setenv("INTERNAL_API_TOKEN", "expected-internal-token")
            get_settings.cache_clear()
            r = await client.get("/internal")
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "FORBIDDEN"

            r = await client.get("/internal", headers={"X-Internal-Token": "wrong-token"})
            assert r.status_code == 403
            assert r.json()["error"]["code"] == "FORBIDDEN"

            # 3. Matching header -> 200
            r = await client.get(
                "/internal",
                headers={"X-Internal-Token": "expected-internal-token"},
            )
            assert r.status_code == 200
            assert r.json() == {"ok": True}
    finally:
        get_settings.cache_clear()
