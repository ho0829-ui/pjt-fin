from __future__ import annotations

import base64
import binascii
import re
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import DataError as DjangoDataError
from rest_framework.pagination import Cursor, CursorPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.utils.urls import replace_query_param

from apps.common.exceptions import ValidationFailed
from apps.common.renderers import Envelope

_URLSAFE_CURSOR_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_ALLOWED_CURSOR_KEYS = frozenset({"r", "o", "p"})


class DomainCursorPagination(CursorPagination):
    """Cursor pagination with URL-safe unpadded tokens and domain-keyed envelope."""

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

    def encode_cursor(self, cursor: Cursor) -> str:
        tokens: dict[str, Any] = {}
        if cursor.offset != 0:
            tokens["o"] = str(cursor.offset)
        if cursor.reverse:
            tokens["r"] = "1"
        if cursor.position is not None:
            tokens["p"] = cursor.position

        querystring = urlencode(tokens, doseq=True)
        encoded = base64.urlsafe_b64encode(querystring.encode("ascii")).rstrip(b"=").decode("ascii")
        return replace_query_param(self.base_url, self.cursor_query_param, encoded)

    def decode_cursor(self, request: Request) -> Cursor | None:
        encoded = request.query_params.get(self.cursor_query_param)
        if encoded is None:
            return None

        if not _URLSAFE_CURSOR_RE.fullmatch(encoded):
            raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]})

        try:
            padded = encoded + "=" * (-len(encoded) % 4)
            querystring = base64.urlsafe_b64decode(padded.encode("ascii")).decode("ascii")
            tokens = parse_qs(querystring, keep_blank_values=True)
        except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
            raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]}) from exc

        if not tokens or not set(tokens.keys()).issubset(_ALLOWED_CURSOR_KEYS):
            raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]})

        try:
            raw_offset = tokens.get("o", ["0"])[0]
            offset = int(raw_offset)
            if offset < 0 or offset > self.offset_cutoff:
                raise ValueError("offset out of range")

            raw_reverse = tokens.get("r", ["0"])[0]
            if raw_reverse not in {"0", "1"}:
                raise ValueError("invalid reverse flag")
            reverse = raw_reverse == "1"

            position: str | None = None
            if "p" in tokens:
                raw_position = tokens["p"][0]
                if not raw_position:
                    raise ValueError("empty cursor position")
                if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_position):
                    raise ValueError("control character in cursor position")
                position = raw_position
        except (TypeError, ValueError) as exc:
            raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]}) from exc

        return Cursor(offset=offset, reverse=reverse, position=position)

    def paginate_queryset(
        self, queryset: Any, request: Request, view: Any = None
    ) -> list[Any] | None:
        self._domain_key = getattr(view, "pagination_domain_key", None) or self.domain_key
        try:
            return super().paginate_queryset(queryset, request, view=view)
        except (ValueError, TypeError, DjangoValidationError, DjangoDataError) as exc:
            if request.query_params.get(self.cursor_query_param):
                raise ValidationFailed(details={"cursor": ["유효하지 않은 커서예요."]}) from exc
            raise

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
            Envelope(
                {
                    "data": {domain_key: data},
                    "meta": {"next_cursor": self.get_next_cursor()},
                }
            )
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
