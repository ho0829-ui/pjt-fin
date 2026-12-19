import { describe, expect, it } from "vitest";

import { resolveAuthNotice } from "./notices";

describe("auth notices", () => {
  it("resolves known static notice codes and ignores unknown codes or prototype keys", () => {
    expect(resolveAuthNotice({ authNotice: "PASSWORD_RESET" })).toEqual({
      code: "PASSWORD_RESET",
      variant: "info",
      message: "비밀번호를 바꿨어요. 새 비밀번호로 로그인해 주세요.",
    });

    expect(resolveAuthNotice({ authNotice: "GOOGLE_EMAIL_TAKEN" })).toEqual({
      code: "GOOGLE_EMAIL_TAKEN",
      variant: "warning",
      message: "같은 이메일로 가입한 계정이 있어요. 이메일 로그인을 이용해 주세요.",
    });

    expect(resolveAuthNotice({ authNotice: "UNKNOWN_CODE" })).toBeNull();
    expect(resolveAuthNotice({ authNotice: "constructor" })).toBeNull();
    expect(resolveAuthNotice(null)).toBeNull();
    expect(resolveAuthNotice({})).toBeNull();
  });

  it("allows server message override only for GOOGLE_FORBIDDEN", () => {
    expect(
      resolveAuthNotice({
        authNotice: "GOOGLE_FORBIDDEN",
        authNoticeMessage: "Google 계정의 이메일 인증이 필요해요.",
      }),
    ).toEqual({
      code: "GOOGLE_FORBIDDEN",
      variant: "warning",
      message: "Google 계정의 이메일 인증이 필요해요.",
    });

    // Other codes ignore authNoticeMessage to prevent arbitrary message spoofing
    expect(
      resolveAuthNotice({
        authNotice: "GOOGLE_FAILED",
        authNoticeMessage: "spoofed",
      })?.message,
    ).not.toContain("spoofed");
  });
});
