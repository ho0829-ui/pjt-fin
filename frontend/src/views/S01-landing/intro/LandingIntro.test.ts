import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as quality from "@/three/quality";

import { INTRO_SEEN_KEY, shouldAutoPlayIntro } from "./introGate";
import LandingIntro from "./LandingIntro.vue";
import { INTRO } from "./timeline";

const intro = vi.hoisted(() => ({ render: vi.fn<(time: number) => void>() }));
vi.mock("./createIntroScene", () => ({
  createIntroScene: async () => ({ render: intro.render, resize: vi.fn(), dispose: vi.fn() }),
}));

function stubMedia(matching: string[]): void {
  vi.stubGlobal(
    "matchMedia",
    (query: string) =>
      ({
        matches: matching.some((part) => query.includes(part)),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      }) as unknown as MediaQueryList,
  );
}

const overlay = () => document.querySelector("[data-testid='s01-intro']");

describe("LandingIntro", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    window.sessionStorage.clear();
    setActivePinia(createPinia());
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  it("건너뛰면 본 것으로 기억하고 첫 화면을 내준다", async () => {
    vi.spyOn(quality, "detectDeviceQuality").mockReturnValue(new Promise(() => {}));
    const wrapper = mount(LandingIntro);
    expect(overlay()).not.toBeNull();

    document.querySelector<HTMLButtonElement>("[data-testid='s01-intro-skip']")!.click();
    vi.advanceTimersByTime(1000);

    expect(wrapper.emitted("done")).toHaveLength(1);
    expect(window.sessionStorage.getItem(INTRO_SEEN_KEY)).not.toBeNull();
    wrapper.unmount();
    expect(overlay()).toBeNull();
  });

  it("3D를 못 여는 기기에서는 기다리지 않고 끝난다", async () => {
    vi.spyOn(quality, "detectDeviceQuality").mockResolvedValue({ quality: "2d", tier: 0 });
    const wrapper = mount(LandingIntro);
    await flushPromises();
    vi.advanceTimersByTime(1000);
    expect(wrapper.emitted("done")).toHaveLength(1);
    wrapper.unmount();
  });

  it("오래 걸리면 첫 화면을 막지 않고 끝난다", async () => {
    vi.spyOn(quality, "detectDeviceQuality").mockReturnValue(new Promise(() => {}));
    const wrapper = mount(LandingIntro);
    // 처음 여는 브라우저에서 3D 파일을 받는 시간(보통 5~7초)은 기다린다.
    vi.advanceTimersByTime(10_000);
    expect(wrapper.emitted("done")).toBeUndefined();
    vi.advanceTimersByTime(3_000);
    expect(wrapper.emitted("done")).toHaveLength(1);
    wrapper.unmount();
  });

  describe("재생", () => {
    let frame: FrameRequestCallback | null = null;
    let now = 0;

    /** 한 장에 `gap`밀리초가 걸리는 컴퓨터에서 `count`장을 그린다. */
    const draw = (gap: number, count: number) => {
      for (let i = 0; i < count; i++) {
        now += gap;
        const run = frame;
        frame = null;
        run?.(now);
      }
    };
    const startPlaying = async () => {
      const wrapper = mount(LandingIntro);
      await flushPromises();
      await vi.dynamicImportSettled();
      await flushPromises();
      return wrapper;
    };
    const isDone = (wrapper: Awaited<ReturnType<typeof startPlaying>>) => {
      vi.advanceTimersByTime(1000);
      return wrapper.emitted("done") !== undefined;
    };

    beforeEach(() => {
      now = 0;
      frame = null;
      intro.render.mockReset();
      vi.stubGlobal(
        "ResizeObserver",
        class {
          observe() {}
          disconnect() {}
        },
      );
      vi.stubGlobal("requestAnimationFrame", (run: FrameRequestCallback) => {
        frame = run;
        return 1;
      });
      vi.stubGlobal("cancelAnimationFrame", vi.fn());
      vi.spyOn(quality, "detectDeviceQuality").mockResolvedValue({ quality: "high", tier: 3 });
    });

    it("보통 컴퓨터에서는 끝까지 틀고, 첫 준비로 한 번 오래 걸려도 끊지 않는다", async () => {
      const wrapper = await startPlaying();
      draw(16, 3);
      draw(2500, 1);
      draw(16, 60 * 14);
      expect(isDone(wrapper)).toBe(false);
      draw(16, 60 * 3);
      expect(intro.render).toHaveBeenLastCalledWith(INTRO.end);
      expect(isDone(wrapper)).toBe(true);
      wrapper.unmount();
    });

    it("아주 느리면 바로, 조금 느리면 정해 둔 시간까지만 튼다", async () => {
      const crawling = await startPlaying();
      draw(300, 17);
      expect(isDone(crawling)).toBe(true);
      crawling.unmount();

      now = 0;
      const slow = await startPlaying();
      const seconds = INTRO.end + 6;
      draw(95, Math.floor((seconds * 1000) / 95) - 2);
      expect(isDone(slow)).toBe(false);
      draw(95, 5);
      expect(isDone(slow)).toBe(true);
      slow.unmount();
    });

    it("그리다가 오류가 나거나 그래픽 장치가 끊기면 첫 화면을 내준다", async () => {
      const broken = await startPlaying();
      draw(16, 2);
      intro.render.mockImplementation(() => {
        throw new Error("draw");
      });
      draw(16, 1);
      expect(isDone(broken)).toBe(true);
      broken.unmount();

      intro.render.mockReset();
      const lost = await startPlaying();
      draw(16, 2);
      expect(isDone(lost)).toBe(false);
      overlay()!.querySelector("canvas")!.dispatchEvent(new Event("webglcontextlost"));
      expect(isDone(lost)).toBe(true);
      lost.unmount();
    });
  });

  it("모션 줄이기이거나 이미 봤으면 자동으로 틀지 않는다", () => {
    stubMedia([]);
    expect(shouldAutoPlayIntro()).toBe(true);
    window.sessionStorage.setItem(INTRO_SEEN_KEY, "1");
    expect(shouldAutoPlayIntro()).toBe(false);
    window.sessionStorage.clear();
    stubMedia(["prefers-reduced-motion"]);
    expect(shouldAutoPlayIntro()).toBe(false);
  });
});
