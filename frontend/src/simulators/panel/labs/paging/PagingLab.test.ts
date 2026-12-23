import { mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import PagingLab, { type PagingLabState } from "./PagingLab.vue";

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

  it("받아 둔 상태로 다시 열면 자리 수·기록·진행 위치에서 멈춘 채 이어진다", async () => {
    const first = mount(PagingLab);
    await get(first, "paging-frames-4").trigger("click");
    await get(first, "paging-player-FIFO").trigger("click");
    await next(first, 13);
    await get(first, "paging-player-ME").trigger("click");
    await next(first, 7);
    expect(get(first, "paging-message").text()).toContain("5번이 들어올 자리가 없어요");
    const state = (first.vm as unknown as { getLabState: () => PagingLabState }).getLabState();
    first.unmount();

    const second = mount(PagingLab, { props: { initialState: state } });
    expect(get(second, "paging-frames-4").attributes("aria-pressed")).toBe("true");
    expect(get(second, "paging-records").text()).toContain("10");
    expect(get(second, "paging-slot-3").text()).toBe("4");
    expect(get(second, "paging-play").text()).toBe("▶ 시작");
    await next(second, 2);
    expect(get(second, "paging-message").text()).not.toContain("자리가 없어요");

    // 시작을 누르면 멈췄던 물음부터 다시 나온다
    await get(second, "paging-play").trigger("click");
    await next(second);
    expect(get(second, "paging-message").text()).toContain("5번이 들어올 자리가 없어요");
    await get(second, "paging-slot-3").trigger("click");
    expect(get(second, "paging-slot-3").text()).toBe("5");
    second.unmount();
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
