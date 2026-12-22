import { existsSync } from "node:fs";
import { resolve } from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const renderers: Array<{ render: ReturnType<typeof vi.fn>; dispose: ReturnType<typeof vi.fn> }> =
  [];

vi.mock("three", async (importOriginal) => {
  const actual = await importOriginal<typeof import("three")>();
  class MockWebGLRenderer {
    setPixelRatio = vi.fn();
    setSize = vi.fn();
    render = vi.fn();
    forceContextLoss = vi.fn();
    dispose = vi.fn();
    constructor() {
      renderers.push(this);
    }
  }
  return { ...actual, WebGLRenderer: MockWebGLRenderer };
});

import * as THREE from "three";

import { CAMPUS_ATLASES, CAMPUS_MODEL_URL, campusNightTextureUrl } from "./assets";
import { CAMPUS_CAMERA, CAMPUS_ZONE_SLOTS, campusCameraFov } from "./campusLayout";
import { type CampusSceneOptions, createCampusScene } from "./createCampusScene";

let frames: FrameRequestCallback[] = [];

function runFrame(now: number): void {
  const queued = frames;
  frames = [];
  queued.forEach((callback) => callback(now));
}

/** 건물 둘이 같은 재질을 나눠 쓰는 작은 모델 */
function makeModel() {
  const dayMap = new THREE.Texture();
  dayMap.colorSpace = THREE.SRGBColorSpace;
  const shared = new THREE.MeshBasicMaterial({ map: dayMap });
  shared.name = "Bake_labs";
  const model = new THREE.Group();
  ["ZONE_os-lab", "ZONE_db-lab"].forEach((name, index) => {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(30, 20, 30), shared);
    mesh.name = name;
    mesh.position.set(index === 0 ? 0 : -60, 10, 0);
    model.add(mesh);
  });
  return { model, dayMap };
}

function setup(overrides: Partial<CampusSceneOptions> = {}) {
  const canvas = document.createElement("canvas");
  Object.defineProperty(canvas, "clientWidth", { value: 1600 });
  Object.defineProperty(canvas, "clientHeight", { value: 900 });
  canvas.getBoundingClientRect = () => new DOMRect(0, 0, 1600, 900);
  const { model, dayMap } = makeModel();
  const nightMap = new THREE.Texture();
  const options: CampusSceneOptions = {
    quality: "high",
    night: false,
    prefersReducedMotion: false,
    loadModel: vi.fn(async () => model),
    loadNightTextures: vi.fn(async () => new Map([["Bake_labs", nightMap]])),
    onReady: vi.fn(),
    onError: vi.fn(),
    onHover: vi.fn(),
    onSelect: vi.fn(),
    onFrame: vi.fn(),
    ...overrides,
  };
  const handle = createCampusScene(canvas, options);
  const material = (name: string) =>
    (model.getObjectByName(name) as THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>)
      .material;
  return { canvas, handle, options, material, dayMap, nightMap };
}

const settle = () => new Promise((done) => setTimeout(done, 0));

beforeEach(() => {
  frames = [];
  renderers.length = 0;
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => frames.push(callback));
  vi.stubGlobal("cancelAnimationFrame", () => {
    frames = [];
  });
});

afterEach(() => vi.unstubAllGlobals());

