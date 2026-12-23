import { mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { useFramePlayback } from "./useFramePlayback";

function setup(last: number | null, initialTick = 0) {
  const onChange = vi.fn();
  let api!: ReturnType<typeof useFramePlayback>;
  const wrapper = mount(
    defineComponent({
      setup() {
        api = useFramePlayback({ lastFrame: () => last, initialTick, onChange });
        return () => h("div");
      },
    }),
  );
  return { wrapper, api, onChange };
}

describe("useFramePlayback", () => {
  beforeEach(() => {
    vi.useFakeTimers({
      toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"],
    });
  });
  afterEach(() => vi.useRealTimers());

  it("실행하면 마지막 장면까지 재생하고 스스로 멈춘다", () => {
    const { api, onChange } = setup(3);
    api.toggle();
    vi.advanceTimersByTime(3_000);
    expect(api.tick.value).toBe(3);
    expect(api.playing.value).toBe(false);
    expect(onChange).toHaveBeenLastCalledWith(3, true);

    // 끝난 뒤 다시 실행하면 처음부터
    api.toggle();
    expect(api.tick.value).toBe(0);
  });

  it("일시정지하거나 화면을 떠나면 더 진행하지 않는다", () => {
    const { api, wrapper } = setup(10);
    api.toggle();
    vi.advanceTimersByTime(1_000);
    const paused = api.tick.value;
    expect(paused).toBeGreaterThan(0);
    api.toggle();
    vi.advanceTimersByTime(3_000);
    expect(api.tick.value).toBe(paused);

    api.toggle();
    wrapper.unmount();
    vi.advanceTimersByTime(3_000);
    expect(api.tick.value).toBe(paused);
  });

  it("설정이 잘못되었거나 장면이 하나뿐이면 재생하지 않는다", () => {
    for (const last of [null, 0]) {
      const { api } = setup(last);
      api.toggle();
      api.step();
      expect(api.playing.value).toBe(false);
      expect(api.tick.value).toBe(0);
    }
  });
});
