from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from django.core.exceptions import (
    PermissionDenied as DjangoPermissionDenied,
)
from django.core.exceptions import (
    RequestDataTooBig,
    SuspiciousOperation,
)
from django.http import Http404
from redis.exceptions import (
    BusyLoadingError as RedisBusyLoadingError,
)
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
)
from redis.exceptions import (
    TimeoutError as RedisTimeoutError,
)
from rest_framework import exceptions as drf_exceptions
from rest_framework.response import Response

from apps.common.logging import REQUEST_ID_HEADER, resolve_trace_id

logger = logging.getLogger(__name__)


class ErrorCode(StrEnum):
    """Standard API error codes defined by docs/spec/04-api.md §0."""

    VALIDATION_FAILED = "VALIDATION_FAILED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    AUTH_TOKEN_EXPIRED = "AUTH_TOKEN_EXPIRED"
    AUTH_INVALID_CREDENTIALS = "AUTH_INVALID_CREDENTIALS"
    FORBIDDEN = "FORBIDDEN"
    GUEST_NOT_ALLOWED = "GUEST_NOT_ALLOWED"
    EMAIL_NOT_VERIFIED = "EMAIL_NOT_VERIFIED"
    NOT_FOUND = "NOT_FOUND"
    EMAIL_TAKEN = "EMAIL_TAKEN"
    NICKNAME_TAKEN = "NICKNAME_TAKEN"
    ALREADY_SUBMITTED = "ALREADY_SUBMITTED"
    INVALID_STATE = "INVALID_STATE"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    RATE_LIMITED = "RATE_LIMITED"
    AI_BUDGET_EXCEEDED = "AI_BUDGET_EXCEEDED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    AI_UNAVAILABLE = "AI_UNAVAILABLE"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"


