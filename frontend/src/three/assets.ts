import type * as THREE from "three";

import type { LabThemeKey } from "./types";

/**
 * 에셋 규칙 (docs/handoff-checklist.md):
 * - 원본 .blend·.glb 원본 파일은 Git 저장소 밖에 보관한다.
 * - 배포 경로에는 Draco(메시) + KTX2(텍스처)로 압축된 웹용 glTF만 올린다.
 * - 현재는 Blender 모델 제작 전이므로 모든 url을 비워 두고 기본 도형 스킨을 사용한다.
 */
export const DRACO_DECODER_PATH = "/decoders/draco/";
export const KTX2_TRANSCODER_PATH = "/decoders/basis/";

export interface LabAssetEntry {
  url?: string;
}

export const LAB_ASSETS: Record<LabThemeKey, LabAssetEntry> = {
  engine_room: {},
  harbor_post_office: {},
  archive_stacks: {},
  locker_room: {},
};

/**
 * 연구동 테마에 연결된 glTF 모델이 있으면 Draco + KTX2 로더로 불러온다.
 * url이 비어 있으면 어떤 로더도 호출하지 않고 null을 반환하여 기본 도형 스킨을 유지한다.
 */
export async function loadLabModel(
  theme: LabThemeKey,
  renderer?: THREE.WebGLRenderer,
): Promise<THREE.Group | null> {
  const entry = LAB_ASSETS[theme];
  if (!entry?.url) {
    return null;
  }

  const [{ GLTFLoader }, { DRACOLoader }, { KTX2Loader }] = await Promise.all([
    import("three/examples/jsm/loaders/GLTFLoader.js"),
    import("three/examples/jsm/loaders/DRACOLoader.js"),
    import("three/examples/jsm/loaders/KTX2Loader.js"),
  ]);

  const loader = new GLTFLoader();
  const dracoLoader = new DRACOLoader();
  dracoLoader.setDecoderPath(DRACO_DECODER_PATH);
  loader.setDRACOLoader(dracoLoader);

  const ktx2Loader = new KTX2Loader();
  ktx2Loader.setTranscoderPath(KTX2_TRANSCODER_PATH);
  if (renderer) {
    ktx2Loader.detectSupport(renderer);
  }
  loader.setKTX2Loader(ktx2Loader);

  try {
    const gltf = await loader.loadAsync(entry.url);
    return gltf.scene;
  } finally {
    dracoLoader.dispose();
    ktx2Loader.dispose();
  }
}
