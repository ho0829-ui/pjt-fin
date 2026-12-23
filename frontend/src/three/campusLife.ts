import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

import { createCampusCrowd, type CrowdPose } from "./campusCrowd";
import { createCampusPedestrians, CROSSWALK } from "./campusPedestrians";
import { createCampusSports, type PlayerPose } from "./campusSports";
import { type Axis, createCampusTraffic } from "./campusTraffic";
import { readCssTokenColor } from "./tokens";

/** 캠퍼스를 움직이게 하는 것들: 자동차, 사람, 자전거와 보드, 신호등. 모두 인스턴스로 그린다. */
export interface CampusLife {
  readonly group: THREE.Group;
  update(nowMs: number): void;
  setNight(night: boolean): void;
}

type Vec3 = readonly [number, number, number];
interface Part {
  size: Vec3;
  at: Vec3;
  color: string;
  /** 위쪽을 좁혀 유리창을 기울인다. */
  taper?: Vec3;
  /** 앞뒤로 기울인 각도(rad) */
  tilt?: number;
  /** 상자 대신 옆에서 보이는 바퀴. size는 [두께, 지름, 지름]이다. */
  wheel?: boolean;
}

const WHITE = "--paint-white";
const GLASS = "--paint-glass";
const TIRE = "--paint-tire";

interface VehicleKind {
  length: number;
  /** 도로에 나오는 대수 */
  count: number;
  paints: readonly string[];
  /** 차마다 색이 다른 차체 */
  body: Part[];
  /** 유리·바퀴처럼 색이 정해진 부분 */
  trim: Part[];
  /** 전조등 높이와 좌우 간격 */
  lights: { y: number; x: number };
}

const wheels = (z: number, x = 0.86, r = 0.36): Part[] =>
  [z, -z].flatMap((at) =>
    [x, -x].map((side) => ({ size: [0.22, r * 2, r * 2], at: [side, r, at], color: TIRE }) as Part),
  );

/** 차체 + 창 + 지붕으로 된 승용차 계열 */
function passenger(
  length: number,
  height: number,
  cabin: { length: number; z: number; height: number },
  rest: Pick<VehicleKind, "count" | "paints">,
  extra: { body?: Part[]; trim?: Part[] } = {},
): VehicleKind {
  const top = 0.35 + height;
  return {
    length,
    ...rest,
    body: [
      { size: [1.8, height, length], at: [0, 0.35 + height / 2, 0], color: WHITE },
      {
        size: [1.4, 0.1, cabin.length * 0.74],
        at: [0, top + cabin.height + 0.03, cabin.z - cabin.length * 0.05],
        color: WHITE,
      },
      ...(extra.body ?? []),
    ],
    trim: [
      {
        size: [1.66, cabin.height, cabin.length],
        at: [0, top + cabin.height / 2, cabin.z],
        taper: [0.86, 1, 0.76],
        color: GLASS,
      },
      ...wheels(length * 0.31),
      ...(extra.trim ?? []),
    ],
    lights: { y: 0.35 + height * 0.62, x: 0.62 },
  };
}

const COMMON = ["white", "silver", "gray", "black", "navy", "red", "sky"].map(
  (c) => `--paint-${c}`,
);
const LIVELY = ["yellow", "mint", "red", "sky", "orange", "white", "burgundy", "green"].map(
  (c) => `--paint-${c}`,
);

