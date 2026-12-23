/** S28·S29 테스트 공용 도구(테스트 파일에서만 가져다 쓴다). */
import { flushPromises, mount } from "@vue/test-utils";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter, RouterView, type RouteComponent } from "vue-router";

import type { SubmissionDetail } from "@/api/conference";
import { SIMULATORS } from "@/simulators";
import { setupAuth, type AuthMode } from "@/views/S22-lounge/loungeTestUtils";

export function makeSubmission(overrides: Partial<SubmissionDetail> = {}): SubmissionDetail {
  return {
    id: 7,
    title: "퀀텀 1의 함정",
    abstract: "**문맥 교환**이 얼마나 늘어나는지 보세요.",
    type_key: "cpu_scheduler",
    config: { ...SIMULATORS.cpu_scheduler.DEFAULT_CONFIG, algorithm: "RR", quantum: 1 },
    status: "accepted",
    author: { nickname: "작성자" },
    like_count: 3,
    liked_by_me: false,
    post_id: 42,
    created_at: "2026-12-21T03:00:00Z",
    updated_at: "2026-12-21T03:00:00Z",
    ...overrides,
  };
}

const stub = { template: "<div />" };
const RoutedApp = defineComponent({ render: () => h(RouterView) });

/** 이탈 가드가 동작하도록 실제 앱처럼 RouterView 안에 띄운다. */
export async function mountRoute(
  path: string,
  components: { detail?: RouteComponent; form?: RouteComponent },
  auth: AuthMode,
  nickname = "작성자",
) {
  const pinia = await setupAuth(auth, nickname);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/conference", component: stub },
      { path: "/conference/submit", component: components.form ?? stub },
      { path: "/conference/:id", component: components.detail ?? stub },
      { path: "/researchers/:nickname", component: stub },
      { path: "/lounge/posts/:id", component: stub },
      { path: "/my-lab", component: stub },
      { path: "/login", component: stub },
    ],
  });
  await router.push(path);
  const wrapper = mount(RoutedApp, {
    global: { plugins: [pinia, router] },
    attachTo: document.body,
  });
  await flushPromises();
  return { wrapper, router };
}
