import { mount } from "@vue/test-utils";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";

import { createCampusRouter } from "@/router";

import AuthCard from "./AuthCard.vue";

beforeAll(() => {
  window.scrollTo = () => {};
});

/** `paths`를 차례로 연 뒤 X를 누르면 `expected`로 가는지 확인한다. */
async function expectLeave(paths: string[], expected: string, back?: string) {
  const history = createMemoryHistory();
  const router = createCampusRouter(history);
  for (const path of paths) await router.push(path);
  // 메모리 기록은 브라우저 기록과 달리 직전 주소를 남기지 않아 직접 넣는다.
  if (back) Object.defineProperty(history, "state", { value: { back } });
  const wrapper = mount(AuthCard, {
    props: { title: "로그인" },
    global: { plugins: [router] },
  });
  await wrapper.get("[data-testid='leave-button']").trigger("click");
  await vi.waitFor(() => expect(router.currentRoute.value.path).toBe(expected), 5000);
}

describe("AuthCard의 X 버튼", () => {
  it("보던 화면으로 돌아간다", async () => {
    await expectLeave(["/maintenance", "/login"], "/maintenance", "/maintenance");
  });

  it("바로 열었거나 직전이 인증 화면이면 캠퍼스로 간다", async () => {
    await expectLeave(["/login"], "/campus");
    await expectLeave(["/login", "/signup"], "/campus", "/login?redirect=/lounge");
  });
});
