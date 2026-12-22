import { apiClient, unwrap, type ApiEnvelope, type AuthSession } from "@/api/client";
import type { components } from "@/api/schema";

export type LoginRequest = components["schemas"]["LoginRequest"];
export type SignupRequest = components["schemas"]["SignupRequest"];
export type VerifyEmailRequest = components["schemas"]["VerifyEmailRequest"];
export type VerifyEmailResponse = components["schemas"]["VerifyEmailResponse"];
export type EmailRequest = components["schemas"]["EmailRequest"];
export type AcceptedResponse = components["schemas"]["AcceptedResponse"];
export type PasswordResetConfirmRequest = components["schemas"]["PasswordResetConfirmRequest"];
export type PasswordResetResponse = components["schemas"]["PasswordResetResponse"];
export type GoogleStartResponse = components["schemas"]["GoogleStartResponse"];
export type GoogleExchangeRequest = components["schemas"]["GoogleExchangeRequest"];
export type SchemaAuthSession = components["schemas"]["AuthSession"];

export interface GoogleExchangeResult {
  session: AuthSession;
  created: boolean;
}

function toAuthSession(raw: SchemaAuthSession): AuthSession {
  return {
    ...raw,
    token_type: "Bearer",
  };
}

export async function login(payload: LoginRequest): Promise<AuthSession> {
  const res = await apiClient.post<ApiEnvelope<SchemaAuthSession>>("/auth/login", payload);
  return toAuthSession(unwrap(res).data);
}

export async function signup(payload: SignupRequest): Promise<AuthSession> {
  const res = await apiClient.post<ApiEnvelope<SchemaAuthSession>>("/auth/signup", payload);
  return toAuthSession(unwrap(res).data);
}

export async function verifyEmail(token: string): Promise<VerifyEmailResponse> {
  const payload: VerifyEmailRequest = { token };
  const res = await apiClient.post<ApiEnvelope<VerifyEmailResponse>>("/auth/verify-email", payload);
  return unwrap(res).data;
}

export async function resendVerification(email: string): Promise<AcceptedResponse> {
  const payload: EmailRequest = { email };
  const res = await apiClient.post<ApiEnvelope<AcceptedResponse>>(
    "/auth/verify-email/resend",
    payload,
  );
  return unwrap(res).data;
}

export async function requestPasswordReset(email: string): Promise<AcceptedResponse> {
  const payload: EmailRequest = { email };
  const res = await apiClient.post<ApiEnvelope<AcceptedResponse>>("/auth/password/reset", payload);
  return unwrap(res).data;
}

export async function confirmPasswordReset(
  token: string,
  newPassword: string,
): Promise<PasswordResetResponse> {
  const payload: PasswordResetConfirmRequest = { token, new_password: newPassword };
  const res = await apiClient.post<ApiEnvelope<PasswordResetResponse>>(
    "/auth/password/reset/confirm",
    payload,
  );
  return unwrap(res).data;
}

export async function googleStart(): Promise<GoogleStartResponse> {
  const res = await apiClient.get<ApiEnvelope<GoogleStartResponse>>("/auth/google/start");
  return unwrap(res).data;
}

export async function googleExchange(code: string, state: string): Promise<GoogleExchangeResult> {
  const payload: GoogleExchangeRequest = { code, state };
  const res = await apiClient.post<ApiEnvelope<SchemaAuthSession>>("/auth/google", payload);
  return {
    session: toAuthSession(unwrap(res).data),
    created: res.status === 201,
  };
}

export type Me = components["schemas"]["Me"];

/** 이 기기의 세션을 끝낸다. 실패하면 쿠키가 남으므로 화면도 로그인 상태를 유지해야 한다. */
export async function logout(): Promise<void> {
  await apiClient.post("/auth/logout");
}

export async function updateNickname(nickname: string): Promise<Me> {
  const res = await apiClient.patch<ApiEnvelope<Me>>("/me", { nickname });
  return unwrap(res).data;
}

/** 탈퇴(소프트 삭제). 되돌릴 수 없고 닉네임은 다시 쓸 수 없다. */
export async function deleteAccount(): Promise<void> {
  await apiClient.delete("/me");
}
