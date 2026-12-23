import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as buildingsApi from "@/api/buildings";
import { apiClient } from "@/api/client";
import { ApiError } from "@/api/errors";
import * as experimentsApi from "@/api/experiments";
import { useAuthStore } from "@/stores/auth";
import * as qualityModule from "@/three/quality";
import type { LabSceneHandle, LabSceneOptions } from "@/three/types";

import { LAB_VIEW_MODE_STORAGE_KEY } from "./labHelpers";

const appleBenchmarkJson = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), "../../../public/detect-gpu/d-apple.json"),
  "utf8",
);

/** 실제 detectDeviceQuality를 쓰는 테스트용: WebGL 렌더러 문자열을 흉내 낸다(null이면 WebGL 없음). */
function fakeWebGL(rendererName: string | null) {
  const UNMASKED = 37446;
  return vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
    rendererName === null
      ? null
      : ({
          RENDERER: 7937,
          getExtension: (name: string) =>
            name === "WEBGL_debug_renderer_info" ? { UNMASKED_RENDERER_WEBGL: UNMASKED } : null,
          getParameter: (param: number) =>
            param === UNMASKED || param === 7937 ? rendererName : "",
        } as unknown as WebGLRenderingContext),
  );
}

async function useRealDetectDeviceQuality() {
  const actual = await vi.importActual<typeof import("@/three/quality")>("@/three/quality");
  vi.mocked(qualityModule.detectDeviceQuality).mockImplementation(actual.detectDeviceQuality);
  window.sessionStorage.clear();
}

const APPLE_M5 = "ANGLE (Apple, ANGLE Metal Renderer: Apple M5, Unspecified Version)";
const FAILED_MSG =
  "기기 성능을 확인하지 못해 2D 목록으로 보여 드려요. 3D로 보기를 누르면 3D로 열어요.";
const NO_WEBGL_MSG = "이 브라우저는 3D(WebGL)를 지원하지 않아 2D 목록으로 보여 드려요.";
import LabSceneCanvas from "./LabSceneCanvas.vue";
import LabView from "./LabView.vue";

vi.mock("@/three/quality", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/three/quality")>();
  return {
    ...actual,
    detectDeviceQuality: vi.fn(),
  };
});

const mockSceneHandle: LabSceneHandle = {
  setBenches: vi.fn(),
  setHighlight: vi.fn(),
  setSpots: vi.fn(),
  setRoomStage: vi.fn(),
  setQuality: vi.fn(),
  getStats: vi.fn(() => ({ calls: 12, geometries: 8, textures: 0, fps: 60 })),
  dispose: vi.fn(),
};
let lastSceneOptions: LabSceneOptions | null = null;
const mockCreateLabScene = vi.fn(
  (_canvas: HTMLCanvasElement, options: LabSceneOptions): LabSceneHandle => {
    lastSceneOptions = options;
    return mockSceneHandle;
  },
);

vi.mock("@/three/createLabScene", () => ({
  createLabScene: (...args: [HTMLCanvasElement, LabSceneOptions]) => mockCreateLabScene(...args),
}));

vi.mock("@/api/buildings", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/buildings")>();
  return {
    ...actual,
    getBuilding: vi.fn(),
  };
});

vi.mock("@/api/experiments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/experiments")>();
  return {
    ...actual,
    getMyProgress: vi.fn(),
  };
});

function makeBuilding(
  overrides: Partial<buildingsApi.BuildingDetail> = {},
): buildingsApi.BuildingDetail {
  return {
    id: 1,
    slug: "os",
    kind: "lab",
    name: "운영체제 연구동",
    status: "open",
    map_slot: "os",
    theme: "engine_room",
    module_key: null,
    color: "#F28C38",
    sort_order: 1,
    experiments: [
      {
        id: 11,
        slug: "process-states",
        title: "프로세스 상태 전이",
        type_key: "panel",
        is_flagship: false,
        difficulty: 1,
        sort_order: 1,
        concepts: [],
      },
      {
        id: 12,
        slug: "cpu-scheduling",
        title: "CPU 스케줄링",
        type_key: "cpu_scheduler",
        is_flagship: true,
        difficulty: 2,
        sort_order: 2,
        concepts: [],
      },
    ],
    ...overrides,
  };
}

