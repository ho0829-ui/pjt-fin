"""BearerAuth OpenAPI scheme is shared by BearerAuthentication subclasses without collisions."""

from __future__ import annotations

from drf_spectacular.drainage import GENERATOR_STATS
from drf_spectacular.generators import SchemaGenerator

from apps.common.authentication import AssistantBearerAuthentication, BearerAuthentication
from apps.common.schema import BEARER_AUTH_SCHEME_NAME, BearerAuthenticationScheme


def test_bearer_scheme_matches_assistant_subclass() -> None:
    for authenticator in (BearerAuthentication(), AssistantBearerAuthentication()):
        scheme = BearerAuthenticationScheme.get_match(authenticator)
        assert isinstance(scheme, BearerAuthenticationScheme)
        assert scheme.name == BEARER_AUTH_SCHEME_NAME


def test_schema_shares_bearer_auth_without_collision_warning() -> None:
    GENERATOR_STATS.reset()
    schema = SchemaGenerator().get_schema(request=None, public=True)
    assert schema is not None

    collision_warnings = [msg for msg in GENERATOR_STATS._warn_cache if "identical names" in msg]
    assert collision_warnings == []

    assert schema["components"]["securitySchemes"][BEARER_AUTH_SCHEME_NAME] == {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
    }
    # AssistantBearerAuthentication view (no per-view auth override) and a plain
    # BearerAuthentication view resolve to the same security requirement.
    ai_usage = schema["paths"]["/api/v1/me/ai-usage"]["get"]
    admin_check = schema["paths"]["/api/v1/admin/ai/check"]["get"]
    assert ai_usage["security"] == [{BEARER_AUTH_SCHEME_NAME: []}]
    assert admin_check["security"] == [{BEARER_AUTH_SCHEME_NAME: []}]
