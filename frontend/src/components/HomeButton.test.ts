import { mount } from "@vue/test-utils";
import { beforeAll, describe, expect, it } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import HomeButton from "./HomeButton.vue";

beforeAll(() => {
  // jsdom에는 모달 dialog 동작이 없어 열림 상태만 흉내 낸다.
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.open = false;
  };
});

async function setup() {
  const page = { template: "<div />" };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/experiments/:slug", component: page },
      { path: "/campus", component: page },
    ],
  });
  await router.push("/experiments/cpu-scheduling");
  const wrapper = mount(HomeButton, {
    props: { message: "진행이 저장되지 않아요." },
    global: { plugins: [router] },
    attachTo: document.body,
  });
  const dialog = wrapper.get<HTMLDialogElement>("[data-testid='home-dialog']");
  await wrapper.get("[data-testid='home-button']").trigger("click");
  return { wrapper, router, dialog };
}

describe("HomeButton", () => {
  it("누르면 바로 이동하지 않고 홈으로 돌아갈지 묻는다", async () => {
    const { wrapper, router, dialog } = await setup();
    expect(dialog.element.open).toBe(true);
    expect(dialog.text()).toContain("홈으로 돌아갈까요?");
    expect(dialog.text()).toContain("진행이 저장되지 않아요.");
    expect(router.currentRoute.value.path).toBe("/experiments/cpu-scheduling");
    wrapper.unmount();
  });

  it("계속하기나 창 바깥을 누르면 닫히고 화면에 남는다", async () => {
    const { wrapper, router, dialog } = await setup();
    await wrapper.get("[data-testid='home-dialog-cancel']").trigger("click");
    expect(dialog.element.open).toBe(false);

    await wrapper.get("[data-testid='home-button']").trigger("click");
    await dialog.get("p").trigger("click");
    expect(dialog.element.open).toBe(true);
    await dialog.trigger("click");
    expect(dialog.element.open).toBe(false);
    expect(router.currentRoute.value.path).toBe("/experiments/cpu-scheduling");
    wrapper.unmount();
  });

  it("건물 색을 받으면 버튼과 확인 창이 그 색을 쓴다", async () => {
    const { wrapper, dialog } = await setup();
    await wrapper.setProps({ accent: "var(--color-building-ds)" });
    for (const element of [wrapper.get("[data-testid='home-button']"), dialog]) {
      expect((element.element as HTMLElement).style.getPropertyValue("--home-accent")).toBe(
        "var(--color-building-ds)",
      );
    }
    wrapper.unmount();
  });

  it("홈으로 돌아가기를 누르면 캠퍼스 지도로 간다", async () => {
    const { wrapper, router } = await setup();
    await wrapper.get("[data-testid='home-dialog-confirm']").trigger("click");
    await new Promise((done) => setTimeout(done, 0));
    expect(router.currentRoute.value.path).toBe("/campus");
    wrapper.unmount();
  });
});
