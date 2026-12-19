import type { ApiError } from "@/api/errors";

/**
 * 공통 비필드 API 오류 문구를 만든다.
 * CANCELED는 null을 반환해 호출 측이 무시할 수 있게 한다.
 */
export function formatCommonAuthError(error: ApiError): string | null {
  if (error.code === "CANCELED") {
    return null;
  }
  if (error.code === "RATE_LIMITED") {
    return error.retryAfter != null
      ? `요청이 너무 많아요. ${error.retryAfter}초 후 다시 시도해 주세요.`
      : "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.";
  }
  if (error.code === "NETWORK_ERROR") {
    return "서버에 연결하지 못했어요. 네트워크를 확인한 뒤 다시 시도해 주세요.";
  }
  if (
    error.status >= 500 ||
    error.code === "INTERNAL_ERROR" ||
    error.code === "SERVICE_UNAVAILABLE"
  ) {
    return "일시적인 오류가 발생했어요. 잠시 후 다시 시도해 주세요.";
  }
  return error.message || "요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.";
}
