import logging
from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from campus_common.logging import TRACE_ID_HEADER, generate_trace_id, get_trace_id

logger = logging.getLogger(__name__)


class ErrorCode(StrEnum):
    """Standard API error codes from docs/spec/04-api.md §0 plus INTERNAL_ERROR."""

    VALIDATION_FAILED = "VALIDATION_FAILED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    AUTH_TOKEN_EXPIRED = "AUTH_TOKEN_EXPIRED"
    AUTH_INVALID_CREDENTIALS = "AUTH_INVALID_CREDENTIALS"
    FORBIDDEN = "FORBIDDEN"
    GUEST_NOT_ALLOWED = "GUEST_NOT_ALLOWED"
    EMAIL_NOT_VERIFIED = "EMAIL_NOT_VERIFIED"
    NOT_FOUND = "NOT_FOUND"
    EMAIL_TAKEN = "EMAIL_TAKEN"
    ALREADY_SUBMITTED = "ALREADY_SUBMITTED"
    INVALID_STATE = "INVALID_STATE"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    RATE_LIMITED = "RATE_LIMITED"
    AI_BUDGET_EXCEEDED = "AI_BUDGET_EXCEEDED"
    AI_UNAVAILABLE = "AI_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """Domain/application error serialized into the standard error envelope."""

    def __init__(
        self,
        code: ErrorCode | str,
        status: int,
        message: str,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = ErrorCode(code) if not isinstance(code, ErrorCode) else code
        self.status = status
        self.message = message
        self.details: dict[str, Any] = {} if details is None else details
        self.headers: dict[str, str] | None = dict(headers) if headers is not None else None


def _resolve_trace_id(request: Request) -> str:
    state_trace = getattr(request.state, "trace_id", None)
    if isinstance(state_trace, str) and state_trace:
        return state_trace
    return get_trace_id() or generate_trace_id()


def _error_response(
    *,
    status: int,
    code: ErrorCode,
    message: str,
    details: dict[str, Any] | None,
    trace_id: str,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    merged_headers: dict[str, str] = {}
    if headers:
        for key, value in headers.items():
            if key.lower() != TRACE_ID_HEADER.lower():
                merged_headers[key] = value
    merged_headers[TRACE_ID_HEADER] = trace_id
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code.value,
                "message": message,
                "details": {} if details is None else details,
                "trace_id": trace_id,
            }
        },
        headers=merged_headers,
    )


def _map_http_status(status_code: int) -> tuple[ErrorCode, str]:
    mapping: dict[int, tuple[ErrorCode, str]] = {
        401: (ErrorCode.AUTH_REQUIRED, "로그인이 필요해요."),
        403: (ErrorCode.FORBIDDEN, "접근 권한이 없어요."),
        404: (ErrorCode.NOT_FOUND, "요청한 리소스를 찾을 수 없어요."),
        405: (ErrorCode.VALIDATION_FAILED, "허용되지 않은 요청 방식이에요."),
        429: (ErrorCode.RATE_LIMITED, "요청이 너무 많아요. 잠시 후 다시 시도해 주세요."),
    }
    if status_code in mapping:
        return mapping[status_code]
    if 400 <= status_code < 500:
        return (ErrorCode.VALIDATION_FAILED, "요청을 처리할 수 없어요.")
    return (ErrorCode.INTERNAL_ERROR, "서버 내부 오류가 발생했어요.")


def register_exception_handlers(app: FastAPI) -> None:
    """Attach standard error handlers for AppError, validation, HTTP, and 500 errors."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        trace_id = _resolve_trace_id(request)
        return _error_response(
            status=exc.status,
            code=exc.code,
            message=exc.message,
            details=exc.details,
            trace_id=trace_id,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        trace_id = _resolve_trace_id(request)
        field_errors = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": str(err.get("msg", "")),
                "type": str(err.get("type", "")),
            }
            for err in exc.errors()
        ]
        return _error_response(
            status=400,
            code=ErrorCode.VALIDATION_FAILED,
            message="입력값을 확인해 주세요.",
            details={"errors": field_errors},
            trace_id=trace_id,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        trace_id = _resolve_trace_id(request)
        code, default_message = _map_http_status(exc.status_code)
        message = (
            default_message
            if exc.status_code >= 500 or exc.status_code in {404, 405}
            else (str(exc.detail) if exc.detail else default_message)
        )
        return _error_response(
            status=exc.status_code,
            code=code,
            message=message,
            details={},
            trace_id=trace_id,
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        trace_id = _resolve_trace_id(request)
        logger.error(
            "Unhandled server exception",
            exc_info=(type(exc), exc, exc.__traceback__),
            extra={"trace_id": trace_id},
        )
        return _error_response(
            status=500,
            code=ErrorCode.INTERNAL_ERROR,
            message="서버 내부 오류가 발생했어요.",
            details={},
            trace_id=trace_id,
        )
