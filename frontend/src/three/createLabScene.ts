import * as THREE from "three";

import { assertBakedTextures, ROOM_SHADOW_MAP } from "./assets";
import { disposeObject3D } from "./dispose";
import {
  assignModelNodes,
  cameraRigForBenchCount,
  isModelNode,
  layoutBenches,
  MAX_BENCH_SLOTS,
  MODEL_BENCH_NODES,
  MODEL_CAMERA,
  MODEL_FLAGSHIP_NODE,
  MODEL_FOCUS,
  modelCameraFov,
  type CameraRig,
} from "./layout";
import { LOW_QUALITY_FPS_CAP } from "./quality";
import { applyRoomShadows } from "./roomShadows";
import { createRoomStages, type RoomStages } from "./roomStages";
import { buildThemeSkin } from "./themes";
import { readCssTokenColor } from "./tokens";
import type {
  ActiveQualityTier,
  BenchPlacement,
  LabBenchInput,
  LabSceneHandle,
  LabSceneOptions,
  LabSceneSpot,
  LabSceneSpotPosition,
  LabSceneStats,
} from "./types";

export interface ThemeBuildOutput {
  group: THREE.Group;
  accentColor: THREE.Color;
  warmLightColor: THREE.Color;
  wallColor: THREE.Color;
  floorColor: THREE.Color;
  setPropDensity(ratio: number): void;
}

export type ThemeBuilderFn = (theme: string | null | undefined) => ThemeBuildOutput;

const YAW_LIMIT = 0.52;
const DRAG_SENSITIVITY = 0.0055;
const CLICK_DRAG_THRESHOLD_PX = 6;
const LOW_FPS_INTERVAL_MS = 1000 / LOW_QUALITY_FPS_CAP;
/** rAF 시각 양자화·vsync 흔들림 때문에 간격이 조금 모자라도 그리도록 두는 허용 오차. */
const LOW_FPS_TOLERANCE_MS = 1;
const LOOK_AT_Y = 0.75;
const LOOK_AT_Z = -0.9;
const RING_INNER_RADIUS = 0.76;
/** 방 모델 바닥 한 변의 절반(m). */
const ROOM_HALF = 5.7;

/** 실험을 맡는 모델 물체. center·top은 진행 표시, floor·radius는 바닥 강조 링 위치. */
interface ModelSlot {
  object: THREE.Object3D;
  center: THREE.Vector3;
  top: number;
  floor: { x: number; z: number };
  radius: number;
  markScale: number;
}

/** 완료 체크 모양: 기울어진 막대 두 개(기준점은 짧은 막대 높이). */
const CHECK_BARS = [
  { x: -0.07, y: 0, angle: -0.78, length: 0.18 },
  { x: 0.06, y: 0.05, angle: 0.72, length: 0.32 },
].map(({ x, y, angle, length }) =>
  new THREE.Matrix4()
    .makeTranslation(x, y, 0)
    .multiply(new THREE.Matrix4().makeRotationZ(angle))
    .multiply(new THREE.Matrix4().makeScale(length, 0.055, 0.055)),
);

function resolveDpr(quality: ActiveQualityTier): number {
  const dpr = typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1;
  if (quality === "high") return Math.min(dpr, 2);
  if (quality === "medium") return Math.min(dpr, 1.5);
  return 1;
}

