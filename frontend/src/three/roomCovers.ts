import * as THREE from "three";

/**
 * 방의 조명은 텍스처에 구워져 있어, 물체만 숨기면 바닥과 벽에 검은 자국이 남는다.
 * 바닥·벽을 정면에서 한 번 찍고, 물체가 있던 자리를 둘레의 색과 무늬로 메운 그림을 만들어
 * 그 자리에 얇게 덮는다.
 */

export type Surface = "floor" | "wallX" | "wallZ";

export interface CoverArea {
  surface: Surface;
  min: THREE.Vector3;
  max: THREE.Vector3;
}

/** 두 벽은 x = -6, z = -6에 있고 방은 +6에서 트여 있다. */
const WALL = -6;
const ROOM_EDGE = 6;
const WALL_TOP = 4.2;
/** 바닥 타일과 깔개(0.024~0.03) 바로 위 */
const FLOOR_COVER_Y = 0.036;
/** 벽에서 걸레받이보다 살짝 앞 */
const WALL_COVER_GAP = 0.07;
/** 구워진 빛이 +x에서 비스듬히 들어와 그림자가 -x로 눕는다. 물체 높이에 대한 그림자 길이. */
const SHADOW_SLOPE = 1.35;
const MAX_SHADOW = 2.4;
const CONTACT_MARGIN = 0.45;
const WALL_MARGIN = 0.75;
/** 이 안쪽에 있는 물체는 벽에도 그림자를 남긴다 */
const NEAR_WALL = 0.95;

const MAP_SIZE = 512;
const MAP_MIN = -6.7;
const MAP_SPAN = 13.4;
/** 가리개 둘레에서 옅어지는 비율 */
const FEATHER = 0.2;

/** 바닥에 닿은 자리와 누운 그림자를 함께 담는 상자. shadow로 그림자 길이를 줄인다. */
export function shadowBox(box: THREE.Box3, shadow = 1): THREE.Box3 {
  const grown = box.clone().expandByScalar(CONTACT_MARGIN);
  grown.min.x -= Math.min(MAX_SHADOW, (box.max.y - box.min.y) * SHADOW_SLOPE) * shadow;
  return grown;
}

/** 물체가 그림자를 남긴 바닥과 벽 */
export function coverAreas(box: THREE.Box3, shadow = 1): CoverArea[] {
  const areas: CoverArea[] = [];
  if (box.min.y < 0.2) areas.push({ surface: "floor", ...shadowBox(box, shadow) });
  const wall = box.clone().expandByScalar(WALL_MARGIN);
  if (box.min.x < WALL + NEAR_WALL) areas.push({ surface: "wallX", ...wall });
  if (box.min.z < WALL + NEAR_WALL) areas.push({ surface: "wallZ", ...wall });
  return areas.map(({ surface, min, max }) => ({ surface, min: min.clone(), max: max.clone() }));
}

/** 월드 좌표 → 그림의 uv. 벽은 방 안에서 바라본 방향이다. */
function surfaceUv(surface: Surface, x: number, y: number, z: number): [number, number] {
  const across = (value: number) => (value - MAP_MIN) / MAP_SPAN;
  if (surface === "floor") return [across(x), 1 - across(z)];
  return [surface === "wallX" ? 1 - across(z) : across(x), y / WALL_TOP];
}

/** 바로 앞의 얇은 층만 담아 천장 보와 가구가 가리지 않는다. */
function surfaceCamera(surface: Surface): THREE.OrthographicCamera {
  const half = MAP_SPAN / 2;
  const camera =
    surface === "floor"
      ? new THREE.OrthographicCamera(-half, half, half, -half, 0, 1)
      : new THREE.OrthographicCamera(-half, half, WALL_TOP, 0, 0, 1);
  if (surface === "floor") {
    camera.position.set(0, 0.06, 0);
    camera.up.set(0, 0, -1);
    camera.lookAt(0, -1, 0);
  } else if (surface === "wallX") {
    camera.position.set(WALL + 0.1, 0, 0);
    camera.lookAt(WALL - 1, 0, 0);
  } else {
    camera.position.set(0, 0, WALL + 0.1);
    camera.lookAt(0, 0, WALL - 1);
  }
  camera.updateMatrixWorld();
  return camera;
}

