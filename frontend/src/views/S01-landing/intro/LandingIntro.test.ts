import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as quality from "@/three/quality";

import { INTRO_SEEN_KEY, shouldAutoPlayIntro } from "./introGate";
import LandingIntro from "./LandingIntro.vue";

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
    vi.advanceTimersByTime(13_000);
    expect(wrapper.emitted("done")).toHaveLength(1);
    wrapper.unmount();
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
