import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { expect, it, vi } from "vitest";

import type { ExperimentDetail } from "@/api/experiments";

import ExperimentScene from "./ExperimentScene.vue";

const { createFpsMonitor } = vi.hoisted(() => ({ createFpsMonitor: vi.fn() }));
vi.mock("@/three/quality", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/three/quality")>()),
  createFpsMonitor,
  detectDeviceQuality: vi.fn(async () => ({ quality: "high", tier: 3 })),
}));
vi.mock("@/api/buildings", () => ({
  getBuilding: vi.fn(async () => ({
    theme: "engine_room",
    experiments: [{ slug: "cpu-scheduling", title: "CPU", type_key: "cpu_scheduler" }],
  })),
}));
vi.mock("@/views/S12-lab/LabSceneCanvas.vue", () => ({
  __esModule: true,
  default: { template: "<div data-testid='lab-canvas-stub' />" },
}));

it("가장 낮은 품질에서도 느리면 그림으로 바꾸지 않고 3D 연구실을 계속 그린다", async () => {
  createFpsMonitor.mockReturnValue({ recordFrame: vi.fn(), reset: vi.fn() });
  const wrapper = mount(ExperimentScene, {
    props: {
      experiment: {
        slug: "cpu-scheduling",
        building_slug: "os",
        building_name: "운영체제 연구동",
        concepts: [],
      } as unknown as ExperimentDetail,
      live: true,
      roomStage: 0,
      shownStage: 0,
    },
    global: { plugins: [createPinia()] },
  });
  const canvas = () => wrapper.find("[data-testid='lab-canvas-stub']").exists();
  await vi.waitFor(() => expect(canvas()).toBe(true));
  createFpsMonitor.mock.calls[0]![0].onSuggest2D();
  await flushPromises();
  expect(canvas()).toBe(true);
  wrapper.unmount();
});
