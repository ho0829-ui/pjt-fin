import { createRouter, createWebHistory, type Router, type RouterHistory } from "vue-router";

import { routes } from "./routes";

const APP_TITLE = import.meta.env.VITE_APP_NAME || "CS 실험 캠퍼스";

export function createCampusRouter(history: RouterHistory = createWebHistory()): Router {
  const router = createRouter({
    history,
    routes,
    scrollBehavior(_to, _from, savedPosition) {
      if (savedPosition) {
        return savedPosition;
      }
      return { top: 0, left: 0 };
    },
  });

  router.afterEach((to) => {
    const pageTitle = to.meta?.title;
    document.title = pageTitle ? `${pageTitle} | ${APP_TITLE}` : APP_TITLE;
  });

  return router;
}

export const router = createCampusRouter();

export { routes, type RouteLayout, type ScreenOwner } from "./routes";
