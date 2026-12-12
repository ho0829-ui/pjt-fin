"""Standard error codes and JSON envelope matching Django backend (04-api.md §0, D61)."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from app.logging import trace_id_var


class ErrorCode(StrEnum):
    VALIDATION_FAILED = "VALIDATION_FAILED"
    FORBIDDEN = "FORBIDDEN"
    AI_BUDGET_EXCEEDED = "AI_BUDGET_EXCEEDED"
    AI_UNAVAILABLE = "AI_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ProxyError(Exception):
    """Structured error serialized to {"error": {"code", "message", "details", "trace_id"}}."""

    def __init__(
        self,
        *,
        status_code: int,
        code: ErrorCode,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details: dict[str, Any] = {} if details is None else dict(details)
        super().__init__(message)


class ValidationFailedError(ProxyError):
    def __init__(
        self,
        message: str = "입력값을 확인해 주세요.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            status_code=400,
            code=ErrorCode.VALIDATION_FAILED,
            message=message,
            details=details,
        )


class ForbiddenError(ProxyError):
    def __init__(self, message: str = "접근 권한이 없어요.") -> None:
        super().__init__(
            status_code=403,
            code=ErrorCode.FORBIDDEN,
            message=message,
            details={},
        )


class BudgetExceededError(ProxyError):
    def __init__(
        self,
        message: str = "오늘 전체 AI 예산에 도달했어요.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            status_code=429,
            code=ErrorCode.AI_BUDGET_EXCEEDED,
            message=message,
            details=details,
        )


class AIUnavailableError(ProxyError):
    def __init__(
        self,
        message: str = "지금 AI 응답을 불러올 수 없어요. 잠시 후 다시 시도해 주세요.",
        *,
        reason: str = "upstream_error",
        extra_details: dict[str, Any] | None = None,
    ) -> None:
        details: dict[str, Any] = {"reason": reason}
        if extra_details:
            details.update(extra_details)
        super().__init__(
            status_code=503,
            code=ErrorCode.AI_UNAVAILABLE,
            message=message,
            details=details,
        )


def build_error_payload(
    *,
    code: ErrorCode | str,
    message: str,
    details: dict[str, Any] | None = None,
    trace_id: str | None = None,
) -> dict[str, Any]:
    resolved_trace = trace_id if trace_id is not None else (trace_id_var.get() or "")
    code_value = code.value if isinstance(code, ErrorCode) else str(code)
    return {
        "error": {
            "code": code_value,
            "message": message,
            "details": {} if details is None else details,
            "trace_id": resolved_trace,
        }
    }