async function mountLab(
  path = "/labs/os",
  options: { authenticated?: boolean; viewportWidth?: number; deferAuthReady?: boolean } = {},
) {
  const pinia = createPinia();
  setActivePinia(pinia);

  if (options.viewportWidth !== undefined) {
    Object.defineProperty(window, "innerWidth", {
      writable: true,
      configurable: true,
      value: options.viewportWidth,
    });
  } else {
    Object.defineProperty(window, "innerWidth", {
      writable: true,
      configurable: true,
      value: 1440,
    });
  }

  const authStore = useAuthStore();
  if (options.authenticated) {
    authStore.setSession({
      access_token: "test-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "lab@example.com",
        nickname: "연구실테스터",
        role: "user",
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-20T00:00:00Z",
      },
    });
  } else if (!options.deferAuthReady) {
    const prevAdapter = apiClient.defaults.adapter;
    apiClient.defaults.adapter = async () => {
      throw new ApiError({ status: 401, code: "AUTH_REQUIRED", message: "없음" });
    };
    try {
      await authStore.restoreSession();
    } finally {
      apiClient.defaults.adapter = prevAdapter;
    }
  }

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/labs/:slug", name: "S12", component: LabView },
      { path: "/campus", name: "S10", component: { template: "<div />" } },
      { path: "/campus/sites/:slug", name: "S25", component: { template: "<div />" } },
      { path: "/experiments/:slug", name: "S13", component: { template: "<div />" } },
    ],
  });
  await router.push(path);
  await router.isReady();

  const wrapper = mount(LabView, {
    global: { plugins: [pinia, router] },
  });
  return { wrapper, router, authStore };
}

