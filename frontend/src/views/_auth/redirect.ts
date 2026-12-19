export const AUTH_REDIRECT_STORAGE_KEY = "auth:redirect";

const CONTROL_CHARS_RE = /[\p{Cc}\p{Cf}]/u;

function hasUnsafePath(pathPart: string): boolean {
  if (!pathPart.startsWith("/")) {
    return true;
  }
  if (pathPart.startsWith("//") || pathPart.startsWith("/\\")) {
    return true;
  }
  const segments = pathPart.split(/[/\\]/);
  return segments.some((segment) => segment === "." || segment === "..");
}

/**
 * 내부 경로만 허용하는 안전한 리다이렉트 검사.
 * 문자열이 아니거나, `/`로 시작하지 않거나, `//`·`/\`·점 세그먼트(`/./`, `/../`)가 있거나,
 * 제어 문자가 포함되면(퍼센트 디코딩 후 포함) fallback을 돌려준다.
 */
export function safeRedirect(raw: unknown, fallback = "/campus"): string {
  if (typeof raw !== "string") {
    return fallback;
  }
  if (CONTROL_CHARS_RE.test(raw)) {
    return fallback;
  }

  const rawPath = raw.split(/[?#]/, 1)[0] ?? "";
  if (hasUnsafePath(rawPath)) {
    return fallback;
  }

  let decodedFull: string;
  let decodedPath: string;
  try {
    decodedFull = decodeURIComponent(raw);
    decodedPath = decodeURIComponent(rawPath);
  } catch {
    return fallback;
  }

  if (CONTROL_CHARS_RE.test(decodedFull) || hasUnsafePath(decodedPath)) {
    return fallback;
  }

  return raw;
}

export function saveAuthRedirect(raw: unknown): void {
  const path = safeRedirect(raw, "");
  try {
    if (path) {
      window.sessionStorage.setItem(AUTH_REDIRECT_STORAGE_KEY, path);
    } else {
      window.sessionStorage.removeItem(AUTH_REDIRECT_STORAGE_KEY);
    }
  } catch {
    // sessionStorage를 쓸 수 없는 환경이면 무시한다.
  }
}

export function consumeAuthRedirect(fallback = "/campus"): string {
  try {
    const raw = window.sessionStorage.getItem(AUTH_REDIRECT_STORAGE_KEY);
    window.sessionStorage.removeItem(AUTH_REDIRECT_STORAGE_KEY);
    return safeRedirect(raw, fallback);
  } catch {
    return fallback;
  }
}

export function isAllowedGoogleAuthorizeUrl(raw: unknown): raw is string {
  if (typeof raw !== "string" || !raw.startsWith("https://accounts.google.com/")) {
    return false;
  }
  try {
    const parsed = new URL(raw);
    return parsed.origin === "https://accounts.google.com";
  } catch {
    return false;
  }
}
