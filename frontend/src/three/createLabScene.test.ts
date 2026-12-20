import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const rendererInstances: Array<{
  setPixelRatio: ReturnType<typeof vi.fn>;
  setSize: ReturnType<typeof vi.fn>;
  render: ReturnType<typeof vi.fn>;
  forceContextLoss: ReturnType<typeof vi.fn>;
  dispose: ReturnType<typeof vi.fn>;
  shadowMap: { enabled: boolean; type: number };
  toneMapping: number;
  toneMappingExposure: number;
  info: { render: { calls: number }; memory: { geometries: number; textures: number } };
  lastScene: unknown;
}> = [];

vi.mock("three", async (importOriginal) => {
  const actual = await importOriginal<typeof import("three")>();
  class MockWebGLRenderer {
    shadowMap = { enabled: false, type: 0 };
    toneMapping = 0;
    toneMappingExposure = 1;
    info = { render: { calls: 12 }, memory: { geometries: 8, textures: 0 } };
    lastScene: unknown = null;
    setPixelRatio = vi.fn();
    setSize = vi.fn();
    render = vi.fn((scene: unknown) => {
      this.lastScene = scene;
    });
    forceContextLoss = vi.fn();
    dispose = vi.fn();

    constructor() {
      rendererInstances.push(this);
    }
  }
  return {
    ...actual,
    WebGLRenderer: MockWebGLRenderer,
  };
});

import * as THREE from "three";

import { createLabScene } from "./createLabScene";
import { buildThemeSkin, type BuiltThemeSkin } from "./themes";

