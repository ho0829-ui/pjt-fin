import * as THREE from "three";

import type { ThemeBuildOutput } from "./createLabScene";
import { readCssTokenColor, type HslTuple } from "./tokens";
import type { LabThemeKey } from "./types";

export type ResolvedThemeKey = LabThemeKey | "neutral";

export interface ThemeSpec {
  key: ResolvedThemeKey;
  accentVar: string;
  accentFallback: HslTuple;
  warmTintVar: string;
  warmTintFallback: HslTuple;
}

export const THEME_SPECS: Record<LabThemeKey, ThemeSpec> = {
  engine_room: {
    key: "engine_room",
    accentVar: "--color-building-os",
    accentFallback: { h: 0.075, s: 0.88, l: 0.58 },
    warmTintVar: "--color-building-hall",
    warmTintFallback: { h: 0.11, s: 0.92, l: 0.65 },
  },
  harbor_post_office: {
    key: "harbor_post_office",
    accentVar: "--color-building-network",
    accentFallback: { h: 0.59, s: 0.82, l: 0.58 },
    warmTintVar: "--color-building-library",
    warmTintFallback: { h: 0.1, s: 0.48, l: 0.7 },
  },
  archive_stacks: {
    key: "archive_stacks",
    accentVar: "--color-building-db",
    accentFallback: { h: 0.42, s: 0.59, l: 0.45 },
    warmTintVar: "--color-building-library",
    warmTintFallback: { h: 0.1, s: 0.48, l: 0.7 },
  },
  locker_room: {
    key: "locker_room",
    accentVar: "--color-building-ds",
    accentFallback: { h: 0.73, s: 0.72, l: 0.66 },
    warmTintVar: "--color-building-my-lab",
    warmTintFallback: { h: 0.59, s: 0.35, l: 0.9 },
  },
};

const NEUTRAL_SPEC: ThemeSpec = {
  key: "neutral",
  accentVar: "--color-ink-muted",
  accentFallback: { h: 0.59, s: 0.13, l: 0.68 },
  warmTintVar: "--color-ink-strong",
  warmTintFallback: { h: 0.58, s: 0.2, l: 0.96 },
};

export interface BuiltThemeSkin extends ThemeBuildOutput {
  resolvedTheme: ResolvedThemeKey;
  accentVar: string;
  instancedMeshes: THREE.InstancedMesh[];
}

export function isLabThemeKey(value: string | null | undefined): value is LabThemeKey {
  return (
    value === "engine_room" ||
    value === "harbor_post_office" ||
    value === "archive_stacks" ||
    value === "locker_room"
  );
}

export function resolveThemeSpec(theme: string | null | undefined): ThemeSpec {
  if (isLabThemeKey(theme)) {
    return THEME_SPECS[theme];
  }
  console.warn(`[S12] 알 수 없는 연구실 테마(${String(theme)})입니다. 중립 스킨을 사용합니다.`);
  return NEUTRAL_SPEC;
}

function createInstanced(
  geo: THREE.BufferGeometry,
  mat: THREE.Material,
  matrices: THREE.Matrix4[],
  colors?: THREE.Color[],
): THREE.InstancedMesh {
  const mesh = new THREE.InstancedMesh(geo, mat, matrices.length);
  for (let i = 0; i < matrices.length; i += 1) {
    mesh.setMatrixAt(i, matrices[i]!);
    if (colors && colors[i]) {
      mesh.setColorAt(i, colors[i]!);
    }
  }
  mesh.instanceMatrix.needsUpdate = true;
  if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  mesh.computeBoundingSphere();
  mesh.userData.maxCount = matrices.length;
  return mesh;
}

