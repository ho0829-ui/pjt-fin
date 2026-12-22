import * as THREE from "three";

import { coverAreas, createCovers, shadowBox, type CoverArea } from "./roomCovers";
import type { RoomStage, RoomStageRegion } from "./roomStageData";

interface StageState {
  /** 원점이 바닥에 닿는 가운데라, 크기를 키우면 바닥에서 솟아오른다. */
  pieces: { object: THREE.Object3D; scale: THREE.Vector3 }[];
  /** 물체가 없을 때 구워진 그림자를 가리는 덮개 */
  covers: THREE.MeshBasicMaterial[];
}

export interface RoomStages {
  /** 바로 그 단계로 맞춘다. */
  jumpTo(stage: number): void;
  /** 새로 들어올 것을 nowMs부터 하나씩 들여온다. */
  setStage(stage: number, nowMs: number): void;
  update(nowMs: number): void;
}

const ENTER_MS = 650;
const STAGGER_MS = 260;
/** 맞닿은 조각을 한 물체로 보는 거리 */
const JOIN_GAP = 0.03;

/** 살짝 커졌다가 제자리로 돌아온다. */
function easeOutBack(t: number): number {
  const c = 1.4;
  return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2;
}

interface Component {
  indices: number[];
  box: THREE.Box3;
}

/** 위치가 같은 꼭짓점을 이어 붙여, 서로 떨어져 있는 조각을 찾는다. */
export function findComponents(geometry: THREE.BufferGeometry): Component[] {
  const position = geometry.attributes.position!;
  const index = geometry.index;
  const count = index ? index.count : position.count;
  const at = (i: number) => (index ? index.getX(i) : i);
  const parent = Int32Array.from({ length: position.count }, (_, i) => i);
  const find = (start: number): number => {
    let node = start;
    while (parent[node] !== node) {
      parent[node] = parent[parent[node]!]!;
      node = parent[node]!;
    }
    return node;
  };
  const seen = new Map<string, number>();
  const point = new THREE.Vector3();
  for (let i = 0; i < position.count; i += 1) {
    point.fromBufferAttribute(position, i).multiplyScalar(1000).round();
    const key = `${point.x},${point.y},${point.z}`;
    const same = seen.get(key);
    if (same === undefined) seen.set(key, i);
    else parent[find(i)] = find(same);
  }
  for (let i = 0; i < count; i += 3) {
    const root = find(at(i));
    parent[find(at(i + 1))] = root;
    parent[find(at(i + 2))] = root;
  }
  const components = new Map<number, Component>();
  for (let i = 0; i < count; i += 1) {
    const vertex = at(i);
    const root = find(vertex);
    let component = components.get(root);
    if (!component) {
      component = { indices: [], box: new THREE.Box3() };
      components.set(root, component);
    }
    component.indices.push(vertex);
    component.box.expandByPoint(point.fromBufferAttribute(position, vertex));
  }
  return [...components.values()];
}

function inRegion(box: THREE.Box3, { box: [x0, x1, z0, z1], maxSize }: RoomStageRegion): boolean {
  const center = box.getCenter(new THREE.Vector3());
  if (center.x < x0 || center.x > x1 || center.z < z0 || center.z > z1) return false;
  const size = box.getSize(new THREE.Vector3());
  return maxSize === undefined || Math.max(size.x, size.y, size.z) <= maxSize;
}

interface SplitPart extends Component {
  mesh: THREE.Mesh;
  region: RoomStageRegion;
}

/** 가까운 조각끼리 묶는다. 묶음마다 따로 들어오는 물체가 된다. */
function clusterParts(parts: SplitPart[]): { box: THREE.Box3; parts: SplitPart[] }[] {
  let clusters = parts.map((part) => ({ box: part.box.clone(), parts: [part] }));
  for (let merged = true; merged;) {
    merged = false;
    const next: typeof clusters = [];
    for (const cluster of clusters) {
      const reach = cluster.box.clone().expandByScalar(JOIN_GAP);
      const near = next.find(({ box }) => box.intersectsBox(reach));
      if (near) {
        near.box.union(cluster.box);
        near.parts.push(...cluster.parts);
        merged = true;
      } else next.push(cluster);
    }
    clusters = next;
  }
  return clusters;
}

/** 원래 메시의 꼭짓점을 함께 쓰고 삼각형만 고른 도형 */
function subsetGeometry(source: THREE.BufferGeometry, indices: number[]): THREE.BufferGeometry {
  const geometry = new THREE.BufferGeometry();
  for (const [name, attribute] of Object.entries(source.attributes)) {
    geometry.setAttribute(name, attribute);
  }
  geometry.setIndex(indices);
  return geometry;
}

/**
 * 방 모델을 단계별 물체로 나눈다. 모델 파일은 그대로 두고 소품 메시를 떨어진 조각으로 쪼갠다.
 * keepObject는 이 실험을 맡은 물체라 처음부터 보여 준다.
 */