describe("createLabScene 실제 정리·품질·컨텍스트 손실", () => {
  const originalResizeObserver = globalThis.ResizeObserver;
  const originalRaf = window.requestAnimationFrame;
  const originalCancelRaf = window.cancelAnimationFrame;

  let disconnectSpy: ReturnType<typeof vi.fn>;
  let observeSpy: ReturnType<typeof vi.fn>;
  let rafCallback: FrameRequestCallback | null = null;
  let cancelRafSpy: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    rendererInstances.length = 0;
    rafCallback = null;
    disconnectSpy = vi.fn();
    observeSpy = vi.fn();
    cancelRafSpy = vi.fn();

    class FakeResizeObserver {
      observe = observeSpy;
      unobserve = vi.fn();
      disconnect = disconnectSpy;
    }
    globalThis.ResizeObserver = FakeResizeObserver as unknown as typeof ResizeObserver;

    window.requestAnimationFrame = vi.fn((cb: FrameRequestCallback) => {
      rafCallback = cb;
      return 777;
    });
    window.cancelAnimationFrame = cancelRafSpy as unknown as typeof window.cancelAnimationFrame;
  });

  afterEach(() => {
    globalThis.ResizeObserver = originalResizeObserver;
    window.requestAnimationFrame = originalRaf;
    window.cancelAnimationFrame = originalCancelRaf;
    vi.restoreAllMocks();
  });

  it("dispose()가 렌더러·컨텍스트·모든 geometry/material·이벤트 리스너·ResizeObserver·rAF를 해제하고, webglcontextlost·low 소품 절반·PCFShadowMap을 적용한다", () => {
    const canvas = document.createElement("canvas");
    Object.defineProperty(canvas, "clientWidth", { value: 960 });
    Object.defineProperty(canvas, "clientHeight", { value: 540 });

    const addedListeners: Array<[string, EventListenerOrEventListenerObject]> = [];
    const removedListeners: Array<[string, EventListenerOrEventListenerObject]> = [];
    const origAdd = canvas.addEventListener.bind(canvas);
    const origRemove = canvas.removeEventListener.bind(canvas);
    vi.spyOn(canvas, "addEventListener").mockImplementation((type, listener, opts) => {
      addedListeners.push([type, listener]);
      return origAdd(type, listener, opts);
    });
    vi.spyOn(canvas, "removeEventListener").mockImplementation((type, listener, opts) => {
      removedListeners.push([type, listener]);
      return origRemove(type, listener, opts);
    });

    const geoDisposeSpy = vi.spyOn(THREE.BufferGeometry.prototype, "dispose");
    const matDisposeSpy = vi.spyOn(THREE.Material.prototype, "dispose");

    let builtTheme!: BuiltThemeSkin;
    const onContextLost = vi.fn();

    const handle = createLabScene(
      canvas,
      {
        theme: "engine_room",
        quality: "high",
        benches: [
          {
            slug: "cpu-scheduling",
            title: "CPU 스케줄링",
            type_key: "cpu_scheduler",
            is_flagship: true,
            status: "completed",
          },
          {
            slug: "process-panel",
            title: "프로세스 상태",
            type_key: "panel",
            is_flagship: false,
            status: "in_progress",
          },
        ],
        onContextLost,
      },
      (theme) => {
        builtTheme = buildThemeSkin(theme);
        return builtTheme;
      },
    );

    const renderer = rendererInstances[0]!;
    expect(renderer).toBeDefined();
    // N1: PCFShadowMap 사용 (제거된 PCFSoftShadowMap 금지)
    expect(renderer.shadowMap.type).toBe(THREE.PCFShadowMap);
    expect(observeSpy).toHaveBeenCalledWith(canvas);

    // M31: webglcontextlost 리스너 등록 및 preventDefault + 콜백 호출 확인
    const lostEvent = new Event("webglcontextlost", { cancelable: true });
    canvas.dispatchEvent(lostEvent);
    expect(lostEvent.defaultPrevented).toBe(true);
    expect(onContextLost).toHaveBeenCalledTimes(1);

    // M32: low 품질 전환 시 인스턴싱 소품 밀도 절반 적용 확인
    const highCounts = builtTheme.instancedMeshes.map((m) => m.count);
    expect(highCounts.every((c) => c > 1)).toBe(true);
    handle.setQuality("low");
    const lowCounts = builtTheme.instancedMeshes.map((m) => m.count);
    for (let i = 0; i < highCounts.length; i += 1) {
      expect(lowCounts[i]).toBe(Math.max(1, Math.floor(highCounts[i]! * 0.5)));
    }

    // 1프레임 렌더해 scene 참조 확인 (low 30fps 상한 33.3ms 이후 시각 전달)
    rafCallback?.(50);
    const renderedScene = renderer.lastScene as THREE.Scene;
    expect(renderedScene).toBeInstanceOf(THREE.Scene);

    const uniqueGeos = new Set<THREE.BufferGeometry>();
    const uniqueMats = new Set<THREE.Material>();
    renderedScene.traverse((obj) => {
      const mesh = obj as THREE.Mesh;
      if (mesh.geometry) uniqueGeos.add(mesh.geometry);
      if (mesh.material) {
        if (Array.isArray(mesh.material)) {
          for (const m of mesh.material) uniqueMats.add(m);
        } else {
          uniqueMats.add(mesh.material);
        }
      }
    });
    expect(uniqueGeos.size).toBeGreaterThan(0);
    expect(uniqueMats.size).toBeGreaterThan(0);

    geoDisposeSpy.mockClear();
    matDisposeSpy.mockClear();

    // dispose() 호출
    handle.dispose();

    // M3 & N2: renderer.forceContextLoss + renderer.dispose
    expect(renderer.forceContextLoss).toHaveBeenCalledTimes(1);
    expect(renderer.dispose).toHaveBeenCalledTimes(1);
    // M4: 장면의 모든 geometry·material dispose
    expect(geoDisposeSpy).toHaveBeenCalledTimes(uniqueGeos.size);
    expect(matDisposeSpy).toHaveBeenCalledTimes(uniqueMats.size);
    // M5: ResizeObserver.disconnect
    expect(disconnectSpy).toHaveBeenCalledTimes(1);
    // rAF 취소
    expect(cancelRafSpy).toHaveBeenCalledWith(777);
    // 등록한 이벤트 리스너 5종(포인터 4 + webglcontextlost) 전부 해제
    const addedTypes = addedListeners.map(([t]) => t).sort();
    expect(addedTypes).toEqual([
      "pointerdown",
      "pointerleave",
      "pointermove",
      "pointerup",
      "webglcontextlost",
    ]);
    for (const [type, listener] of addedListeners) {
      expect(removedListeners).toContainEqual([type, listener]);
    }
  });

  it("실험대가 13개면 12개만 배치하고, setBenches가 다시 불려도 개발 모드 경고는 1회뿐이다 (N3)", () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    const canvas = document.createElement("canvas");
    Object.defineProperty(canvas, "clientWidth", { value: 1440 });
    Object.defineProperty(canvas, "clientHeight", { value: 640 });

    const benches = Array.from({ length: 13 }, (_, idx) => ({
      slug: `exp-${idx + 1}`,
      title: `실험 ${idx + 1}`,
      type_key: "panel",
      is_flagship: idx === 0,
      status: "not_started" as const,
    }));
    const handle = createLabScene(canvas, { theme: "engine_room", quality: "high", benches });
    handle.setBenches(benches.map((b) => ({ ...b, status: "completed" as const })));

    const benchWarnings = warnSpy.mock.calls.filter((args) => String(args[0]).includes("[S12]"));
    expect(benchWarnings).toHaveLength(1);
    expect(String(benchWarnings[0]![0])).toContain("13");

    // 장면의 실험대 받침(InstancedMesh, BoxGeometry 1.15×0.85×0.85) 인스턴스 수는 12개다
    rafCallback?.(16);
    const renderedScene = rendererInstances[0]!.lastScene as THREE.Scene;
    const pedestalCounts: number[] = [];
    renderedScene.traverse((obj) => {
      if (
        obj instanceof THREE.InstancedMesh &&
        obj.geometry instanceof THREE.BoxGeometry &&
        obj.geometry.parameters.width === 1.15
      ) {
        pedestalCounts.push(obj.count);
      }
    });
    expect(pedestalCounts).toEqual([12]);
    handle.dispose();
    warnSpy.mockRestore();
  });

  it("초기 quality가 low이면 생성 직후부터 소품 인스턴스 밀도를 절반으로 줄인다 (M32)", () => {
    const canvas = document.createElement("canvas");
    Object.defineProperty(canvas, "clientWidth", { value: 800 });
    Object.defineProperty(canvas, "clientHeight", { value: 450 });

    let builtTheme!: BuiltThemeSkin;
    const handle = createLabScene(
      canvas,
      {
        theme: "locker_room",
        quality: "low",
        benches: [],
      },
      (theme) => {
        builtTheme = buildThemeSkin(theme);
        return builtTheme;
      },
    );

    for (const mesh of builtTheme.instancedMeshes) {
      const maxCount = mesh.userData.maxCount as number;
      expect(mesh.count).toBe(Math.max(1, Math.floor(maxCount * 0.5)));
    }
    handle.dispose();
  });
});