describe("S12 LabView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    lastSceneOptions = null;
    window.localStorage.clear();
    vi.mocked(qualityModule.detectDeviceQuality).mockResolvedValue({
      quality: "high",
      tier: 3,
      gpu: "mock-gpu",
    });
  });

  it("로딩·404·에러 상태를 올바르게 표시하고 재시도로 복구한다", async () => {
    let resolveDetail!: (detail: buildingsApi.BuildingDetail) => void;
    vi.mocked(buildingsApi.getBuilding).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveDetail = resolve;
        }),
    );

    const { wrapper: loadingWrap } = await mountLab("/labs/os");
    expect(loadingWrap.find("[data-testid='s12-loading']").exists()).toBe(true);
    // 화면이 뜨지 않아도 나가는 버튼은 있다
    expect(loadingWrap.get("[data-testid='home-button']").attributes("href")).toBe("/campus");
    resolveDetail(makeBuilding());
    await flushPromises();
    expect(loadingWrap.find("[data-testid='s12-building-name']").text()).toBe("운영체제 연구동");
    // 연구동 안의 홈 버튼은 바로 나가지 않고 확인 창으로 묻는다
    expect(loadingWrap.get("[data-testid='home-button']").element.tagName).toBe("BUTTON");
    expect(loadingWrap.get("[data-testid='home-dialog']").text()).toContain("홈으로 돌아갈까요?");
    expect(document.title).toBe("운영체제 연구동 · 연구실");

    vi.mocked(buildingsApi.getBuilding).mockRejectedValueOnce(
      new ApiError({ status: 404, code: "NOT_FOUND", message: "없음" }),
    );
    const { wrapper: notFoundWrap } = await mountLab("/labs/unknown");
    await flushPromises();
    expect(notFoundWrap.find("[data-testid='s12-not-found']").exists()).toBe(true);
    expect(notFoundWrap.find("[data-testid='s12-back-campus']").attributes("href")).toBe("/campus");

    vi.mocked(buildingsApi.getBuilding)
      .mockRejectedValueOnce(new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "실패" }))
      .mockResolvedValueOnce(makeBuilding());
    const { wrapper: errWrap } = await mountLab("/labs/os");
    await flushPromises();
    expect(errWrap.find("[data-testid='s12-error']").exists()).toBe(true);
    await errWrap.find("[data-testid='error-retry']").trigger("click");
    await flushPromises();
    expect(errWrap.find("[data-testid='s12-building-name']").text()).toBe("운영체제 연구동");
  });

  it("시설 slug는 /campus로, 공사·예정 연구동은 /campus/sites/:slug로 리다이렉트하고 실험 0개는 EmptyState를 보여 준다", async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValueOnce(
      makeBuilding({ slug: "lounge", kind: "facility", name: "라운지" }),
    );
    const facility = await mountLab("/labs/lounge");
    await flushPromises();
    expect(facility.router.currentRoute.value.path).toBe("/campus");

    vi.mocked(buildingsApi.getBuilding).mockResolvedValueOnce(
      makeBuilding({ slug: "arch", kind: "lab", status: "planned", name: "컴퓨터구조 연구동" }),
    );
    const planned = await mountLab("/labs/arch");
    await flushPromises();
    expect(planned.router.currentRoute.value.path).toBe("/campus/sites/arch");

    vi.mocked(buildingsApi.getBuilding).mockResolvedValueOnce(makeBuilding({ experiments: [] }));
    const empty = await mountLab("/labs/os");
    await flushPromises();
    expect(empty.wrapper.find("[data-testid='s12-empty']").text()).toContain(
      "아직 열린 실험이 없어요",
    );
    expect(empty.wrapper.find("[data-testid='s12-empty-campus']").attributes("href")).toBe(
      "/campus",
    );
  });

  it("실험이 없는 연구동도 안내와 함께 3D 방을 보여 주고, 2D로 바꾸면 안내만 남는다", async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValueOnce(
      makeBuilding({ slug: "db", theme: "archive_stacks", experiments: [] }),
    );
    const { wrapper } = await mountLab("/labs/db");
    await flushPromises();
    await flushPromises();
    expect(wrapper.find("[data-testid='s12-empty']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='lab-3d-canvas']").exists()).toBe(true);
    expect(lastSceneOptions?.theme).toBe("archive_stacks");
    expect(lastSceneOptions?.benches).toEqual([]);
    expect(lastSceneOptions?.loadModel).toBeTypeOf("function");

    await wrapper.find("[data-testid='lab-mode-toggle']").trigger("click");
    expect(wrapper.find("[data-testid='lab-3d-canvas']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s12-empty']").exists()).toBe(true);
  });

  it("로그인 시 진행 상태를 매핑(시작 전·진행 중·완료+점수)하고, 비로그인·진행 API 실패 시 표시 없이 정상 동작한다", async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValue(
      makeBuilding({
        experiments: [
          {
            id: 1,
            slug: "exp-done",
            title: "완료 실험",
            type_key: "cpu_scheduler",
            is_flagship: true,
            difficulty: 2,
            sort_order: 1,
            concepts: [],
          },
          {
            id: 2,
            slug: "exp-ing",
            title: "진행 중 실험",
            type_key: "panel",
            is_flagship: false,
            difficulty: 1,
            sort_order: 2,
            concepts: [],
          },
          {
            id: 3,
            slug: "exp-new",
            title: "시작 전 실험",
            type_key: "panel",
            is_flagship: false,
            difficulty: 3,
            sort_order: 3,
            concepts: [],
          },
        ],
      }),
    );
    vi.mocked(experimentsApi.getMyProgress).mockResolvedValueOnce([
      {
        experiment_id: 1,
        experiment_slug: "exp-done",
        building_slug: "os",
        status: "completed",
        best_score: 95,
        concept_slugs: [],
      },
      {
        experiment_id: 2,
        experiment_slug: "exp-ing",
        building_slug: "os",
        status: "in_progress",
        best_score: null,
        concept_slugs: [],
      },
    ]);

    window.localStorage.setItem(LAB_VIEW_MODE_STORAGE_KEY, "2d");
    const loggedIn = await mountLab("/labs/os", { authenticated: true });
    await flushPromises();

    expect(loggedIn.wrapper.find("[data-testid='lab-progress-summary']").text()).toContain("1 / 3");
    expect(loggedIn.wrapper.find("[data-testid='lab-2d-status-exp-done']").text()).toContain(
      "완료",
    );
    expect(loggedIn.wrapper.find("[data-testid='lab-2d-status-exp-done']").text()).toContain(
      "95점",
    );
    expect(loggedIn.wrapper.find("[data-testid='lab-2d-status-exp-ing']").text()).toContain(
      "진행 중",
    );
    expect(loggedIn.wrapper.find("[data-testid='lab-2d-status-exp-new']").text()).toContain(
      "시작 전",
    );

    // 비로그인: getMyProgress 미호출, 진행 표시 숨김
    vi.clearAllMocks();
    vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());
    const anon = await mountLab("/labs/os", { authenticated: false });
    await flushPromises();
    expect(experimentsApi.getMyProgress).not.toHaveBeenCalled();
    expect(anon.wrapper.find("[data-testid='lab-progress-summary']").exists()).toBe(false);

    // 로그인 + 진행 API 실패: 오류 없이 정상 화면 표시
    vi.mocked(experimentsApi.getMyProgress).mockRejectedValueOnce(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "실패" }),
    );
    const failedProgress = await mountLab("/labs/os", { authenticated: true });
    await flushPromises();
    expect(failedProgress.wrapper.find("[data-testid='s12-building-name']").text()).toBe(
      "운영체제 연구동",
    );
    expect(failedProgress.wrapper.find("[data-testid='lab-progress-summary']").exists()).toBe(
      false,
    );
  });

  it("2D 목록은 대표 실험을 먼저 배치하고 카드 링크를 제공하며, 모바일 기본 2D 및 전환 버튼 localStorage 저장·복원이 동작한다", async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());

    // 모바일(< 768px)은 기본값이 2D
    const mobile = await mountLab("/labs/os", { viewportWidth: 375 });
    await flushPromises();

    expect(mobile.wrapper.find("[data-testid='lab-2d-list']").exists()).toBe(true);
    const titles = mobile.wrapper.findAll("[data-testid='lab-2d-title']").map((el) => el.text());
    expect(titles).toEqual(["CPU 스케줄링", "프로세스 상태 전이"]);
    expect(
      mobile.wrapper.find("[data-testid='lab-2d-card-cpu-scheduling']").attributes("href"),
    ).toBe("/experiments/cpu-scheduling");
    expect(mobile.wrapper.find("[data-testid='lab-mode-toggle']").text()).toBe("3D로 보기");

    // 3D로 전환 -> localStorage에 "3d" 저장
    await mobile.wrapper.find("[data-testid='lab-mode-toggle']").trigger("click");
    await flushPromises();
    expect(window.localStorage.getItem(LAB_VIEW_MODE_STORAGE_KEY)).toBe("3d");
    expect(mobile.wrapper.find("[data-testid='lab-3d-shell']").exists()).toBe(true);

    // 측면 목록 선택 -> 정보 카드 표시 및 CTA 링크 확인
    await mobile.wrapper.find("[data-testid='lab-side-item-cpu-scheduling']").trigger("click");
    expect(mobile.wrapper.find("[data-testid='lab-info-title']").text()).toBe("CPU 스케줄링");
    expect(mobile.wrapper.find("[data-testid='lab-info-start']").attributes("href")).toBe(
      "/experiments/cpu-scheduling",
    );

    // 다시 2D로 전환 -> localStorage에 "2d" 저장 후 다음 마운트에 복원
    await mobile.wrapper.find("[data-testid='lab-mode-toggle']").trigger("click");
    expect(window.localStorage.getItem(LAB_VIEW_MODE_STORAGE_KEY)).toBe("2d");

    const restoredDesktop = await mountLab("/labs/os", { viewportWidth: 1440 });
    await flushPromises();
    expect(restoredDesktop.wrapper.find("[data-testid='lab-2d-list']").exists()).toBe(true);
  });

  it("3D 모드에서 마운트 시 createLabScene, 목록 포커스 시 setHighlight, webglcontextlost 시 2D 전환, 언마운트 시 dispose를 호출한다", async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());

    const { wrapper } = await mountLab("/labs/os", { viewportWidth: 1440 });
    await flushPromises();

    expect(mockCreateLabScene).toHaveBeenCalledTimes(1);
    const canvas = wrapper.find("[data-testid='lab-3d-canvas']");
    expect(canvas.attributes("role")).toBe("img");
    expect(canvas.attributes("aria-label")).toBe("운영체제 연구동 3D 연구실, 실험대 2개");

    // 목록 항목 포커스 -> 3D setHighlight 호출 + 정보 카드 표시
    await wrapper.find("[data-testid='lab-side-item-cpu-scheduling']").trigger("focus");
    await flushPromises();
    expect(mockSceneHandle.setHighlight).toHaveBeenCalledWith("cpu-scheduling");
    expect(wrapper.find("[data-testid='lab-info-title']").text()).toBe("CPU 스케줄링");

    // 3D 실험대 클릭 콜백 -> 정보 카드 갱신
    lastSceneOptions?.onSelect?.("process-states");
    await flushPromises();
    expect(wrapper.find("[data-testid='lab-info-title']").text()).toBe("프로세스 상태 전이");

    // webglcontextlost -> 즉시 2D 목록 전환 + 안내 표시 + dispose 호출
    lastSceneOptions?.onContextLost?.();
    await flushPromises();
    expect(wrapper.find("[data-testid='lab-2d-list']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='lab-context-lost-notice']").text()).toContain("2D 목록");
    expect(mockSceneHandle.dispose).toHaveBeenCalledTimes(1);

    // 다시 3D 모드로 전환 후 언마운트 시 dispose 호출 확인
    await wrapper.find("[data-testid='lab-mode-toggle']").trigger("click");
    await flushPromises();
    expect(mockCreateLabScene).toHaveBeenCalledTimes(2);
    wrapper.unmount();
    expect(mockSceneHandle.dispose).toHaveBeenCalledTimes(2);
  });

  it("detectDeviceQuality가 2d를 반환하면 3D를 만들지 않고 2D 대체 목록으로 전환하며, 3D로 보기 버튼으로 재시도할 수 있다", async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());
    vi.mocked(qualityModule.detectDeviceQuality)
      .mockResolvedValueOnce({
        quality: "2d",
        tier: 0,
      })
      .mockResolvedValueOnce({
        quality: "high",
        tier: 3,
      });

    const { wrapper } = await mountLab("/labs/os", { viewportWidth: 1440 });
    await flushPromises();

    expect(mockCreateLabScene).not.toHaveBeenCalled();
    expect(wrapper.find("[data-testid='lab-2d-list']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='lab-context-lost-notice']").text()).toContain("2D 목록");
    expect(wrapper.find("[data-testid='lab-mode-toggle']").text()).toBe("3D로 보기");

    // 실패는 캐시되지 않으므로 '3D로 보기' 클릭 시 다시 판별해 3D로 진입한다.
    await wrapper.find("[data-testid='lab-mode-toggle']").trigger("click");
    await flushPromises();
    expect(qualityModule.detectDeviceQuality).toHaveBeenCalledTimes(2);
    expect(mockCreateLabScene).toHaveBeenCalledTimes(1);
    expect(wrapper.find("[data-testid='lab-3d-canvas']").exists()).toBe(true);
  });

  it("3D 모드에서 4번째 목록 항목에 포커스하면 바로 다음 Tab 대상이 그 항목의 실험 시작 링크이고 정보 카드에 aria-live=polite가 있다", async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValue(
      makeBuilding({
        experiments: [1, 2, 3, 4, 5].map((n) => ({
          id: n,
          slug: `exp-${n}`,
          title: `실험 ${n}`,
          type_key: "panel",
          is_flagship: n === 1,
          difficulty: 1,
          sort_order: n,
          concepts: [],
        })),
      }),
    );

    const { wrapper } = await mountLab("/labs/os", { viewportWidth: 1440 });
    await flushPromises();

    const fourthBtn = wrapper.find("[data-testid='lab-side-item-exp-4']");
    await fourthBtn.trigger("focus");
    await flushPromises();

    const focusables = wrapper
      .find("[data-testid='lab-side-list']")
      .findAll("button, a[href]")
      .map((el) => el.attributes("data-testid"));
    const fourthIdx = focusables.indexOf("lab-side-item-exp-4");
    expect(fourthIdx).toBeGreaterThanOrEqual(0);
    expect(focusables[fourthIdx + 1]).toBe("lab-side-start-exp-4");

    const startLink = wrapper.find("[data-testid='lab-side-start-exp-4']");
    expect(startLink.attributes("href")).toBe("/experiments/exp-4");
    expect(startLink.attributes("aria-label")).toContain("실험 4");
    expect(wrapper.find("[data-testid='lab-info-card']").attributes("aria-live")).toBe("polite");
    // N4: 내부 키 type_key 미노출
    expect(wrapper.find("[data-testid='lab-info-type']").exists()).toBe(false);
  });

  it("세션 복구(authStore.ready)를 기다린 뒤 getBuilding을 1회만 호출하고, 13개 초과·알 수 없는 slug 표시를 맞춘다 (N3·N5·N6)", async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValue(
      makeBuilding({
        slug: "quantum",
        name: "양자 연구동",
        theme: "unknown_theme",
        experiments: Array.from({ length: 13 }, (_, idx) => ({
          id: idx + 1,
          slug: `exp-${idx + 1}`,
          title: `실험 ${idx + 1}`,
          type_key: "panel",
          is_flagship: idx === 0,
          difficulty: 1,
          sort_order: idx + 1,
          concepts: [],
        })),
      }),
    );
    vi.mocked(experimentsApi.getMyProgress).mockResolvedValue([]);

    // N6: 아직 세션 복구 전이면 getBuilding이 호출되지 않는다.
    const { wrapper, authStore } = await mountLab("/labs/quantum", {
      deferAuthReady: true,
      viewportWidth: 1440,
    });
    await flushPromises();
    expect(buildingsApi.getBuilding).not.toHaveBeenCalled();

    // 세션 복구 완료 -> getBuilding 정확히 1회
    authStore.setSession({
      access_token: "test-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "lab@example.com",
        nickname: "연구실테스터",
        role: "user",
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-20T00:00:00Z",
      },
    });
    await flushPromises();

    expect(buildingsApi.getBuilding).toHaveBeenCalledTimes(1);
    expect(experimentsApi.getMyProgress).toHaveBeenCalledTimes(1);
    // N3: 13개 중 12개 배치 표시
    expect(wrapper.find("[data-testid='lab-3d-canvas']").attributes("aria-label")).toBe(
      "양자 연구동 3D 연구실, 실험대 12개 (목록에는 13개)",
    );
    // N5: 알 수 없는 연구동 slug는 중립 토큰 사용
    expect(wrapper.find("[data-testid='view-s12']").attributes("style")).toContain(
      "--lab-accent: var(--color-ink-muted)",
    );
  });

  it("탭이 숨겨지면(visibilitychange hidden) fps 창을 버려 돌아온 뒤 품질이 그대로이고, 언마운트 때 리스너를 뗀다 (Must 1)", async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());
    const { wrapper } = await mountLab("/labs/os", { viewportWidth: 1440 });
    await flushPromises();
    expect(wrapper.find("[data-testid='lab-quality-badge']").text()).toContain("높음");

    const onFrame = lastSceneOptions!.onFrame!;
    const stats = { calls: 12, geometries: 8, textures: 0, fps: 60 };
    const feed = (startMs: number, seconds: number, fps: number): number => {
      const total = Math.round(fps * seconds);
      let t = startMs;
      for (let i = 1; i <= total; i += 1) {
        t = startMs + (i * seconds * 1000) / total;
        onFrame(t, stats);
      }
      return t;
    };
    const setHidden = (hidden: boolean) => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        get: () => (hidden ? "hidden" : "visible"),
      });
      document.dispatchEvent(new Event("visibilitychange"));
    };

    try {
      let now = 0;
      onFrame(now, stats);
      now = feed(now, 1, 60); // 워밍업
      now = feed(now, 4.5, 30); // 숨기기 직전은 느렸다(창이 끝나지 않음)
      setHidden(true);
      setHidden(false);
      now = feed(now + 400, 6, 60); // 짧은 전환 뒤 정상 fps
      await flushPromises();
      expect(wrapper.find("[data-testid='lab-quality-badge']").text()).toContain("높음");
      expect(wrapper.find("[data-testid='lab-suggest-2d-toast']").exists()).toBe(false);

      const removeSpy = vi.spyOn(document, "removeEventListener");
      wrapper.unmount();
      expect(removeSpy).toHaveBeenCalledWith("visibilitychange", expect.any(Function));
    } finally {
      // jsdom 기본값으로 되돌린다
      delete (document as unknown as Record<string, unknown>).hidden;
      delete (document as unknown as Record<string, unknown>).visibilityState;
    }
  });

  describe("명시적 3D 선택과 판별 실패 (Must 2, 실제 detectDeviceQuality + 실제 detect-gpu)", () => {
    const originalFetch = globalThis.fetch;

    afterEach(() => {
      globalThis.fetch = originalFetch;
      vi.useRealTimers();
      vi.restoreAllMocks();
      window.sessionStorage.clear();
    });

    function serveAppleBenchmarks() {
      globalThis.fetch = vi.fn().mockImplementation(
        async () =>
          new Response(appleBenchmarkJson, {
            status: 200,
            headers: { "content-type": "application/json" },
          }),
      );
    }

    it("벤치마크에 없는 GPU(Apple M5)는 자동 진입이면 2D와 판별 실패 안내, 3D로 보기를 누르면 medium 3D가 열린다", async () => {
      await useRealDetectDeviceQuality();
      fakeWebGL(APPLE_M5);
      serveAppleBenchmarks();
      vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());

      const { wrapper } = await mountLab("/labs/os", { viewportWidth: 1440 });
      await flushPromises();

      expect(mockCreateLabScene).not.toHaveBeenCalled();
      expect(wrapper.find("[data-testid='lab-2d-list']").exists()).toBe(true);
      expect(wrapper.find("[data-testid='lab-context-lost-notice']").text()).toBe(FAILED_MSG);
      expect(window.localStorage.getItem(LAB_VIEW_MODE_STORAGE_KEY)).toBeNull();

      await wrapper.find("[data-testid='lab-mode-toggle']").trigger("click");
      await flushPromises();

      expect(mockCreateLabScene).toHaveBeenCalledTimes(1);
      expect(lastSceneOptions?.quality).toBe("medium");
      expect(wrapper.find("[data-testid='lab-quality-badge']").text()).toContain("중간");
      expect(wrapper.find("[data-testid='lab-context-lost-notice']").exists()).toBe(false);
      expect(window.sessionStorage.getItem(qualityModule.GPU_TIER_CACHE_KEY)).toBeNull();
    });

    it("판별 시간 초과로 2D가 된 뒤 3D로 보기를 누르면 다시 시간 초과여도 medium 3D가 열린다", async () => {
      await useRealDetectDeviceQuality();
      vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
      fakeWebGL("ANGLE (Apple, ANGLE Metal Renderer: Apple M2, Unspecified Version)");
      globalThis.fetch = vi.fn().mockImplementation(() => new Promise<Response>(() => {}));
      vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());

      const { wrapper } = await mountLab("/labs/os", { viewportWidth: 1440 });
      await flushPromises();
      await vi.advanceTimersByTimeAsync(3000);
      await flushPromises();
      expect(wrapper.find("[data-testid='lab-context-lost-notice']").text()).toBe(FAILED_MSG);
      expect(mockCreateLabScene).not.toHaveBeenCalled();

      await wrapper.find("[data-testid='lab-mode-toggle']").trigger("click");
      await flushPromises();
      await vi.advanceTimersByTimeAsync(3000);
      await flushPromises();

      expect(mockCreateLabScene).toHaveBeenCalledTimes(1);
      expect(lastSceneOptions?.quality).toBe("medium");
      expect(wrapper.find("[data-testid='lab-quality-badge']").text()).toContain("중간");
    });

    it("WebGL이 없으면 3D로 보기를 눌러도 2D이고 WebGL 미지원 안내가 나온다", async () => {
      await useRealDetectDeviceQuality();
      fakeWebGL(null);
      globalThis.fetch = vi.fn();
      vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());

      const { wrapper } = await mountLab("/labs/os", { viewportWidth: 1440 });
      await flushPromises();
      expect(wrapper.find("[data-testid='lab-context-lost-notice']").text()).toBe(NO_WEBGL_MSG);

      await wrapper.find("[data-testid='lab-mode-toggle']").trigger("click");
      await flushPromises();

      expect(mockCreateLabScene).not.toHaveBeenCalled();
      expect(wrapper.find("[data-testid='lab-2d-list']").exists()).toBe(true);
      expect(wrapper.find("[data-testid='lab-context-lost-notice']").text()).toBe(NO_WEBGL_MSG);
      expect(globalThis.fetch).not.toHaveBeenCalled();
    });

    it("저장된 3D 선택(lab-view-mode=3d)은 명시적 선택이라 모바일에서도 판별 실패 시 medium 3D로 열고, 저장값이 없으면 모바일은 판별 없이 2D다", async () => {
      await useRealDetectDeviceQuality();
      fakeWebGL(APPLE_M5);
      serveAppleBenchmarks();
      vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());

      const fresh = await mountLab("/labs/os", { viewportWidth: 375 });
      await flushPromises();
      expect(fresh.wrapper.find("[data-testid='lab-2d-list']").exists()).toBe(true);
      expect(fresh.wrapper.find("[data-testid='lab-context-lost-notice']").exists()).toBe(false);
      expect(globalThis.fetch).not.toHaveBeenCalled();
      fresh.wrapper.unmount();

      window.localStorage.setItem(LAB_VIEW_MODE_STORAGE_KEY, "3d");
      const saved = await mountLab("/labs/os", { viewportWidth: 375 });
      await flushPromises();
      expect(mockCreateLabScene).toHaveBeenCalledTimes(1);
      expect(lastSceneOptions?.quality).toBe("medium");
      expect(saved.wrapper.find("[data-testid='lab-quality-badge']").text()).toContain("중간");
    });
  });

  it('진행 중인 실험을 목록에서 고르면 목록 안 링크가 "이어서 하기"다 (N26)', async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());
    const inProgressSlug = makeBuilding().experiments[0]!.slug;
    vi.mocked(experimentsApi.getMyProgress).mockResolvedValue([
      {
        experiment_id: 11,
        experiment_slug: inProgressSlug,
        building_slug: "os",
        status: "in_progress",
        best_score: null,
        concept_slugs: [],
      },
    ]);

    const { wrapper } = await mountLab("/labs/os", { authenticated: true, viewportWidth: 1440 });
    await flushPromises();

    await wrapper.find(`[data-testid='lab-side-item-${inProgressSlug}']`).trigger("focus");
    await flushPromises();
    const link = wrapper.find(`[data-testid='lab-side-start-${inProgressSlug}']`);
    expect(link.text()).toContain("이어서 하기");
    expect(link.attributes("aria-label")).toContain("이어서 하기");

    const other = makeBuilding().experiments[1]!.slug;
    await wrapper.find(`[data-testid='lab-side-item-${other}']`).trigger("focus");
    await flushPromises();
    expect(wrapper.find(`[data-testid='lab-side-start-${other}']`).text()).toContain("실험 시작");
  });

  it("늦은 getBuilding 응답이 최신 연구동을 덮어쓰지 않는다 (M16)", async () => {
    let resolveOs!: (detail: buildingsApi.BuildingDetail) => void;
    vi.mocked(buildingsApi.getBuilding).mockImplementation((slug) => {
      if (slug === "os") {
        return new Promise((resolve) => {
          resolveOs = resolve;
        });
      }
      return Promise.resolve(
        makeBuilding({
          slug: "network",
          name: "네트워크 연구동",
          theme: "harbor_post_office",
        }),
      );
    });

    const { wrapper, router } = await mountLab("/labs/os", { viewportWidth: 1440 });
    await flushPromises();
    await router.push("/labs/network");
    await flushPromises();

    expect(wrapper.find("[data-testid='s12-building-name']").text()).toBe("네트워크 연구동");
    expect(document.title).toBe("네트워크 연구동 · 연구실");

    resolveOs(makeBuilding({ slug: "os", name: "운영체제 연구동" }));
    await flushPromises();

    expect(wrapper.find("[data-testid='s12-building-name']").text()).toBe("네트워크 연구동");
    expect(document.title).toBe("네트워크 연구동 · 연구실");
  });

  it("품질 판별 경쟁에서 늦게 도착한 이전 결과는 마지막 판별 결과를 덮지 않는다 (M24)", async () => {
    vi.mocked(buildingsApi.getBuilding).mockImplementation((slug) =>
      Promise.resolve(
        makeBuilding({
          slug,
          name: slug === "os" ? "운영체제 연구동" : "네트워크 연구동",
          theme: slug === "os" ? "engine_room" : "harbor_post_office",
        }),
      ),
    );

    let resolveFirstQuality!: (res: qualityModule.DetectedQualityResult) => void;
    vi.mocked(qualityModule.detectDeviceQuality)
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveFirstQuality = resolve;
          }),
      )
      .mockResolvedValueOnce({ quality: "high", tier: 3 });

    const { wrapper, router } = await mountLab("/labs/os", { viewportWidth: 1440 });
    await flushPromises();

    await router.push("/labs/network");
    await flushPromises();
    expect(wrapper.find("[data-testid='lab-quality-badge']").text()).toContain("높음");

    resolveFirstQuality({ quality: "low", tier: 1 });
    await flushPromises();
    expect(wrapper.find("[data-testid='lab-quality-badge']").text()).toContain("높음");
  });

  it("언마운트 뒤 늦게 도착한 getBuilding 응답은 제목을 덮지 않고 진행 API도 부르지 않는다 (M30)", async () => {
    let resolveDetail!: (detail: buildingsApi.BuildingDetail) => void;
    vi.mocked(buildingsApi.getBuilding).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveDetail = resolve;
        }),
    );

    const { wrapper } = await mountLab("/labs/os", {
      authenticated: true,
      viewportWidth: 1440,
    });
    document.title = "캠퍼스 지도 | 컴원정";
    wrapper.unmount();

    resolveDetail(makeBuilding());
    await flushPromises();

    expect(document.title).toBe("캠퍼스 지도 | 컴원정");
    expect(experimentsApi.getMyProgress).not.toHaveBeenCalled();
  });

  it("동적 import가 끝나기 전에 LabSceneCanvas가 언마운트되면 장면을 생성하지 않는다 (M17)", async () => {
    let resolveModule!: (mod: typeof import("@/three/createLabScene")) => void;
    const delayedCreate = vi.fn();
    const loadSceneModule = () =>
      new Promise<typeof import("@/three/createLabScene")>((resolve) => {
        resolveModule = resolve;
      });

    const wrapper = mount(LabSceneCanvas, {
      props: {
        buildingName: "운영체제 연구동",
        theme: "engine_room",
        benches: [],
        highlightedSlug: null,
        quality: "high",
        loadSceneModule,
      },
    });
    wrapper.unmount();

    resolveModule({
      createLabScene: delayedCreate,
    } as unknown as typeof import("@/three/createLabScene"));
    await flushPromises();

    expect(delayedCreate).not.toHaveBeenCalled();
  });

  it("완료한 실험 수만큼 방이 채워지고, 비로그인은 빈 방과 로그인 안내, 진행 API 실패는 완성된 방을 보여 준다", async () => {
    vi.mocked(buildingsApi.getBuilding).mockResolvedValue(makeBuilding());
    const progress = (slug: string, status: "completed" | "in_progress") => ({
      experiment_id: 1,
      experiment_slug: slug,
      building_slug: "os",
      status,
      best_score: null,
      concept_slugs: [],
    });
    const openLab = async (authenticated: boolean) => {
      lastSceneOptions = null;
      const { wrapper } = await mountLab("/labs/os", { authenticated });
      await flushPromises();
      expect(lastSceneOptions).not.toBeNull();
      const result = {
        stage: (lastSceneOptions as LabSceneOptions | null)?.roomStages?.stage,
        loginHint: wrapper.find("[data-testid='lab-login-hint'] a"),
        roomHint: wrapper.find("[data-testid='lab-room-hint']").exists(),
        item: wrapper.find("[data-testid='lab-side-item-cpu-scheduling']").text(),
      };
      const href = result.loginHint.exists() ? result.loginHint.attributes("href") : null;
      wrapper.unmount();
      return { ...result, href };
    };

    const guest = await openLab(false);
    expect(guest.stage).toBe(0);
    expect(guest.href).toBe("/login?redirect=/labs/os");
    expect(guest.item).not.toContain("시작 전");

    // 시작만 한 실험은 아직 세지 않는다
    vi.mocked(experimentsApi.getMyProgress).mockResolvedValueOnce([
      progress("cpu-scheduling", "in_progress"),
    ]);
    const started = await openLab(true);
    expect(started).toMatchObject({ stage: 0, href: null, roomHint: true });
    expect(started.item).toContain("진행 중");

    vi.mocked(experimentsApi.getMyProgress).mockResolvedValueOnce([
      progress("cpu-scheduling", "completed"),
    ]);
    const half = await openLab(true);
    expect(half.stage).toBe(4);
    expect(half.item).toContain("완료");

    vi.mocked(experimentsApi.getMyProgress).mockResolvedValueOnce([
      progress("cpu-scheduling", "completed"),
      progress("process-states", "completed"),
    ]);
    expect(await openLab(true)).toMatchObject({ stage: 8, roomHint: false });

    vi.mocked(experimentsApi.getMyProgress).mockRejectedValueOnce(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "실패" }),
    );
    expect(await openLab(true)).toMatchObject({ stage: undefined, href: null, roomHint: false });
  });

  it("모델이 있는 테마만 loadModel을 넘기고, 받는 동안에만 안내를 보인다", async () => {
    const mountCanvas = (theme: string) =>
      mount(LabSceneCanvas, {
        props: {
          buildingName: "연구동",
          theme,
          benches: [],
          highlightedSlug: null,
          quality: "high",
        },
      });

    const unknown = mountCanvas("unknown_theme");
    await flushPromises();
    expect(lastSceneOptions?.loadModel).toBeUndefined();
    unknown.unmount();

    const network = mountCanvas("harbor_post_office");
    await flushPromises();
    expect(lastSceneOptions?.loadModel).toBeTypeOf("function");
    network.unmount();

    const os = mountCanvas("engine_room");
    await flushPromises();
    expect(lastSceneOptions?.loadModel).toBeTypeOf("function");
    lastSceneOptions?.onModelState?.("loading");
    await flushPromises();
    expect(os.find("[data-testid='lab-model-loading']").text()).toContain("모델을 불러오는 중");
    lastSceneOptions?.onModelState?.("ready");
    await flushPromises();
    expect(os.find("[data-testid='lab-model-loading']").exists()).toBe(false);
    os.unmount();
  });
});
