import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it, vi } from "vitest";

const gltfLoadSpy = vi.fn();
const dracoSpy = vi.fn();
const ktx2Spy = vi.fn();

vi.mock("three/examples/jsm/loaders/GLTFLoader.js", () => ({
  GLTFLoader: class {
    setDRACOLoader = vi.fn();
    setKTX2Loader = vi.fn();
    loadAsync = gltfLoadSpy;
  },
}));

vi.mock("three/examples/jsm/loaders/DRACOLoader.js", () => ({
  DRACOLoader: class {
    constructor() {
      dracoSpy();
    }
    setDecoderPath = vi.fn();
    dispose = vi.fn();
  },
}));

vi.mock("three/examples/jsm/loaders/KTX2Loader.js", () => ({
  KTX2Loader: class {
    constructor() {
      ktx2Spy();
    }
    setTranscoderPath = vi.fn();
    detectSupport = vi.fn();
    dispose = vi.fn();
  },
}));

import {
  DRACO_DECODER_PATH,
  hasLabModel,
  KTX2_TRANSCODER_PATH,
  LAB_ASSETS,
  loadLabModel,
} from "./assets";
import { isModelNode, MODEL_BENCH_NODES, MODEL_FLAGSHIP_NODE } from "./layout";
import { ROOM_STAGES } from "./roomStageData";
import type { LabThemeKey } from "./types";

describe("three/assets glb 교체 자리", () => {
  const themes = Object.keys(LAB_ASSETS) as LabThemeKey[];

  it("url이 비어 있는 테마는 로더를 호출하지 않고 null을 반환한다", async () => {
    const original = LAB_ASSETS.locker_room;
    LAB_ASSETS.locker_room = {};
    try {
      expect(hasLabModel("locker_room")).toBe(false);
      await expect(loadLabModel("locker_room")).resolves.toBeNull();
    } finally {
      LAB_ASSETS.locker_room = original;
    }
    expect(gltfLoadSpy).not.toHaveBeenCalled();
    expect(dracoSpy).not.toHaveBeenCalled();
    expect(ktx2Spy).not.toHaveBeenCalled();
  });

  it("연구동 4곳 모두 자기 모델 url로 로더를 호출한다", async () => {
    expect(themes).toHaveLength(4);
    expect(new Set(themes.map((theme) => LAB_ASSETS[theme].url)).size).toBe(4);
    for (const theme of themes) {
      const scene = { name: theme };
      gltfLoadSpy.mockResolvedValueOnce({ scene });
      expect(hasLabModel(theme)).toBe(true);
      await expect(loadLabModel(theme)).resolves.toBe(scene);
      expect(gltfLoadSpy).toHaveBeenLastCalledWith(LAB_ASSETS[theme].url);
    }
  });

  it("디코더 파일이 public에 있다", () => {
    expect(DRACO_DECODER_PATH).toBe("/decoders/draco/");
    expect(KTX2_TRANSCODER_PATH).toBe("/decoders/basis/");
    for (const path of [
      `${DRACO_DECODER_PATH}draco_wasm_wrapper.js`,
      `${DRACO_DECODER_PATH}draco_decoder.wasm`,
      `${KTX2_TRANSCODER_PATH}basis_transcoder.js`,
      `${KTX2_TRANSCODER_PATH}basis_transcoder.wasm`,
    ]) {
      expect(existsSync(resolve("public", `.${path}`)), path).toBe(true);
    }
  });

  it.each(themes)("%s 모델 파일에 실험을 맡는 물체가 역할마다 하나씩 있다", (theme) => {
    const glb = readFileSync(resolve("public", `.${LAB_ASSETS[theme].url}`));
    const json = JSON.parse(glb.toString("utf8", 20, 20 + glb.readUInt32LE(12))) as {
      nodes: { name: string }[];
    };
    for (const role of [MODEL_FLAGSHIP_NODE, ...MODEL_BENCH_NODES]) {
      const matches = json.nodes.filter((node) => isModelNode(node.name, role));
      expect(matches, role).toHaveLength(1);
    }
  });

  it.each(themes)("%s 모델에 단계별 물건과 그림자 그림이 있다", (theme) => {
    const { url, shadowsUrl } = LAB_ASSETS[theme];
    const glb = readFileSync(resolve("public", `.${url}`));
    const { nodes } = JSON.parse(glb.toString("utf8", 20, 20 + glb.readUInt32LE(12))) as {
      nodes: { name: string }[];
    };
    ROOM_STAGES[theme].forEach(({ props, nodes: named = [] }, stage) => {
      const pieces = nodes.filter(({ name }) => name.startsWith(`STAGE${stage + 1}_`));
      expect(pieces.length > 0, `${stage + 1}단계 물건`).toBe(Boolean(props));
      for (const role of named) {
        expect(
          nodes.some(({ name }) => isModelNode(name, role)),
          role,
        ).toBe(true);
      }
    });
    expect(existsSync(resolve("public", `.${shadowsUrl}`))).toBe(true);
  });

  it("알 수 없는 테마나 빈 테마에는 모델이 없다", () => {
    expect(hasLabModel(null)).toBe(false);
    expect(hasLabModel("toString")).toBe(false);
  });
});
