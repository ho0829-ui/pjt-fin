import { fieldErrors, type ApiError } from "@/api/errors";

/** 관리자 동작이 실패한 이유를 한 줄로 바꾼다. */
export function describeAdminError(error: ApiError): string {
  switch (error.code) {
    case "AUTH_REQUIRED":
    case "AUTH_TOKEN_EXPIRED":
      return "로그인이 끊겼어요. 다시 로그인해 주세요.";
    case "FORBIDDEN":
      return "관리자 권한이 없어요.";
    case "RATE_LIMITED":
      return error.retryAfter != null
        ? `요청이 너무 많아요. ${error.retryAfter}초 뒤 다시 시도해 주세요.`
        : "요청이 너무 많아요. 잠시 뒤 다시 시도해 주세요.";
    case "NETWORK_ERROR":
      return "서버에 연결하지 못했어요. 네트워크를 확인한 뒤 다시 시도해 주세요.";
    case "VALIDATION_FAILED":
      return Object.values(fieldErrors(error)).flat()[0] ?? error.message;
    default:
      return error.message || "잠시 뒤 다시 시도해 주세요.";
  }
}