function buildEngineRoomProps(
  group: THREE.Group,
  accent: THREE.Color,
  metalBase: THREE.Color,
  instancedMeshes: THREE.InstancedMesh[],
): void {
  const dummy = new THREE.Object3D();

  // 벽면 원기둥 파이프 (InstancedMesh)
  const pipeMatrices: THREE.Matrix4[] = [];
  for (const x of [-8.2, -5.8, -3.4, 3.4, 5.8, 8.2]) {
    dummy.position.set(x, 3.4, -6.85);
    dummy.rotation.set(0, 0, 0);
    dummy.scale.set(1, 1, 1);
    dummy.updateMatrix();
    pipeMatrices.push(dummy.matrix.clone());
  }
  for (const z of [-4.6, -2.0, 0.6, 3.2]) {
    for (const side of [-1, 1]) {
      dummy.position.set(side * 9.55, 3.4, z);
      dummy.rotation.set(0, 0, 0);
      dummy.scale.set(0.85, 1, 0.85);
      dummy.updateMatrix();
      pipeMatrices.push(dummy.matrix.clone());
    }
  }
  const pipeMesh = createInstanced(
    new THREE.CylinderGeometry(0.18, 0.18, 6.4, 14),
    new THREE.MeshStandardMaterial({
      color: metalBase.clone().lerp(accent, 0.28),
      roughness: 0.42,
      metalness: 0.65,
    }),
    pipeMatrices,
  );
  group.add(pipeMesh);
  instancedMeshes.push(pipeMesh);

  // 정면 뒷벽 큰 톱니 원판 + 톱니(InstancedMesh)
  const gearCenter = new THREE.Vector3(0, 3.7, -6.78);
  const gearDisc = new THREE.Mesh(
    new THREE.CylinderGeometry(1.75, 1.75, 0.22, 28),
    new THREE.MeshStandardMaterial({
      color: metalBase.clone().lerp(accent, 0.35),
      emissive: accent,
      emissiveIntensity: 0.18,
      roughness: 0.45,
      metalness: 0.6,
    }),
  );
  gearDisc.rotation.x = Math.PI / 2;
  gearDisc.position.copy(gearCenter);
  group.add(gearDisc);

  const toothMatrices: THREE.Matrix4[] = [];
  const toothCount = 12;
  for (let i = 0; i < toothCount; i += 1) {
    const angle = (i / toothCount) * Math.PI * 2;
    dummy.position.set(
      gearCenter.x + Math.cos(angle) * 1.9,
      gearCenter.y + Math.sin(angle) * 1.9,
      gearCenter.z,
    );
    dummy.rotation.set(0, 0, angle);
    dummy.scale.set(1, 1, 1);
    dummy.updateMatrix();
    toothMatrices.push(dummy.matrix.clone());
  }
  const teethMesh = createInstanced(
    new THREE.BoxGeometry(0.42, 0.28, 0.24),
    new THREE.MeshStandardMaterial({
      color: accent,
      emissive: accent,
      emissiveIntensity: 0.25,
      roughness: 0.4,
      metalness: 0.55,
    }),
    toothMatrices,
  );
  group.add(teethMesh);
  instancedMeshes.push(teethMesh);
}

function buildHarborPostOfficeProps(
  group: THREE.Group,
  accent: THREE.Color,
  woodTone: THREE.Color,
  metalBase: THREE.Color,
  instancedMeshes: THREE.InstancedMesh[],
): void {
  const dummy = new THREE.Object3D();

  // 벽 선반 (InstancedMesh)
  const shelfMatrices: THREE.Matrix4[] = [];
  for (const y of [1.6, 3.1, 4.6]) {
    for (const x of [-5.2, 0, 5.2]) {
      dummy.position.set(x, y, -6.75);
      dummy.rotation.set(0, 0, 0);
      dummy.scale.set(1, 1, 1);
      dummy.updateMatrix();
      shelfMatrices.push(dummy.matrix.clone());
    }
  }
  const shelfMesh = createInstanced(
    new THREE.BoxGeometry(3.8, 0.14, 0.72),
    new THREE.MeshStandardMaterial({
      color: metalBase.clone().lerp(accent, 0.22),
      roughness: 0.6,
      metalness: 0.35,
    }),
    shelfMatrices,
  );
  group.add(shelfMesh);
  instancedMeshes.push(shelfMesh);

  // 쌓인 상자 / 소포 (InstancedMesh)
  const crateMatrices: THREE.Matrix4[] = [];
  const crateColors: THREE.Color[] = [];
  const white = new THREE.Color().setHSL(0, 0, 1);
  const cratePositions: Array<[number, number, number, number]> = [
    [-6.0, 2.02, -6.75, 0.75],
    [-4.8, 1.98, -6.75, 0.68],
    [-0.9, 2.02, -6.75, 0.76],
    [0.5, 1.96, -6.75, 0.64],
    [4.6, 2.02, -6.75, 0.75],
    [5.8, 1.98, -6.75, 0.66],
    [-5.4, 3.5, -6.75, 0.72],
    [0.1, 3.48, -6.75, 0.68],
    [5.1, 3.5, -6.75, 0.7],
    [-8.7, 0.45, -4.8, 0.9],
    [-8.7, 1.28, -4.8, 0.72],
    [-8.7, 0.45, -3.5, 0.85],
    [8.7, 0.45, -4.8, 0.9],
    [8.7, 1.28, -4.8, 0.7],
    [8.7, 0.45, -3.5, 0.82],
    [8.7, 0.45, -1.8, 0.78],
  ];
  for (let i = 0; i < cratePositions.length; i += 1) {
    const [x, y, z, s] = cratePositions[i]!;
    dummy.position.set(x, y, z);
    dummy.rotation.set(0, (i % 3) * 0.08 - 0.08, 0);
    dummy.scale.set(s, s * 0.92, s);
    dummy.updateMatrix();
    crateMatrices.push(dummy.matrix.clone());
    crateColors.push(i % 3 === 0 ? accent.clone().lerp(woodTone, 0.45) : woodTone.clone());
  }
  const crateMesh = createInstanced(
    new THREE.BoxGeometry(0.9, 0.8, 0.7),
    new THREE.MeshStandardMaterial({
      color: white,
      roughness: 0.72,
      metalness: 0.12,
    }),
    crateMatrices,
    crateColors,
  );
  group.add(crateMesh);
  instancedMeshes.push(crateMesh);
}

