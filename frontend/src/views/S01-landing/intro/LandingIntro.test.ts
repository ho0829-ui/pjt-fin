import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as quality from "@/three/quality";

import { introQuality } from "./introGate";
import LandingIntro from "./LandingIntro.vue";
import { INTRO } from "./timeline";

const intro = vi.hoisted(() => ({ render: vi.fn<(time: number) => void>() }));
vi.mock("./createIntroScene", () => ({
  createIntroScene: async () => ({
    render: intro.render,
    resize: vi.fn(),
    warmUp: vi.fn(),
    setPixelRatio: vi.fn(),
    dispose: vi.fn(),
  }),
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
    setActivePinia(createPinia());
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  it("건너뛰면 첫 화면을 내준다", async () => {
    vi.spyOn(quality, "detectDeviceQuality").mockReturnValue(new Promise(() => {}));
    const wrapper = mount(LandingIntro);
    expect(overlay()).not.toBeNull();

    document.querySelector<HTMLButtonElement>("[data-testid='s01-intro-skip']")!.click();
    vi.advanceTimersByTime(1000);

    expect(wrapper.emitted("done")).toEqual([["ended"]]);
    wrapper.unmount();
    expect(overlay()).toBeNull();
  });

  it("3D를 못 여는 기기에서는 기다리지 않고 끝난다", async () => {
    vi.spyOn(quality, "detectDeviceQuality").mockResolvedValue({
      quality: "2d",
      tier: null,
      reason: "webgl-unsupported",
    });
    const wrapper = mount(LandingIntro);
    await flushPromises();
    vi.advanceTimersByTime(1000);
    expect(wrapper.emitted("done")).toEqual([["unsupported"]]);
    wrapper.unmount();
  });

  it("오래 걸리면 첫 화면을 막지 않고 끝난다", async () => {
    vi.spyOn(quality, "detectDeviceQuality").mockReturnValue(new Promise(() => {}));
    const wrapper = mount(LandingIntro);
    // 처음 여는 브라우저에서 3D 파일을 받는 시간(보통 5~7초)은 기다린다.
    vi.advanceTimersByTime(10_000);
    expect(wrapper.emitted("done")).toBeUndefined();
    vi.advanceTimersByTime(3_000);
    expect(wrapper.emitted("done")).toEqual([["interrupted"]]);
    wrapper.unmount();
  });

  it("버튼으로 직접 틀면 느린 네트워크에서도 더 기다린다", async () => {
    vi.spyOn(quality, "detectDeviceQuality").mockReturnValue(new Promise(() => {}));
    const wrapper = mount(LandingIntro, { props: { requested: true } });
    vi.advanceTimersByTime(39_000);
    expect(wrapper.emitted("done")).toBeUndefined();
    vi.advanceTimersByTime(2_000);
    expect(wrapper.emitted("done")).toEqual([["interrupted"]]);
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
    const startPlaying = async (requested = false) => {
      const wrapper = mount(LandingIntro, { props: { requested } });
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
      expect(crawling.emitted("done")).toEqual([["interrupted"]]);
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

    it("버튼으로 직접 튼 것은 느려도 멈추지 않는다", async () => {
      const wrapper = await startPlaying(true);
      draw(300, 40);
      expect(isDone(wrapper)).toBe(false);
      draw(300, 40);
      expect(isDone(wrapper)).toBe(true);
      expect(wrapper.emitted("done")).toEqual([["ended"]]);
      wrapper.unmount();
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

  describe("저절로 트는 규칙", () => {
    /** 주소를 새로 열거나 새로고침한 것처럼 기억을 비우고 다시 불러온다. */
    const openPage = (path: string) => {
      vi.resetModules();
      vi.spyOn(performance, "getEntriesByType").mockReturnValue([
        { name: `https://campus.test${path}` } as PerformanceEntry,
      ]);
      return import("./introGate");
    };

    it("첫 화면을 열 때마다 한 번 틀고, 안에서 돌아오면 다시 틀지 않는다", async () => {
      stubMedia([]);
      const first = await openPage("/");
      expect(first.shouldAutoPlayIntro()).toBe(true);
      first.markIntroAutoPlayed();
      expect(first.shouldAutoPlayIntro()).toBe(false);

      const refreshed = await openPage("/?from=share");
      expect(refreshed.shouldAutoPlayIntro()).toBe(true);
    });

    it("다른 화면을 열었다가 첫 화면으로 오면 틀지 않는다", async () => {
      stubMedia([]);
      const gate = await openPage("/campus");
      expect(gate.shouldAutoPlayIntro()).toBe(false);
      expect(gate.canPlayIntro()).toBe(true);
    });

    it("모션 줄이기에서는 저절로 틀지 않지만 버튼은 남긴다", async () => {
      stubMedia(["prefers-reduced-motion"]);
      const gate = await openPage("/");
      expect(gate.shouldAutoPlayIntro()).toBe(false);
      expect(gate.canPlayIntro()).toBe(true);
    });
  });

  describe("화질", () => {
    const stubRenderer = (renderer: string) =>
      vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
        getExtension: () => ({ UNMASKED_RENDERER_WEBGL: 1, loseContext: vi.fn() }),
        getParameter: () => renderer,
      } as unknown as WebGLRenderingContext);

    it.each([
      { quality: "high", tier: 3 },
      { quality: "medium", tier: null, reason: "detect-failed" },
      { quality: "low", tier: 1 },
      { quality: "2d", tier: 0, reason: "low-tier" },
    ] as const)("그래픽 장치가 있으면 등급이 낮아도 튼다 (%o)", async (detected) => {
      stubRenderer("ANGLE (Intel, Intel(R) UHD Graphics 610 Direct3D11)");
      vi.spyOn(quality, "detectDeviceQuality").mockResolvedValue(detected);
      const result = await introQuality();
      expect(result?.bloom).toBe(detected.quality === "high");
      expect(result?.pixelRatio).toBeLessThanOrEqual(1.5);
    });

    it("그래픽 장치 없이 그리는 브라우저에서는 틀지 않는다", async () => {
      stubRenderer("ANGLE (Microsoft, Microsoft Basic Render Driver Direct3D11)");
      vi.spyOn(quality, "detectDeviceQuality").mockResolvedValue({
        quality: "medium",
        tier: null,
        reason: "detect-failed",
      });
      expect(await introQuality()).toBeNull();
    });
  });
});
