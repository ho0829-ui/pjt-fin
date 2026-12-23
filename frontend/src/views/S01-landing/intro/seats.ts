import * as THREE from "three";

/** 한 덩어리로 지어질 물체(건물 한 채, 나무 한 그루)의 바닥 중심과 높이 */
interface Seat {
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
  minY: number;
  maxY: number;
}

/** 이보다 넓은 조각(길, 광장)은 건물끼리 이어 붙이는 다리가 되지 않게 따로 둔다. */
const MAX_FOOTPRINT = 70;
/** 이보다 얇고 넓은 조각은 건물이 아니라 땅이다. */
const SLAB_HEIGHT = 3;
const CELL = 24;

class Groups {
  private readonly parent: Uint32Array;
  constructor(count: number) {
    this.parent = Uint32Array.from({ length: count }, (_, i) => i);
  }
  find(i: number): number {
    const { parent } = this;
    while (parent[i] !== i) {
      parent[i] = parent[parent[i]!]!;
      i = parent[i]!;
    }
    return i;
  }
  join(a: number, b: number): void {
    const [x, y] = [this.find(a), this.find(b)];
    if (x !== y) this.parent[Math.max(x, y)] = Math.min(x, y);
  }
}

/**
 * 합쳐진 모델에서 건물을 한 채씩 알아내, 꼭짓점마다 `aSeat`(바닥 중심 x·z, 높이)를 붙인다.
 * 이어진 면끼리 먼저 묶고, 바닥이 겹치는 조각(본체 위의 옥상·난간)을 한 채로 합친다.
 * 건물이 기울지 않고 통째로 지어지게 하는 데 쓴다. 넓은 바닥판은 높이를 0으로 적어 땅으로 다루게 한다. 모델은 움직이지 않은 상태여야 한다.
 */
export function addSeats(geometry: THREE.BufferGeometry, matrixWorld: THREE.Matrix4): number {
  const position = geometry.getAttribute("position");
  const { count } = position;
  const points = new Float32Array(count * 3);
  const point = new THREE.Vector3();
  const groups = new Groups(count);
  // 면이 달라 나뉜 꼭짓점도 같은 자리면 이어진 것으로 본다(1cm 격자).
  const seen = new Map<number, number>();
  for (let i = 0; i < count; i++) {
    point
      .fromBufferAttribute(position, i)
      .applyMatrix4(matrixWorld)
      .toArray(points, i * 3);
    const key =
      (Math.round(point.x * 100) + 1e5) * 4e10 +
      (Math.round(point.z * 100) + 1e5) * 2e5 +
      (Math.round(point.y * 100) + 1e4);
    const twin = seen.get(key);
    if (twin === undefined) seen.set(key, i);
    else groups.join(i, twin);
  }
  const index = geometry.getIndex();
  const corners = index ? index.count : count;
  const at = (i: number) => (index ? index.getX(i) : i);
  for (let i = 0; i + 2 < corners; i += 3) {
    groups.join(at(i), at(i + 1));
    groups.join(at(i), at(i + 2));
  }

  const parts = new Map<number, Seat>();
  for (let i = 0; i < count; i++) {
    const root = groups.find(i);
    const [x, y, z] = [points[i * 3]!, points[i * 3 + 1]!, points[i * 3 + 2]!];
    const part = parts.get(root);
    if (!part) parts.set(root, { minX: x, maxX: x, minZ: z, maxZ: z, minY: y, maxY: y });
    else {
      part.minX = Math.min(part.minX, x);
      part.maxX = Math.max(part.maxX, x);
      part.minZ = Math.min(part.minZ, z);
      part.maxZ = Math.max(part.maxZ, z);
      part.minY = Math.min(part.minY, y);
      part.maxY = Math.max(part.maxY, y);
    }
  }

  const isWide = (part: Seat) =>
    part.maxX - part.minX > MAX_FOOTPRINT || part.maxZ - part.minZ > MAX_FOOTPRINT;
  const cells = new Map<string, number[]>();
  for (const [root, part] of parts) {
    if (isWide(part)) continue;
    for (let cx = Math.floor(part.minX / CELL); cx <= Math.floor(part.maxX / CELL); cx++) {
      for (let cz = Math.floor(part.minZ / CELL); cz <= Math.floor(part.maxZ / CELL); cz++) {
        const key = `${cx}:${cz}`;
        const cell = cells.get(key) ?? [];
        for (const other of cell) {
          const seat = parts.get(other)!;
          const overlapX = Math.min(part.maxX, seat.maxX) - Math.max(part.minX, seat.minX);
          const overlapZ = Math.min(part.maxZ, seat.maxZ) - Math.max(part.minZ, seat.minZ);
          if (overlapX > 0.05 && overlapZ > 0.05) groups.join(root, other);
        }
        cell.push(root);
        cells.set(key, cell);
      }
    }
  }

  const seats = new Map<number, Seat>();
  for (const [root, part] of parts) {
    const top = groups.find(root);
    const seat = seats.get(top);
    if (!seat) seats.set(top, { ...part });
    else {
      seat.minX = Math.min(seat.minX, part.minX);
      seat.maxX = Math.max(seat.maxX, part.maxX);
      seat.minZ = Math.min(seat.minZ, part.minZ);
      seat.maxZ = Math.max(seat.maxZ, part.maxZ);
      seat.minY = Math.min(seat.minY, part.minY);
      seat.maxY = Math.max(seat.maxY, part.maxY);
    }
  }
  const data = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) {
    const seat = seats.get(groups.find(i))!;
    data[i * 3] = (seat.minX + seat.maxX) / 2;
    data[i * 3 + 1] = (seat.minZ + seat.maxZ) / 2;
    const slab = isWide(seat) && seat.maxY - seat.minY < SLAB_HEIGHT;
    data[i * 3 + 2] = slab ? 0 : Math.max(seat.maxY, 0.1);
  }
  geometry.setAttribute("aSeat", new THREE.BufferAttribute(data, 3));
  return seats.size;
}

/** 물체 전체(연구동 한 채와 그 부품)를 한 덩어리로 짓는다. */
export function addSharedSeat(geometry: THREE.BufferGeometry, box: THREE.Box3): void {
  const { count } = geometry.getAttribute("position");
  const center = box.getCenter(new THREE.Vector3());
  const data = new Float32Array(count * 3);
  for (let i = 0; i < count; i++) data.set([center.x, center.z, Math.max(box.max.y, 0.1)], i * 3);
  geometry.setAttribute("aSeat", new THREE.BufferAttribute(data, 3));
}
