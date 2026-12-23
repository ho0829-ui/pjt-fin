import * as THREE from "three";

import { assertBakedTextures } from "./assets";
import { type CampusLife, createCampusLife } from "./campusLife";
import {
  CAMPUS_CAMERA,
  CAMPUS_CORE_ASPECT,
  CAMPUS_ZONE_SLOTS,
  campusCameraFov,
} from "./campusLayout";
import { type CampusMotion, createCampusMotion } from "./campusMotion";
import { disposeObject3D } from "./dispose";
import type { ActiveQualityTier } from "./types";

export interface CampusSceneOptions {
  quality: ActiveQualityTier;
  night: boolean;
  prefersReducedMotion: boolean;
  loadModel: (renderer: THREE.WebGLRenderer) => Promise<THREE.Group>;
  loadNightTextures: (renderer: THREE.WebGLRenderer) => Promise<Map<string, THREE.Texture>>;
  /** 첫 장면을 그린 뒤. 이때 배경 그림 위로 캔버스를 드러낸다. */
  onReady: () => void;
  onError: () => void;
  /** 마우스가 올라간 건물의 map_slot */
  onHover: (slot: string | null) => void;
  onSelect: (slot: string) => void;
  /** 계속 움직이는 장면에서만 부른다 (fps 측정용) */
  onFrame?: (nowMs: number) => void;
}

/** 발표 화면의 카메라. 목표까지 다가간 뒤에도 아주 천천히 돈다. */
export interface CampusShot {
  /** 다가갈 건물의 map_slot. null이면 캠퍼스 전체 */
  slot: string | null;
  /** 다가가는 데 걸리는 시간 */
  ms: number;
}

export interface CampusSceneHandle {
  setNight(night: boolean): void;
  setHighlight(slot: string | null): void;
  setQuality(quality: ActiveQualityTier): void;
  /** 건물 쪽으로 다가간다. 끝나면 resolve */
  flyTo(slot: string): Promise<void>;
  resetView(): void;
  /** null이면 지도 기본 시점으로 돌아간다. */
  setShot(shot: CampusShot | null): void;
  dispose(): void;
}

const HIGHLIGHT_GAIN = 1.35;
const FLY_MS = 750;
/** 발표 카메라가 좌우로 도는 폭(rad)과 빠르기(rad/s) */
const SHOT_YAW = 0.22;
const SHOT_YAW_SPEED = 0.16;
const UP = new THREE.Vector3(0, 1, 0);

interface Zone {
  object: THREE.Object3D;
  materials: THREE.MeshBasicMaterial[];
  center: THREE.Vector3;
  size: number;
}

function resolveDpr(quality: ActiveQualityTier): number {
  const limit = quality === "high" ? 2 : quality === "medium" ? 1.5 : 1;
  return Math.min(window.devicePixelRatio || 1, limit);
}

const easeInOut = (t: number) => t * t * (3 - 2 * t);