class ApiError(drf_exceptions.APIException):
    """Base application error serialized into the standard error envelope.

    Subclasses DRF APIException so DRF authentication/permission/throttle internals
    that catch APIException handle ApiError consistently.
    """

    def __init__(
        self,
        status_code: int,
        code: ErrorCode | str,
        message: str,
        details: dict[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        resolved_code = ErrorCode(code) if not isinstance(code, ErrorCode) else code
        self.status_code = status_code
        self.code = resolved_code
        self.error_code = resolved_code
        self.message = message
        self.details: dict[str, Any] = {} if details is None else dict(details)
        self.headers: dict[str, str] = {} if headers is None else dict(headers)
        super().__init__(detail=message, code=resolved_code.value)


class ValidationFailed(ApiError):
    def __init__(
        self,
        message: str = "입력값을 확인해 주세요.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(400, ErrorCode.VALIDATION_FAILED, message, details=details)


class AuthRequired(ApiError):
    def __init__(
        self,
        code: ErrorCode = ErrorCode.AUTH_REQUIRED,
        message: str = "로그인이 필요해요.",
        details: dict[str, Any] | None = None,
        auth_header: str = "Bearer",
    ) -> None:
        super().__init__(
            401,
            code,
            message,
            details=details,
            headers={"WWW-Authenticate": auth_header},
        )


class Forbidden(ApiError):
    def __init__(
        self,
        code: ErrorCode = ErrorCode.FORBIDDEN,
        message: str = "접근 권한이 없어요.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(403, code, message, details=details)


class NotFound(ApiError):
    def __init__(
        self,
        message: str = "요청한 리소스를 찾을 수 없어요.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(404, ErrorCode.NOT_FOUND, message, details=details)


class Conflict(ApiError):
    def __init__(
        self,
        code: ErrorCode = ErrorCode.INVALID_STATE,
        message: str = "현재 상태에서는 요청을 처리할 수 없어요.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(409, code, message, details=details)


class AccountLocked(ApiError):
    def __init__(
        self,
        *,
        retry_after: int,
        message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        retry_sec = max(1, int(retry_after))
        minutes = max(1, (retry_sec + 59) // 60)
        resolved_message = (
            message
            or f"로그인에 여러 번 실패해 잠시 잠겼어요. {minutes}분 뒤에 다시 시도해 주세요."
        )
        resolved_details = {"retry_after_sec": retry_sec}
        if details:
            resolved_details.update(details)
        super().__init__(
            423,
            ErrorCode.ACCOUNT_LOCKED,
            resolved_message,
            details=resolved_details,
            headers={"Retry-After": str(retry_sec)},
        )


class RateLimited(ApiError):
    def __init__(
        self,
        *,
        retry_after: int | None = None,
        code: ErrorCode = ErrorCode.RATE_LIMITED,
        message: str = "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.",
        details: dict[str, Any] | None = None,
    ) -> None:
        headers: dict[str, str] = {"X-RateLimit-Remaining": "0"}
        if retry_after is not None:
            headers["Retry-After"] = str(max(0, int(retry_after)))
        super().__init__(429, code, message, details=details, headers=headers)


class ServiceUnavailable(ApiError):
    def __init__(
        self,
        code: ErrorCode = ErrorCode.SERVICE_UNAVAILABLE,
        message: str = "서비스를 일시적으로 이용할 수 없어요.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(503, code, message, details=details)


def build_error_payload(
    *,
    code: ErrorCode | str,
    message: str,
    details: dict[str, Any] | None,
    trace_id: str,
) -> dict[str, Any]:
    code_value = code.value if isinstance(code, ErrorCode) else str(code)
    return {
        "error": {
            "code": code_value,
            "message": message,
            "details": {} if details is None else details,
            "trace_id": trace_id,
        }
    }


def _normalize_drf_detail(detail: Any) -> Any:
    if isinstance(detail, Mapping):
        return {str(key): _normalize_drf_detail(value) for key, value in detail.items()}
    if isinstance(detail, list):
        return [_normalize_drf_detail(item) for item in detail]
    return str(detail)


def _format_validation_details(detail: Any) -> dict[str, Any]:
    normalized = _normalize_drf_detail(detail)
    if isinstance(normalized, dict):
        return normalized
    if isinstance(normalized, list):
        return {"non_field_errors": normalized}
    return {"non_field_errors": [str(normalized)]}


def _map_status(status_code: int) -> tuple[ErrorCode, str]:
    mapping: dict[int, tuple[ErrorCode, str]] = {
        400: (ErrorCode.VALIDATION_FAILED, "입력값을 확인해 주세요."),
        401: (ErrorCode.AUTH_REQUIRED, "로그인이 필요해요."),
        403: (ErrorCode.FORBIDDEN, "접근 권한이 없어요."),
        404: (ErrorCode.NOT_FOUND, "요청한 리소스를 찾을 수 없어요."),
        405: (ErrorCode.VALIDATION_FAILED, "허용되지 않은 요청 방식이에요."),
        409: (ErrorCode.INVALID_STATE, "현재 상태에서는 요청을 처리할 수 없어요."),
        415: (ErrorCode.VALIDATION_FAILED, "지원하지 않는 요청 형식이에요."),
        423: (ErrorCode.ACCOUNT_LOCKED, "계정이 일시적으로 잠겼어요."),
        429: (ErrorCode.RATE_LIMITED, "요청이 너무 많아요. 잠시 후 다시 시도해 주세요."),
        503: (ErrorCode.SERVICE_UNAVAILABLE, "서비스를 일시적으로 이용할 수 없어요."),
    }
    if status_code in mapping:
        return mapping[status_code]
    if 400 <= status_code < 500:
        return (ErrorCode.VALIDATION_FAILED, "요청을 처리할 수 없어요.")
    return (ErrorCode.INTERNAL_ERROR, "서버 내부 오류가 발생했어요.")


def _extract_error_code(exc: Exception, default_code: ErrorCode) -> ErrorCode:
    explicit = getattr(exc, "error_code", None)
    if isinstance(explicit, ErrorCode):
        return explicit
    if isinstance(explicit, str):
        try:
            return ErrorCode(explicit)
        except ValueError:
            return default_code
    return default_code


def _auth_headers(exc: Exception, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    headers = dict(extra) if extra else {}
    has_www_auth = any(key.lower() == "www-authenticate" for key in headers)
    if not has_www_auth:
        headers["WWW-Authenticate"] = str(getattr(exc, "auth_header", None) or "Bearer")
    return headers


def _make_response(
    *,
    status_code: int,
    code: ErrorCode,
    message: str,
    details: dict[str, Any] | None,
    trace_id: str,
    headers: Mapping[str, str] | None = None,
) -> Response:
    merged_headers: dict[str, str] = {}
    if headers:
        for key, value in headers.items():
            if key.lower() != REQUEST_ID_HEADER.lower():
                merged_headers[key] = value
    merged_headers[REQUEST_ID_HEADER] = trace_id
    return Response(
        build_error_payload(
            code=code,
            message=message,
            details=details,
            trace_id=trace_id,
        ),
        status=status_code,
        headers=merged_headers,
    )


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    """DRF exception handler returning the standard error envelope for all errors."""
    from rest_framework.views import set_rollback

    request = context.get("request")
    trace_id = resolve_trace_id(request)

    if isinstance(exc, ApiError):
        set_rollback()
        headers = _auth_headers(exc, exc.headers) if exc.status_code == 401 else exc.headers
        return _make_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
            trace_id=trace_id,
            headers=headers,
        )

    if isinstance(exc, drf_exceptions.ValidationError):
        set_rollback()
        return _make_response(
            status_code=400,
            code=ErrorCode.VALIDATION_FAILED,
            message="입력값을 확인해 주세요.",
            details=_format_validation_details(exc.detail),
            trace_id=trace_id,
        )

    if isinstance(exc, drf_exceptions.MethodNotAllowed):
        set_rollback()
        return _make_response(
            status_code=405,
            code=ErrorCode.VALIDATION_FAILED,
            message="허용되지 않은 요청 방식이에요.",
            details={},
            trace_id=trace_id,
        )

    if isinstance(exc, (Http404, drf_exceptions.NotFound)):
        set_rollback()
        return _make_response(
            status_code=404,
            code=ErrorCode.NOT_FOUND,
            message="요청한 리소스를 찾을 수 없어요.",
            details={},
            trace_id=trace_id,
        )

    if isinstance(exc, (drf_exceptions.NotAuthenticated, drf_exceptions.AuthenticationFailed)):
        set_rollback()
        code = _extract_error_code(exc, ErrorCode.AUTH_REQUIRED)
        message = (
            "로그인이 만료되었어요."
            if code == ErrorCode.AUTH_TOKEN_EXPIRED
            else "로그인이 필요해요."
        )
        return _make_response(
            status_code=401,
            code=code,
            message=message,
            details={},
            trace_id=trace_id,
            headers=_auth_headers(exc),
        )

    if isinstance(exc, (DjangoPermissionDenied, drf_exceptions.PermissionDenied)):
        set_rollback()
        code = _extract_error_code(exc, ErrorCode.FORBIDDEN)
        return _make_response(
            status_code=403,
            code=code,
            message="접근 권한이 없어요.",
            details={},
            trace_id=trace_id,
        )

    if isinstance(exc, drf_exceptions.Throttled):
        set_rollback()
        headers: dict[str, str] = {}
        if exc.wait is not None:
            headers["Retry-After"] = str(max(1, math.ceil(exc.wait)))
        return _make_response(
            status_code=429,
            code=ErrorCode.RATE_LIMITED,
            message="요청이 너무 많아요. 잠시 후 다시 시도해 주세요.",
            details={},
            trace_id=trace_id,
            headers=headers,
        )

    if isinstance(exc, drf_exceptions.ParseError):
        set_rollback()
        return _make_response(
            status_code=400,
            code=ErrorCode.VALIDATION_FAILED,
            message="요청 본문 형식이 올바르지 않아요.",
            details={},
            trace_id=trace_id,
        )

    if isinstance(exc, SuspiciousOperation):
        set_rollback()
        logger.warning(
            "Rejected suspicious request (%s)",
            type(exc).__name__,
            extra={"trace_id": trace_id},
        )
        message = (
            "요청 본문이 허용된 크기를 초과했어요."
            if isinstance(exc, RequestDataTooBig)
            else "요청을 처리할 수 없어요."
        )
        return _make_response(
            status_code=400,
            code=ErrorCode.VALIDATION_FAILED,
            message=message,
            details={},
            trace_id=trace_id,
        )

    if isinstance(exc, drf_exceptions.APIException):
        set_rollback()
        default_code, message = _map_status(exc.status_code)
        code = _extract_error_code(exc, default_code)
        headers = _auth_headers(exc) if exc.status_code == 401 else None
        return _make_response(
            status_code=exc.status_code,
            code=code,
            message=message,
            details={},
            trace_id=trace_id,
            headers=headers,
        )

    if isinstance(exc, (RedisConnectionError, RedisTimeoutError, RedisBusyLoadingError)):
        set_rollback()
        logger.warning(
            "Redis dependency unavailable (%s)",
            type(exc).__name__,
            extra={"trace_id": trace_id},
        )
        return _make_response(
            status_code=503,
            code=ErrorCode.SERVICE_UNAVAILABLE,
            message="서비스를 일시적으로 이용할 수 없어요.",
            details={},
            trace_id=trace_id,
        )

    set_rollback()
    logger.error(
        "Unhandled server exception",
        exc_info=(type(exc), exc, exc.__traceback__),
        extra={"trace_id": trace_id},
    )
    return _make_response(
        status_code=500,
        code=ErrorCode.INTERNAL_ERROR,
        message="서버 내부 오류가 발생했어요.",
        details={},
        trace_id=trace_id,
    )