const VEHICLES: readonly VehicleKind[] = [
  // 세단
  passenger(4.4, 0.68, { length: 2.3, z: -0.15, height: 0.58 }, { count: 11, paints: COMMON }),
  // 소형차
  passenger(3.5, 0.72, { length: 2.2, z: -0.4, height: 0.68 }, { count: 9, paints: LIVELY }),
  // SUV
  passenger(
    4.6,
    0.95,
    { length: 3.1, z: -0.55, height: 0.7 },
    {
      count: 7,
      paints: [
        "--paint-black",
        "--paint-white",
        "--paint-green",
        "--paint-burgundy",
        "--paint-gray",
      ],
    },
  ),
  // 택시
  passenger(
    4.4,
    0.68,
    { length: 2.3, z: -0.15, height: 0.58 },
    { count: 4, paints: ["--paint-orange", "--paint-silver", "--paint-orange"] },
    { trim: [{ size: [0.9, 0.26, 0.4], at: [0, 1.85, -0.25], color: "--paint-yellow" }] },
  ),
  // 픽업트럭
  passenger(
    5.2,
    0.8,
    { length: 1.8, z: 0.45, height: 0.68 },
    { count: 3, paints: ["--paint-red", "--paint-navy", "--paint-silver"] },
    { trim: [{ size: [1.5, 0.06, 1.9], at: [0, 1.17, -1.55], color: TIRE }] },
  ),
  // 승합차
  {
    length: 5,
    count: 4,
    paints: ["--paint-white", "--paint-yellow", "--paint-gray", "--paint-mint"],
    body: [
      { size: [1.9, 0.95, 5], at: [0, 0.85, 0], color: WHITE },
      { size: [1.84, 0.4, 4.2], at: [0, 2.1, -0.35], color: WHITE },
    ],
    trim: [
      { size: [1.8, 0.62, 4.55], at: [0, 1.62, -0.18], taper: [1, 1, 0.94], color: GLASS },
      ...wheels(1.6, 0.92),
    ],
    lights: { y: 0.85, x: 0.68 },
  },
  // 화물차: 짐칸은 흰색, 운전석만 칠한다
  {
    length: 7,
    count: 4,
    paints: ["--paint-navy", "--paint-orange", "--paint-green", "--paint-white"],
    body: [{ size: [2, 1.7, 1.7], at: [0, 1.35, 2.6], color: WHITE }],
    trim: [
      { size: [2.2, 2.4, 4.9], at: [0, 2, -0.95], color: WHITE },
      { size: [1.84, 0.7, 0.2], at: [0, 1.75, 3.42], color: GLASS },
      { size: [2.04, 0.6, 0.8], at: [0, 1.75, 2.75], color: GLASS },
      { size: [1.7, 0.35, 6.6], at: [0, 0.62, 0], color: TIRE },
      ...wheels(2.3, 0.95, 0.46),
    ],
    lights: { y: 0.8, x: 0.72 },
  },
  // 시내버스
  {
    length: 9.8,
    count: 4,
    paints: ["--paint-bus-blue", "--paint-bus-green", "--paint-red"],
    body: [
      { size: [2.4, 1.15, 9.8], at: [0, 0.95, 0], color: WHITE },
      { size: [2.4, 0.42, 9.8], at: [0, 2.72, 0], color: WHITE },
    ],
    trim: [
      { size: [2.3, 1, 9.7], at: [0, 2.02, 0], color: GLASS },
      { size: [1.5, 0.3, 2.2], at: [0, 3.05, -2], color: WHITE },
      { size: [1.5, 0.3, 1.4], at: [0, 3.05, 2.2], color: WHITE },
      ...wheels(3.1, 1.12, 0.48),
    ],
    lights: { y: 0.8, x: 0.86 },
  },
];

const WALKER_COUNT = 170;
const BIKE_FRAME: readonly Part[] = [
  { size: [0.07, 0.07, 0.78], at: [0, 0.83, 0.08], color: WHITE },
  { size: [0.07, 0.07, 0.78], at: [0, 0.6, -0.02], color: WHITE, tilt: -0.75 },
  { size: [0.07, 0.62, 0.07], at: [0, 0.66, -0.26], color: WHITE, tilt: -0.25 },
  { size: [0.07, 0.75, 0.07], at: [0, 0.74, 0.54], color: WHITE, tilt: -0.3 },
];
const BIKE_TRIM: readonly Part[] = [
  { size: [0.05, 0.76, 0.76], at: [0, 0.38, 0.66], color: TIRE, wheel: true },
  { size: [0.05, 0.76, 0.76], at: [0, 0.38, -0.62], color: TIRE, wheel: true },
  { size: [0.62, 0.06, 0.06], at: [0, 1.12, 0.44], color: TIRE },
  { size: [0.2, 0.08, 0.32], at: [0, 1.0, -0.34], color: TIRE },
];
const BOARD_DECK: readonly Part[] = [
  { size: [0.32, 0.06, 0.95], at: [0, 0.17, 0], color: WHITE },
  { size: [0.32, 0.06, 0.24], at: [0, 0.21, 0.56], color: WHITE, tilt: -0.35 },
  { size: [0.32, 0.06, 0.24], at: [0, 0.21, -0.56], color: WHITE, tilt: 0.35 },
];
const BOARD_TRIM: readonly Part[] = [0.36, -0.36].map((z) => ({
  size: [0.36, 0.13, 0.13],
  at: [0, 0.07, z],
  color: TIRE,
}));

const SHIRTS = ["white", "navy", "red", "mint", "yellow", "gray", "sky", "burgundy", "orange"];
const PANTS = ["navy", "black", "gray", "beige"];
const TEAM_SHIRTS: Record<PlayerPose["sport"], readonly [string, string]> = {
  basketball: ["yellow", "white"],
  futsal: ["red", "sky"],
};
const TEAM_PANTS = ["black", "navy"] as const;
const HAIR = ["black", "tire", "burgundy", "beige"];