export function createRoomStages(
  model: THREE.Group,
  stages: readonly RoomStage[],
  options: {
    renderer: THREE.WebGLRenderer;
    keepObject?: THREE.Object3D | null;
    reducedMotion: boolean;
  },
): RoomStages {
  model.updateMatrixWorld(true);
  const states: StageState[] = stages.map(() => ({ pieces: [], covers: [] }));
  const areas: (CoverArea & { stage: number })[] = [];
  const added = new THREE.Group();
  const boxOf = (object: THREE.Object3D) => new THREE.Box3().setFromObject(object);
  const named = (name: string) =>
    model.children.find((child) => child.name.startsWith("INT_") && child.name.endsWith(name));

  const stagedObjects = new Map<THREE.Object3D, number>();
  stages.forEach(({ nodes = [] }, stage) => {
    for (const name of nodes) {
      const object = named(name);
      if (object && object !== options.keepObject) stagedObjects.set(object, stage);
    }
  });
  /** 처음부터 있는 물체의 그림자 자리 */
  const fixed = model.children
    .filter((child) => child.name.startsWith("INT_") && !stagedObjects.has(child))
    .map((child) => shadowBox(boxOf(child)));

  // 1. 소품 메시를 조각으로 나눠 단계에 배정한다. 배정되지 않은 조각은 원래 메시에 남는다.
  const parts: SplitPart[][] = stages.map(() => []);
  for (const root of model.children.filter((child) => child.name.endsWith("_Props"))) {
    root.traverse((object) => {
      const mesh = object as THREE.Mesh;
      if (!mesh.isMesh) return;
      const rest: number[] = [];
      for (const component of findComponents(mesh.geometry)) {
        let region: RoomStageRegion | undefined;
        const stage = stages.findIndex(({ regions = [] }) => {
          region = regions.find((candidate) => inRegion(component.box, candidate));
          return region !== undefined;
        });
        if (region) parts[stage]!.push({ ...component, mesh, region });
        else {
          rest.push(...component.indices);
          if (component.box.min.y < 0.2) fixed.push(shadowBox(component.box));
        }
      }
      mesh.geometry.setIndex(rest);
    });
  }
  parts.forEach((own, stage) => {
    for (const cluster of clusterParts(own)) {
      const pivot = cluster.box.getCenter(new THREE.Vector3()).setY(cluster.box.min.y);
      const group = new THREE.Group();
      group.position.copy(pivot);
      for (const mesh of new Set(cluster.parts.map((part) => part.mesh))) {
        const indices = cluster.parts.flatMap((part) => (part.mesh === mesh ? part.indices : []));
        const piece = new THREE.Mesh(subsetGeometry(mesh.geometry, indices), mesh.material);
        piece.position.copy(pivot).negate();
        group.add(piece);
      }
      added.add(group);
      states[stage]!.pieces.push({ object: group, scale: new THREE.Vector3(1, 1, 1) });
      // 선반 속 작은 물건은 바닥·벽에 그림자를 남기지 않는다.
      const { maxSize, shadow } = cluster.parts[0]!.region;
      if (maxSize === undefined) {
        areas.push(...coverAreas(cluster.box, shadow).map((area) => ({ ...area, stage })));
      }
    }
  });

  // 2. 이름이 있는 물체(연구원·화이트보드)
  for (const [object, stage] of stagedObjects) {
    states[stage]!.pieces.push({ object, scale: object.scale.clone() });
    areas.push(...coverAreas(boxOf(object)).map((area) => ({ ...area, stage })));
  }

  // 3. 빈자리의 그림자 덮개. 만들지 못해도 물체는 단계대로 들어온다.
  const shell = model.children.find((child) => child.name.endsWith("_Shell"));
  if (shell) {
    try {
      createCovers(options.renderer, shell, areas, fixed).forEach((cover, i) => {
        added.add(cover);
        states[areas[i]!.stage]!.covers.push(cover.material);
      });
    } catch (err) {
      if (import.meta.env?.DEV) console.warn("[S13] 빈자리의 그림자를 가리지 못했습니다.", err);
    }
  }
  model.add(added);

  let current = stages.length;
  let queue: { stage: number; startsAt: number }[] = [];

  /** amount: 0이면 없음, 1이면 다 들어옴 */
  function apply(stage: number, amount: number): void {
    const { pieces, covers } = states[stage]!;
    const size = amount >= 1 ? 1 : Math.max(0.001, easeOutBack(amount));
    for (const { object, scale } of pieces) {
      object.visible = amount > 0;
      object.scale.copy(scale).multiplyScalar(size);
    }
    for (const material of covers) {
      material.opacity = Math.max(0, 1 - amount * 1.6);
      material.visible = material.opacity > 0;
    }
  }

  function jumpTo(stage: number): void {
    current = stage;
    queue = [];
    states.forEach((_, i) => apply(i, i < stage ? 1 : 0));
  }

  return {
    jumpTo,
    setStage(stage, nowMs) {
      if (options.reducedMotion || stage < current) {
        jumpTo(stage);
        return;
      }
      for (; current < stage; current += 1) {
        const last = queue.at(-1);
        const startsAt = Math.max(nowMs, last ? last.startsAt + STAGGER_MS : 0);
        queue.push({ stage: current, startsAt });
      }
    },
    update(nowMs) {
      queue = queue.filter(({ stage, startsAt }) => {
        if (nowMs < startsAt) return true;
        const amount = Math.min(1, (nowMs - startsAt) / ENTER_MS);
        apply(stage, amount);
        return amount < 1;
      });
    },
  };
}
