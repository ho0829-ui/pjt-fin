import * as THREE from "three";

import { cameraRigForBenchCount, layoutBenches, MAX_BENCH_SLOTS, type CameraRig } from "./layout";
import { LOW_QUALITY_FPS_CAP } from "./quality";
import { buildThemeSkin } from "./themes";
import { readCssTokenColor } from "./tokens";
import type {
  ActiveQualityTier,
  BenchPlacement,
  LabBenchInput,
  LabSceneHandle,
  LabSceneOptions,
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

function resolveDpr(quality: ActiveQualityTier): number {
  const dpr = typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1;
  if (quality === "high") return Math.min(dpr, 2);
  if (quality === "medium") return Math.min(dpr, 1.5);
  return 1;
}

function disposeObject3D(root: THREE.Object3D): void {
  const geometries = new Set<THREE.BufferGeometry>();
  const materials = new Set<THREE.Material>();

  root.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    if (mesh.geometry) {
      geometries.add(mesh.geometry);
    }
    if (mesh.material) {
      if (Array.isArray(mesh.material)) {
        for (const mat of mesh.material) materials.add(mat);
      } else {
        materials.add(mesh.material);
      }
    }
  });

  for (const geo of geometries) geo.dispose();
  for (const mat of materials) mat.dispose();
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

  const selectionRingGeo = new THREE.RingGeometry(0.76, 0.94, 32);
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

  let activeBenches: LabBenchInput[] = [];
  let activePlacements: BenchPlacement[] = [];
  let raycastTargets: THREE.Object3D[] = [];
  let highlightedSlug: string | null = options.highlightedSlug ?? null;
  let hoveredSlug: string | null = null;

  function updateHighlightRing(): void {
    const targetSlug = highlightedSlug ?? hoveredSlug;
    if (!targetSlug) {
      selectionRing.visible = false;
      return;
    }
    const idx = activeBenches.findIndex((b) => b.slug === targetSlug);
    const placement = idx >= 0 ? activePlacements[idx] : undefined;
    if (!placement) {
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
    const clamped = nextBenches.slice(0, MAX_BENCH_SLOTS);
    activeBenches = clamped;
    const flagshipIdx = clamped.findIndex((b) => Boolean(b.is_flagship));
    const placements = layoutBenches(clamped.length, flagshipIdx);
    activePlacements = placements;

    // 실험대 수에 맞춰 카메라 거리·FOV를 정한다(위치는 다음 프레임의 applyCameraTransform에서 반영).
    const nextRig = cameraRigForBenchCount(clamped.length);
    if (nextRig.fov !== cameraRig.fov) {
      camera.fov = nextRig.fov;
      camera.updateProjectionMatrix();
    }
    cameraRig = nextRig;

    if (clamped.length === 0) {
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
    const pedestalMesh = new THREE.InstancedMesh(pedestalGeo, pedestalMat, clamped.length);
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

      dummy.position.set(p.x, 0.425 * p.scale, p.z);
      dummy.rotation.set(0, p.rotationY, 0);
      dummy.scale.setScalar(p.scale);
      dummy.updateMatrix();
      pedestalMesh.setMatrixAt(i, dummy.matrix);
      pedestalMesh.setColorAt(i, p.isFlagship ? flagshipBaseColor : normalBaseColor);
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
        // 체크 모양(두 개의 기울어진 막대)
        const shortBar = new THREE.Matrix4()
          .makeTranslation(-0.07, 0.64, 0.22)
          .multiply(new THREE.Matrix4().makeRotationZ(-0.78))
          .multiply(new THREE.Matrix4().makeScale(0.18, 0.055, 0.055));
        const longBar = new THREE.Matrix4()
          .makeTranslation(0.06, 0.69, 0.22)
          .multiply(new THREE.Matrix4().makeRotationZ(0.72))
          .multiply(new THREE.Matrix4().makeScale(0.32, 0.055, 0.055));
        completedMatrices.push(benchMatrix.clone().multiply(shortBar));
        completedMatrices.push(benchMatrix.clone().multiply(longBar));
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
    benchGroup.add(pedestalMesh);
    raycastTargets.push(pedestalMesh);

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
    const rect = canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    pointerNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    pointerNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(pointerNdc, camera);
    const hits = raycaster.intersectObjects(raycastTargets, false);
    const first = hits[0];
    if (!first || first.instanceId === undefined) return null;
    const slugs = first.object.userData.instanceSlugs as string[] | undefined;
    return slugs?.[first.instanceId] ?? null;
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
      targetYaw = Math.max(-YAW_LIMIT, Math.min(YAW_LIMIT, targetYaw - dx * DRAG_SENSITIVITY));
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
        highlightedSlug = hitSlug;
        updateHighlightRing();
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
  let disposed = false;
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

  function tick(now: number): void {
    if (disposed) return;
    rafId = requestAnimationFrame(tick);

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
    applyCameraTransform();

    renderer.render(scene, camera);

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
      renderer.forceContextLoss();
      renderer.dispose();
    },
  };
}