/** 조명이 없으므로 면이 향한 쪽에 따라 밝기를 미리 칠한다. */
function buildParts(parts: readonly Part[]): THREE.BufferGeometry {
  const built = parts.map(({ size, at, color, taper, tilt, wheel }) => {
    const geometry = wheel
      ? new THREE.TorusGeometry(size[1] / 2 - size[0], size[0], 4, 12).rotateY(Math.PI / 2)
      : new THREE.BoxGeometry(...size);
    const position = geometry.getAttribute("position") as THREE.BufferAttribute;
    const normal = geometry.getAttribute("normal") as THREE.BufferAttribute;
    const base = readCssTokenColor(color, "light");
    const colors = new Float32Array(position.count * 3);
    for (let i = 0; i < position.count; i += 1) {
      if (taper && position.getY(i) > 0) {
        position.setX(i, position.getX(i) * taper[0]);
        position.setZ(i, position.getZ(i) * taper[2]);
      }
      const shade =
        normal.getY(i) > 0.5 ? 1 : normal.getY(i) < -0.5 ? 0.35 : normal.getZ(i) !== 0 ? 0.66 : 0.8;
      colors.set([base.r * shade, base.g * shade, base.b * shade], i * 3);
    }
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    geometry.deleteAttribute("uv");
    if (tilt) geometry.rotateX(tilt);
    return geometry.translate(...at);
  });
  const merged = mergeGeometries(built);
  for (const geometry of built) geometry.dispose();
  return merged;
}

/** 전조등·후미등과 도로에 비친 불빛. 더하기 혼합이라 검은색이 투명이다. */
function buildLights({ length, lights: { x, y } }: VehicleKind): THREE.BufferGeometry {
  const front = readCssTokenColor("--light-head", "light");
  const rear = readCssTokenColor("--light-tail", "light");
  const positions: number[] = [];
  const colors: number[] = [];
  const quad = (corners: readonly Vec3[], color: THREE.Color, gains: readonly number[]) => {
    for (const i of [0, 1, 2, 0, 2, 3]) {
      positions.push(...corners[i]!);
      const gain = gains[i]!;
      colors.push(color.r * gain, color.g * gain, color.b * gain);
    }
  };
  for (const [sign, color] of [
    [1, front],
    [-1, rear],
  ] as const) {
    const z = sign * (length / 2 + 0.04);
    for (const side of [x, -x]) {
      // 등 자체는 위에서 내려다봐도 보이게 앞면과 윗면을 함께 둔다.
      quad(
        [
          [side - 0.24, y - 0.16, z],
          [side + 0.24, y - 0.16, z],
          [side + 0.24, y + 0.16, z],
          [side - 0.24, y + 0.16, z],
        ],
        color,
        [1, 1, 1, 1],
      );
      quad(
        [
          [side - 0.24, y + 0.17, z],
          [side + 0.24, y + 0.17, z],
          [side + 0.24, y + 0.17, z - sign * 0.3],
          [side - 0.24, y + 0.17, z - sign * 0.3],
        ],
        color,
        [1, 1, 1, 1],
      );
    }
    const reach = sign > 0 ? 8.5 : 2.2;
    const near = 0.26;
    quad(
      [
        [-0.8, 0.14, z],
        [0.8, 0.14, z],
        [sign > 0 ? 2 : 1, 0.14, z + sign * reach],
        [sign > 0 ? -2 : -1, 0.14, z + sign * reach],
      ],
      color,
      [near, near, 0, 0],
    );
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));
  return geometry;
}

