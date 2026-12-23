import { mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import PagingLab from "./PagingLab.vue";

const get = (wrapper: ReturnType<typeof mount>, id: string) => wrapper.get(`[data-testid='${id}']`);

/** 다음 요청까지 기다린다. */
async function next(wrapper: ReturnType<typeof mount>, count = 1): Promise<void> {
  for (let i = 0; i < count; i++) {
    vi.advanceTimersByTime(1100);
    await wrapper.vm.$nextTick();
  }
}

describe("PagingLab", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("자리가 꽉 차면 멈춰서 묻고, 고른 페이지를 내보낸다", async () => {
    const wrapper = mount(PagingLab);
    await get(wrapper, "paging-play").trigger("click");
    await next(wrapper, 5);

    expect(get(wrapper, "paging-message").text()).toContain("4번이 들어올 자리가 없어요");
    expect(get(wrapper, "paging-slot-2").text()).toBe("3");

    await get(wrapper, "paging-slot-2").trigger("click");
    expect(get(wrapper, "paging-slot-2").text()).toBe("4");
    expect(get(wrapper, "paging-message").text()).toContain("3번을 내보내고 4번을");
    wrapper.unmount();
  });

  it("FIFO를 3칸과 4칸으로 돌리면 벨라디의 역설을 발견한다", async () => {
    const wrapper = mount(PagingLab);
    await get(wrapper, "paging-player-FIFO").trigger("click");
    await next(wrapper, 13);
    expect(get(wrapper, "paging-records").text()).toContain("9");
    expect(wrapper.find("[data-testid='paging-belady']").exists()).toBe(false);

    await get(wrapper, "paging-frames-4").trigger("click");
    await get(wrapper, "paging-play").trigger("click");
    await next(wrapper, 13);
    expect(get(wrapper, "paging-records").text()).toContain("10");
    expect(get(wrapper, "paging-belady").text()).toContain("벨라디의 역설");
    wrapper.unmount();
  });

  it("조작할 때마다 활동을 알리고, 화면을 떠나면 더 진행하지 않는다", async () => {
    const wrapper = mount(PagingLab);
    await get(wrapper, "paging-player-LRU").trigger("click");
    await next(wrapper, 2);
    const count = wrapper.emitted("activity")!.length;
    expect(count).toBeGreaterThanOrEqual(3);
    wrapper.unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});