function buildArchiveStacksProps(
  group: THREE.Group,
  accent: THREE.Color,
  woodTone: THREE.Color,
  metalBase: THREE.Color,
  instancedMeshes: THREE.InstancedMesh[],
): void {
  const dummy = new THREE.Object3D();

  // 긴 책장 기둥·선반 프레임 (InstancedMesh)
  const rackMatrices: THREE.Matrix4[] = [];
  for (const x of [-6.6, -3.3, 0, 3.3, 6.6]) {
    dummy.position.set(x, 2.9, -6.72);
    dummy.rotation.set(0, 0, 0);
    dummy.scale.set(1, 1, 1);
    dummy.updateMatrix();
    rackMatrices.push(dummy.matrix.clone());
  }
  for (const z of [-4.2, -1.2, 1.8]) {
    for (const side of [-1, 1]) {
      dummy.position.set(side * 9.35, 2.9, z);
      dummy.rotation.set(0, Math.PI / 2, 0);
      dummy.scale.set(0.95, 1, 1);
      dummy.updateMatrix();
      rackMatrices.push(dummy.matrix.clone());
    }
  }
  const rackMesh = createInstanced(
    new THREE.BoxGeometry(2.6, 5.4, 0.55),
    new THREE.MeshStandardMaterial({
      color: metalBase.clone().lerp(woodTone, 0.35),
      roughness: 0.75,
      metalness: 0.15,
    }),
    rackMatrices,
  );
  group.add(rackMesh);
  instancedMeshes.push(rackMesh);

  // 반복 책장 칸 / 책 더미 (InstancedMesh)
  const bookMatrices: THREE.Matrix4[] = [];
  const bookColors: THREE.Color[] = [];
  const white = new THREE.Color().setHSL(0, 0, 1);
  for (const x of [-6.6, -3.3, 0, 3.3, 6.6]) {
    for (const y of [1.1, 2.2, 3.3, 4.4]) {
      dummy.position.set(x, y, -6.4);
      dummy.rotation.set(0, 0, 0);
      dummy.scale.set(1, 1, 1);
      dummy.updateMatrix();
      bookMatrices.push(dummy.matrix.clone());
      bookColors.push(
        y === 2.2 || y === 4.4 ? accent.clone().lerp(metalBase, 0.35) : woodTone.clone(),
      );
    }
  }
  const bookMesh = createInstanced(
    new THREE.BoxGeometry(2.25, 0.52, 0.14),
    new THREE.MeshStandardMaterial({
      color: white,
      roughness: 0.62,
      metalness: 0.15,
    }),
    bookMatrices,
    bookColors,
  );
  group.add(bookMesh);
  instancedMeshes.push(bookMesh);
}