describe("createCampusScene", () => {
  it("모델을 그린 뒤 준비를 알리고, 낮에는 밤 텍스처를 받지 않는다", async () => {
    const { handle, options } = setup();
    expect(options.onReady).not.toHaveBeenCalled();
    await settle();
    expect(options.onReady).toHaveBeenCalledOnce();
    expect(options.loadNightTextures).not.toHaveBeenCalled();
    handle.dispose();
  });

  it("건물을 누르거나 가리키면 그 건물의 슬롯을 알린다", async () => {
    const { canvas, handle, options, material } = setup();
    await settle();
    canvas.dispatchEvent(new MouseEvent("click", { clientX: 800, clientY: 440 }));
    expect(options.onSelect).toHaveBeenCalledExactlyOnceWith("lab-1");
    canvas.dispatchEvent(new MouseEvent("click", { clientX: 1590, clientY: 10 }));
    expect(options.onSelect).toHaveBeenCalledOnce();

    canvas.dispatchEvent(new MouseEvent("pointermove", { clientX: 800, clientY: 440 }));
    runFrame(16);
    expect(options.onHover).toHaveBeenLastCalledWith("lab-1");
    expect(material("ZONE_os-lab").color.r).toBeGreaterThan(1);
    expect(material("ZONE_db-lab").color.r).toBe(1);

    canvas.dispatchEvent(new MouseEvent("pointerleave"));
    expect(options.onHover).toHaveBeenLastCalledWith(null);
    expect(material("ZONE_os-lab").color.r).toBe(1);
    handle.dispose();
  });

  it("밤으로 바꾸면 텍스처를 한 번만 받아 바꾸고 낮으로 되돌릴 수 있다", async () => {
    const { handle, options, material, dayMap, nightMap } = setup();
    await settle();
    handle.setNight(true);
    await settle();
    expect(material("ZONE_os-lab").map).toBe(nightMap);
    expect(nightMap.colorSpace).toBe(THREE.SRGBColorSpace);
    handle.setNight(false);
    expect(material("ZONE_os-lab").map).toBe(dayMap);
    handle.setNight(true);
    expect(options.loadNightTextures).toHaveBeenCalledOnce();
    handle.dispose();
  });

  it("모션 줄이기에서는 변화가 없으면 다시 그리지 않고 이동도 건너뛴다", async () => {
    const { handle, options } = setup({ prefersReducedMotion: true });
    await settle();
    runFrame(16);
    const drawn = renderers[0]!.render.mock.calls.length;
    runFrame(32);
    runFrame(48);
    expect(renderers[0]!.render).toHaveBeenCalledTimes(drawn);
    expect(options.onFrame).not.toHaveBeenCalled();
    await expect(handle.flyTo("lab-1")).resolves.toBeUndefined();
    handle.dispose();
  });

  it("건물로 다가가는 이동은 프레임이 끝까지 가야 완료된다", async () => {
    const { handle } = setup();
    await settle();
    const done = vi.fn();
    void handle.flyTo("lab-1").then(done);
    runFrame(100);
    runFrame(300);
    await settle();
    expect(done).not.toHaveBeenCalled();
    runFrame(5000);
    await settle();
    expect(done).toHaveBeenCalledOnce();
    handle.dispose();
  });

  it("모델을 못 받으면 onError만 부르고, 화면을 떠난 뒤에는 아무것도 부르지 않는다", async () => {
    const failed = setup({ loadModel: () => Promise.reject(new Error("404")) });
    await settle();
    expect(failed.options.onError).toHaveBeenCalledOnce();
    expect(failed.options.onReady).not.toHaveBeenCalled();
    failed.handle.dispose();

    const left = setup();
    left.handle.dispose();
    await settle();
    expect(left.options.onReady).not.toHaveBeenCalled();
    expect(renderers[1]!.dispose).toHaveBeenCalledOnce();
  });
});

describe("campusLayout", () => {
  it("건물 12곳이 서로 다른 슬롯에 이어지고 모델 파일이 있다", () => {
    expect(new Set(Object.values(CAMPUS_ZONE_SLOTS)).size).toBe(12);
    for (const url of [CAMPUS_MODEL_URL, ...CAMPUS_ATLASES.map(campusNightTextureUrl)]) {
      expect(existsSync(resolve(process.cwd(), "public", url.slice(1))), url).toBe(true);
    }
  });

  it("화면 비율이 달라도 가로 시야는 같다", () => {
    for (const aspect of [16 / 9, 1]) {
      const half = Math.tan((campusCameraFov(aspect) * Math.PI) / 360) * aspect;
      expect(half).toBeCloseTo(CAMPUS_CAMERA.halfWidthTan, 6);
    }
  });
});
