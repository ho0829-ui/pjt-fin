/** 라운지 글에서 실험 설정을 들고 올 때 `history.state`에 싣는 자리 */
export const SHARED_SETUP_KEY = "sharedSetup";

/** 들고 온 설정. 새로고침해도 남지만, 형식이 다르면 없는 것으로 본다. */
export function readSharedSetup(typeKey: string): Record<string, unknown> | null {
  const raw: unknown = (window.history.state as Record<string, unknown> | null)?.[SHARED_SETUP_KEY];
  if (typeof raw !== "string") return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    return typeof parsed === "object" &&
      parsed !== null &&
      "type" in parsed &&
      parsed.type === typeKey
      ? (parsed as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}