/** 정사각형 그림의 화소 범위(양 끝 포함) */
export interface PixelRect {
  x0: number;
  x1: number;
  y0: number;
  y1: number;
}

function pixelRect({ surface, min, max }: CoverArea): PixelRect {
  const [u0, v0] = surfaceUv(surface, min.x, min.y, min.z);
  const [u1, v1] = surfaceUv(surface, max.x, max.y, max.z);
  const pixel = (value: number) =>
    Math.min(MAP_SIZE - 1, Math.max(0, Math.round(value * MAP_SIZE)));
  return {
    x0: pixel(Math.min(u0, u1)),
    x1: pixel(Math.max(u0, u1)),
    y0: pixel(Math.min(v0, v1)),
    y1: pixel(Math.max(v0, v1)),
  };
}

function forEachPixel(rect: PixelRect, size: number, visit: (index: number) => void): void {
  for (let y = rect.y0; y <= rect.y1; y += 1) {
    for (let x = rect.x0; x <= rect.x1; x += 1) visit(y * size + x);
  }
}

/**
 * 빈 화소를 둘레의 색으로 부드럽게 메운다(반씩 줄였다가 다시 키우기).
 * pixels는 rgb와 무게(0이면 빈 화소)를 담은, 한 변이 2의 거듭제곱인 정사각형 그림이다.
 */
export function fillHoles(pixels: Float32Array, size: number): Float32Array {
  if (size === 1) return pixels;
  const half = size / 2;
  const small = new Float32Array(half * half * 4);
  for (let i = 0; i < size * size; i += 1) {
    const x = i % size;
    const y = (i - x) / size;
    const to = ((y >> 1) * half + (x >> 1)) * 4;
    const weight = pixels[i * 4 + 3]!;
    for (let c = 0; c < 3; c += 1) small[to + c]! += pixels[i * 4 + c]! * weight;
    small[to + 3]! += weight;
  }
  for (let i = 0; i < small.length; i += 4) {
    const weight = small[i + 3]!;
    if (weight > 0) for (let c = 0; c < 3; c += 1) small[i + c]! /= weight;
    small[i + 3] = Math.min(1, weight);
  }
  const filled = fillHoles(small, half);
  const out = pixels.slice();
  const near = (value: number) => Math.min(half - 1, Math.max(0, value / 2 - 0.25));
  for (let i = 0; i < size * size; i += 1) {
    if (pixels[i * 4 + 3]! > 0) continue;
    const x = near(i % size);
    const y = near(Math.floor(i / size));
    const x0 = Math.floor(x);
    const y0 = Math.floor(y);
    const x1 = Math.min(half - 1, x0 + 1);
    const y1 = Math.min(half - 1, y0 + 1);
    for (let c = 0; c < 3; c += 1) {
      const at = (px: number, py: number) => filled[(py * half + px) * 4 + c]!;
      const top = THREE.MathUtils.lerp(at(x0, y0), at(x1, y0), x - x0);
      const bottom = THREE.MathUtils.lerp(at(x0, y1), at(x1, y1), x - x0);
      out[i * 4 + c] = THREE.MathUtils.lerp(top, bottom, y - y0);
    }
    out[i * 4 + 3] = 1;
  }
  return out;
}

/**
 * 메운 자리에 바닥 무늬(타일 줄·나뭇결)를 이어 준다. 둘레 무늬와 가장 잘 맞는 깨끗한 바닥을 찾아
 * 밝기는 메운 색을 따르고 무늬만 옮긴다. 온전한 자리가 없으면 메운 색 그대로 둔다.
 */
