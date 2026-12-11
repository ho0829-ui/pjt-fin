from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response


class Envelope(dict[str, Any]):
    """Explicit marker indicating a response payload is already wrapped in {data, meta}."""


class EnvelopeJSONRenderer(JSONRenderer):
    """Wrap all non-empty successful DRF responses in {"data": ..., "meta": {...}}."""

    def render(
        self,
        data: Any,
        accepted_media_type: str | None = None,
        renderer_context: dict[str, Any] | None = None,
    ) -> bytes:
        response = renderer_context.get("response") if renderer_context else None
        status_code = getattr(response, "status_code", 200)

        if status_code == 204 or (data is None and status_code in {204, 304}):
            return b""

        if status_code >= 400:
            return super().render(data, accepted_media_type, renderer_context)

        if isinstance(data, Envelope):
            envelope: dict[str, Any] = dict(data)
        else:
            envelope = {"data": data, "meta": {}}

        return super().render(envelope, accepted_media_type, renderer_context)


def envelope_response(
    data: Any,
    *,
    meta: dict[str, Any] | None = None,
    status: int = 200,
    headers: Mapping[str, str] | None = None,
) -> Response:
    """Explicit helper when a view needs custom metadata in the success envelope."""
    return Response(
        Envelope({"data": data, "meta": {} if meta is None else meta}),
        status=status,
        headers=dict(headers) if headers else None,
    )
