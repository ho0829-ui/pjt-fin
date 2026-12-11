from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlsplit

from rest_framework.exceptions import NotFound as DRFNotFound
from rest_framework.pagination import CursorPagination
from rest_framework.request import Request
from rest_framework.response import Response

from apps.common.exceptions import ValidationFailed


class DomainCursorPagination(CursorPagination):
    """Cursor pagination with ?cursor=&limit= and domain-keyed envelope response."""

    page_size = 20
    max_page_size = 100
    page_size_query_param = "limit"
    cursor_query_param = "cursor"
    ordering: str | tuple[str, ...] = "-id"
    domain_key = "items"

    def get_ordering(self, request: Request, queryset: Any, view: Any) -> tuple[str, ...]:
        view_ordering = getattr(view, "cursor_ordering", None)
        if isinstance(view_ordering, str):
            return (view_ordering,)
        if isinstance(view_ordering, (list, tuple)):
            return tuple(view_ordering)
        return super().get_ordering(request, queryset, view)

    def get_page_size(self, request: Request) -> int:
        raw_limit = request.query_params.get(self.page_size_query_param)
        if raw_limit is None or raw_limit == "":
            return self.page_size

        try:
            limit = int(raw_limit)
        except (TypeError, ValueError) as exc:
            raise ValidationFailed(
                details={"limit": [f"1 이상 {self.max_page_size} 이하의 정수를 입력해 주세요."]}
            ) from exc

        if limit < 1 or limit > self.max_page_size:
            raise ValidationFailed(
                details={"limit": [f"1 이상 {self.max_page_size} 이하의 값이어야 해요."]}
            )
        return limit

    def decode_cursor(self, request: Request) -> Any:
        try:
            return super().decode_cursor(request)
        except DRFNotFound as exc:
            raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]}) from exc

    def paginate_queryset(
        self, queryset: Any, request: Request, view: Any = None
    ) -> list[Any] | None:
        self._domain_key = getattr(view, "pagination_domain_key", None) or self.domain_key
        return super().paginate_queryset(queryset, request, view=view)

    def get_next_cursor(self) -> str | None:
        next_link = self.get_next_link()
        if not next_link:
            return None
        query = parse_qs(urlsplit(next_link).query)
        values = query.get(self.cursor_query_param)
        return values[0] if values else None

    def get_paginated_response(self, data: Any) -> Response:
        domain_key = getattr(self, "_domain_key", self.domain_key)
        return Response(
            {
                "data": {domain_key: data},
                "meta": {"next_cursor": self.get_next_cursor()},
            }
        )

    def get_paginated_response_schema(self, schema: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "object",
            "required": ["data", "meta"],
            "properties": {
                "data": {
                    "type": "object",
                    "required": [self.domain_key],
                    "properties": {
                        self.domain_key: schema,
                    },
                },
                "meta": {
                    "type": "object",
                    "required": ["next_cursor"],
                    "properties": {
                        "next_cursor": {
                            "type": "string",
                            "nullable": True,
                        },
                    },
                },
            },
        }