export function copyDetail(
  source: Float32Array,
  filled: Float32Array,
  hole: PixelRect,
  size: number,
): void {
  const { x0, x1, y0, y1 } = hole;
  const known = (x: number, y: number) =>
    x >= 0 && y >= 0 && x < size && y < size && source[(y * size + x) * 4 + 3]! > 0;
  const light = (x: number, y: number) => {
    const i = (y * size + x) * 4;
    return source[i]! + source[i + 1]! + source[i + 2]!;
  };
  // 구멍 바로 바깥 한 바퀴. 여기 무늬가 이어져야 자연스럽다.
  const gap = 3;
  const rim: [number, number][] = [];
  const addRim = (x: number, y: number) => {
    if (known(x, y)) rim.push([x, y]);
  };
  for (let x = x0 - gap; x <= x1 + gap; x += 2) [y0 - gap, y1 + gap].forEach((y) => addRim(x, y));
  for (let y = y0 - gap; y <= y1 + gap; y += 2) [x0 - gap, x1 + gap].forEach((x) => addRim(x, y));

  const missingAt = (dx: number, dy: number) => {
    let missing = 0;
    let total = 0;
    for (let y = y0; y <= y1; y += 6) {
      for (let x = x0; x <= x1; x += 6) {
        total += 1;
        if (!known(x + dx, y + dy)) missing += 1;
      }
    }
    return missing / total;
  };

  /** 전체 밝기 차이는 빼고 무늬 차이만 본다. 빈 곳이 많을수록 불리하다. */
  const costAt = (dx: number, dy: number) => {
    if (x0 + dx < 0 || y0 + dy < 0 || x1 + dx >= size || y1 + dy >= size) return Infinity;
    const missing = missingAt(dx, dy);
    if (missing > 0.4) return Infinity;
    let sum = 0;
    let square = 0;
    let count = 0;
    for (const [x, y] of rim) {
      if (!known(x + dx, y + dy)) continue;
      const difference = light(x, y) - light(x + dx, y + dy);
      sum += difference;
      square += difference * difference;
      count += 1;
    }
    return count < 8 ? Infinity : square / count - (sum / count) ** 2 + missing * 0.05;
  };
  let best: readonly [number, number] | undefined;
  let bestCost = Infinity;
  const search = ([cx, cy]: readonly [number, number], reach: number, step: number) => {
    for (let dy = cy - reach; dy <= cy + reach; dy += step) {
      for (let dx = cx - reach; dx <= cx + reach; dx += step) {
        const cost = costAt(dx, dy);
        if (cost < bestCost) {
          bestCost = cost;
          best = [dx, dy];
        }
      }
    }
    return best;
  };
  // 넓게 훑고 가장 나은 자리 둘레만 자세히 본다.
  const rough = search([0, 0], size - (size % 5), 5);
  const found = rough && search(rough, 4, 1);
  if (!found) return;

  const [dx, dy] = found;
  const radius = 8;
  for (let y = y0; y <= y1; y += 1) {
    for (let x = x0; x <= x1; x += 1) {
      const to = (y * size + x) * 4;
      if (source[to + 3]! > 0 || !known(x + dx, y + dy)) continue;
      // 가까운 둘레 평균에 대한 밝기 비율이 무늬다.
      let sum = 0;
      let count = 0;
      for (let oy = -radius; oy <= radius; oy += radius) {
        for (let ox = -radius; ox <= radius; ox += radius) {
          if (!known(x + dx + ox, y + dy + oy)) continue;
          sum += light(x + dx + ox, y + dy + oy);
          count += 1;
        }
      }
      const ratio = THREE.MathUtils.clamp((light(x + dx, y + dy) * count) / sum, 0.7, 1.15);
      for (let c = 0; c < 3; c += 1) filled[to + c]! *= ratio;
    }
  }
}

const linearToSrgb = (value: number) =>
  value <= 0.0031308 ? Math.max(value, 0) * 12.92 : 1.055 * value ** (1 / 2.4) - 0.055;

