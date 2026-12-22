/** 실험 slug 형식(backend `content_sync.SLUG_RE`와 같다). */
export const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

const SLUG_MAX_LENGTH = 160;

/** 실험 링크·쿼리로 써도 되는 slug인지. */
export function isExperimentSlug(value: unknown): value is string {
  return typeof value === "string" && value.length <= SLUG_MAX_LENGTH && SLUG_RE.test(value);
}