function buildLockerRoomProps(
  group: THREE.Group,
  accent: THREE.Color,
  metalBase: THREE.Color,
  instancedMeshes: THREE.InstancedMesh[],
): void {
  const dummy = new THREE.Object3D();

  // 사물함 격자 벽 (InstancedMesh)
  const lockerMatrices: THREE.Matrix4[] = [];
  const lockerColors: THREE.Color[] = [];
  const white = new THREE.Color().setHSL(0, 0, 1);
  const cols = 8;
  const rows = 3;
  for (let c = 0; c < cols; c += 1) {
    for (let r = 0; r < rows; r += 1) {
      const x = -7.0 + c * 2.0;
      const y = 1.05 + r * 1.75;
      dummy.position.set(x, y, -6.68);
      dummy.rotation.set(0, 0, 0);
      dummy.scale.set(1, 1, 1);
      dummy.updateMatrix();
      lockerMatrices.push(dummy.matrix.clone());
      lockerColors.push(
        (c + r) % 3 === 0 ? metalBase.clone().lerp(accent, 0.42) : metalBase.clone(),
      );
    }
  }
  const lockerMesh = createInstanced(
    new THREE.BoxGeometry(1.78, 1.56, 0.64),
    new THREE.MeshStandardMaterial({
      color: white,
      roughness: 0.52,
      metalness: 0.45,
    }),
    lockerMatrices,
    lockerColors,
  );
  group.add(lockerMesh);
  instancedMeshes.push(lockerMesh);

  // 사물함 발광 번호 슬롯 (InstancedMesh)
  const slotMatrices: THREE.Matrix4[] = [];
  for (let c = 0; c < cols; c += 1) {
    for (let r = 0; r < rows; r += 1) {
      const x = -7.0 + c * 2.0;
      const y = 1.42 + r * 1.75;
      dummy.position.set(x, y, -6.34);
      dummy.rotation.set(0, 0, 0);
      dummy.scale.set(1, 1, 1);
      dummy.updateMatrix();
      slotMatrices.push(dummy.matrix.clone());
    }
  }
  const slotMesh = createInstanced(
    new THREE.BoxGeometry(0.44, 0.12, 0.05),
    new THREE.MeshStandardMaterial({
      color: accent,
      emissive: accent,
      emissiveIntensity: 0.55,
      roughness: 0.35,
    }),
    slotMatrices,
  );
  group.add(slotMesh);
  instancedMeshes.push(slotMesh);
}

function buildNeutralProps(
  group: THREE.Group,
  metalBase: THREE.Color,
  instancedMeshes: THREE.InstancedMesh[],
): void {
  const dummy = new THREE.Object3D();
  const pillarMatrices: THREE.Matrix4[] = [];
  for (const x of [-6.5, -2.2, 2.2, 6.5]) {
    dummy.position.set(x, 3.2, -6.75);
    dummy.rotation.set(0, 0, 0);
    dummy.scale.set(1, 1, 1);
    dummy.updateMatrix();
    pillarMatrices.push(dummy.matrix.clone());
  }
  const pillarMesh = createInstanced(
    new THREE.BoxGeometry(0.55, 6.2, 0.55),
    new THREE.MeshStandardMaterial({
      color: metalBase,
      roughness: 0.7,
      metalness: 0.25,
    }),
    pillarMatrices,
  );
  group.add(pillarMesh);
  instancedMeshes.push(pillarMesh);
}

export function buildThemeSkin(theme: string | null | undefined): BuiltThemeSkin {
  const spec = resolveThemeSpec(theme);
  const accentColor = readCssTokenColor(spec.accentVar, spec.accentFallback);
  const warmLightColor = readCssTokenColor(spec.warmTintVar, spec.warmTintFallback);
  const baseColor = readCssTokenColor("--color-base", { h: 0.6, s: 0.25, l: 0.07 });
  const cardColor = readCssTokenColor("--color-card", { h: 0.6, s: 0.28, l: 0.14 });
  const lineColor = readCssTokenColor("--color-line", { h: 0.6, s: 0.22, l: 0.25 });
  const woodTone = readCssTokenColor("--color-building-library", { h: 0.1, s: 0.48, l: 0.7 });

  const wallColor = cardColor.clone().lerp(accentColor, 0.11);
  const floorColor = baseColor.clone().lerp(cardColor, 0.55);
  const metalBase = lineColor.clone().lerp(cardColor, 0.35);

  const group = new THREE.Group();
  const instancedMeshes: THREE.InstancedMesh[] = [];

  if (spec.key === "engine_room") {
    buildEngineRoomProps(group, accentColor, metalBase, instancedMeshes);
  } else if (spec.key === "harbor_post_office") {
    buildHarborPostOfficeProps(group, accentColor, woodTone, metalBase, instancedMeshes);
  } else if (spec.key === "archive_stacks") {
    buildArchiveStacksProps(group, accentColor, woodTone, metalBase, instancedMeshes);
  } else if (spec.key === "locker_room") {
    buildLockerRoomProps(group, accentColor, metalBase, instancedMeshes);
  } else {
    buildNeutralProps(group, metalBase, instancedMeshes);
  }

  return {
    resolvedTheme: spec.key,
    accentVar: spec.accentVar,
    group,
    accentColor,
    warmLightColor,
    wallColor,
    floorColor,
    instancedMeshes,
    setPropDensity(ratio: number): void {
      const clamped = Math.max(0.25, Math.min(1, ratio));
      for (const mesh of instancedMeshes) {
        const maxCount = (mesh.userData.maxCount as number | undefined) ?? mesh.count;
        mesh.count = Math.max(1, Math.floor(maxCount * clamped));
      }
    },
  };
}