function photograph(
  renderer: THREE.WebGLRenderer,
  shell: THREE.Object3D,
  surface: Surface,
): Float32Array {
  const target = new THREE.WebGLRenderTarget(MAP_SIZE, MAP_SIZE, { type: THREE.FloatType });
  const pixels = new Float32Array(MAP_SIZE * MAP_SIZE * 4);
  const scene = new THREE.Scene();
  const parent = shell.parent;
  const clearColor = renderer.getClearColor(new THREE.Color());
  const clearAlpha = renderer.getClearAlpha();
  try {
    scene.add(shell);
    // 창문처럼 뚫린 곳은 알파 0으로 남겨 덮개에서도 뚫어 둔다.
    renderer.setClearColor(0, 0);
    renderer.setRenderTarget(target);
    renderer.clear();
    renderer.render(scene, surfaceCamera(surface));
    renderer.readRenderTargetPixels(target, 0, 0, MAP_SIZE, MAP_SIZE, pixels);
  } finally {
    renderer.setRenderTarget(null);
    renderer.setClearColor(clearColor, clearAlpha);
    parent?.add(shell);
    target.dispose();
  }
  return pixels;
}

function cleanMap(
  original: Float32Array,
  surface: Surface,
  areas: CoverArea[],
  fixed: readonly THREE.Box3[],
): THREE.DataTexture {
  // 색과 무늬를 가져올 수 있는 화소만 남긴다: 방 안이고, 그림자가 없는 곳.
  const usable = original.slice();
  const edge = Math.round(((WALL - MAP_MIN) / MAP_SPAN) * MAP_SIZE) + 2;
  for (let i = 0; i < MAP_SIZE * MAP_SIZE; i += 1) {
    const x = i % MAP_SIZE;
    const y = Math.floor(i / MAP_SIZE);
    const outside =
      Math.min(x, MAP_SIZE - 1 - x) < edge ||
      (surface === "floor" && Math.min(y, MAP_SIZE - 1 - y) < edge);
    const light = usable[i * 4]! + usable[i * 4 + 1]! + usable[i * 4 + 2]!;
    usable[i * 4 + 3] = !outside && original[i * 4 + 3]! > 0.5 && light > 0.15 ? 1 : 0;
  }
  const holes = areas.map(pixelRect);
  const inHole = new Uint8Array(MAP_SIZE * MAP_SIZE);
  for (const hole of holes) {
    forEachPixel(hole, MAP_SIZE, (i) => {
      inHole[i] = 1;
      usable[i * 4 + 3] = 0;
    });
  }
  if (surface === "floor") {
    for (const { min, max } of fixed) {
      forEachPixel(pixelRect({ surface, min, max }), MAP_SIZE, (i) => (usable[i * 4 + 3] = 0));
    }
  }

  const filled = fillHoles(usable, MAP_SIZE);
  if (surface === "floor") {
    for (const hole of holes) copyDetail(usable, filled, hole, MAP_SIZE);
  }

  // 메운 자리 밖은 원래 화소를 그대로 써서, 가리개가 겹쳐도 티가 나지 않게 한다.
  const data = new Uint8Array(MAP_SIZE * MAP_SIZE * 4).fill(255);
  for (let i = 0; i < MAP_SIZE * MAP_SIZE; i += 1) {
    const from = inHole[i] ? filled : original;
    for (let c = 0; c < 3; c += 1) {
      data[i * 4 + c] = Math.round(Math.min(1, linearToSrgb(from[i * 4 + c]!)) * 255);
    }
    if (original[i * 4 + 3]! < 0.5) data[i * 4 + 3] = 0;
  }
  const map = new THREE.DataTexture(data, MAP_SIZE, MAP_SIZE);
  map.colorSpace = THREE.SRGBColorSpace;
  map.magFilter = THREE.LinearFilter;
  map.minFilter = THREE.LinearFilter;
  map.needsUpdate = true;
  return map;
}