/** 만들어 둔 캠퍼스 모델을 고정 시점으로 그린다. 조명은 텍스처에 구워져 있다. */
export function createCampusScene(
  canvas: HTMLCanvasElement,
  options: CampusSceneOptions,
): CampusSceneHandle {
  // 배경은 투명하게 두고 화면(CSS)의 낮·밤 바탕색을 그대로 쓴다.
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  renderer.setPixelRatio(resolveDpr(options.quality));

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(
    campusCameraFov(CAMPUS_CORE_ASPECT),
    CAMPUS_CORE_ASPECT,
    5,
    900,
  );
  const homePosition = new THREE.Vector3(...CAMPUS_CAMERA.position);
  const homeTarget = new THREE.Vector3(...CAMPUS_CAMERA.target);
  const viewTarget = homeTarget.clone();
  camera.position.copy(homePosition);
  camera.lookAt(viewTarget);

  const zones = new Map<string, Zone>();
  let motion: CampusMotion | null = null;
  const bakedMaterials: THREE.MeshBasicMaterial[] = [];
  const dayMaps = new Map<string, THREE.Texture | null>();
  let nightMaps: Map<string, THREE.Texture> | null = null;
  let nightRequest: Promise<void> | null = null;

  let disposed = false;
  let ready = false;
  let night = options.night;
  let highlighted: string | null = null;
  let hovered: string | null = null;
  let needsRender = true;
  let fly: {
    start: number | null;
    from: THREE.Vector3;
    to: THREE.Vector3;
    lookFrom: THREE.Vector3;
    lookTo: THREE.Vector3;
    done: () => void;
  } | null = null;

  let shot:
    (CampusShot & { start: number | null; from: THREE.Vector3; lookFrom: THREE.Vector3 }) | null =
    null;

  // --- 자동차·사람·신호등 --- 모션 줄이기에서는 두지 않는다.
  const life: CampusLife | null = options.prefersReducedMotion ? null : createCampusLife();

  // --- 낮·밤, 강조 ---
  function applyTime(): void {
    const useNight = night && nightMaps !== null;
    for (const material of bakedMaterials) {
      const map = useNight ? nightMaps!.get(material.name) : dayMaps.get(material.name);
      if (map) material.map = map;
    }
    life?.setNight(useNight);
    needsRender = true;
  }

  function ensureNightMaps(): Promise<void> {
    nightRequest ??= options.loadNightTextures(renderer).then((textures) => {
      if (disposed) {
        for (const texture of textures.values()) texture.dispose();
        return;
      }
      for (const [name, texture] of textures) {
        // glTF가 정한 색 공간·UV 채널·감싸기를 그대로 따른다.
        const day = dayMaps.get(name);
        if (!day) continue;
        texture.colorSpace = day.colorSpace;
        texture.channel = day.channel;
        texture.wrapS = day.wrapS;
        texture.wrapT = day.wrapT;
        texture.needsUpdate = true;
      }
      nightMaps = textures;
    });
    return nightRequest;
  }

  function applyHighlight(): void {
    const active = highlighted ?? hovered;
    for (const [slot, zone] of zones) {
      const gain = slot === active ? HIGHLIGHT_GAIN : 1;
      for (const material of zone.materials) material.color.setScalar(gain);
    }
    needsRender = true;
  }

  function prepareModel(model: THREE.Group): void {
    model.updateMatrixWorld(true);
    for (const node of model.children) {
      const slot = CAMPUS_ZONE_SLOTS[node.name];
      const materials: THREE.MeshBasicMaterial[] = [];
      node.traverse((obj) => {
        const mesh = obj as THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>;
        if (!mesh.isMesh) return;
        // 건물마다 따로 밝힐 수 있게 재질만 나누고 텍스처는 함께 쓴다.
        if (slot) mesh.material = mesh.material.clone();
        const { material } = mesh;
        material.toneMapped = false;
        if (!dayMaps.has(material.name)) dayMaps.set(material.name, material.map);
        materials.push(material);
      });
      bakedMaterials.push(...materials);
      if (!slot) continue;
      const box = new THREE.Box3().setFromObject(node);
      zones.set(slot, {
        object: node,
        materials,
        center: box.getCenter(new THREE.Vector3()),
        size: box.getSize(new THREE.Vector3()).length(),
      });
    }
    scene.add(model);
    // 모션 줄이기에서도 처음 자세는 맞춘다. 시계는 지금 시각을 가리킨다.
    motion = createCampusMotion(model);
    motion.update(0);
    if (life) scene.add(life.group);
  }

  // --- 마우스 ---
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  let pendingHover: { x: number; y: number } | null = null;

  function pickSlot(clientX: number, clientY: number): string | null {
    const rect = canvas.getBoundingClientRect();
    if (!ready || rect.width <= 0 || rect.height <= 0) return null;
    pointer.set(
      ((clientX - rect.left) / rect.width) * 2 - 1,
      1 - ((clientY - rect.top) / rect.height) * 2,
    );
    camera.updateMatrixWorld();
    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObjects(
      [...zones.values()].map((zone) => zone.object),
      true,
    )[0];
    let object: THREE.Object3D | null = hit?.object ?? null;
    while (object && !CAMPUS_ZONE_SLOTS[object.name]) object = object.parent;
    return object ? CAMPUS_ZONE_SLOTS[object.name]! : null;
  }

  function setHovered(slot: string | null): void {
    if (slot === hovered) return;
    hovered = slot;
    canvas.style.cursor = slot ? "pointer" : "";
    applyHighlight();
    options.onHover(slot);
  }

  function handlePointerMove(ev: PointerEvent): void {
    if (ev.pointerType === "touch" || fly) return;
    // 판정은 프레임마다 한 번만 한다.
    pendingHover = { x: ev.clientX, y: ev.clientY };
  }

  function handlePointerLeave(): void {
    pendingHover = null;
    setHovered(null);
  }

  function handleClick(ev: MouseEvent): void {
    if (fly) return;
    const slot = pickSlot(ev.clientX, ev.clientY);
    if (slot) options.onSelect(slot);
  }

  function handleContextLost(ev: Event): void {
    ev.preventDefault();
    options.onError();
  }

  function handleResize(): void {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (width <= 0 || height <= 0) return;
    camera.aspect = width / height;
    camera.fov = campusCameraFov(camera.aspect);
    camera.updateProjectionMatrix();
    renderer.setSize(width, height, false);
    needsRender = true;
  }

  canvas.addEventListener("pointermove", handlePointerMove);
  canvas.addEventListener("pointerleave", handlePointerLeave);
  canvas.addEventListener("click", handleClick);
  canvas.addEventListener("webglcontextlost", handleContextLost);
  const resizeObserver =
    typeof ResizeObserver === "undefined" ? null : new ResizeObserver(handleResize);
  resizeObserver?.observe(canvas);
  handleResize();

  // --- 그리기 ---
  let rafId = 0;
  let motionStart: number | null = null;

  function updateFly(now: number): void {
    if (!fly) return;
    fly.start ??= now;
    const t = Math.min(1, (now - fly.start) / FLY_MS);
    camera.position.lerpVectors(fly.from, fly.to, easeInOut(t));
    viewTarget.lerpVectors(fly.lookFrom, fly.lookTo, easeInOut(t));
    camera.lookAt(viewTarget);
    needsRender = true;
    if (t >= 1) {
      const { done } = fly;
      fly = null;
      done();
    }
  }

  const homeOffset = homePosition.clone().sub(homeTarget);
  const shotOffset = new THREE.Vector3();
  const shotTarget = new THREE.Vector3();

  function updateShot(now: number): void {
    if (!shot) return;
    shot.start ??= now;
    const elapsed = now - shot.start;
    const zone = shot.slot ? zones.get(shot.slot) : undefined;
    shotOffset.copy(homeOffset);
    if (zone) shotOffset.setLength(zone.size * 1.35);
    else shotOffset.multiplyScalar(0.86);
    shotOffset.applyAxisAngle(UP, SHOT_YAW * Math.sin((elapsed / 1000) * SHOT_YAW_SPEED));
    shotTarget.copy(zone?.center ?? homeTarget);
    const t = easeInOut(Math.min(1, elapsed / shot.ms));
    viewTarget.lerpVectors(shot.lookFrom, shotTarget, t);
    camera.position.lerpVectors(shot.from, shotOffset.add(shotTarget), t);
    camera.lookAt(viewTarget);
    needsRender = true;
  }

  function tick(now: number): void {
    if (disposed) return;
    rafId = requestAnimationFrame(tick);
    if (!ready) return;
    if (pendingHover) {
      setHovered(pickSlot(pendingHover.x, pendingHover.y));
      pendingHover = null;
    }
    updateFly(now);
    updateShot(now);
    if (life) {
      life.update(now);
      motionStart ??= now;
      motion?.update((now - motionStart) / 1000);
    } else if (!needsRender) return;
    needsRender = false;
    renderer.render(scene, camera);
    if (life) options.onFrame?.(now);
  }
  rafId = requestAnimationFrame(tick);

  async function load(): Promise<void> {
    const model = await options.loadModel(renderer);
    if (disposed) {
      disposeObject3D(model);
      return;
    }
    try {
      assertBakedTextures(model);
    } catch (err) {
      disposeObject3D(model);
      throw err;
    }
    prepareModel(model);
    if (night) await ensureNightMaps();
    if (disposed) return;
    applyTime();
    applyHighlight();
    life?.update(performance.now());
    renderer.render(scene, camera);
    ready = true;
    options.onReady();
  }

  load().catch((err: unknown) => {
    if (disposed) return;
    if (import.meta.env?.DEV) console.warn("[S10] 3D 캠퍼스를 불러오지 못했습니다.", err);
    options.onError();
  });

  return {
    setNight(next) {
      night = next;
      if (!ready) return;
      if (!next || nightMaps) {
        applyTime();
        return;
      }
      ensureNightMaps()
        .then(() => {
          if (!disposed) applyTime();
        })
        .catch(() => {
          // 밤 텍스처만 못 받은 경우: 낮 모습을 유지하고 다음 전환 때 다시 받는다.
          nightRequest = null;
        });
    },
    setHighlight(slot) {
      if (highlighted === slot) return;
      highlighted = slot;
      applyHighlight();
    },
    setQuality(quality) {
      renderer.setPixelRatio(resolveDpr(quality));
      handleResize();
    },
    flyTo(slot) {
      const zone = zones.get(slot);
      if (!ready || !zone || options.prefersReducedMotion) return Promise.resolve();
      const back = homePosition.clone().sub(homeTarget).normalize();
      return new Promise<void>((done) => {
        fly = {
          start: null,
          from: camera.position.clone(),
          to: zone.center.clone().addScaledVector(back, zone.size * 1.5),
          lookFrom: viewTarget.clone(),
          lookTo: zone.center.clone(),
          done,
        };
      });
    },
    setShot(next) {
      if (!next || options.prefersReducedMotion) {
        if (shot) this.resetView();
        return;
      }
      fly = null;
      shot = { ...next, start: null, from: camera.position.clone(), lookFrom: viewTarget.clone() };
    },
    resetView() {
      fly = null;
      shot = null;
      camera.position.copy(homePosition);
      viewTarget.copy(homeTarget);
      camera.lookAt(viewTarget);
      needsRender = true;
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      cancelAnimationFrame(rafId);
      resizeObserver?.disconnect();
      canvas.removeEventListener("pointermove", handlePointerMove);
      canvas.removeEventListener("pointerleave", handlePointerLeave);
      canvas.removeEventListener("click", handleClick);
      canvas.removeEventListener("webglcontextlost", handleContextLost);
      disposeObject3D(scene);
      if (life) disposeObject3D(life.group);
      // 지금 화면에 쓰이지 않는 쪽(낮 또는 밤)의 텍스처도 해제한다.
      for (const texture of dayMaps.values()) texture?.dispose();
      for (const texture of nightMaps?.values() ?? []) texture.dispose();
      renderer.forceContextLoss();
      renderer.dispose();
    },
  };
}
