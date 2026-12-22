import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CampusSceneOptions } from "@/three/createCampusScene";
import { LAB_VIEW_MODE_STORAGE_KEY } from "@/views/S12-lab/labHelpers";

import CampusScene from "./CampusScene.vue";

const { createCampusScene, createFpsMonitor, dispose } = vi.hoisted(() => ({
  createFpsMonitor: vi.fn(),
  createCampusScene: vi.fn(),
  dispose: vi.fn(),
}));
vi.mock("@/three/createCampusScene", () => ({ createCampusScene }));
vi.mock("@/three/quality", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/three/quality")>();
  return {
    ...actual,
    createFpsMonitor,
    // 성능이 되는 데스크톱. 사용자 선택은 실제 규칙대로 따른다.
    detectDeviceQuality: vi.fn(async ({ userPref }: { userPref?: "2d" | "3d" | null }) => ({
      quality: actual.pickQuality({ tier: 3, isMobile: false, webgl: true, userPref }),
      tier: 3,
    })),
  };
});

function mountScene() {
  return mount(CampusScene, { props: { time: "day", highlightedSlot: null } });
}

function sceneOptions(): CampusSceneOptions {
  return createCampusScene.mock.calls[0]![1] as CampusSceneOptions;
}

beforeEach(() => {
  createFpsMonitor.mockReset().mockReturnValue({ recordFrame: vi.fn(), reset: vi.fn() });
  createCampusScene.mockReset().mockReturnValue({ dispose, setHighlight: vi.fn() });
  dispose.mockReset();
});
afterEach(() => window.localStorage.clear());

describe("CampusScene", () => {
  it("연구동에서 2D를 골라 두어도 캠퍼스는 3D로 연다", async () => {
    window.localStorage.setItem(LAB_VIEW_MODE_STORAGE_KEY, "2d");
    const wrapper = mountScene();
    await vi.waitFor(() => expect(createCampusScene).toHaveBeenCalledOnce());
    sceneOptions().onReady();
    await flushPromises();
    expect(wrapper.attributes("data-mode")).toBe("3d");
    wrapper.unmount();
    expect(dispose).toHaveBeenCalledOnce();
  });

  it("가장 낮은 품질에서도 느리면 그림으로 바꾸지 않고 3D를 계속 그린다", async () => {
    const wrapper = mountScene();
    await vi.waitFor(() => expect(createFpsMonitor).toHaveBeenCalledOnce());
    sceneOptions().onReady();
    createFpsMonitor.mock.calls[0]![0].onSuggest2D();
    await flushPromises();
    expect(wrapper.attributes("data-mode")).toBe("3d");
    expect(dispose).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("3D 장면이 오류를 알리면 그림으로 돌아간다", async () => {
    const wrapper = mountScene();
    await vi.waitFor(() => expect(createCampusScene).toHaveBeenCalledOnce());
    sceneOptions().onReady();
    sceneOptions().onError();
    await flushPromises();
    expect(wrapper.attributes("data-mode")).toBe("image");
    expect(wrapper.find("[data-testid='campus-canvas']").exists()).toBe(false);
    expect(dispose).toHaveBeenCalledOnce();
    wrapper.unmount();
  });
});
