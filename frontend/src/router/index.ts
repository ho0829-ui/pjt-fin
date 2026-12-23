import { createRouter, createWebHistory, type Router, type RouterHistory } from "vue-router";

import { SERVICE_NAME } from "@/brand";

import { routes } from "./routes";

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
    document.title = pageTitle ? `${pageTitle} | ${SERVICE_NAME}` : SERVICE_NAME;
  });

  return router;
}

export const router = createCampusRouter();

export { routes, type RouteLayout, type ScreenOwner } from "./routes";
