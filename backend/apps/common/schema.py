from __future__ import annotations

import copy
from typing import Any

from drf_spectacular.drainage import set_override
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.plumbing import ResolvedComponent
from rest_framework import serializers

from apps.common.authentication import AssistantBearerAuthentication
from apps.common.pagination import DomainCursorPagination

BEARER_AUTH_SCHEME_NAME = "BearerAuth"


class BearerAuthenticationScheme(OpenApiAuthenticationExtension):
    """Register the single BearerAuth OpenAPI security scheme for BearerAuthentication.

    ``match_subclasses`` makes subclasses such as ``AssistantBearerAuthentication`` (guest tokens
    → 403 instead of 401) resolve to this same scheme, so views never need a per-view
    ``auth=[{"BearerAuth": []}]`` override.
    """

    target_class = "apps.common.authentication.BearerAuthentication"
    name = BEARER_AUTH_SCHEME_NAME
    match_subclasses = True

    def get_security_definition(self, auto_schema: Any) -> dict[str, str]:
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
        }


# drf-spectacular registers security components keyed by the authenticator class, so a
# BearerAuthentication subclass sharing the "BearerAuth" name triggers an "identical names"
# collision warning even though the definition is the same object above. The subclass only
# changes guest-token handling at runtime, so the shared component is intentional.
set_override(AssistantBearerAuthentication, "suppress_collision_warning", True)


class GuestTokenAuthenticationScheme(OpenApiAuthenticationExtension):
    """Register GuestBearerAuth OpenAPI security scheme for GuestTokenAuthentication."""

    target_class = "apps.common.authentication.GuestTokenAuthentication"
    name = "GuestBearerAuth"

    def get_security_definition(self, auto_schema: Any) -> dict[str, str]:
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "GuestToken",
        }


class OptionalGuestTokenAuthenticationScheme(OpenApiAuthenticationExtension):
    """Register GuestBearerAuth OpenAPI scheme for OptionalGuestTokenAuthentication."""

    target_class = "apps.common.authentication.OptionalGuestTokenAuthentication"
    name = "GuestBearerAuth"

    def get_security_definition(self, auto_schema: Any) -> dict[str, str]:
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "GuestToken",
        }


class ErrorDetailSchemaSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    details = serializers.DictField()
    trace_id = serializers.CharField()


class ErrorEnvelopeSchemaSerializer(serializers.Serializer):
    error = ErrorDetailSchemaSerializer()


class EnvelopeAutoSchema(AutoSchema):
    """Reflect EnvelopeJSONRenderer, domain-keyed cursor pagination, and standard error schema."""

    def _get_paginator(self) -> Any:
        paginator = super()._get_paginator()
        if paginator is not None and isinstance(paginator, DomainCursorPagination):
            domain_key = getattr(self.view, "pagination_domain_key", None)
            if domain_key and paginator.domain_key != domain_key:
                paginator = copy.copy(paginator)
                paginator.domain_key = domain_key
        return paginator

    def get_paginated_name(self, serializer_name: str) -> str:
        paginator = self._get_paginator()
        if paginator is not None and isinstance(paginator, DomainCursorPagination):
            domain_key = getattr(paginator, "domain_key", "items")
            pascal_key = "".join(part.capitalize() for part in domain_key.split("_") if part)
            return f"Paginated{pascal_key}{serializer_name}List"
        return super().get_paginated_name(serializer_name)

    def _error_envelope_ref(self) -> dict[str, Any]:
        component = self.resolve_serializer(ErrorEnvelopeSchemaSerializer, direction="response")
        assert isinstance(component, ResolvedComponent)
        return component.ref

    def _get_response_bodies(self, direction: str = "response") -> dict[str, Any]:
        responses = super()._get_response_bodies(direction=direction)
        is_paginated = self._is_list_view() and self._get_paginator() is not None

        for status_code, response_obj in responses.items():
            if not (status_code.startswith("2") and status_code != "204"):
                continue
            if is_paginated:
                continue
            content = response_obj.get("content")
            if not isinstance(content, dict) or "application/json" not in content:
                continue
            json_content = content["application/json"]
            inner_schema = json_content.get("schema")
            if not isinstance(inner_schema, dict):
                continue
            json_content["schema"] = {
                "type": "object",
                "required": ["data", "meta"],
                "properties": {
                    "data": inner_schema,
                    "meta": {
                        "type": "object",
                        "additionalProperties": True,
                    },
                },
            }

        error_ref = self._error_envelope_ref()
        for error_code, description in (
            ("4XX", "Client error response"),
            ("5XX", "Server error response"),
        ):
            if error_code not in responses:
                responses[error_code] = {
                    "description": description,
                    "content": {
                        "application/json": {
                            "schema": error_ref,
                        }
                    },
                }

        return responses