export function createCampusLife(random: () => number = Math.random): CampusLife {
  const group = new THREE.Group();
  const pick = <T>(items: readonly T[]) => items[Math.floor(random() * items.length)]!;
  const paint = (name: string) => readCssTokenColor(name, "light");

  /** 밤에 함께 어두워지는 재질 */
  const lit = new THREE.MeshBasicMaterial({ vertexColors: true });
  const nightTint = readCssTokenColor("--light-night", "dark");
  const shadowMaterial = new THREE.MeshBasicMaterial({
    color: readCssTokenColor("--color-base", "dark"),
    transparent: true,
    opacity: 0.3,
    depthWrite: false,
  });
  /** 색을 인스턴스마다 정하고 밤에도 어두워지지 않는 재질 */
  const lampMaterial = new THREE.MeshBasicMaterial();
  const lightMaterial = new THREE.MeshBasicMaterial({
    vertexColors: true,
    blending: THREE.AdditiveBlending,
    transparent: true,
    depthWrite: false,
    side: THREE.DoubleSide,
  });

  function instanced(geometry: THREE.BufferGeometry, material: THREE.Material, count: number) {
    const mesh = new THREE.InstancedMesh(geometry, material, count);
    // 인스턴스가 맵 전체에 흩어져 있어 통째로 잘라내면 안 된다.
    mesh.frustumCulled = false;
    group.add(mesh);
    return mesh;
  }

  // --- 자동차 ---
  const fleet = VEHICLES.flatMap(({ count, length }, kind) =>
    Array.from({ length: count }, () => [kind, length] as const),
  );
  const traffic = createCampusTraffic(fleet, random);
  const pedestrians = createCampusPedestrians(WALKER_COUNT, traffic, random);
  const crowd = createCampusCrowd(random);
  const sports = createCampusSports(random);
  const people = WALKER_COUNT + crowd.poses.length + sports.players.length;
  const vehicleMeshes = VEHICLES.map((vehicle) => {
    const body = instanced(buildParts(vehicle.body), lit, vehicle.count);
    // 같은 차종끼리 색이 몰리지 않게 섞은 목록을 차례로 쓴다.
    const shift = Math.floor(random() * vehicle.paints.length);
    for (let i = 0; i < vehicle.count; i += 1) {
      body.setColorAt(i, paint(vehicle.paints[(i + shift) % vehicle.paints.length]!));
    }
    const trim = instanced(buildParts(vehicle.trim), lit, vehicle.count);
    const lamps = instanced(buildLights(vehicle), lightMaterial, vehicle.count);
    lamps.visible = false;
    return { body, trim, lamps };
  });

  // --- 그림자 ---
  const shadows = instanced(
    new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2),
    shadowMaterial,
    fleet.length + people + sports.balls.length,
  );

  // --- 사람 --- 작아서 알아보기 쉽게 실제보다 조금 크게 그린다.
  const WALKER_SCALE = 1.35;
  const torso = instanced(
    buildParts([{ size: [0.52, 0.66, 0.3], at: [0, 1.13, 0], color: WHITE }]),
    lit,
    people,
  );
  const face = instanced(
    buildParts([{ size: [0.3, 0.26, 0.3], at: [0, 1.58, 0.02], color: WHITE }]),
    lit,
    people,
  );
  const hair = instanced(
    buildParts([{ size: [0.35, 0.16, 0.36], at: [0, 1.76, -0.02], color: WHITE }]),
    lit,
    people,
  );
  const legs = instanced(
    buildParts([{ size: [0.2, 0.82, 0.22], at: [0, -0.41, 0], color: WHITE }]),
    lit,
    people * 2,
  );
  // 팔은 어깨와 팔꿈치에서 꺾이도록 두 마디로 나눈다.
  const upperArms = instanced(
    buildParts([{ size: [0.14, 0.32, 0.17], at: [0, -0.15, 0], color: WHITE }]),
    lit,
    people * 2,
  );
  const foreArms = instanced(
    buildParts([{ size: [0.12, 0.28, 0.14], at: [0, -0.13, 0], color: WHITE }]),
    lit,
    people * 2,
  );
  const hands = instanced(
    buildParts([{ size: [0.13, 0.13, 0.15], at: [0, -0.33, 0], color: WHITE }]),
    lit,
    people * 2,
  );
  for (let i = 0; i < people; i += 1) {
    const player = sports.players[i - WALKER_COUNT - crowd.poses.length];
    const shirt = paint(
      `--paint-${player ? TEAM_SHIRTS[player.sport][player.team] : pick(SHIRTS)}`,
    );
    const skin = paint(pick(["--skin-1", "--skin-2", "--skin-3"]));
    const pants = paint(`--paint-${player ? TEAM_PANTS[player.team] : pick(PANTS)}`);
    // 운동하는 사람은 반팔이다.
    const sleeve = player || random() < 0.45 ? skin : shirt;
    torso.setColorAt(i, shirt);
    face.setColorAt(i, skin);
    hair.setColorAt(i, paint(`--paint-${pick(HAIR)}`));
    for (const k of [i * 2, i * 2 + 1]) {
      legs.setColorAt(k, pants);
      upperArms.setColorAt(k, shirt);
      foreArms.setColorAt(k, sleeve);
      hands.setColorAt(k, skin);
    }
  }

  // --- 공 ---
  const balls = instanced(new THREE.SphereGeometry(0.3, 10, 8), lampMaterial, sports.balls.length);
  sports.balls.forEach(({ sport }, i) => {
    balls.setColorAt(i, paint(sport === "basketball" ? "--paint-orange" : "--paint-white"));
  });

  // --- 자전거와 보드 ---
  const rideMeshes = (
    kind: CrowdPose["posture"],
    frame: readonly Part[],
    trim: readonly Part[],
  ) => {
    const riders = crowd.poses.filter(({ posture }) => posture === kind);
    const body = instanced(buildParts(frame), lit, riders.length);
    riders.forEach((_, i) => body.setColorAt(i, paint(LIVELY[(i * 3) % LIVELY.length]!)));
    return { riders, meshes: [body, instanced(buildParts(trim), lit, riders.length)] };
  };
  const rides = [
    rideMeshes("bike", BIKE_FRAME, BIKE_TRIM),
    rideMeshes("board", BOARD_DECK, BOARD_TRIM),
  ];

  // --- 신호등 ---
  const pose = new THREE.Object3D();
  const approaches = traffic.signals.flatMap(({ x, z, legs: roads }, signal) =>
    roads.map(({ dx, dz }) => ({
      signal,
      x,
      z,
      dx,
      dz,
      axis: (Math.abs(dz) > 0.5 ? "vertical" : "horizontal") as Axis,
    })),
  );
  const LAMP_GAP = 1.05;
  // 기둥은 들어오는 차로 오른쪽 인도에 서고, 팔을 차로 위로 뻗는다. +z가 운전자를 향한다.
  const posts = instanced(
    buildParts([
      { size: [0.26, 6.4, 0.26], at: [2.75, 3.2, 0], color: "--paint-gray" },
      { size: [4.4, 0.18, 0.18], at: [0.7, 6.2, 0], color: "--paint-gray" },
      { size: [3.5, 1.15, 0.5], at: [0, 6.2, 0.1], color: TIRE },
    ]),
    lit,
    approaches.length,
  );
  const crossingPosts = instanced(
    buildParts([
      { size: [0.18, 2.9, 0.18], at: [0, 1.45, 0], color: "--paint-gray" },
      { size: [0.7, 0.95, 0.7], at: [0, 3.1, 0], color: TIRE },
    ]),
    lit,
    approaches.length * 2,
  );
  const carLamps = instanced(
    new THREE.SphereGeometry(0.46, 10, 8),
    lampMaterial,
    approaches.length * 3,
  );
  const walkLamps = instanced(
    new THREE.SphereGeometry(0.44, 10, 8),
    lampMaterial,
    approaches.length * 2,
  );
  approaches.forEach(({ x, z, dx, dz }, i) => {
    // 들어오는 차의 오른쪽. 차는 -d 방향으로 달린다.
    const [rx, rz] = [dz, -dx];
    const yaw = Math.atan2(dx, dz);
    pose.scale.setScalar(1);
    pose.rotation.set(0, yaw, 0);
    pose.position.set(x + dx * 13 + rx * 2, 0, z + dz * 13 + rz * 2);
    pose.updateMatrix();
    posts.setMatrixAt(i, pose.matrix);
    for (let k = 0; k < 3; k += 1) {
      // 운전자가 볼 때 왼쪽부터 빨강·노랑·초록
      const along = 2 + (k - 1) * LAMP_GAP;
      pose.position.set(x + dx * 13.25 + rx * along, 6.2, z + dz * 13.25 + rz * along);
      pose.updateMatrix();
      carLamps.setMatrixAt(i * 3 + k, pose.matrix);
    }
    [1, -1].forEach((side, k) => {
      const [px, pz] = [
        x + dx * (CROSSWALK - 2.4) + rx * side * 4.7,
        z + dz * (CROSSWALK - 2.4) + rz * side * 4.7,
      ];
      pose.position.set(px, 0.3, pz);
      pose.updateMatrix();
      crossingPosts.setMatrixAt(i * 2 + k, pose.matrix);
      pose.position.y = 3.5;
      pose.updateMatrix();
      walkLamps.setMatrixAt(i * 2 + k, pose.matrix);
    });
  });

  const LAMP_ON = {
    red: paint("--light-red"),
    yellow: paint("--light-yellow"),
    green: paint("--light-green"),
  };
  const LAMP_OFF = {
    red: LAMP_ON.red.clone().multiplyScalar(0.14),
    yellow: LAMP_ON.yellow.clone().multiplyScalar(0.14),
    green: LAMP_ON.green.clone().multiplyScalar(0.14),
  };
  const lampOrder = ["red", "yellow", "green"] as const;
  const shown: string[] = [];

  function updateLamps(nowMs: number): void {
    const blinkOff = Math.floor(nowMs / 400) % 2 === 0;
    let changed = false;
    approaches.forEach(({ signal, axis }, i) => {
      const lamp = traffic.lamp(signal, axis);
      const walk = traffic.walkLamp(signal);
      const key = `${lamp}-${walk === "blink" ? blinkOff : walk}`;
      if (shown[i] === key) return;
      shown[i] = key;
      changed = true;
      lampOrder.forEach((color, k) => {
        carLamps.setColorAt(i * 3 + k, (color === lamp ? LAMP_ON : LAMP_OFF)[color]);
      });
      const walkColor =
        walk === "stop"
          ? LAMP_ON.red
          : walk === "blink" && blinkOff
            ? LAMP_OFF.green
            : LAMP_ON.green;
      walkLamps.setColorAt(i * 2, walkColor);
      walkLamps.setColorAt(i * 2 + 1, walkColor);
    });
    if (!changed) return;
    carLamps.instanceColor!.needsUpdate = true;
    walkLamps.instanceColor!.needsUpdate = true;
  }

  function placeShadow(index: number, x: number, y: number, z: number, w: number, l: number): void {
    pose.position.set(x, y, z);
    pose.scale.set(w, 1, l);
    pose.updateMatrix();
    shadows.setMatrixAt(index, pose.matrix);
  }

  function placeCars(): void {
    const used = VEHICLES.map(() => 0);
    traffic.poses.forEach(({ x, z, dx, dz }, i) => {
      const kind = traffic.kinds[i]!;
      const slot = used[kind]!;
      used[kind] = slot + 1;
      pose.rotation.set(0, Math.atan2(dx, dz), 0);
      pose.position.set(x, 0.05, z);
      pose.scale.setScalar(1);
      pose.updateMatrix();
      const { body, trim, lamps } = vehicleMeshes[kind]!;
      for (const mesh of [body, trim, lamps]) mesh.setMatrixAt(slot, pose.matrix);
      placeShadow(i, x, 0.13, z, 2.5, VEHICLES[kind]!.length + 0.6);
    });
    for (const { body, trim, lamps } of vehicleMeshes) {
      for (const mesh of [body, trim, lamps]) mesh.instanceMatrix.needsUpdate = true;
    }
  }

  const HIP = 0.82;
  const SHOULDER = 1.41;
  interface Figure {
    /** 엉덩이 위치 */
    hip: Vec3;
    yaw: number;
    lean?: number;
    /** 좌우로 기울기 */
    roll?: number;
    /** 다리 각도. 앞이 음수다. */
    legs: readonly [number, number];
    /** 팔마다 [어깨 각도, 팔꿈치 각도, 옆으로 벌린 각도]. 앞이 음수다. */
    arms: readonly [Vec3, Vec3];
    size: number;
    /** 발 사이를 옆으로 벌린 정도 */
    spread?: number;
  }
  const bodyMatrix = new THREE.Matrix4();
  const hipOffset = new THREE.Matrix4().makeTranslation(0, -HIP, 0);
  const armMatrix = new THREE.Matrix4();
  const joint = new THREE.Object3D();
  const REST: Vec3 = [0, -0.12, 0.06];

  /** 엉덩이를 기준으로 몸통을 기울이고, 팔은 몸통에, 다리는 엉덩이에 매단다. */
  function placePerson(index: number, figure: Figure): void {
    const { hip, yaw, lean = 0, roll = 0, size, spread = 0 } = figure;
    pose.scale.setScalar(size);
    pose.rotation.set(lean, yaw, roll, "YXZ");
    pose.position.set(...hip);
    pose.updateMatrix();
    bodyMatrix.multiplyMatrices(pose.matrix, hipOffset);
    for (const mesh of [torso, face, hair]) mesh.setMatrixAt(index, bodyMatrix);
    const [rx, rz] = [Math.cos(yaw), -Math.sin(yaw)];
    for (const k of [0, 1] as const) {
      const sign = k === 0 ? 1 : -1;
      const [shoulder, elbow, out] = figure.arms[k];
      joint.position.set(sign * 0.33, SHOULDER, 0);
      joint.rotation.set(shoulder, 0, sign * out, "ZXY");
      joint.updateMatrix();
      armMatrix.multiplyMatrices(bodyMatrix, joint.matrix);
      upperArms.setMatrixAt(index * 2 + k, armMatrix);
      joint.position.set(0, -0.29, 0);
      joint.rotation.set(elbow, 0, 0);
      joint.updateMatrix();
      armMatrix.multiply(joint.matrix);
      foreArms.setMatrixAt(index * 2 + k, armMatrix);
      hands.setMatrixAt(index * 2 + k, armMatrix);

      const side = sign * (0.13 + spread) * size;
      pose.rotation.set(figure.legs[k], yaw, 0, "YXZ");
      pose.position.set(hip[0] + rx * side, hip[1], hip[2] + rz * side);
      pose.updateMatrix();
      legs.setMatrixAt(index * 2 + k, pose.matrix);
    }
  }

  /** 걷거나 뛸 때 팔은 같은 쪽 다리와 반대로 흔든다. */
  const swingArms = (swing: number, reach: number, elbow: number): Figure["arms"] => [
    [-swing * reach, elbow - Math.max(0, swing) * 0.3, 0.06],
    [swing * reach, elbow - Math.max(0, -swing) * 0.3, 0.06],
  ];

  function placeWalkers(): void {
    pedestrians.poses.forEach(({ x, z, dx, dz, stride, walking, scale }, i) => {
      const size = WALKER_SCALE * scale;
      const yaw = Math.atan2(dx, dz);
      const swing = walking ? Math.sin(stride * 4.2) : 0;
      placePerson(i, {
        hip: [x, 0.32 + HIP * size + Math.abs(swing) * 0.05, z],
        yaw,
        legs: [swing * 0.55, swing * -0.55],
        arms: walking ? swingArms(swing, 0.65, -0.25) : [REST, REST],
        size,
      });
      pose.rotation.set(0, yaw, 0);
      placeShadow(fleet.length + i, x, 0.37, z, 0.95 * scale, 0.75 * scale);
    });
  }

  function figureOf(person: CrowdPose, seconds: number, phase: number): Figure {
    const { x, z, dx, dz, stride, posture, ground, pitch = 0, bank = 0 } = person;
    const size = WALKER_SCALE;
    const yaw = Math.atan2(dx, dz);
    const standing = ground + HIP * size;
    switch (posture) {
      case "run": {
        const swing = Math.sin(stride * 2.9);
        const lift = Math.abs(Math.cos(stride * 2.9)) * 0.16;
        return {
          hip: [x, standing + lift, z],
          yaw,
          lean: 0.16,
          legs: [swing * 0.95, swing * -0.95],
          arms: swingArms(swing, 0.95, -1.45),
          size,
        };
      }
      case "bike": {
        // 손은 손잡이를 쥐고, 페달을 밟는 박자에 맞춰 몸과 팔이 좌우로 조금씩 움직인다.
        const beat = Math.sin(stride * 1.7);
        return {
          hip: [x - dx * 0.44, ground + 1.42, z - dz * 0.44],
          yaw,
          lean: 0.55 + Math.abs(beat) * 0.04,
          roll: beat * 0.07,
          legs: [-0.42 + beat * 0.32, -0.42 - beat * 0.32],
          arms: [
            [-1.4 - beat * 0.1, -0.12 + beat * 0.12, -0.05],
            [-1.4 + beat * 0.1, -0.12 - beat * 0.12, -0.05],
          ],
          size,
        };
      }
      case "board": {
        // 옆으로 서서 두 팔을 벌려 균형을 잡는다.
        const sway = Math.sin(stride * 0.9);
        return {
          hip: [x, ground + 0.24 + HIP * size, z],
          yaw: yaw + 1.35,
          lean: 0.1 + sway * 0.08 - bank * 0.4,
          roll: pitch * 0.4,
          legs: [0, 0],
          arms: [
            [-0.25 - sway * 0.2, -0.35, 0.95 + sway * 0.3],
            [-0.25 + sway * 0.2, -0.35, 0.95 - sway * 0.3],
          ],
          size,
          spread: 0.14,
        };
      }
      case "stand": {
        // 이야기하며 번갈아 손짓한다.
        const talk = Math.max(0, Math.sin(seconds * 0.7 + phase));
        const wave = Math.sin(seconds * 5 + phase) * 0.22 * talk;
        return {
          hip: [x, standing, z],
          yaw,
          legs: [0, 0],
          arms: [[-0.75 * talk + wave, -0.2 - 1.25 * talk + wave, 0.1 + 0.2 * talk], REST],
          size,
        };
      }
      default: {
        const bench = posture === "bench";
        const angle = bench ? -0.95 : -1.42;
        const arm: Vec3 = bench ? [-0.45, -0.75, 0] : [0.6, 0, 0.2];
        return {
          hip: [x, ground + 0.14, z],
          yaw,
          lean: -0.08,
          legs: [angle, angle],
          arms: [arm, arm],
          size,
        };
      }
    }
  }

  /** 앉아 쉬는 사람은 처음 한 번만 놓는다. */
  function placeCrowd(first: boolean, seconds: number): void {
    crowd.poses.forEach((person, k) => {
      const { x, z, dx, dz, posture, ground } = person;
      const seated = posture === "bench" || posture === "mat";
      if (seated && !first) return;
      const i = WALKER_COUNT + k;
      placePerson(i, figureOf(person, seconds, k * 1.9));
      const floor = posture === "bench" ? 0.5 : posture === "mat" ? 0.57 : ground + 0.06;
      pose.rotation.set(0, Math.atan2(dx, dz), 0);
      placeShadow(fleet.length + i, x, floor, z, 0.95, posture === "bike" ? 2.4 : 0.8);
    });
    for (const { riders, meshes } of rides) {
      riders.forEach(({ x, z, dx, dz, ground, pitch = 0, bank = 0 }, i) => {
        pose.rotation.set(-pitch, Math.atan2(dx, dz), bank, "YXZ");
        pose.position.set(x, ground, z);
        pose.scale.setScalar(WALKER_SCALE);
        pose.updateMatrix();
        for (const mesh of meshes) mesh.setMatrixAt(i, pose.matrix);
      });
      for (const mesh of meshes) mesh.instanceMatrix.needsUpdate = true;
    }
  }

  function placePlayers(seconds: number): void {
    const offset = WALKER_COUNT + crowd.poses.length;
    sports.players.forEach((player, k) => {
      const { x, z, dx, dz, stride, speed, action, progress, jump, ground, sport } = player;
      const yaw = Math.atan2(dx, dz);
      const effort = Math.min(1, speed / 2.5);
      const swing = Math.sin(stride * 2.9) * effort;
      let legAngles: Figure["legs"] = [swing * 0.85, swing * -0.85];
      let arms = swingArms(swing, 0.9, -0.3 - effort * 1.1);
      let lift = Math.abs(Math.cos(stride * 2.9)) * 0.14 * effort + jump;
      if (action === "dribble" && sport === "basketball") {
        // 공이 손에 닿을 때 팔을 들고 바닥으로 갈 때 내린다.
        const up = Math.abs(Math.cos(sports.beatOf(k)));
        arms = [[-0.35 - up * 0.35, -0.5 - up * 0.55, 0.12], arms[1]];
      } else if (action === "throw") {
        const raise = Math.sin(Math.min(1, progress * 1.6) * (Math.PI / 2));
        const arm: Vec3 = [-0.9 - raise * 1.9, -1.1 + raise * 0.9, 0.02];
        arms = [arm, arm];
      } else if (action === "kick") {
        // 뒤로 뺐다가 앞으로 차고, 팔은 벌려 균형을 잡는다.
        const kick = progress < 0.35 ? progress * 2.2 : 0.77 - (progress - 0.35) * 3.2;
        legAngles = [progress < 0.8 ? kick : -0.67 * (1 - progress) * 5, 0.12];
        arms = [
          [0.4, -0.4, 0.6],
          [-0.7, -0.4, 0.7],
        ];
      } else if (action === "defend") {
        const wave = Math.sin(seconds * 6 + k) * 0.2;
        const high = sport === "basketball" ? 1.75 : 0.9;
        arms = [
          [-0.3, -0.3, high + wave],
          [-0.3, -0.3, high - wave],
        ];
      } else if (action === "cheer") {
        const wave = Math.sin(seconds * 9 + k) * 0.25;
        arms = [
          [0, -0.2, 2.6 + wave],
          [0, -0.2, 2.6 - wave],
        ];
        lift += Math.abs(Math.sin(seconds * 6 + k)) * 0.3;
      }
      placePerson(offset + k, {
        hip: [x, ground + HIP * WALKER_SCALE + lift, z],
        yaw,
        lean: 0.05 + effort * 0.1,
        legs: legAngles,
        arms,
        size: WALKER_SCALE,
      });
      pose.rotation.set(0, yaw, 0);
      placeShadow(fleet.length + offset + k, x, ground + 0.05, z, 0.95, 0.8);
    });
    sports.balls.forEach(({ x, y, z }, i) => {
      pose.rotation.set(0, 0, 0);
      pose.scale.setScalar(1);
      pose.position.set(x, y + 0.1, z);
      pose.updateMatrix();
      balls.setMatrixAt(i, pose.matrix);
      placeShadow(fleet.length + people + i, x, 0.64, z, 0.55, 0.55);
    });
    for (const mesh of [torso, face, hair, legs, upperArms, foreArms, hands, balls]) {
      mesh.instanceMatrix.needsUpdate = true;
    }
  }

  let last: number | null = null;
  return {
    group,
    update(nowMs) {
      const first = last === null;
      const seconds = last === null ? 0 : (nowMs - last) / 1000;
      last = nowMs;
      traffic.step(seconds);
      pedestrians.step(seconds, crowd.riders);
      crowd.step(seconds, pedestrians.poses);
      sports.step(seconds);
      placeCars();
      placeWalkers();
      placeCrowd(first, nowMs / 1000);
      placePlayers(nowMs / 1000);
      shadows.instanceMatrix.needsUpdate = true;
      updateLamps(nowMs);
    },
    setNight(night) {
      if (night) lit.color.copy(nightTint);
      else lit.color.setScalar(1);
      shadowMaterial.opacity = night ? 0.45 : 0.3;
      for (const { lamps } of vehicleMeshes) lamps.visible = night;
    },
  };
}