/** 가장자리가 옅어지는 네모 */
function createFeatherMap(): THREE.DataTexture {
  const size = 64;
  const data = new Uint8Array(size * size * 4);
  for (let i = 0; i < size * size; i += 1) {
    const x = i % size;
    const y = Math.floor(i / size);
    const t = Math.min(1, Math.min(x, y, size - 1 - x, size - 1 - y) / (size * FEATHER));
    data.fill(Math.round(t * t * (3 - 2 * t) * 255), i * 4, i * 4 + 4);
  }
  const map = new THREE.DataTexture(data, size, size);
  map.magFilter = THREE.LinearFilter;
  map.minFilter = THREE.LinearFilter;
  map.channel = 1;
  map.needsUpdate = true;
  return map;
}

function coverGeometry({ surface, min, max }: CoverArea): THREE.BufferGeometry {
  // 옅어지는 둘레가 메운 자리 밖에 놓이게 넓힌다.
  const extra = max
    .clone()
    .sub(min)
    .multiplyScalar(FEATHER / (1 - 2 * FEATHER));
  const outerMin = min.clone().sub(extra);
  const outerMax = max.clone().add(extra);
  // 방 밖으로 나가는 쪽은 잘라 내고, 잘린 가장자리는 옅어지지 않게 uv1은 자르기 전 크기로 잡는다.
  const low = new THREE.Vector3(WALL - 0.2, 0, WALL - 0.2);
  const high = new THREE.Vector3(ROOM_EDGE, WALL_TOP, ROOM_EDGE);
  const a = outerMin.clone().clamp(low, high);
  const b = outerMax.clone().clamp(low, high);
  const wall = WALL + WALL_COVER_GAP;
  const corners: [number, number, number][] =
    surface === "floor"
      ? [
          [a.x, FLOOR_COVER_Y, b.z],
          [b.x, FLOOR_COVER_Y, b.z],
          [b.x, FLOOR_COVER_Y, a.z],
          [a.x, FLOOR_COVER_Y, a.z],
        ]
      : surface === "wallX"
        ? [
            [wall, a.y, b.z],
            [wall, a.y, a.z],
            [wall, b.y, a.z],
            [wall, b.y, b.z],
          ]
        : [
            [a.x, a.y, wall],
            [b.x, a.y, wall],
            [b.x, b.y, wall],
            [a.x, b.y, wall],
          ];
  const part = (value: number, axis: "x" | "y" | "z") =>
    (value - outerMin[axis]) / (outerMax[axis] - outerMin[axis]);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(corners.flat(), 3));
  geometry.setAttribute(
    "uv",
    new THREE.Float32BufferAttribute(
      corners.flatMap(([x, y, z]) => surfaceUv(surface, x, y, z)),
      2,
    ),
  );
  geometry.setAttribute(
    "uv1",
    new THREE.Float32BufferAttribute(
      corners.flatMap(([x, y, z]) => [
        surface === "wallX" ? part(z, "z") : part(x, "x"),
        surface === "floor" ? part(z, "z") : part(y, "y"),
      ]),
      2,
    ),
  );
  geometry.setIndex([0, 1, 2, 0, 2, 3]);
  return geometry;
}

/**
 * 자리마다 덮개 하나를 만든다. 결과의 순서는 areas와 같다.
 * fixed는 처음부터 있는 물체의 그림자 자리라, 색과 무늬를 가져오는 데 쓰지 않는다.
 */
export function createCovers(
  renderer: THREE.WebGLRenderer,
  shell: THREE.Object3D,
  areas: readonly CoverArea[],
  fixed: readonly THREE.Box3[],
): THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>[] {
  const alphaMap = createFeatherMap();
  const maps = new Map<Surface, THREE.Texture>();
  for (const surface of new Set(areas.map((area) => area.surface))) {
    const own = areas.filter((area) => area.surface === surface);
    maps.set(surface, cleanMap(photograph(renderer, shell, surface), surface, own, fixed));
  }
  return areas.map((area) => {
    const cover = new THREE.Mesh(
      coverGeometry(area),
      new THREE.MeshBasicMaterial({
        map: maps.get(area.surface)!,
        alphaMap,
        transparent: true,
        depthWrite: false,
        toneMapped: false,
        fog: false,
      }),
    );
    // 유리·홀로그램보다 먼저 그린다.
    cover.renderOrder = -1;
    return cover;
  });
}