export function createLabScene(
  canvas: HTMLCanvasElement,
  options: LabSceneOptions,
  themeBuilder: ThemeBuilderFn = buildThemeSkin,
): LabSceneHandle {
  let quality: ActiveQualityTier = options.quality;
  const reducedMotion = Boolean(options.prefersReducedMotion);

  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: quality === "high",
    alpha: false,
    powerPreference: quality === "low" ? "low-power" : "high-performance",
  });
  renderer.setPixelRatio(resolveDpr(quality));
  renderer.shadowMap.enabled = quality === "high";
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.1;

  const scene = new THREE.Scene();
  const themeOutput = themeBuilder(options.theme);
  scene.background = themeOutput.floorColor.clone().multiplyScalar(0.65);
  scene.fog = new THREE.Fog(scene.background, 16, 30);

  // 방 모델: 받는 동안에는 그리지 않고, 실패하면 아래의 기본 도형 연구실을 그대로 쓴다.
  let disposed = false;
  let modelLoading = Boolean(options.loadModel);
  let modelSlots: Map<string, ModelSlot> | null = null;
  let roomStages: RoomStages | null = null;
  let roomShadowMap: THREE.Texture | null = null;
  let wantedStage = options.roomStages?.stage ?? 0;

  const width = canvas.clientWidth || canvas.width || 960;
  const height = canvas.clientHeight || canvas.height || 540;
  renderer.setSize(width, height, false);

  let cameraRig: CameraRig = cameraRigForBenchCount(
    Math.min(options.benches.length, MAX_BENCH_SLOTS),
  );
  const camera = new THREE.PerspectiveCamera(cameraRig.fov, width / Math.max(height, 1), 0.1, 60);

  // 따뜻한 실내 조명 (07 §2)
  const hemiLight = new THREE.HemisphereLight(
    themeOutput.warmLightColor,
    themeOutput.floorColor,
    1.15,
  );
  scene.add(hemiLight);

  const keyLight = new THREE.DirectionalLight(themeOutput.warmLightColor, 1.35);
  keyLight.position.set(4.5, 9.5, 5.5);
  keyLight.castShadow = quality === "high";
  keyLight.shadow.mapSize.set(1024, 1024);
  keyLight.shadow.camera.near = 1;
  keyLight.shadow.camera.far = 26;
  keyLight.shadow.camera.left = -9;
  keyLight.shadow.camera.right = 9;
  keyLight.shadow.camera.top = 9;
  keyLight.shadow.camera.bottom = -9;
  scene.add(keyLight);

  const accentLight = new THREE.PointLight(themeOutput.accentColor, 2.2, 18, 1.6);
  accentLight.position.set(0, 4.4, -1.2);
  scene.add(accentLight);

  // 연구실 템플릿: 바닥 + 벽 3면 + 상단 강조 띠
  const roomGroup = new THREE.Group();
  const floorMat = new THREE.MeshStandardMaterial({
    color: themeOutput.floorColor,
    roughness: 0.85,
    metalness: 0.12,
  });
  const wallMat = new THREE.MeshStandardMaterial({
    color: themeOutput.wallColor,
    roughness: 0.78,
    metalness: 0.1,
  });
  const trimMat = new THREE.MeshStandardMaterial({
    color: themeOutput.accentColor,
    emissive: themeOutput.accentColor,
    emissiveIntensity: 0.55,
    roughness: 0.4,
    metalness: 0.3,
  });

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(20, 16), floorMat);
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(0, 0, -0.5);
  floor.receiveShadow = true;
  roomGroup.add(floor);

  const backWall = new THREE.Mesh(new THREE.PlaneGeometry(20, 7), wallMat);
  backWall.position.set(0, 3.5, -7.2);
  backWall.receiveShadow = true;
  roomGroup.add(backWall);

  const leftWall = new THREE.Mesh(new THREE.PlaneGeometry(16, 7), wallMat);
  leftWall.rotation.y = Math.PI / 2;
  leftWall.position.set(-10, 3.5, -0.5);
  leftWall.receiveShadow = true;
  roomGroup.add(leftWall);

  const rightWall = new THREE.Mesh(new THREE.PlaneGeometry(16, 7), wallMat);
  rightWall.rotation.y = -Math.PI / 2;
  rightWall.position.set(10, 3.5, -0.5);
  rightWall.receiveShadow = true;
  roomGroup.add(rightWall);

  const backTrim = new THREE.Mesh(new THREE.BoxGeometry(18.6, 0.12, 0.12), trimMat);
  backTrim.position.set(0, 6.2, -7.1);
  roomGroup.add(backTrim);

  scene.add(roomGroup);

  // 테마 소품 추가
  themeOutput.setPropDensity(quality === "low" ? 0.5 : 1);
  scene.add(themeOutput.group);

  // 실험대 그룹
  const benchGroup = new THREE.Group();
  scene.add(benchGroup);

  // 선택 / 호버 강조 링 (1개 재사용)
  const inkStrongColor = readCssTokenColor("--color-ink-strong", "light");
  const liveColor = readCssTokenColor("--color-live", "light");
  const deviceColor = readCssTokenColor("--color-device", "dark");
  const lineColor = readCssTokenColor("--color-line", "dark");

  const selectionRingGeo = new THREE.RingGeometry(RING_INNER_RADIUS, 0.94, 48);
  selectionRingGeo.rotateX(-Math.PI / 2);
  const selectionRingMat = new THREE.MeshStandardMaterial({
    color: inkStrongColor,
    emissive: themeOutput.accentColor,
    emissiveIntensity: 0.95,
    roughness: 0.3,
    metalness: 0.2,
    side: THREE.DoubleSide,
  });
  const selectionRing = new THREE.Mesh(selectionRingGeo, selectionRingMat);
  selectionRing.visible = false;
  scene.add(selectionRing);

  // 0이면 방 전체, 1이면 focusSlug 실험대로 다가간 구도
  let focusAmount = 0;
  const focusPoint = new THREE.Vector3();
  let hasFocus = false;

  function modelFov(): number {
    return (
      modelCameraFov(camera.aspect) * THREE.MathUtils.lerp(1, MODEL_FOCUS.fovScale, focusAmount)
    );
  }

  function updateCameraFov(): void {
    const fov = modelSlots ? modelFov() : cameraRig.fov;
    if (fov === camera.fov) return;
    camera.fov = fov;
    camera.updateProjectionMatrix();
  }

  let latestBenches: LabBenchInput[] = options.benches;
  let activeBenches: LabBenchInput[] = [];
  let activePlacements: BenchPlacement[] = [];
  let raycastTargets: THREE.Object3D[] = [];
  let highlightedSlug: string | null = options.highlightedSlug ?? null;
  let hoveredSlug: string | null = null;
  let spots: LabSceneSpot[] | undefined = options.spots;
  let assignedSlots = new Map<string, ModelSlot>();
  /** 누를 수 있는 물체의 이름표 자리와 바닥 강조 링 */
  let spotAnchors: {
    id: string;
    top: THREE.Vector3;
    floor: { x: number; z: number };
    scale: number;
  }[] = [];

  /** 누를 수 있는 물체만 남긴다. 방 모델이 없으면 실험대만 누를 수 있다. */
  function applySpots(): void {
    spotAnchors = [];
    if (!spots) return;
    if (modelSlots) {
      for (const slot of modelSlots.values()) delete slot.object.userData.benchSlug;
      raycastTargets = [];
    }
    for (const spot of spots) {
      const slot = spot.node ? modelSlots?.get(spot.node) : assignedSlots.get(spot.benchSlug ?? "");
      if (slot) {
        slot.object.userData.benchSlug = spot.id;
        raycastTargets.push(slot.object);
        spotAnchors.push({
          id: spot.id,
          top: new THREE.Vector3(slot.center.x, slot.top + 0.25, slot.center.z),
          floor: slot.floor,
          scale: slot.radius / RING_INNER_RADIUS,
        });
        continue;
      }
      const placement = activePlacements[activeBenches.findIndex((b) => b.slug === spot.benchSlug)];
      if (!modelSlots && placement) {
        spotAnchors.push({
          id: spot.id,
          top: new THREE.Vector3(placement.x, 1.6 * placement.scale, placement.z),
          floor: placement,
          scale: placement.scale,
        });
      }
    }
  }

  function updateHighlightRing(): void {
    const targetSlug = highlightedSlug ?? hoveredSlug;
    if (!targetSlug) {
      selectionRing.visible = false;
      return;
    }
    if (spots) {
      const anchor = spotAnchors.find(({ id }) => id === targetSlug);
      selectionRing.visible = Boolean(anchor);
      if (!anchor) return;
      selectionRing.position.set(anchor.floor.x, 0.03, anchor.floor.z);
      selectionRing.scale.setScalar(anchor.scale * 1.08);
      selectionRingMat.emissiveIntensity = 1.15;
      return;
    }
    const idx = activeBenches.findIndex((b) => b.slug === targetSlug);
    const placement = idx >= 0 ? activePlacements[idx] : undefined;
    // 아직 들어오지 않은 물체의 빈자리에는 링을 두르지 않는다.
    if (!placement || assignedSlots.get(targetSlug)?.object.visible === false) {
      selectionRing.visible = false;
      return;
    }
    selectionRing.visible = true;
    selectionRing.position.set(placement.x, 0.03, placement.z);
    selectionRing.scale.setScalar(placement.scale * (highlightedSlug ? 1.08 : 1.0));
    selectionRingMat.emissiveIntensity = highlightedSlug ? 1.15 : 0.65;
  }

  // 13개 이상일 때 개발 모드 경고는 장면당 1회만 남긴다 (setBenches가 진행 상태마다 다시 불린다).
  let benchOverflowWarned = false;

  function rebuildBenches(nextBenches: LabBenchInput[]): void {
    latestBenches = nextBenches;
    // 기존 실험대 지오메트리·머티리얼 해제
    disposeObject3D(benchGroup);
    benchGroup.clear();
    raycastTargets = [];

    if (nextBenches.length > MAX_BENCH_SLOTS && !benchOverflowWarned) {
      benchOverflowWarned = true;
      if (import.meta.env?.DEV) {
        console.warn(
          `[S12] 실험대 수(${nextBenches.length})가 최대 슬롯(${MAX_BENCH_SLOTS})을 넘어 앞 ${MAX_BENCH_SLOTS}개만 배치합니다. 나머지는 목록에서 고를 수 있습니다.`,
        );
      }
    }
    // 모델 방에서는 받침 상자를 만들지 않고 모델 물체가 실험을 맡는다.
    const assigned = modelSlots
      ? assignModelNodes(nextBenches).flatMap(({ bench, node }) => {
          const slot = modelSlots?.get(node);
          return slot ? [{ bench, slot }] : [];
        })
      : null;
    const clamped = assigned
      ? assigned.map(({ bench }) => bench)
      : nextBenches.slice(0, MAX_BENCH_SLOTS);
    activeBenches = clamped;
    const flagshipIdx = clamped.findIndex((b) => Boolean(b.is_flagship));
    const placements: BenchPlacement[] = assigned
      ? assigned.map(({ bench, slot }, index) => ({
          index,
          ...slot.floor,
          rotationY: MODEL_CAMERA.azimuth,
          scale: slot.radius / RING_INNER_RADIUS,
          isFlagship: Boolean(bench.is_flagship),
        }))
      : layoutBenches(clamped.length, flagshipIdx);
    activePlacements = placements;

    // 실험대 수에 맞춰 카메라 거리·FOV를 정한다(위치는 다음 프레임의 applyCameraTransform에서 반영).
    cameraRig = cameraRigForBenchCount(clamped.length);
    updateCameraFov();

    for (const slot of modelSlots?.values() ?? []) delete slot.object.userData.benchSlug;
    for (const { bench, slot } of assigned ?? []) {
      slot.object.userData.benchSlug = bench.slug;
      raycastTargets.push(slot.object);
    }
    assignedSlots = new Map((assigned ?? []).map(({ bench, slot }) => [bench.slug, slot]));

    if (clamped.length === 0) {
      applySpots();
      updateHighlightRing();
      return;
    }

    const dummy = new THREE.Object3D();
    const whiteColor = new THREE.Color().setScalar(1);

    // 1. 실험대 받침 InstancedMesh (모든 실험대 1 draw call)
    const pedestalGeo = new THREE.BoxGeometry(1.15, 0.85, 0.85);
    const pedestalMat = new THREE.MeshStandardMaterial({
      color: whiteColor,
      roughness: 0.6,
      metalness: 0.25,
    });
    const pedestalMesh = new THREE.InstancedMesh(
      pedestalGeo,
      pedestalMat,
      assigned ? 0 : clamped.length,
    );
    pedestalMesh.castShadow = quality === "high";
    pedestalMesh.receiveShadow = true;
    const pedestalSlugs: string[] = [];

    const normalBaseColor = deviceColor.clone().lerp(lineColor, 0.5);
    const flagshipBaseColor = deviceColor.clone().lerp(themeOutput.accentColor, 0.3);

    // 대표 실험대 발광 테두리용
    let flagshipPlacement: BenchPlacement | null = null;

    // 타입별 인스턴스 행렬 목록 수집
    const cpuMatrices: THREE.Matrix4[] = [];
    const urlMatrices: THREE.Matrix4[] = [];
    const dbMatrices: THREE.Matrix4[] = [];
    const hashMatrices: THREE.Matrix4[] = [];
    const panelMatrices: THREE.Matrix4[] = [];
    const defaultMatrices: THREE.Matrix4[] = [];

    // 진행 표시별 인스턴스 행렬 목록 수집
    const completedMatrices: THREE.Matrix4[] = [];
    const inProgressMatrices: THREE.Matrix4[] = [];
    const notStartedMatrices: THREE.Matrix4[] = [];

    const benchMatrix = new THREE.Matrix4();
    const localMatrix = new THREE.Matrix4();

    for (let i = 0; i < clamped.length; i += 1) {
      const bench = clamped[i]!;
      const p = placements[i]!;

      const slot = assigned?.[i]?.slot;
      if (slot) {
        // 아직 방에 들어오지 않은 물체는 표시만 허공에 뜨지 않게 건너뛴다.
        if (!slot.object.visible) continue;
        // 진행 표시만 물체 위에 띄우고, 시작 전은 꺼진 상태(표시 없음)로 둔다.
        const { center, top, markScale } = slot;
        const mark = new THREE.Matrix4()
          .makeTranslation(center.x, top + 0.14 * markScale, center.z)
          .multiply(new THREE.Matrix4().makeRotationY(p.rotationY))
          .multiply(new THREE.Matrix4().makeScale(markScale, markScale, markScale));
        if (bench.status === "completed") {
          for (const bar of CHECK_BARS) completedMatrices.push(mark.clone().multiply(bar));
        } else if (bench.status === "in_progress") {
          // 머리에 얹힌 것처럼 보이지 않게 작게 줄여 더 띄운다.
          localMatrix.makeScale(0.7, 0.7, 0.7).setPosition(0, 0.16, 0);
          inProgressMatrices.push(mark.multiply(localMatrix));
        }
        continue;
      }

      dummy.position.set(p.x, 0.425 * p.scale, p.z);
      dummy.rotation.set(0, p.rotationY, 0);
      dummy.scale.setScalar(p.scale);
      dummy.updateMatrix();
      pedestalMesh.setMatrixAt(pedestalSlugs.length, dummy.matrix);
      pedestalMesh.setColorAt(
        pedestalSlugs.length,
        p.isFlagship ? flagshipBaseColor : normalBaseColor,
      );
      pedestalSlugs.push(bench.slug);

      if (p.isFlagship) {
        flagshipPlacement = p;
      }

      // 실험대 상단 기준 좌표계
      dummy.position.set(p.x, 0.85 * p.scale, p.z);
      dummy.rotation.set(0, p.rotationY, 0);
      dummy.scale.setScalar(p.scale);
      dummy.updateMatrix();
      benchMatrix.copy(dummy.matrix);

      // 타입별 기본 도형 소품 배치
      if (bench.type_key === "cpu_scheduler") {
        for (const offsetX of [-0.28, 0, 0.28]) {
          localMatrix.makeTranslation(offsetX, 0.14, 0);
          cpuMatrices.push(benchMatrix.clone().multiply(localMatrix));
        }
      } else if (bench.type_key === "url_journey") {
        localMatrix.makeTranslation(0, 0.24, 0);
        urlMatrices.push(benchMatrix.clone().multiply(localMatrix));
      } else if (bench.type_key === "db_index") {
        for (const offsetY of [0.06, 0.18, 0.3]) {
          localMatrix.makeTranslation(0, offsetY, 0);
          dbMatrices.push(benchMatrix.clone().multiply(localMatrix));
        }
      } else if (bench.type_key === "hash_table") {
        for (const ox of [-0.15, 0.15]) {
          for (const oz of [-0.12, 0.12]) {
            localMatrix.makeTranslation(ox, 0.13, oz);
            hashMatrices.push(benchMatrix.clone().multiply(localMatrix));
          }
        }
      } else if (bench.type_key === "panel") {
        const tilt = new THREE.Matrix4().makeRotationX(-0.22);
        localMatrix.makeTranslation(0, 0.26, -0.05).multiply(tilt);
        panelMatrices.push(benchMatrix.clone().multiply(localMatrix));
      } else {
        localMatrix.makeTranslation(0, 0.2, 0);
        defaultMatrices.push(benchMatrix.clone().multiply(localMatrix));
      }

      // 진행 상태 표시 (색 + 모양 차별화)
      if (bench.status === "completed") {
        localMatrix.makeTranslation(0, 0.64, 0.22);
        for (const bar of CHECK_BARS) {
          completedMatrices.push(benchMatrix.clone().multiply(localMatrix).multiply(bar));
        }
      } else if (bench.status === "in_progress") {
        localMatrix.makeTranslation(0.38, 0.12, 0.26);
        inProgressMatrices.push(benchMatrix.clone().multiply(localMatrix));
      } else {
        localMatrix.makeTranslation(0.38, 0.03, 0.26);
        notStartedMatrices.push(benchMatrix.clone().multiply(localMatrix));
      }
    }

    pedestalMesh.instanceMatrix.needsUpdate = true;
    if (pedestalMesh.instanceColor) pedestalMesh.instanceColor.needsUpdate = true;
    pedestalMesh.computeBoundingSphere();
    pedestalMesh.userData.instanceSlugs = pedestalSlugs;
    if (assigned) {
      pedestalGeo.dispose();
      pedestalMat.dispose();
    } else {
      benchGroup.add(pedestalMesh);
      raycastTargets.push(pedestalMesh);
    }

    // 대표 실험대 발광 테두리
    if (flagshipPlacement) {
      const rimGeo = new THREE.BoxGeometry(1.24, 0.09, 0.94);
      const rimMat = new THREE.MeshStandardMaterial({
        color: themeOutput.accentColor,
        emissive: themeOutput.accentColor,
        emissiveIntensity: 0.9,
        roughness: 0.3,
        metalness: 0.35,
      });
      const rim = new THREE.Mesh(rimGeo, rimMat);
      rim.position.set(flagshipPlacement.x, 0.84 * flagshipPlacement.scale, flagshipPlacement.z);
      rim.rotation.y = flagshipPlacement.rotationY;
      rim.scale.setScalar(flagshipPlacement.scale);
      benchGroup.add(rim);
    }

    const addInstancedGroup = (
      geo: THREE.BufferGeometry,
      mat: THREE.Material,
      matrices: THREE.Matrix4[],
    ): void => {
      if (matrices.length === 0) {
        geo.dispose();
        mat.dispose();
        return;
      }
      const mesh = new THREE.InstancedMesh(geo, mat, matrices.length);
      for (let i = 0; i < matrices.length; i += 1) {
        mesh.setMatrixAt(i, matrices[i]!);
      }
      mesh.instanceMatrix.needsUpdate = true;
      mesh.computeBoundingSphere();
      mesh.castShadow = quality === "high";
      benchGroup.add(mesh);
    };

    const iconMat = () =>
      new THREE.MeshStandardMaterial({
        color: themeOutput.accentColor,
        emissive: themeOutput.accentColor,
        emissiveIntensity: 0.38,
        roughness: 0.35,
        metalness: 0.4,
      });

    addInstancedGroup(new THREE.BoxGeometry(0.18, 0.24, 0.18), iconMat(), cpuMatrices);
    addInstancedGroup(new THREE.SphereGeometry(0.22, 18, 14), iconMat(), urlMatrices);
    addInstancedGroup(new THREE.BoxGeometry(0.56, 0.07, 0.38), iconMat(), dbMatrices);
    addInstancedGroup(new THREE.BoxGeometry(0.2, 0.2, 0.2), iconMat(), hashMatrices);
    addInstancedGroup(new THREE.BoxGeometry(0.62, 0.42, 0.06), iconMat(), panelMatrices);
    addInstancedGroup(new THREE.CylinderGeometry(0.18, 0.2, 0.36, 16), iconMat(), defaultMatrices);

    // 진행 상태 인디케이터 3종
    addInstancedGroup(
      new THREE.BoxGeometry(1, 1, 1),
      new THREE.MeshStandardMaterial({
        color: liveColor,
        emissive: liveColor,
        emissiveIntensity: 0.95,
        roughness: 0.25,
      }),
      completedMatrices,
    );
    addInstancedGroup(
      new THREE.CylinderGeometry(0.08, 0.08, 0.2, 14),
      new THREE.MeshStandardMaterial({
        color: themeOutput.warmLightColor,
        emissive: themeOutput.warmLightColor,
        emissiveIntensity: 0.6,
        roughness: 0.35,
      }),
      inProgressMatrices,
    );
    addInstancedGroup(
      new THREE.CylinderGeometry(0.09, 0.09, 0.04, 14),
      new THREE.MeshStandardMaterial({
        color: lineColor,
        roughness: 0.85,
        metalness: 0.1,
      }),
      notStartedMatrices,
    );

    applySpots();
    updateHighlightRing();
  }

  rebuildBenches(options.benches);

  // 카메라 회전(드래그·스와이프, 각도 제한, 줌 없음)
  let currentYaw = 0;
  let targetYaw = 0;
  let isPointerDown = false;
  let dragStartX = 0;
  let dragStartY = 0;
  let dragLastX = 0;
  let movedDistance = 0;

  function applyCameraTransform(): void {
    if (modelSlots) {
      const yaw = MODEL_CAMERA.azimuth + currentYaw;
      camera.position.set(
        Math.sin(yaw) * MODEL_CAMERA.radius,
        MODEL_CAMERA.height,
        Math.cos(yaw) * MODEL_CAMERA.radius,
      );
      const pull = MODEL_FOCUS.pull * focusAmount;
      camera.lookAt(
        focusPoint.x * pull,
        THREE.MathUtils.lerp(MODEL_CAMERA.lookAtY, focusPoint.y, pull),
        focusPoint.z * pull,
      );
      return;
    }
    camera.position.set(
      Math.sin(currentYaw) * cameraRig.radius,
      cameraRig.height,
      Math.cos(currentYaw) * cameraRig.radius,
    );
    camera.lookAt(0, LOOK_AT_Y, LOOK_AT_Z);
  }
  applyCameraTransform();

  const raycaster = new THREE.Raycaster();
  const pointerNdc = new THREE.Vector2();

  function pickBenchSlug(clientX: number, clientY: number): string | null {
    if (modelLoading) return null;
    const rect = canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    pointerNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    pointerNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointerNdc, camera);
    // 아직 방에 들어오지 않은 물체는 누를 수 없다(raycaster는 visible을 보지 않는다).
    const hits = raycaster.intersectObjects(
      raycastTargets.filter(({ visible }) => visible),
      true,
    );
    const first = hits[0];
    if (!first) return null;
    if (first.instanceId === undefined) {
      let obj: THREE.Object3D | null = first.object;
      while (obj && !obj.userData.benchSlug) obj = obj.parent;
      return (obj?.userData.benchSlug as string | undefined) ?? null;
    }
    const slugs = first.object.userData.instanceSlugs as string[] | undefined;
    const slug = slugs?.[first.instanceId] ?? null;
    return spots ? (spots.find((spot) => spot.benchSlug === slug)?.id ?? null) : slug;
  }

  function handlePointerDown(ev: PointerEvent): void {
    isPointerDown = true;
    dragStartX = ev.clientX;
    dragStartY = ev.clientY;
    dragLastX = ev.clientX;
    movedDistance = 0;
  }

  function handlePointerMove(ev: PointerEvent): void {
    if (isPointerDown) {
      const dx = ev.clientX - dragLastX;
      dragLastX = ev.clientX;
      movedDistance = Math.hypot(ev.clientX - dragStartX, ev.clientY - dragStartY);
      const yawLimit = modelSlots ? MODEL_CAMERA.yawLimit : YAW_LIMIT;
      targetYaw = Math.max(-yawLimit, Math.min(yawLimit, targetYaw - dx * DRAG_SENSITIVITY));
      if (reducedMotion) {
        currentYaw = targetYaw;
      }
      return;
    }

    const hitSlug = pickBenchSlug(ev.clientX, ev.clientY);
    if (hitSlug !== hoveredSlug) {
      hoveredSlug = hitSlug;
      canvas.style.cursor = hitSlug ? "pointer" : "grab";
      options.onHover?.(hitSlug);
      updateHighlightRing();
    }
  }

  function handlePointerUp(ev: PointerEvent): void {
    if (!isPointerDown) return;
    isPointerDown = false;
    if (movedDistance < CLICK_DRAG_THRESHOLD_PX) {
      const hitSlug = pickBenchSlug(ev.clientX, ev.clientY);
      if (hitSlug) {
        if (!spots) {
          highlightedSlug = hitSlug;
          updateHighlightRing();
        }
        options.onSelect?.(hitSlug);
      }
    }
  }

  function handlePointerLeave(): void {
    isPointerDown = false;
    if (hoveredSlug !== null) {
      hoveredSlug = null;
      canvas.style.cursor = "grab";
      options.onHover?.(null);
      updateHighlightRing();
    }
  }

  function handleContextLost(ev: Event): void {
    ev.preventDefault();
    options.onContextLost?.();
  }

  function handleResize(): void {
    const nextW = canvas.clientWidth || 960;
    const nextH = canvas.clientHeight || 540;
    if (nextW <= 0 || nextH <= 0) return;
    camera.aspect = nextW / nextH;
    if (modelSlots) camera.fov = modelFov();
    camera.updateProjectionMatrix();
    renderer.setSize(nextW, nextH, false);
  }

  canvas.style.cursor = "grab";
  canvas.addEventListener("pointerdown", handlePointerDown);
  canvas.addEventListener("pointermove", handlePointerMove);
  canvas.addEventListener("pointerup", handlePointerUp);
  canvas.addEventListener("pointerleave", handlePointerLeave);
  canvas.addEventListener("webglcontextlost", handleContextLost);

  let resizeObserver: ResizeObserver | null = null;
  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver(() => handleResize());
    resizeObserver.observe(canvas);
  } else if (typeof window !== "undefined") {
    window.addEventListener("resize", handleResize);
  }

  // 렌더 루프 + fps 계산
  let rafId = 0;
  let lastRenderTime = 0;
  let fpsWindowStart = performance.now();
  let fpsFrames = 0;
  let currentFps = 0;

  function collectStats(): LabSceneStats {
    return {
      calls: renderer.info.render.calls,
      geometries: renderer.info.memory.geometries,
      textures: renderer.info.memory.textures,
      fps: currentFps,
    };
  }

  const spotPoint = new THREE.Vector3();
  let lastSpots = "";

  /** 이름표가 물체를 따라가게 화면 좌표를 알린다. 1px도 안 움직였으면 알리지 않는다. */
  function reportSpots(): void {
    if (!spots || !options.onSpotsMove) return;
    camera.updateMatrixWorld();
    const positions: LabSceneSpotPosition[] = [];
    for (const { id, top } of spotAnchors) {
      spotPoint.copy(top).project(camera);
      if (Math.abs(spotPoint.x) > 1 || Math.abs(spotPoint.y) > 1) continue;
      positions.push({
        id,
        x: Math.round(((spotPoint.x + 1) / 2) * canvas.clientWidth),
        y: Math.round(((1 - spotPoint.y) / 2) * canvas.clientHeight),
      });
    }
    const key = positions.map(({ id, x, y }) => `${id}:${x},${y}`).join("|");
    if (key === lastSpots) return;
    lastSpots = key;
    options.onSpotsMove(positions);
  }

  function tick(now: number): void {
    if (disposed) return;
    rafId = requestAnimationFrame(tick);
    // 받는 동안의 프레임은 fps 측정에도 넣지 않는다(품질이 잘못 내려가는 것을 막는다).
    if (modelLoading) {
      fpsWindowStart = now;
      return;
    }

    if (quality === "low") {
      // 고정 간격 누적: 남은 시간을 다음 프레임으로 넘겨 60Hz에서도 30fps를 유지한다.
      // 너무 뒤처졌으면(탭 복귀 등) 현재 시각 기준으로 다시 맞춘다.
      if (now - lastRenderTime < LOW_FPS_INTERVAL_MS - LOW_FPS_TOLERANCE_MS) {
        return;
      }
      lastRenderTime = Math.max(lastRenderTime + LOW_FPS_INTERVAL_MS, now - LOW_FPS_INTERVAL_MS);
    } else {
      lastRenderTime = now;
    }

    if (reducedMotion) {
      currentYaw = targetYaw;
    } else {
      currentYaw += (targetYaw - currentYaw) * 0.12;
    }
    if (hasFocus && focusAmount < 1) {
      focusAmount =
        reducedMotion || focusAmount > 0.999 ? 1 : focusAmount + (1 - focusAmount) * 0.045;
      updateCameraFov();
    }
    applyCameraTransform();
    roomStages?.update(now);

    renderer.render(scene, camera);
    reportSpots();

    fpsFrames += 1;
    const elapsed = now - fpsWindowStart;
    if (elapsed >= 1000) {
      currentFps = Math.round((fpsFrames * 1000) / elapsed);
      fpsFrames = 0;
      fpsWindowStart = now;
    }
    options.onFrame?.(now, collectStats());
  }

  rafId = requestAnimationFrame(tick);

  function applyRoomModel(model: THREE.Group): void {
    const findNode = (role: string) =>
      model.children.find((child) => isModelNode(child.name, role));
    try {
      if (!findNode(MODEL_FLAGSHIP_NODE)) {
        throw new Error(`방 모델에 ${MODEL_FLAGSHIP_NODE} 노드가 없습니다.`);
      }
      assertBakedTextures(model);
    } catch (err) {
      disposeObject3D(model);
      throw err;
    }

    // 조명이 텍스처에 구워져 있으므로 톤 매핑과 안개를 다시 입히지 않는다.
    model.traverse((obj) => {
      const material = (obj as THREE.Mesh).material;
      if (!material) return;
      for (const mat of Array.isArray(material) ? material : [material]) {
        mat.toneMapped = false;
        (mat as THREE.MeshBasicMaterial).fog = false;
      }
    });
    const shadowMap = model.userData[ROOM_SHADOW_MAP] as THREE.Texture | undefined;
    let shadowAmounts: number[] | null = null;
    if (shadowMap) {
      roomShadowMap = shadowMap;
      // 재질이 둘 이상인 방은 벽 모델이 여러 메시로 나뉘므로 재질 이름으로 찾는다.
      model.traverse((object) => {
        const { material } = object as THREE.Mesh<THREE.BufferGeometry, THREE.Material>;
        if (material?.name === "Bake_shell") {
          shadowAmounts = applyRoomShadows(material, shadowMap);
        }
      });
    }
    scene.fog = null;
    // 모델 둘레는 화면 바탕과 같은 색으로 이어지게 한다.
    const light = document.documentElement.dataset.bsTheme === "light";
    scene.background = light
      ? readCssTokenColor("--color-base", "light", "light")
      : readCssTokenColor("--color-base");

    // 남은 조명은 진행 표시와 강조 링만 비춘다. 테마 색 조명 대신 구워 둔 방과 어울리는 중립색을 쓴다.
    hemiLight.color.copy(inkStrongColor);
    hemiLight.groundColor.copy(inkStrongColor).multiplyScalar(0.5);
    keyLight.color.copy(inkStrongColor);
    scene.remove(accentLight);

    for (const group of [roomGroup, themeOutput.group]) {
      scene.remove(group);
      disposeObject3D(group);
    }
    scene.add(model);

    model.updateMatrixWorld(true);
    modelSlots = new Map();
    for (const name of [MODEL_FLAGSHIP_NODE, ...MODEL_BENCH_NODES]) {
      const object = findNode(name);
      if (!object) continue;
      const box = new THREE.Box3().setFromObject(object);
      const center = box.getCenter(new THREE.Vector3());
      const isConsole = name === MODEL_FLAGSHIP_NODE;
      const half = Math.max(box.max.x - box.min.x, box.max.z - box.min.z) / 2;
      const radius = isConsole ? half : THREE.MathUtils.clamp(half, 0.5, 0.8);
      // 벽에 걸린 물체는 링이 벽에 묻히지 않게 바로 앞 바닥으로 당긴다.
      const inside = (v: number) =>
        THREE.MathUtils.clamp(v, -ROOM_HALF + radius * 1.4, ROOM_HALF - radius * 1.4);
      modelSlots.set(name, {
        object,
        center,
        top: box.max.y,
        floor: { x: inside(center.x), z: inside(center.z) },
        radius,
        markScale: isConsole ? 3 : 1.8,
      });
    }

    rebuildBenches(latestBenches);
    const focused = options.focusSlug ? assignedSlots.get(options.focusSlug) : undefined;
    if (options.roomStages) {
      roomStages = createRoomStages(model, options.roomStages.stages, {
        keepObject: focused?.object ?? null,
        reducedMotion,
        shadowAmounts,
      });
      roomStages.jumpTo(options.roomStages.stage);
      // 방을 잠깐 보여 준 뒤에 새 물건을 들여온다.
      roomStages.setStage(wantedStage, performance.now() + 600);
      // 방에 들어와 있는 물체에 맞춰 진행 표시와 강조 링을 다시 놓는다.
      rebuildBenches(latestBenches);
    }
    if (focused) {
      focusPoint.copy(focused.center);
      hasFocus = true;
    }
    applyCameraTransform();
  }

  if (options.loadModel) {
    options.onModelState?.("loading");
    options
      .loadModel(renderer)
      .then((model) => {
        if (disposed) {
          if (model) disposeObject3D(model);
          return;
        }
        if (model) applyRoomModel(model);
        modelLoading = false;
        options.onModelState?.(model ? "ready" : "fallback");
      })
      .catch((err: unknown) => {
        if (disposed) return;
        if (import.meta.env?.DEV) {
          console.warn("[S12] 방 모델을 불러오지 못해 기본 도형으로 표시합니다.", err);
        }
        modelLoading = false;
        options.onModelState?.("fallback");
      });
  }

  return {
    setBenches(nextBenches: LabBenchInput[]): void {
      if (disposed) return;
      rebuildBenches(nextBenches);
    },
    setHighlight(nextSlug: string | null): void {
      if (disposed) return;
      highlightedSlug = nextSlug;
      updateHighlightRing();
    },
    setSpots(nextSpots: LabSceneSpot[]): void {
      if (disposed) return;
      spots = nextSpots;
      hoveredSlug = null;
      applySpots();
      updateHighlightRing();
    },
    setRoomStage(stage: number): void {
      if (disposed) return;
      wantedStage = stage;
      roomStages?.setStage(stage, performance.now());
    },
    setQuality(nextQuality: ActiveQualityTier): void {
      if (disposed) return;
      quality = nextQuality;
      renderer.setPixelRatio(resolveDpr(quality));
      const shadowsOn = quality === "high";
      renderer.shadowMap.enabled = shadowsOn;
      keyLight.castShadow = shadowsOn;
      themeOutput.setPropDensity(quality === "low" ? 0.5 : 1);
      handleResize();
    },
    getStats(): LabSceneStats {
      return collectStats();
    },
    dispose(): void {
      if (disposed) return;
      disposed = true;
      cancelAnimationFrame(rafId);

      canvas.removeEventListener("pointerdown", handlePointerDown);
      canvas.removeEventListener("pointermove", handlePointerMove);
      canvas.removeEventListener("pointerup", handlePointerUp);
      canvas.removeEventListener("pointerleave", handlePointerLeave);
      canvas.removeEventListener("webglcontextlost", handleContextLost);
      if (resizeObserver) {
        resizeObserver.disconnect();
        resizeObserver = null;
      } else if (typeof window !== "undefined") {
        window.removeEventListener("resize", handleResize);
      }

      disposeObject3D(scene);
      roomShadowMap?.dispose();
      renderer.forceContextLoss();
      renderer.dispose();
    },
  };
}
