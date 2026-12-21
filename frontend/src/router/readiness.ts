import type { RouteLocationNormalized, RouteLocationRaw, Router } from "vue-router";

type CurrentLocation = Parameters<Router["resolve"]>[1];
type RedirectFn = (to: RouteLocationNormalized) => RouteLocationRaw;

import ScreenPlaceholder from "@/components/ScreenPlaceholder.vue";

import { placeholderView } from "./routes";

/** E01(없는 경로) 라우트 이름. 여기로 떨어지면 갈 곳이 없는 것으로 본다. */
const NOT_FOUND_ROUTE_NAME = "E01";
/** redirect를 따라가는 최대 횟수(순환 방지) */
const MAX_REDIRECT_DEPTH = 5;

/**
 * 자리표시 컴포넌트인지.
 * vue-router는 지연 로드 함수(`placeholderView`)를 처음 불러오면 레코드의 `components.default`를
 * 불러온 컴포넌트 객체로 바꿔 넣는다. 그래서 지연 함수와 불러온 컴포넌트를 모두 자리표시로 본다.
 */
function isPlaceholderComponent(component: unknown): boolean {
  return component === placeholderView || component === ScreenPlaceholder;
}

function resolveTarget(
  router: Router,
  to: RouteLocationRaw,
  depth: number,
  currentLocation?: CurrentLocation,
): boolean {
  let resolved;
  try {
    resolved = router.resolve(to, currentLocation);
  } catch {
    return true;
  }
  const matched = resolved.matched;
  const last = matched[matched.length - 1];
  if (!last) return true;
  if (last.name === NOT_FOUND_ROUTE_NAME) return true;

  // `/campus/terminal`처럼 redirect가 있는 레코드는 실제로 도착하는 곳을 판정한다.
  if (last.redirect !== undefined) {
    if (depth >= MAX_REDIRECT_DEPTH) return true;
    let next: RouteLocationRaw;
    try {
      next =
        typeof last.redirect === "function"
          ? (last.redirect as RedirectFn)(resolved as unknown as RouteLocationNormalized)
          : (last.redirect as RouteLocationRaw);
    } catch {
      return true;
    }
    return resolveTarget(router, next, depth + 1, resolved as unknown as CurrentLocation);
  }

  return isPlaceholderComponent(last.components?.default);
}

/**
 * 이동 대상이 아직 만들지 않은 화면(`ScreenPlaceholder`)인지 판정한다.
 * 라우트 표의 `component`가 `placeholderView`인지로 보므로, 화면 PR이 그 항목을
 * 실제 화면으로 바꾸면 막힌 곳이 저절로 풀린다.
 *
 * - 해석에 실패하거나 일치하는 레코드가 없으면 true
 * - E01(없는 경로)로 떨어지면 true
 * - 마지막 레코드에 redirect가 있으면 redirect 대상을 다시 판정한다(최대 5번)
 * - 한 번 방문해 지연 로드된 자리표시도 그대로 true
 */
export function isPlaceholderTarget(router: Router, to: RouteLocationRaw): boolean {
  return resolveTarget(router, to, 0);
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
