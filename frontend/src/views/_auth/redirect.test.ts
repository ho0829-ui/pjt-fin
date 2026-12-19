import { beforeEach, describe, expect, it } from "vitest";

import {
  AUTH_REDIRECT_STORAGE_KEY,
  consumeAuthRedirect,
  isAllowedGoogleAuthorizeUrl,
  safeRedirect,
  saveAuthRedirect,
} from "./redirect";

describe("safeRedirect", () => {
  it.each([
    ["/campus", "/campus"],
    ["/experiments/cpu-scheduling?assignment=3", "/experiments/cpu-scheduling?assignment=3"],
    ["/my-lab#recent", "/my-lab#recent"],
    [
      "/library?q=%EC%9A%B4%EC%98%81%EC%B2%B4%EC%A0%9C",
      "/library?q=%EC%9A%B4%EC%98%81%EC%B2%B4%EC%A0%9C",
    ],
    ["/..//evil.com", "/campus"],
    ["/%2e%2e//x", "/campus"],
    ["/%2E/x", "/campus"],
    ["/./campus", "/campus"],
    ["/%2F%2Fx", "/campus"],
    ["/%5Cx", "/campus"],
    ["https://x", "/campus"],
    ["http://evil.example/campus", "/campus"],
    ["//x", "/campus"],
    ["//evil.example/path", "/campus"],
    ["/\\x", "/campus"],
    ["javascript:alert(1)", "/campus"],
    [["/campus", "/my-lab"], "/campus"],
    ["/campus\nLocation: https://evil.example", "/campus"],
    ["/campus\r\nfoo", "/campus"],
    ["/campus\tbar", "/campus"],
    ["", "/campus"],
    [null, "/campus"],
    [undefined, "/campus"],
  ])("safeRedirect(%j) -> %s", (input, expected) => {
    expect(safeRedirect(input)).toBe(expected);
  });

  it("supports custom fallback", () => {
    expect(safeRedirect("https://x", "/")).toBe("/");
  });
});

describe("sessionStorage auth:redirect helpers", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("saves validated path, consumes it once, and rejects tampered values", () => {
    saveAuthRedirect("/my-lab");
    expect(window.sessionStorage.getItem(AUTH_REDIRECT_STORAGE_KEY)).toBe("/my-lab");
    expect(consumeAuthRedirect()).toBe("/my-lab");
    expect(window.sessionStorage.getItem(AUTH_REDIRECT_STORAGE_KEY)).toBeNull();

    saveAuthRedirect("https://evil.example");
    expect(window.sessionStorage.getItem(AUTH_REDIRECT_STORAGE_KEY)).toBeNull();

    window.sessionStorage.setItem(AUTH_REDIRECT_STORAGE_KEY, "//evil.example");
    expect(consumeAuthRedirect()).toBe("/campus");
  });
});

describe("isAllowedGoogleAuthorizeUrl", () => {
  it("accepts only https://accounts.google.com/ URLs", () => {
    expect(
      isAllowedGoogleAuthorizeUrl("https://accounts.google.com/o/oauth2/v2/auth?client_id=abc"),
    ).toBe(true);
    expect(isAllowedGoogleAuthorizeUrl("https://evil.example/o/oauth2/v2/auth")).toBe(false);
    expect(isAllowedGoogleAuthorizeUrl("http://accounts.google.com/o/oauth2/v2/auth")).toBe(false);
    expect(isAllowedGoogleAuthorizeUrl("https://accounts.google.com.evil.com/auth")).toBe(false);
    expect(isAllowedGoogleAuthorizeUrl("javascript:alert(1)")).toBe(false);
  });
});
