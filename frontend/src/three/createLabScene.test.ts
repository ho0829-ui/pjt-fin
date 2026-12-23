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
  lastCamera: unknown;
}> = [];

vi.mock("three", async (importOriginal) => {
  const actual = await importOriginal<typeof import("three")>();
  class MockWebGLRenderer {
    shadowMap = { enabled: false, type: 0 };
    toneMapping = 0;
    toneMappingExposure = 1;
    info = { render: { calls: 12 }, memory: { geometries: 8, textures: 0 } };
    lastScene: unknown = null;
    lastCamera: unknown = null;
    setPixelRatio = vi.fn();
    setSize = vi.fn();
    render = vi.fn((scene: unknown, camera: unknown) => {
      this.lastScene = scene;
      this.lastCamera = camera;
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
import { CAMERA_RIG_FAR, CAMERA_RIG_NEAR } from "./layout";
import { createFpsMonitor } from "./quality";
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

  function makeBenches(count: number) {
    return Array.from({ length: count }, (_, idx) => ({
      slug: `exp-${idx + 1}`,
      title: `실험 ${idx + 1}`,
      type_key: "panel",
      is_flagship: idx === 0,
      status: "not_started" as const,
    }));
  }

  // 화면 주사율 hz의 실제 rAF 시각(브라우저처럼 0.1ms 단위로 양자화)을 seconds 동안 tick에 넣는다.
  // jitterMs를 주면 vsync 흔들림처럼 각 시각을 ±jitterMs 안에서 결정적으로 흔든다.
  function driveRaf(hz: number, seconds: number, startMs = 1000, jitterMs = 0): void {
    const total = Math.round(hz * seconds);
    let seed = 12345;
    const rand = () => {
      seed = (seed * 1103515245 + 12345) % 2147483648;
      return seed / 2147483648;
    };
    for (let i = 1; i <= total; i += 1) {
      const jitter = jitterMs > 0 ? (rand() * 2 - 1) * jitterMs : 0;
      const t = Math.round((startMs + (i * 1000) / hz + jitter) * 10) / 10;
      rafCallback?.(t);
    }
  }

  it.each([
    [60, 0],
    [60, 0.2],
    [120, 0],
    [144, 0],
  ])(
    "low 30fps 상한은 %iHz(흔들림 ±%fms) 실제 rAF 시각에서 29~31fps로 그리고, 실제 fps 모니터는 2D를 제안하지 않는다 (Must 1)",
    (hz, jitterMs) => {
      const canvas = document.createElement("canvas");
      Object.defineProperty(canvas, "clientWidth", { value: 960 });
      Object.defineProperty(canvas, "clientHeight", { value: 540 });

      const onSuggest2D = vi.fn();
      const onDowngrade = vi.fn();
      const monitor = createFpsMonitor({
        isMobile: false,
        initialQuality: "low",
        onDowngrade,
        onSuggest2D,
      });
      const frameTimes: number[] = [];
      const handle = createLabScene(canvas, {
        theme: "engine_room",
        quality: "low",
        benches: makeBenches(4),
        onFrame: (now) => {
          frameTimes.push(now);
          monitor.recordFrame(now);
        },
      });

      const seconds = 20;
      driveRaf(hz, seconds, 1000, jitterMs);
      const drawnFps = frameTimes.length / seconds;
      expect(drawnFps).toBeGreaterThanOrEqual(29);
      expect(drawnFps).toBeLessThanOrEqual(31);
      expect(onSuggest2D).not.toHaveBeenCalled();
      expect(onDowngrade).not.toHaveBeenCalled();
      handle.dispose();
    },
  );

  it("high에서는 rAF마다 그린다 (low 제한이 high에 새지 않는다)", () => {
    const canvas = document.createElement("canvas");
    const frames: number[] = [];
    const handle = createLabScene(canvas, {
      theme: "engine_room",
      quality: "high",
      benches: makeBenches(4),
      onFrame: (now) => frames.push(now),
    });
    driveRaf(60, 2);
    expect(frames).toHaveLength(120);
    handle.dispose();
  });

  it("카메라 거리·FOV는 실험대 수에 맞춘다: 8개 이하는 가깝게, 12개는 멀게 (n1)", () => {
    const fovs: Record<number, number> = {};
    const radii: Record<number, number> = {};
    for (const count of [3, 8, 12]) {
      const canvas = document.createElement("canvas");
      const handle = createLabScene(canvas, {
        theme: "engine_room",
        quality: "high",
        benches: makeBenches(count),
      });
      rafCallback?.(2000);
      const scene = rendererInstances.at(-1)!.lastScene as THREE.Scene;
      expect(scene).toBeInstanceOf(THREE.Scene);
      const camera = rendererInstances.at(-1)!.lastCamera as THREE.PerspectiveCamera;
      fovs[count] = camera.fov;
      radii[count] = Math.hypot(camera.position.x, camera.position.z);
      expect(camera.position.y).toBeCloseTo(count === 12 ? 6.2 : 5.2, 5);
      handle.dispose();
    }
    expect(fovs[3]).toBe(44);
    expect(fovs[8]).toBe(44);
    expect(fovs[12]).toBe(46);
    expect(radii[3]).toBeCloseTo(9.4, 5);
    expect(radii[8]).toBeCloseTo(9.4, 5);
    expect(radii[12]).toBeCloseTo(12.2, 5);
    expect(CAMERA_RIG_NEAR).toEqual({ radius: 9.4, height: 5.2, fov: 44 });
    expect(CAMERA_RIG_FAR).toEqual({ radius: 12.2, height: 6.2, fov: 46 });

    // setBenches로 개수가 바뀌면 FOV도 따라간다
    const canvas = document.createElement("canvas");
    const handle = createLabScene(canvas, {
      theme: "engine_room",
      quality: "high",
      benches: makeBenches(3),
    });
    handle.setBenches(makeBenches(12));
    rafCallback?.(3000);
    const camera = rendererInstances.at(-1)!.lastCamera as THREE.PerspectiveCamera;
    expect(camera.fov).toBe(46);
    expect(Math.hypot(camera.position.x, camera.position.z)).toBeCloseTo(12.2, 5);
    handle.dispose();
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

  describe("방 모델", () => {
    function makeModel(nodeName = "INT_OS_CpuConsole") {
      const texture = new THREE.Texture();
      const material = new THREE.MeshBasicMaterial({ map: texture });
      const flagship = new THREE.Group();
      flagship.name = nodeName;
      const mesh = new THREE.Mesh(new THREE.CylinderGeometry(2.4, 2.4, 1), material);
      mesh.position.set(-0.8, 0.5, -0.1);
      flagship.add(mesh);
      const model = new THREE.Group();
      model.add(flagship);
      for (const [i, x] of [-1, 2.4, 3.8].entries()) {
        const person = new THREE.Mesh(new THREE.BoxGeometry(0.5, 1.8, 0.5), material);
        person.name = `INT_OS_Researcher${i + 1}`;
        person.position.set(x, 0.9, 4);
        model.add(person);
      }
      return { model, material, texture };
    }

    /** 텍스처 디코더를 못 받으면 구운 재질의 `map`만 빈 채로 온다 */
    function makeUntexturedModel() {
      const { model, material } = makeModel();
      material.name = "Bake_props";
      material.map = null;
      return model;
    }

    function makeCanvas() {
      const canvas = document.createElement("canvas");
      Object.defineProperty(canvas, "clientWidth", { value: 960 });
      Object.defineProperty(canvas, "clientHeight", { value: 540 });
      canvas.getBoundingClientRect = () =>
        ({ left: 0, top: 0, width: 960, height: 540 }) as DOMRect;
      return canvas;
    }

    function pedestals(scene: THREE.Scene): THREE.InstancedMesh[] {
      const found: THREE.InstancedMesh[] = [];
      scene.traverse((obj) => {
        if (obj instanceof THREE.InstancedMesh && obj.userData.instanceSlugs) found.push(obj);
      });
      return found;
    }

    function click(canvas: HTMLCanvasElement, world: THREE.Vector3, camera: THREE.Camera) {
      const p = world.clone().project(camera);
      const init = { clientX: ((p.x + 1) / 2) * 960, clientY: ((1 - p.y) / 2) * 540 };
      canvas.dispatchEvent(new MouseEvent("pointerdown", init));
      canvas.dispatchEvent(new MouseEvent("pointerup", init));
    }

    it("받는 동안 그리지 않고, 받은 뒤 콘솔은 대표 실험·연구원은 나머지 실험으로 선택된다", async () => {
      const { model, material, texture } = makeModel();
      let resolveModel!: (m: THREE.Group) => void;
      const states: string[] = [];
      const onSelect = vi.fn();
      const onFrame = vi.fn();
      const canvas = makeCanvas();
      const handle = createLabScene(canvas, {
        theme: "engine_room",
        quality: "high",
        benches: makeBenches(3),
        loadModel: () => new Promise((resolve) => (resolveModel = resolve)),
        onModelState: (s) => states.push(s),
        onSelect,
        onFrame,
      });
      rafCallback?.(1000);
      expect(onFrame).not.toHaveBeenCalled();

      // 받는 동안 바뀐 목록도 모델 방에 반영된다
      handle.setBenches(makeBenches(6));
      resolveModel(model);
      await vi.waitFor(() => expect(states).toEqual(["loading", "ready"]));
      rafCallback?.(2000);
      expect(onFrame).toHaveBeenCalledTimes(1);
      expect(material.toneMapped).toBe(false);

      const scene = rendererInstances[0]!.lastScene as THREE.Scene;
      const camera = rendererInstances[0]!.lastCamera as THREE.PerspectiveCamera;
      camera.updateMatrixWorld();
      // 모델 방에는 받침 상자가 없다
      expect(pedestals(scene)).toHaveLength(0);

      click(canvas, new THREE.Vector3(-0.8, 1, -0.1), camera);
      expect(onSelect).toHaveBeenLastCalledWith("exp-1");
      click(canvas, new THREE.Vector3(2.4, 1, 4), camera);
      expect(onSelect).toHaveBeenLastCalledWith("exp-3");
      // 실험이 줄어 맡은 실험이 없는 연구원은 선택되지 않는다
      handle.setBenches(makeBenches(2));
      onSelect.mockClear();
      click(canvas, new THREE.Vector3(2.4, 1, 4), camera);
      expect(onSelect).not.toHaveBeenCalled();

      const textureDispose = vi.spyOn(texture, "dispose");
      handle.dispose();
      expect(textureDispose).toHaveBeenCalledTimes(1);
    });

    it("아직 방에 들어오지 않은 연구원의 빈자리는 눌러도 선택되지 않고, 방 안에는 완료 표시를 띄우지 않는다", async () => {
      const onSelect = vi.fn();
      const states: string[] = [];
      const canvas = makeCanvas();
      const benches = makeBenches(3).map((bench) => ({
        ...bench,
        status: bench.slug === "exp-3" ? ("completed" as const) : ("not_started" as const),
      }));
      const handle = createLabScene(canvas, {
        theme: "engine_room",
        quality: "high",
        benches,
        prefersReducedMotion: true,
        roomStages: { stages: [{ label: "연구원", nodes: ["Researcher2"] }], stage: 0 },
        loadModel: () => Promise.resolve(makeModel().model),
        onModelState: (s) => states.push(s),
        onSelect,
      });
      await vi.waitFor(() => expect(states).toContain("ready"));
      rafCallback?.(1000);
      const camera = rendererInstances[0]!.lastCamera as THREE.PerspectiveCamera;
      camera.updateMatrixWorld();

      const countInstances = () => {
        let count = 0;
        (rendererInstances[0]!.lastScene as THREE.Scene).traverse((obj) => {
          if (obj instanceof THREE.InstancedMesh) count += obj.count;
        });
        return count;
      };
      const withCompleted = countInstances();
      click(canvas, new THREE.Vector3(2.4, 1, 4), camera);
      expect(onSelect).not.toHaveBeenCalled();
      handle.setRoomStage(1);
      expect(countInstances()).toBe(withCompleted);
      handle.setBenches(makeBenches(3).map((b) => ({ ...b, status: "not_started" as const })));
      expect(countInstances()).toBe(withCompleted);
      click(canvas, new THREE.Vector3(2.4, 1, 4), camera);
      expect(onSelect).toHaveBeenLastCalledWith("exp-3");
      handle.dispose();
    });

    it("실험을 맡은 물체가 아직 없으면 가운데 콘솔이 대신하고, 물체를 미리 보여 주지 않는다", async () => {
      const states: string[] = [];
      const onSelect = vi.fn();
      const canvas = makeCanvas();
      const { model } = makeModel();
      const handle = createLabScene(canvas, {
        theme: "engine_room",
        quality: "high",
        benches: makeBenches(3),
        prefersReducedMotion: true,
        focusSlug: "exp-3",
        spots: [{ id: "start", benchSlug: "exp-3" }],
        roomStages: { stages: [{ label: "연구원", nodes: ["Researcher2"] }], stage: 0 },
        loadModel: () => Promise.resolve(model),
        onModelState: (s) => states.push(s),
        onSelect,
      });
      await vi.waitFor(() => expect(states).toContain("ready"));
      rafCallback?.(1000);
      const person = model.getObjectByName("INT_OS_Researcher2")!;
      expect(person.visible).toBe(false);
      const camera = rendererInstances[0]!.lastCamera as THREE.PerspectiveCamera;
      camera.updateMatrixWorld();
      click(canvas, new THREE.Vector3(-0.8, 1, -0.1), camera);
      expect(onSelect).toHaveBeenLastCalledWith("start");

      // 끝내면 들어오고, 다가갔던 카메라는 방 전체가 보이게 물러난다
      const focusedFov = camera.fov;
      handle.setRoomStage(1);
      rafCallback?.(2000);
      expect(person.visible).toBe(true);
      expect(camera.fov).toBeGreaterThan(focusedFov);
      handle.dispose();
    });

    it.each([
      ["불러오기 실패", () => Promise.reject(new Error("404"))],
      ["콘솔 노드 없음", () => Promise.resolve(makeModel("Other").model)],
      ["모델 없음", () => Promise.resolve(null)],
      ["텍스처 없음", () => Promise.resolve(makeUntexturedModel())],
    ])("%s이면 기본 도형 연구실로 그린다", async (_name, loadModel) => {
      vi.spyOn(console, "warn").mockImplementation(() => {});
      const states: string[] = [];
      const handle = createLabScene(makeCanvas(), {
        theme: "engine_room",
        quality: "high",
        benches: makeBenches(6),
        loadModel,
        onModelState: (s) => states.push(s),
      });
      await vi.waitFor(() => expect(states).toEqual(["loading", "fallback"]));
      rafCallback?.(1000);
      const renderer = rendererInstances[0]!;
      expect(pedestals(renderer.lastScene as THREE.Scene)[0]!.count).toBe(6);
      expect((renderer.lastCamera as THREE.PerspectiveCamera).fov).toBe(44);
      handle.dispose();
    });

    it("spots를 정하면 그 물체만 누를 수 있고, 이름표 자리를 화면 좌표로 알린다", async () => {
      const { model } = makeModel();
      const robot = model.children.find((child) => child.name.endsWith("Researcher2"))!;
      robot.name = "INT_OS_AiNpc";
      const onSelect = vi.fn();
      const onSpotsMove = vi.fn();
      const states: string[] = [];
      const canvas = makeCanvas();
      const handle = createLabScene(canvas, {
        theme: "engine_room",
        quality: "high",
        benches: makeBenches(3),
        prefersReducedMotion: true,
        loadModel: () => Promise.resolve(model),
        onModelState: (s) => states.push(s),
        spots: [
          { id: "start", benchSlug: "exp-1" },
          { id: "ask", node: "AiNpc" },
        ],
        onSelect,
        onSpotsMove,
      });
      await vi.waitFor(() => expect(states).toEqual(["loading", "ready"]));
      rafCallback?.(1000);
      const ids = () => onSpotsMove.mock.lastCall![0].map(({ id }: { id: string }) => id);
      expect(ids()).toEqual(["start", "ask"]);
      // 움직이지 않으면 다시 알리지 않는다
      rafCallback?.(2000);
      expect(onSpotsMove).toHaveBeenCalledTimes(1);

      const camera = rendererInstances[0]!.lastCamera as THREE.PerspectiveCamera;
      camera.updateMatrixWorld();
      click(canvas, new THREE.Vector3(-0.8, 1, -0.1), camera);
      expect(onSelect).toHaveBeenLastCalledWith("start");
      click(canvas, new THREE.Vector3(2.4, 1, 4), camera);
      expect(onSelect).toHaveBeenLastCalledWith("ask");
      // 다른 실험을 맡은 연구원은 눌리지 않는다
      onSelect.mockClear();
      click(canvas, new THREE.Vector3(-1, 1, 4), camera);
      expect(onSelect).not.toHaveBeenCalled();

      handle.setSpots([{ id: "ask", node: "AiNpc" }]);
      rafCallback?.(3000);
      expect(ids()).toEqual(["ask"]);
      click(canvas, new THREE.Vector3(-0.8, 1, -0.1), camera);
      expect(onSelect).not.toHaveBeenCalled();
      handle.dispose();
    });

    it("원래 텍스처가 없는 단색 재질은 정상 모델로 본다", async () => {
      const { model } = makeModel();
      const flat = new THREE.MeshBasicMaterial();
      flat.name = "FlatColor";
      model.add(new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), flat));
      const states: string[] = [];
      const handle = createLabScene(makeCanvas(), {
        theme: "engine_room",
        quality: "high",
        benches: makeBenches(2),
        loadModel: () => Promise.resolve(model),
        onModelState: (s) => states.push(s),
      });
      await vi.waitFor(() => expect(states).toEqual(["loading", "ready"]));
      handle.dispose();
    });

    it("받는 중에 화면을 떠나면 늦게 온 모델을 해제하고 알리지 않는다", async () => {
      const { model, texture } = makeModel();
      const textureDispose = vi.spyOn(texture, "dispose");
      let resolveModel!: (m: THREE.Group) => void;
      const states: string[] = [];
      const handle = createLabScene(makeCanvas(), {
        theme: "engine_room",
        quality: "high",
        benches: makeBenches(2),
        loadModel: () => new Promise((resolve) => (resolveModel = resolve)),
        onModelState: (s) => states.push(s),
      });
      handle.dispose();
      resolveModel(model);
      await vi.waitFor(() => expect(textureDispose).toHaveBeenCalledTimes(1));
      expect(states).toEqual(["loading"]);
    });
  });
});
