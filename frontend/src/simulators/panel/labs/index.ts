import { type Component, defineAsyncComponent } from "vue";

/**
 * 단계 카드(`panel`) 실험 가운데 직접 조작하는 무대가 있는 것.
 * 설정 형식과 저장 상태는 카드 그대로이고, 카드는 무대 옆에 함께 보인다.
 */
const PANEL_LABS: Readonly<Record<string, Component>> = {
  "virtual-memory-and-paging": defineAsyncComponent(() => import("./paging/PagingLab.vue")),
  "tcp-connection-and-congestion": defineAsyncComponent(() => import("./tcp/TcpLab.vue")),
  "graph-traversal": defineAsyncComponent(() => import("./graph/GraphLab.vue")),
};

export function panelLabFor(slug: string | null | undefined): Component | null {
  return slug && Object.hasOwn(PANEL_LABS, slug) ? PANEL_LABS[slug]! : null;
}
