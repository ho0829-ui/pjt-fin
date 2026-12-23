import type * as THREE from "three";
import type { KTX2Loader } from "three/examples/jsm/loaders/KTX2Loader.js";

import type { LabThemeKey } from "./types";

/**
 * 에셋 규칙 (docs/handoff-checklist.md):
 * - 원본 .blend·.glb 원본 파일은 Git 저장소 밖에 보관한다.
 * - 배포 경로에는 Draco(메시) + KTX2(텍스처)로 압축된 웹용 glTF만 올린다.
 * - url이 비어 있는 테마는 아직 모델이 없으므로 기본 도형 스킨을 사용한다.
 * - 디코더는 외부 CDN 대신 `public/decoders/`에 둔다. `three` 버전을 올리면
 *   `three/examples/jsm/libs/{draco/gltf,basis}`에서 다시 복사한다.
 */
export const DRACO_DECODER_PATH = "/decoders/draco/";
export const KTX2_TRANSCODER_PATH = "/decoders/basis/";

export interface LabAssetEntry {
  url?: string;
  /** 단계별 그림자 그림. 배치는 roomShadows.ts에 있다. */
  shadowsUrl?: string;
}

export const LAB_ASSETS: Record<LabThemeKey, LabAssetEntry> = {
  engine_room: {
    url: "/models/os-lab-v2.glb",
    shadowsUrl: "/models/os-lab-v2-shadows.ktx2",
  },
  harbor_post_office: {
    url: "/models/network-lab-v2.glb",
    shadowsUrl: "/models/network-lab-v2-shadows.ktx2",
  },
  archive_stacks: {
    url: "/models/db-lab-v2.glb",
    shadowsUrl: "/models/db-lab-v2-shadows.ktx2",
  },
  locker_room: {
    url: "/models/ds-lab-v2.glb",
    shadowsUrl: "/models/ds-lab-v2-shadows.ktx2",
  },
};

export function hasLabModel(theme: string | null | undefined): theme is LabThemeKey {
  return Boolean(theme && Object.hasOwn(LAB_ASSETS, theme) && LAB_ASSETS[theme as LabThemeKey].url);
}

async function createKtx2Loader(renderer?: THREE.WebGLRenderer): Promise<KTX2Loader> {
  const { KTX2Loader } = await import("three/examples/jsm/loaders/KTX2Loader.js");
  const loader = new KTX2Loader();
  loader.setTranscoderPath(KTX2_TRANSCODER_PATH);
  if (renderer) loader.detectSupport(renderer);
  return loader;
}

/** Draco + KTX2로 압축한 glb를 불러온다. */
async function loadModel(url: string, renderer?: THREE.WebGLRenderer): Promise<THREE.Group> {
  const [{ GLTFLoader }, { DRACOLoader }, ktx2Loader] = await Promise.all([
    import("three/examples/jsm/loaders/GLTFLoader.js"),
    import("three/examples/jsm/loaders/DRACOLoader.js"),
    createKtx2Loader(renderer),
  ]);

  const loader = new GLTFLoader();
  const dracoLoader = new DRACOLoader();
  dracoLoader.setDecoderPath(DRACO_DECODER_PATH);
  loader.setDRACOLoader(dracoLoader);
  loader.setKTX2Loader(ktx2Loader);

  try {
    const gltf = await loader.loadAsync(url);
    return gltf.scene;
  } finally {
    dracoLoader.dispose();
    ktx2Loader.dispose();
  }
}

/**
 * 연구동 테마에 연결된 glTF 모델이 있으면 Draco + KTX2 로더로 불러온다.
 * url이 비어 있으면 어떤 로더도 호출하지 않고 null을 반환하여 기본 도형 스킨을 유지한다.
 */
export async function loadLabModel(
  theme: LabThemeKey,
  renderer?: THREE.WebGLRenderer,
): Promise<THREE.Group | null> {
  const { url, shadowsUrl } = LAB_ASSETS[theme] ?? {};
  if (!url) return null;
  const [model, shadows] = await Promise.all([
    loadModel(url, renderer),
    // 그림자를 못 받아도 방은 보여 준다.
    shadowsUrl ? loadShadowMap(shadowsUrl, renderer).catch(() => null) : null,
  ]);
  if (shadows) model.userData[ROOM_SHADOW_MAP] = shadows;
  return model;
}

/** 방 모델의 userData에서 단계별 그림자 그림을 찾는 이름 */
export const ROOM_SHADOW_MAP = "roomShadowMap";

async function loadShadowMap(url: string, renderer?: THREE.WebGLRenderer): Promise<THREE.Texture> {
  const loader = await createKtx2Loader(renderer);
  try {
    return await loader.loadAsync(url);
  } finally {
    loader.dispose();
  }
}

export const CAMPUS_MODEL_URL = "/models/campus-v3.glb";
/** 캠퍼스 모델의 재질 이름 `Bake_<아틀라스>`에 쓰이는 아틀라스 */
export const CAMPUS_ATLASES = [
  "ground",
  "trees",
  "hubs",
  "labs",
  "city",
  "park",
  "movers",
] as const;

/**
 * 텍스처를 구워 둔 재질(`Bake_*`)인데 텍스처가 비어 있으면 오류를 낸다.
 * 텍스처 디코더만 못 받으면 GLTFLoader가 `map` 없이 성공으로 끝나 화면이 하얗게 보이기 때문이다.
 * 연구동 모델의 `Flat*` 재질은 원래 텍스처가 없으므로 이름으로 구분한다.
 */
export function assertBakedTextures(model: THREE.Object3D): void {
  model.traverse((object) => {
    const { material } = object as THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>;
    for (const mat of Array.isArray(material) ? material : [material]) {
      if (mat?.name.startsWith("Bake_") && !mat.map) {
        throw new Error(`${mat.name} 재질의 텍스처를 불러오지 못했습니다.`);
      }
    }
  });
}

export function campusNightTextureUrl(atlas: string): string {
  return `/models/campus-v1-${atlas}-night.ktx2`;
}

export function loadCampusModel(renderer: THREE.WebGLRenderer): Promise<THREE.Group> {
  return loadModel(CAMPUS_MODEL_URL, renderer);
}

/** 재질 이름(`Bake_<아틀라스>`)별 밤 텍스처를 불러온다. */
export async function loadCampusNightTextures(
  renderer: THREE.WebGLRenderer,
): Promise<Map<string, THREE.Texture>> {
  const loader = await createKtx2Loader(renderer);
  try {
    const entries = await Promise.all(
      CAMPUS_ATLASES.map(
        async (atlas) =>
          [`Bake_${atlas}`, await loader.loadAsync(campusNightTextureUrl(atlas))] as const,
      ),
    );
    return new Map(entries);
  } finally {
    loader.dispose();
  }
}
