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

import { DRACO_DECODER_PATH, KTX2_TRANSCODER_PATH, LAB_ASSETS, loadLabModel } from "./assets";
import type { LabThemeKey } from "./types";

describe("three/assets glb 교체 자리", () => {
  it("모든 테마의 url이 비어 있고, loadLabModel은 로더를 호출하지 않고 null을 반환한다", async () => {
    expect(DRACO_DECODER_PATH).toBe("/decoders/draco/");
    expect(KTX2_TRANSCODER_PATH).toBe("/decoders/basis/");

    const themes: LabThemeKey[] = [
      "engine_room",
      "harbor_post_office",
      "archive_stacks",
      "locker_room",
    ];

    for (const theme of themes) {
      expect(LAB_ASSETS[theme].url).toBeUndefined();
      const result = await loadLabModel(theme);
      expect(result).toBeNull();
    }

    expect(gltfLoadSpy).not.toHaveBeenCalled();
    expect(dracoSpy).not.toHaveBeenCalled();
    expect(ktx2Spy).not.toHaveBeenCalled();
  });
});
