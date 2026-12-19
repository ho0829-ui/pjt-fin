export type AuthNoticeCode =
  | "PASSWORD_RESET"
  | "GOOGLE_CANCELED"
  | "GOOGLE_EMAIL_TAKEN"
  | "GOOGLE_FORBIDDEN"
  | "GOOGLE_STATE"
  | "GOOGLE_UNAVAILABLE"
  | "GOOGLE_FAILED";

export type AuthNoticeVariant = "info" | "warning";

export interface ResolvedAuthNotice {
  code: AuthNoticeCode;
  variant: AuthNoticeVariant;
  message: string;
}

const AUTH_NOTICE_MAP = new Map<AuthNoticeCode, { variant: AuthNoticeVariant; message: string }>([
  [
    "PASSWORD_RESET",
    {
      variant: "info",
      message: "비밀번호를 바꿨어요. 새 비밀번호로 로그인해 주세요.",
    },
  ],
  [
    "GOOGLE_CANCELED",
    {
      variant: "warning",
      message: "Google 로그인이 취소되었어요. 다시 시도해 주세요.",
    },
  ],
  [
    "GOOGLE_EMAIL_TAKEN",
    {
      variant: "warning",
      message: "같은 이메일로 가입한 계정이 있어요. 이메일 로그인을 이용해 주세요.",
    },
  ],
  [
    "GOOGLE_FORBIDDEN",
    {
      variant: "warning",
      message: "Google 계정으로 로그인할 수 없어요.",
    },
  ],
  [
    "GOOGLE_STATE",
    {
      variant: "warning",
      message: "로그인 시간이 지났어요. 다시 시도해 주세요.",
    },
  ],
  [
    "GOOGLE_UNAVAILABLE",
    {
      variant: "warning",
      message: "Google 로그인을 지금 쓸 수 없어요.",
    },
  ],
  [
    "GOOGLE_FAILED",
    {
      variant: "warning",
      message: "Google 로그인에 실패했어요. 잠시 후 다시 시도해 주세요.",
    },
  ],
]);

export function resolveAuthNotice(state: unknown): ResolvedAuthNotice | null {
  if (!state || typeof state !== "object") {
    return null;
  }
  const { authNotice, authNoticeMessage } = state as {
    authNotice?: unknown;
    authNoticeMessage?: unknown;
  };
  if (typeof authNotice !== "string") {
    return null;
  }

  const entry = AUTH_NOTICE_MAP.get(authNotice as AuthNoticeCode);
  if (!entry) {
    return null;
  }

  // 403(GOOGLE_FORBIDDEN)만 서버 message 전달을 예외적으로 허용한다.
  const message =
    authNotice === "GOOGLE_FORBIDDEN" &&
    typeof authNoticeMessage === "string" &&
    authNoticeMessage.trim() !== ""
      ? authNoticeMessage.trim()
      : entry.message;

  return {
    code: authNotice as AuthNoticeCode,
    variant: entry.variant,
    message,
  };
}
