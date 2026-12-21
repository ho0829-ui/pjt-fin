import type { RouteLocationRaw, Router } from "vue-router";

import { placeholderView } from "./routes";

/** E01(없는 경로) 라우트 이름. 여기로 떨어지면 갈 곳이 없는 것으로 본다. */
const NOT_FOUND_ROUTE_NAME = "E01";

/**
 * 이동 대상이 아직 만들지 않은 화면(`ScreenPlaceholder`)인지 판정한다.
 * 라우트 표의 `component`가 `placeholderView`인지로 보므로, 화면 PR이 그 항목을
 * 실제 화면으로 바꾸면 막힌 곳이 저절로 풀린다.
 *
 * - 해석에 실패하거나 일치하는 레코드가 없으면 true
 * - E01(없는 경로)로 떨어지면 true
 */
export function isPlaceholderTarget(router: Router, to: RouteLocationRaw): boolean {
  let matched;
  try {
    matched = router.resolve(to).matched;
  } catch {
    return true;
  }
  const last = matched[matched.length - 1];
  if (!last) return true;
  if (last.name === NOT_FOUND_ROUTE_NAME) return true;
  return last.components?.default === placeholderView;
}

/** 후보 중 자리표시가 아닌 첫 경로. 모두 자리표시면 `fallback`. */
export function firstReadyTarget<T extends RouteLocationRaw>(
  router: Router,
  candidates: readonly T[],
  fallback: T,
): T {
  return candidates.find((candidate) => !isPlaceholderTarget(router, candidate)) ?? fallback;
}

/** 순수 함수에 넘길 판정 함수 형태. 라우터가 없으면(단독 마운트) 모두 준비된 것으로 본다. */
export type PlaceholderCheck = (to: string) => boolean;

export function placeholderCheckFor(router: Router | undefined | null): PlaceholderCheck {
  if (!router) return () => false;
  return (to) => isPlaceholderTarget(router, to);
}
