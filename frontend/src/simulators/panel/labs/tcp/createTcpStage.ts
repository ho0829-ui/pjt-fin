import * as THREE from "three";

import {
  block,
  clay,
  createStage,
  damp,
  DecalLibrary,
  glowDisc,
  labelSprite,
  type Mood,
  setMap,
  Sparks,
  toy,
} from "@/three/stageKit";
import {
  belt,
  contactShadow,
  frame,
  legs,
  repeat,
  roundedBox,
  softFloor,
  turned,
} from "@/three/stageParts";
import { readCssTokenColor } from "@/three/tokens";
import type { ActiveQualityTier } from "@/three/types";

import type { TcpRound } from "./engine";
import type { TcpBeat } from "./TcpLab.vue";

export interface TcpStageView {
  slots: number;
  rwnd: number;
  /** 라우터 칸 수를 알아냈는지. 모르면 물음표로 보인다. */
  doorKnown: boolean;
  /** 주고받은 연결 인사 수(0~3) */
  shaken: number;
  beat: TcpBeat | null;
  /** 지금 장면의 길이(초) */
  beatSeconds: number;
  playing: boolean;
  /** 길 위에 있는 묶음 */
  round: TcpRound | null;
  cwnd: number | null;
  /** 아직 도착하지 않은 패킷 번호 */
  pending: readonly number[];
  arrived: number;
  total: number;
}

export interface TcpStageHandle {
  update(view: TcpStageView): void;
  dispose(): void;
}

const BOX = 0.7;
const PITCH = 0.76;
const ROAD_Y = 0.86;
const SENDER_X = -7.55;
const DOCK_END = -5.95;
const DOOR_X = 1.35;
const QUEUE_X = -DOOR_X - 0.62;
const ROW = 8;
const SHELF_X = 6.95;
const CELL = 0.83;
const SHELF_Y = 0.52;
const SHELF_Z = -0.35;
const ACK_Y = 0.56;
const ACK_Z = 1.42;
const ACK_FROM = 5.35;
const ACK_TO = -6.05;
const DOCK_COUNT = 3;
const MAX_ACKS = 16;
/** 도착하는 장면에서 줄을 떠나 라우터 문에 닿을 때까지의 몫 */
const WALK = 0.26;

const clamp01 = (value: number) => Math.min(1, Math.max(0, value));
const smooth = (k: number) => k * k * (3 - 2 * k);
/** 차례로 떠나는 것들. index번째의 진행(0~1) */
function staggered(t: number, index: number, count: number, spread: number): number {
  const gap = count > 1 ? Math.min(0.12, spread / (count - 1)) : 0;
  return clamp01((t - gap * index) / (1 - gap * (count - 1)));
}

/** 묶음의 index번째가 라우터 앞에서 기다리는 자리. 여덟 개를 넘으면 위에 얹는다. */
const queueSpot = (index: number) =>
  new THREE.Vector3(QUEUE_X - (index % ROW) * PITCH, ROAD_Y + Math.floor(index / ROW) * BOX, 0);
const dockSpot = (index: number) =>
  new THREE.Vector3(DOCK_END - 0.75 - index * PITCH * 1.06, ROAD_Y, 0);
const cellSpot = (index: number) =>
  new THREE.Vector3(
    SHELF_X + ((index % 4) - 1.5) * CELL,
    SHELF_Y + 0.07 + Math.floor(index / 4) * CELL,
    SHELF_Z + 0.17,
  );
/** 떨어진 것이 뒹구는 바닥. 여덟을 넘으면 그 위에 쌓인다. */
const floorSpot = (index: number, count: number, around: number) => {
  const perRow = Math.min(count, ROW);
  const column = (index % ROW) - (perRow - 1) / 2;
  const layer = Math.floor(index / ROW);
  return new THREE.Vector3(
    around + (column + layer * 0.4) * 0.86,
    layer * BOX,
    2.24 + (index % 2) * 0.14,
  );
};

/** 숫자는 얼굴 위 이마에 크게 쓴다. */
class NumberDecals {
  private readonly textures = new Map<string, THREE.CanvasTexture>();

  constructor(private readonly ink: string) {}

  get(text: string): THREE.CanvasTexture {
    let texture = this.textures.get(text);
    if (!texture) {
      const canvas = document.createElement("canvas");
      canvas.width = 128;
      canvas.height = 80;
      const ctx = canvas.getContext("2d");
      if (ctx) {
        ctx.font = `800 82px ${getComputedStyle(document.body).fontFamily || "sans-serif"}`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillStyle = this.ink;
        ctx.fillText(text, 64, 45, 124);
      }
      texture = new THREE.CanvasTexture(canvas);
      texture.colorSpace = THREE.SRGBColorSpace;
      texture.anisotropy = 4;
      this.textures.set(text, texture);
    }
    return texture;
  }

  dispose(): void {
    for (const texture of this.textures.values()) texture.dispose();
  }
}

const decalMaterial = () =>
  new THREE.MeshBasicMaterial({ transparent: true, toneMapped: false, depthWrite: false });

interface Pose {
  position: THREE.Vector3;
  mood: Mood;
  scale: number;
  tilt: number;
  /** 바닥에 닿아 있어 발밑이 어두운지 */
  resting: boolean;
}

/** 얼굴 달린 패킷 상자. 모양은 함께 쓰고 색·얼굴·번호만 다르다. */
class Packet {
  readonly group = new THREE.Group();
  readonly body: THREE.Mesh;
  private readonly footprint: THREE.Mesh;
  private readonly face: THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>;
  /** 지금 있는 곳. 이어지지 않는 곳으로 옮길 때는 작아졌다가 새 자리에서 커진다. */
  private place = "";
  private size = 0;

  constructor(
    readonly seq: number,
    readonly color: THREE.Color,
    parts: {
      body: THREE.BufferGeometry;
      skin: THREE.Material;
      face: THREE.BufferGeometry;
      number: THREE.BufferGeometry;
      shadow: THREE.Mesh;
      text: THREE.Texture;
    },
    private readonly decals: DecalLibrary,
    private readonly ink: string,
  ) {
    this.body = new THREE.Mesh(parts.body, parts.skin);
    this.body.castShadow = this.body.receiveShadow = true;
    this.face = new THREE.Mesh(parts.face, decalMaterial());
    this.face.position.set(0, -0.09, BOX / 2 + 0.006);
    const number = new THREE.Mesh(parts.number, decalMaterial());
    setMap(number.material, parts.text);
    number.position.set(0, 0.2, BOX / 2 + 0.006);
    this.body.add(this.face, number);
    this.footprint = parts.shadow.clone();
    this.footprint.position.y = 0.012;
    this.group.add(this.footprint, this.body);
    this.group.visible = false;
  }

  hide(dt: number): void {
    this.place = "";
    this.size = Math.max(0, this.size - dt * 5);
    this.group.scale.setScalar(Math.max(this.size, 0.001));
    this.group.visible = this.size > 0;
  }

  pose(place: string, next: Pose, joined: boolean, dt: number, now: number): void {
    if (place !== this.place) {
      if (this.size > 0 && !joined) {
        this.hide(dt);
        return;
      }
      if (this.size === 0) this.group.position.copy(next.position);
      this.place = place;
    }
    this.size = Math.min(1, this.size + dt * 5);
    this.group.visible = next.scale > 0.01;
    if (place === "dock") {
      // 줄이 한 칸씩 앞으로 당겨진다.
      this.group.position.lerp(next.position, 1 - Math.exp(-9 * dt));
    } else this.group.position.copy(next.position);
    this.group.scale.setScalar(Math.max(0.001, next.scale * smooth(this.size)));
    this.body.position.y = BOX / 2 + (next.resting ? Math.sin(now * 2.4 + this.seq) * 0.01 : 0);
    this.body.rotation.z = next.tilt;
    this.footprint.visible = next.resting;
    setMap(this.face.material, this.decals.face(next.mood, this.ink));
  }
}

/** 왼쪽 보내는 콘솔, 가운데 라우터 문, 오른쪽 받는 선반. 상자는 위 길로, ACK는 앞 레일로 돌아온다. */
export function createTcpStage(
  canvas: HTMLCanvasElement,
  options: { quality: ActiveQualityTier; onLost: () => void },
): TcpStageHandle {
  const decals = new DecalLibrary();
  const sparks = new Sparks(200);
  const token = (name: string, theme: "dark" | "light" = "light") =>
    readCssTokenColor(name, "light", theme);
  const hex = (color: THREE.Color) => `#${color.getHexString()}`;
  const blue = token("--color-building-network");
  const cool = token("--color-building-control-room");
  const warm = token("--color-building-hall");
  const good = token("--color-live", "dark");
  const bad = token("--color-building-lounge");
  const ink = hex(token("--color-on-accent"));
  const paper = hex(token("--color-ink-strong", "dark"));
  const numbers = new NumberDecals(ink);

  let view: TcpStageView | null = null;
  /** 지금 장면에서 지난 비율. 멈추면 함께 멈춘다. */
  let t = 0;
  let conveyor = 0;
  let lit = 0;
  let alarm = 0;
  let ringing = 0;
  let cheer = 0;
  /** 이번 장면에서 이미 터뜨린 반응 */
  const fired = new Set<string>();
  const once = (key: string, act: () => void) => {
    if (fired.has(key)) return;
    fired.add(key);
    act();
  };

  const stage = createStage(canvas, {
    quality: options.quality,
    onLost: options.onLost,
    onUpdate(dt, now) {
      if (!view) return;
      if (view.playing && view.beat) t = Math.min(1, t + dt / view.beatSeconds);
      tick(view, dt, now);
      sparks.update(dt);
    },
  });
  const { scene } = stage;
  scene.add(sparks.mesh);

  // --- 재질 ---
  const surface = (name: string, roughness: number, metalness = 0) =>
    clay(readCssTokenColor(name, "light"), { roughness, metalness });
  const shell = surface("--stage-shell", 0.42);
  const steel = surface("--stage-steel", 0.42, 0.55);
  const panel = surface("--stage-panel", 0.6);
  const seam = surface("--stage-seam", 0.8);
  const screen = surface("--stage-screen", 0.32);
  const cabinet = surface("--stage-cabinet", 0.5);
  const rubber = surface("--stage-belt", 0.75);
  const slat = surface("--stage-slat", 0.7);
  const stripe = clay(blue, { roughness: 0.38 });
  const roadLight = clay(cool, { emissive: 1 });
  const doorLight = clay(cool, { emissive: 1 });
  const lampOn = clay(cool, { emissive: 1.6 });
  const railLight = clay(good, { emissive: 0.4 });

  // --- 짓기 도우미 ---
  function put<T extends THREE.Object3D>(mesh: T, x: number, y: number, z: number): T {
    mesh.position.set(x, y, z);
    scene.add(mesh);
    return mesh;
  }
  function flat<T extends THREE.Mesh>(mesh: T): T {
    mesh.castShadow = false;
    return mesh;
  }
  /** 화면에 붙은 글자. 앞의 물체에는 가려진다. */
  function text(scale: number, x: number, y: number, z: number): THREE.Sprite {
    const sprite = labelSprite(scale);
    sprite.material.depthTest = true;
    sprite.renderOrder = 2;
    return put(sprite, x, y, z);
  }
  const write = (sprite: THREE.Sprite, words: string, color = paper) =>
    setMap(sprite.material, decals.label({ text: words, ink: color }));
  const screwAt = new THREE.CylinderGeometry(0.04, 0.04, 0.03, 6).rotateX(Math.PI / 2);
  /** 네 귀퉁이의 나사 */
  function screws(x: number, y: number, z: number, w: number, h: number): void {
    scene.add(
      repeat(
        screwAt,
        steel,
        [-1, 1].flatMap((sx) =>
          [-1, 1].map((sy) => [x + (sx * w) / 2, y + (sy * h) / 2, z] as const),
        ),
      ),
    );
  }
  function monitor(x: number, y: number, z: number, w: number, h: number): void {
    put(frame([w, h, 0.18], 0.1, cabinet, 0.12), x, y, z + 0.05);
    put(flat(block([w - 0.14, h - 0.14, 0.03], screen, 0.014)), x, y, z);
  }

  const floor = put(softFloor(60, 24), 0, 0, -3);
  floor.receiveShadow = true;

  // --- 보내는 콘솔: 화면, 상자가 나오는 문, 앞의 승강장 ---
  const consoleZ = -1.75;
  const consoleFace = consoleZ + 0.4;
  put(contactShadow(4.6, 2.6, 0.46), SENDER_X, 0.011, consoleZ);
  put(block([3.3, 0.3, 1.02], steel, 0.08), SENDER_X, 0.15, consoleZ);
  put(block([3.1, 3.55, 0.8], shell, 0.2), SENDER_X, 2.05, consoleZ);
  put(block([3.16, 0.07, 0.86], stripe, 0.03), SENDER_X, 2.18, consoleZ);
  monitor(SENDER_X, 2.98, consoleFace + 0.02, 2.7, 1.3);
  const senderName = text(0.44, SENDER_X, 3.33, consoleFace + 0.12);
  const senderCwnd = text(0.68, SENDER_X, 2.96, consoleFace + 0.12);
  const senderLeft = text(0.44, SENDER_X, 2.57, consoleFace + 0.12);
  write(senderName, "보내는 컴퓨터");
  // 상자가 나오는 문
  put(flat(block([1.26, 1.06, 0.04], cabinet, 0.018)), SENDER_X, 1.42, consoleFace + 0.01);
  put(frame([1.5, 1.26, 0.16], 0.12, stripe, 0.2), SENDER_X, 1.44, consoleFace + 0.05);
  for (const side of [-1, 1]) {
    scene.add(
      repeat(
        roundedBox([0.4, 0.05, 0.03], 0.014),
        cabinet,
        [0, 1, 2, 3].map((i) => [SENDER_X + side * 1.16, 1.2 + i * 0.13, consoleFace + 0.01]),
      ),
    );
  }
  const dockWidth = 3.25;
  put(
    block([dockWidth, 0.26, 1.5], shell, 0.12),
    DOCK_END - dockWidth / 2 + 0.05,
    ROAD_Y - 0.13,
    0,
  );
  put(
    flat(block([dockWidth - 0.16, 0.05, 0.03], stripe, 0.014)),
    DOCK_END - dockWidth / 2 + 0.05,
    ROAD_Y - 0.15,
    0.752,
  );
  scene.add(
    repeat(
      roundedBox([0.72, 0.025, 1.02], 0.012),
      panel,
      Array.from({ length: DOCK_COUNT }, (_, i) => [dockSpot(i).x, ROAD_Y - 0.004, 0] as const),
    ),
  );
  put(contactShadow(dockWidth + 0.9, 2.5, 0.34), DOCK_END - dockWidth / 2, 0.01, 0);
  put(
    legs([DOCK_END - 0.5, DOCK_END - dockWidth + 0.55], {
      height: ROAD_Y - 0.24,
      spread: 1.2,
      steel,
    }),
    0,
    0,
    0,
  );

  // 머리 위 알람 시계: 타임아웃을 잰다.
  const clock = new THREE.Group();
  const dial = new THREE.CylinderGeometry(0.42, 0.42, 0.24, 40).rotateX(Math.PI / 2);
  const dialMesh = new THREE.Mesh(dial, stripe);
  dialMesh.castShadow = true;
  const glass = new THREE.Mesh(
    new THREE.CylinderGeometry(0.34, 0.34, 0.02, 40).rotateX(Math.PI / 2),
    shell,
  );
  glass.position.z = 0.125;
  const hand = new THREE.Group();
  const needle = flat(block([0.055, 0.27, 0.03], screen, 0.014));
  needle.position.y = 0.11;
  hand.add(needle);
  hand.position.z = 0.15;
  const pin = flat(block([0.09, 0.09, 0.05], screen, 0.024));
  pin.position.z = 0.155;
  const bellTint = clay(warm, { roughness: 0.32, metalness: 0.45, emissive: 0.05 });
  clock.add(dialMesh, glass, hand, pin);
  for (const side of [-1, 1]) {
    const bell = new THREE.Mesh(
      new THREE.SphereGeometry(0.17, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2),
      bellTint,
    );
    bell.castShadow = true;
    bell.position.set(side * 0.3, 0.36, 0);
    bell.rotation.z = -side * 0.66;
    const foot = block([0.09, 0.2, 0.12], steel, 0.04);
    foot.position.set(side * 0.24, -0.4, 0);
    foot.rotation.z = side * 0.5;
    clock.add(bell, foot);
  }
  put(clock, SENDER_X - 1.02, 4.32, consoleZ);
  // 접시 안테나
  const mast = turned(
    [
      [0, 0],
      [0.2, 0],
      [0.16, 0.08],
      [0.045, 0.12],
      [0.045, 0.42],
      [0, 0.42],
    ],
    steel,
    0.02,
  );
  put(mast, SENDER_X + 1.05, 3.82, consoleZ);
  put(flat(block([0.17, 0.17, 0.17], roadLight, 0.08)), SENDER_X + 1.05, 4.3, consoleZ);

  // --- 길: 라우터 앞뒤의 컨베이어와 길가의 불 ---
  const slats: { mesh: THREE.InstancedMesh; end: number; length: number }[] = [];
  function road(from: number, to: number): void {
    const length = to - from;
    const track = new THREE.Mesh(belt(length, 0.26, 1.24), rubber);
    track.castShadow = track.receiveShadow = true;
    put(track, to, ROAD_Y, 0);
    const middle = (from + to) / 2;
    for (const z of [0.72, -0.72]) {
      put(block([length, 0.2, 0.13], shell, 0.06), middle, ROAD_Y - 0.13, z);
      put(flat(block([length - 0.1, 0.035, 0.02], stripe, 0.009)), middle, ROAD_Y - 0.17, z + 0.07);
    }
    const lights = Math.round(length / 0.62);
    scene.add(
      flat(
        repeat(
          roundedBox([0.26, 0.05, 0.07], 0.024),
          roadLight,
          Array.from({ length: lights }, (_, i) => from + ((i + 0.5) / lights) * length).flatMap(
            (x) => [0.72, -0.72].map((z) => [x, ROAD_Y - 0.02, z] as const),
          ),
        ),
      ),
    );
    const count = Math.floor(length / 0.5);
    const mesh = new THREE.InstancedMesh(roundedBox([0.07, 0.04, 1.14], 0.018), slat, count);
    mesh.receiveShadow = true;
    mesh.frustumCulled = false;
    put(mesh, 0, ROAD_Y - 0.008, 0);
    slats.push({ mesh, end: to, length: count * 0.5 });
    put(contactShadow(length + 0.8, 2.3, 0.32), middle, 0.01, 0);
    put(
      legs(length > 4 ? [from + 1.1, to - 0.9] : [middle], {
        height: ROAD_Y - 0.24,
        spread: 1.16,
        steel,
      }),
      0,
      0,
      0,
    );
  }
  road(DOCK_END + 0.02, -DOOR_X + 0.1);
  road(DOOR_X - 0.1, SHELF_X - 2.12);

  // --- 라우터: 양옆으로 길이 지나는 문, 칸 표시등, 안테나 ---
  const routerFace = 0.96;
  put(contactShadow(4, 3.4, 0.5), 0, 0.012, 0);
  put(block([2.62, 0.24, 2.06], steel, 0.08), 0, 0.12, 0);
  put(block([2.5, 2.86, 1.92], shell, 0.26), 0, 1.6, 0);
  put(block([2.56, 0.07, 1.98], stripe, 0.03), 0, 0.42, 0);
  put(block([2.56, 0.07, 1.98], stripe, 0.03), 0, 1.98, 0);
  monitor(0, 2.46, routerFace + 0.02, 2.14, 0.84);
  const routerName = text(0.4, 0, 2.65, routerFace + 0.12);
  const routerState = text(0.56, 0, 2.32, routerFace + 0.12);
  write(routerName, "라우터");
  // 칸 표시등이 놓이는 안쪽 판
  put(flat(block([2.12, 1.1, 0.03], seam, 0.014)), 0, 1.2, routerFace + 0.002);
  put(flat(block([2.06, 1.04, 0.05], panel, 0.022)), 0, 1.2, routerFace + 0.012);
  screws(0, 1.2, routerFace + 0.045, 1.86, 0.86);
  for (const side of [-1, 1]) {
    // 길이 드나드는 자리의 두꺼운 테. 꽉 차면 붉어진다.
    const collar = frame([1.62, 1.86, 0.34], 0.16, shell, 0.24);
    collar.rotation.y = Math.PI / 2;
    put(collar, side * (DOOR_X - 0.08), ROAD_Y + 0.62, 0);
    const glow = flat(frame([1.44, 1.68, 0.06], 0.06, doorLight, 0.2));
    glow.rotation.y = Math.PI / 2;
    put(glow, side * (DOOR_X + 0.1), ROAD_Y + 0.62, 0);
    const antenna = turned(
      [
        [0, 0],
        [0.17, 0],
        [0.13, 0.12],
        [0.05, 0.18],
        [0.035, 1.02],
        [0, 1.02],
      ],
      cabinet,
      0.03,
    );
    antenna.rotation.z = -side * 0.24;
    put(antenna, side * 0.82, 2.98, -0.35);
    const tip = flat(block([0.2, 0.2, 0.2], doorLight, 0.095));
    put(tip, side * 1.09, 4.05, -0.35);
  }
  const doorGlow = put(glowDisc(cool, 1.7), -DOOR_X - 0.3, ROAD_Y + 0.02, 0);
  doorGlow.rotation.x = -Math.PI / 2;
  const socketShape = roundedBox([0.24, 0.24, 0.05], 0.02);
  const lampShape = roundedBox([0.18, 0.18, 0.08], 0.035);
  const lamps: { socket: THREE.Mesh; light: THREE.Mesh }[] = Array.from({ length: 12 }, () => ({
    socket: put(flat(new THREE.Mesh(socketShape, screen)), 0, 0, routerFace + 0.05),
    light: put(flat(new THREE.Mesh(lampShape, lampOn)), 0, 0, routerFace + 0.08),
  }));

  // 길을 막는 바리케이드. 위에서 떨어진다.
  const barrier = new THREE.Group();
  const coral = clay(bad, { roughness: 0.45 });
  const post = block([0.5, 1.3, 1.36], coral, 0.12);
  post.position.y = 0.65;
  barrier.add(post);
  for (const y of [0.34, 0.94]) {
    const band = flat(block([0.52, 0.2, 1.38], shell, 0.06));
    band.position.y = y;
    barrier.add(band);
  }
  const barrierSign = labelSprite(0.5);
  setMap(barrierSign.material, decals.label({ text: "길 막힘", fill: hex(bad), ink }));
  barrierSign.position.y = 1.62;
  barrier.add(barrierSign);
  put(barrier, -DOOR_X - 0.42, 8, 0);

  // --- 받는 선반: 칸이 열여섯인 보관함. 버퍼가 작으면 넷만 열린다. ---
  const shelfW = CELL * 4 + 0.28;
  const shelfH = CELL * 4 + 0.16;
  const shelfMid = SHELF_Y + shelfH / 2 - 0.04;
  put(contactShadow(shelfW + 1.2, 3, 0.48), SHELF_X, 0.011, SHELF_Z);
  put(block([shelfW + 0.16, 0.26, 1.3], steel, 0.08), SHELF_X, 0.13, SHELF_Z);
  put(block([shelfW + 0.04, 0.24, 1.2], stripe, 0.08), SHELF_X, 0.36, SHELF_Z);
  put(block([shelfW, shelfH, 0.16], cabinet, 0.06), SHELF_X, shelfMid, SHELF_Z - 0.48);
  scene.add(
    repeat(
      roundedBox([0.1, shelfH, 1.06], 0.04),
      shell,
      [-2, -1, 0, 1, 2].map((i) => [SHELF_X + i * CELL, shelfMid, SHELF_Z] as const),
    ),
    repeat(
      roundedBox([shelfW - 0.12, 0.1, 1.04], 0.04),
      shell,
      [0, 1, 2, 3, 4].map((i) => [SHELF_X, SHELF_Y + i * CELL, SHELF_Z] as const),
    ),
  );
  const cells = Array.from({ length: 16 }, (_, i) => cellSpot(i));
  const doors = new THREE.Group();
  const closed = cells.slice(4);
  doors.add(
    repeat(
      roundedBox([CELL - 0.13, CELL - 0.13, 0.06], 0.028),
      panel,
      closed.map(({ x, y }) => [x, y + CELL / 2 - 0.07, SHELF_Z + 0.46] as const),
    ),
    repeat(
      roundedBox([0.26, 0.06, 0.07], 0.026),
      steel,
      closed.map(({ x, y }) => [x, y + CELL / 2 + 0.1, SHELF_Z + 0.52] as const),
    ),
  );
  scene.add(doors);
  const headY = SHELF_Y + CELL * 4 + 0.62;
  put(block([shelfW + 0.1, 1.1, 0.86], shell, 0.2), SHELF_X, headY, SHELF_Z);
  put(block([shelfW + 0.16, 0.07, 0.92], stripe, 0.03), SHELF_X, headY - 0.46, SHELF_Z);
  monitor(SHELF_X, headY + 0.05, SHELF_Z + 0.45, shelfW - 0.3, 0.84);
  const receiverName = text(0.44, SHELF_X, headY + 0.24, SHELF_Z + 0.55);
  const receiverState = text(0.52, SHELF_X, headY - 0.12, SHELF_Z + 0.55);
  write(receiverName, "받는 컴퓨터");

  // --- ACK 레일 ---
  const railLength = ACK_FROM - ACK_TO + 0.3;
  const railX = (ACK_FROM + ACK_TO) / 2;
  put(block([railLength, 0.1, 0.42], shell, 0.045), railX, ACK_Y - 0.06, ACK_Z);
  put(flat(block([railLength - 0.1, 0.03, 0.1], railLight, 0.014)), railX, ACK_Y, ACK_Z);
  const posts = [-5.4, -2.7, 0, 2.7, 5];
  scene.add(
    repeat(
      new THREE.CylinderGeometry(0.05, 0.05, ACK_Y - 0.1, 14),
      steel,
      posts.map((x) => [x, (ACK_Y - 0.1) / 2, ACK_Z] as const),
    ),
    repeat(
      new THREE.CylinderGeometry(0.12, 0.15, 0.06, 20),
      steel,
      posts.map((x) => [x, 0.03, ACK_Z] as const),
    ),
  );
  put(contactShadow(railLength + 0.5, 1, 0.26), railX, 0.01, ACK_Z);
  for (const x of [ACK_FROM + 0.36, ACK_TO - 0.36]) {
    // 레일 양 끝의 ACK 우편함
    put(block([0.72, 0.86, 0.72], shell, 0.16), x, 0.46, ACK_Z);
    put(block([0.76, 0.06, 0.76], stripe, 0.026), x, 0.24, ACK_Z);
    put(flat(block([0.46, 0.09, 0.03], screen, 0.014)), x, 0.66, ACK_Z + 0.36);
    put(contactShadow(1.3, 1.3, 0.36), x, 0.012, ACK_Z);
  }
  const ackShape = roundedBox([0.62, 0.34, 0.32], 0.15);
  const ackFace = new THREE.PlaneGeometry(0.42, 0.262);
  const ackSkins = { ok: toy(good), dup: toy(bad) };
  const ackCards = Array.from({ length: MAX_ACKS }, () => {
    const mesh = new THREE.Mesh(ackShape, ackSkins.ok);
    mesh.castShadow = true;
    const words = new THREE.Mesh(ackFace, decalMaterial());
    words.position.set(0, 0.01, 0.165);
    mesh.add(words);
    // 내려다보는 카메라 쪽으로 숫자를 들어 보인다.
    mesh.rotation.x = -0.36;
    mesh.visible = false;
    return { mesh: put(mesh, 0, 0, 0), words };
  });
  /** 맨 앞 ACK 위의 이름표. 같은 번호가 되풀이되면 그쪽을 가리킨다. */
  const ackSign = labelSprite(0.56);
  ackSign.visible = false;
  scene.add(ackSign);

  // --- 상자 친구들 ---
  const boxShape = roundedBox([BOX, BOX, BOX], 0.15);
  const faceShape = new THREE.PlaneGeometry(0.46, 0.4);
  const numberShape = new THREE.PlaneGeometry(0.34, 0.2125);
  const footprint = contactShadow(BOX * 1.4, BOX * 1.4, 0.42);
  const skins = [
    "--color-building-hall",
    "--color-building-control-room",
    "--color-building-os",
    "--color-building-db",
    "--color-building-ds",
  ].map((name) => toy(token(name)));
  const packets = new Map<number, Packet>();
  function packetOf(seq: number): Packet {
    let packet = packets.get(seq);
    if (!packet) {
      const skin = skins[(seq - 1) % skins.length]!;
      packet = new Packet(
        seq,
        skin.color,
        {
          body: boxShape,
          skin,
          face: faceShape,
          number: numberShape,
          shadow: footprint,
          text: numbers.get(String(seq)),
        },
        decals,
        ink,
      );
      packets.set(seq, packet);
      scene.add(packet.group);
    }
    return packet;
  }
  /** 연결 인사를 나르는 상자 */
  const greeter = new THREE.Mesh(boxShape, toy(blue));
  greeter.castShadow = true;
  const greeterFace = new THREE.Mesh(faceShape, decalMaterial());
  greeterFace.position.set(0, -0.02, BOX / 2 + 0.006);
  setMap(greeterFace.material, decals.face("happy", ink));
  greeter.add(greeterFace);
  greeter.visible = false;
  scene.add(greeter);
  const greeterSign = labelSprite(0.62);
  greeterSign.visible = false;
  scene.add(greeterSign);

  stage.frame({
    target: [-0.25, 2.12, 0],
    direction: [0, 0.34, 1],
    width: 19.1,
    height: 6.9,
  });

  // --- 상자마다 지금 있어야 할 곳 ---
  function sending(index: number, count: number): Pose {
    const k = staggered(t, index, count, 0.45);
    const spot = queueSpot(index);
    const high = index >= ROW;
    const position = index < DOCK_COUNT ? dockSpot(index) : new THREE.Vector3(SENDER_X, ROAD_Y, 0);
    let scale = 1;
    if (index >= DOCK_COUNT) {
      // 콘솔의 문에서 걸어 나온다.
      const out = clamp01(k / 0.24);
      scale = out === 0 ? 0 : 0.55 + 0.45 * out;
      position.z = THREE.MathUtils.lerp(consoleFace + 0.2, 0, out);
    }
    const go = smooth(clamp01(index < DOCK_COUNT ? k : (k - 0.2) / 0.8));
    position.x = THREE.MathUtils.lerp(position.x, spot.x, go);
    if (high) {
      const climb = clamp01((go - 0.62) / 0.38);
      position.y = THREE.MathUtils.lerp(ROAD_Y, spot.y, smooth(climb)) + BOX * bump(climb);
      // 다른 상자를 뚫고 가지 않게 위로 지나간다.
      if (go > 0.2) position.y = Math.max(position.y, spot.y * clamp01((go - 0.2) / 0.2));
    }
    return {
      position,
      mood: go >= 1 ? "calm" : "happy",
      scale,
      tilt: go > 0 && go < 1 ? -0.07 : 0,
      resting: !high,
    };
  }

  const bump = (k: number) => Math.sin(clamp01(k) * Math.PI);

  /** 라우터 문으로 걸어가는 상자의 x. 문을 지난 뒤에도 그대로 나아간다고 보고 잰다. */
  function walkX(index: number, count: number, time: number): number {
    const k = staggered(time, index, count, 0.5);
    return THREE.MathUtils.lerp(queueSpot(index).x, -DOOR_X + 0.35, (k / WALK) ** 1.4);
  }

  /** 위에 얹힌 상자는 아래층의 마지막 상자가 다 지나간 뒤에 내려앉는다. */
  function settled(index: number, count: number, time: number, x?: number): THREE.Vector3 {
    const spot = queueSpot(index);
    if (index >= ROW) {
      const gap = walkX(ROW - 1, count, time) - (x ?? spot.x);
      spot.y = THREE.MathUtils.lerp(spot.y, ROAD_Y, smooth(clamp01(gap / BOX - 1)));
    }
    return spot;
  }

  function passing(packet: Packet, index: number, count: number, cell: number, time: number): Pose {
    const k = staggered(time, index, count, 0.5);
    const target = cellSpot(cell);
    const position =
      k < WALK
        ? settled(index, count, time, walkX(index, count, time))
        : new THREE.Vector3(-DOOR_X + 0.35, ROAD_Y, 0);
    const exit = DOOR_X + 0.2;
    const end = SHELF_X - 2.5;
    let scale = 1;
    let mood: Mood = "calm";
    if (k < WALK) position.x = walkX(index, count, time);
    else if (k < 0.38) scale = 0;
    else if (k < 0.6) {
      position.set(THREE.MathUtils.lerp(exit - 0.5, end, (k - 0.38) / 0.22), ROAD_Y, 0);
      mood = "happy";
    } else {
      const fly = smooth((k - 0.6) / 0.4);
      position.set(end, ROAD_Y, 0).lerp(target, fly);
      position.y += bump(fly) * 0.75;
      position.z += bump(fly) * 1.5;
      mood = "happy";
      if (k >= 1 && time < 1) {
        once(`land${index}`, () => {
          const at = target.clone().add(new THREE.Vector3(0, 0.2, 0.7));
          sparks.emit(at, packet.color, { count: 7, speed: 1.4, up: 1.8, size: 0.07 });
        });
      }
    }
    return { position, mood, scale, tilt: k > 0 && k < 0.6 ? -0.06 : 0, resting: k === 0 };
  }

  /** 넘치거나 막혀서 길 앞 바닥으로 굴러떨어진다. */
  function falling(
    packet: Packet,
    index: number,
    count: number,
    why: TcpRound["lost"][number]["why"],
    lostIndex: number,
    lostCount: number,
    time: number,
  ): Pose {
    const k = staggered(time, index, count, 0.5);
    const spot = settled(index, count, time);
    const blocked = why === "block";
    const ground = floorSpot(lostIndex, lostCount, why === "router" ? -3.1 : -4);
    // 라우터 앞까지 가서 부딪히거나, 가던 자리에서 미끄러진다.
    const bonkX = why === "drop" ? spot.x - 1.6 : blocked ? spot.x + 0.16 : QUEUE_X + 0.24;
    const position = spot.clone();
    const reach = 0.3;
    let tilt = 0;
    let mood: Mood = "calm";
    if (k < reach) position.x = THREE.MathUtils.lerp(spot.x, bonkX, k / reach);
    else {
      if (time < 1)
        once(`bonk${index}`, () => {
          alarm = 1;
          const at = new THREE.Vector3(bonkX + BOX / 2, position.y + BOX / 2, 0.3);
          sparks.emit(at, bad, { count: 16, speed: 2.6, up: 2.6, size: 0.1 });
        });
      const drop = clamp01((k - reach) / 0.62);
      position.x = THREE.MathUtils.lerp(bonkX, ground.x, drop);
      position.z = THREE.MathUtils.lerp(0, ground.z, smooth(drop));
      const down = drop * drop;
      position.y =
        THREE.MathUtils.lerp(spot.y, ground.y, down) +
        bump(drop) * 0.9 +
        bump((k - 0.92) / 0.08) * 0.12;
      tilt = (1 - drop) * 0.2 - drop * Math.PI * 2;
      mood = "angry";
      if (drop >= 1) {
        tilt = lostIndex % 2 ? 0.05 : -0.05;
        mood = "bored";
        if (time < 1)
          once(`thud${index}`, () => {
            sparks.emit(ground, packet.color, { count: 6, speed: 1.6, up: 1.2, size: 0.07 });
          });
      }
    }
    return { position, mood, scale: 1, tilt, resting: k >= 0.95 && ground.y === 0 };
  }

  function movePackets(now: number, dt: number, current: TcpStageView): void {
    const { round, beat } = current;
    const sent = round?.sent ?? [];
    const lost = round?.lost ?? [];
    const busy = beat === "send" || beat === "arrive";
    const placed = new Set<number>(sent);

    sent.forEach((seq, index) => {
      const packet = packetOf(seq);
      if (beat === "send") {
        packet.pose("road", sending(index, sent.length), true, dt, now);
        return;
      }
      const lostIndex = lost.findIndex((loss) => loss.seq === seq);
      // 다음 장면에서는 도착한 자리에 그대로 머문다.
      const time = beat === "arrive" ? t : 1;
      const pose =
        lostIndex >= 0
          ? falling(packet, index, sent.length, lost[lostIndex]!.why, lostIndex, lost.length, time)
          : passing(packet, index, sent.length, landing(sent, lost, index), time);
      if (beat !== "arrive") {
        pose.position.y += lostIndex < 0 ? Math.abs(Math.sin(now * 5 + index * 0.7)) * 0.05 : 0;
        pose.resting &&= lostIndex >= 0;
      }
      packet.pose("road", pose, true, dt, now);
    });

    // 승강장에서 차례를 기다리는 상자. 앞이 떠난 다음에 당겨 앉고, 묶음이 길면 자리를 비켜 준다.
    const leaving = beat === "send" && t < 0.6;
    const line = leaving ? current.pending.slice(0, DOCK_COUNT) : current.pending;
    const waiting = line
      .map((seq, index) => ({ seq, index }))
      .filter(({ seq }) => !placed.has(seq))
      .map(({ seq, index }, order) => ({ seq, spot: leaving ? index : order }))
      .slice(0, busy && sent.length > 4 ? 0 : DOCK_COUNT);
    for (const { seq, spot } of waiting) {
      placed.add(seq);
      const pose: Pose = {
        position: dockSpot(spot),
        mood: current.shaken < 3 ? "asleep" : "calm",
        scale: 1,
        tilt: 0,
        resting: true,
      };
      packetOf(seq).pose("dock", pose, false, dt, now);
    }
    if (current.pending.length === 0) celebrate(current, placed, now, dt);
    for (const [seq, packet] of packets) if (!placed.has(seq)) packet.hide(dt);
  }

  /** 모두 건넸으면 마지막에 도착한 친구들이 선반을 가득 채우고 기뻐한다. */
  function celebrate({ total, rwnd }: TcpStageView, placed: Set<number>, now: number, dt: number) {
    for (let i = 0; i < rwnd; i++) {
      const seq = total - rwnd + 1 + i;
      const position = cellSpot(i);
      position.y += Math.abs(Math.sin(now * 4 - i * 0.45)) * 0.07;
      placed.add(seq);
      packetOf(seq).pose(
        "party",
        { position, mood: "happy", scale: 1, tilt: 0, resting: false },
        false,
        dt,
        now,
      );
    }
    once("party", () => {
      cheer = 1;
      for (const color of [warm, good, cool, blue, bad]) {
        sparks.emit(new THREE.Vector3(SHELF_X, SHELF_Y + CELL * 2, SHELF_Z + 1), color, {
          count: 20,
          speed: 3.4,
          up: 5,
          spread: 1.2,
          span: 1.3,
        });
      }
    });
  }

  /** 도착한 것끼리의 순서 = 선반의 칸 */
  const landing = (sent: readonly number[], lost: TcpRound["lost"], index: number) =>
    sent.slice(0, index).filter((seq) => !lost.some((loss) => loss.seq === seq)).length;

  function moveAcks({ round, beat }: TcpStageView): void {
    const acks = beat === "reply" && round ? round.acks : [];
    const wanted = round && round.lost.length > 0 ? Math.min(...round.lost.map((l) => l.seq)) : -1;
    let seen = 0;
    let dup = false;
    let lead: THREE.Vector3 | null = null;
    ackCards.forEach(({ mesh, words }, index) => {
      const ack = acks[index];
      const k = ack === undefined ? 0 : staggered(t, index, acks.length, 0.42);
      mesh.visible = k > 0 && k < 1;
      if (ack === undefined) return;
      const again = ack === wanted && (seen++ > 0 || round!.sent[0] === wanted);
      if (k >= 1) {
        once(`ack${index}`, () => {
          cheer = again ? cheer : 1;
          const at = new THREE.Vector3(ACK_TO, ACK_Y + 0.4, ACK_Z);
          sparks.emit(at, again ? bad : good, { count: 6, speed: 1.4, up: 2, size: 0.07 });
        });
        return;
      }
      mesh.material = again ? ackSkins.dup : ackSkins.ok;
      const ease = k < 0.5 ? 2 * k * k : 1 - (2 - 2 * k) ** 2 / 2;
      mesh.position.set(
        THREE.MathUtils.lerp(ACK_FROM, ACK_TO, 0.35 * ease + 0.65 * k),
        ACK_Y + 0.2 + (again ? Math.abs(Math.sin(k * 26)) * 0.16 : 0),
        ACK_Z,
      );
      setMap(words.material, numbers.get(String(ack)));
      if (k > 0 && (again || !lead)) {
        if (again && !dup) lead = null;
        lead ??= mesh.position;
        dup ||= again;
      }
    });
    ackSign.visible = lead !== null;
    if (!lead) return;
    const at = lead as THREE.Vector3;
    setMap(
      ackSign.material,
      decals.label(
        dup
          ? { text: `ACK ${wanted} 또!`, fill: hex(bad), ink }
          : { text: "ACK", fill: hex(good), ink },
      ),
    );
    ackSign.position.set(at.x, ACK_Y + 0.88, ACK_Z);
  }

  function greet({ beat }: TcpStageView): void {
    const words = beat === "syn" ? "SYN" : beat === "syn-ack" ? "SYN-ACK" : "ACK";
    greeter.visible = greeterSign.visible = beat === "syn" || beat === "syn-ack" || beat === "ack";
    if (!greeter.visible) return;
    const back = beat === "syn-ack";
    const k = smooth(t);
    const [from, to] = [DOCK_END - 0.75, SHELF_X - 2.5];
    const x = back ? THREE.MathUtils.lerp(to, from, k) : THREE.MathUtils.lerp(from, to, k);
    // 라우터를 훌쩍 뛰어넘는다.
    const over = Math.max(0, 1 - (x / 2.7) ** 2);
    const y = ROAD_Y + BOX / 2 + over * 2.5;
    greeter.position.set(x, y, 0.1 + over * 0.9);
    greeter.rotation.z = (back ? 1 : -1) * over * 0.22;
    greeterSign.position.set(x, y + 0.72, 0.1 + over * 0.9);
    const tint = back ? good : blue;
    (greeter.material as THREE.MeshPhysicalMaterial).color.copy(tint);
    setMap(greeterSign.material, decals.label({ text: words, fill: hex(tint), ink }));
    if (t >= 1) {
      once("greet", () => {
        cheer = 1;
        sparks.emit(greeter.position, tint, { count: 18, speed: 2.2, up: 2.8, spread: 0.3 });
      });
    }
  }

  function showDoor(current: TcpStageView, dt: number, now: number): void {
    const { round, beat, slots, doorKnown } = current;
    const lost = round?.lost ?? [];
    const spilled = beat === "arrive" && lost.some(({ why }) => why === "router");
    const passed = (round?.sent ?? []).filter((seq) => !lost.some((loss) => loss.seq === seq));
    const count = round?.sent.length ?? 0;
    const inside =
      beat === "arrive"
        ? passed.filter((seq) => staggered(t, round!.sent.indexOf(seq), count, 0.5) > 0.24).length
        : 0;
    const columns = slots / 2;
    const gap = Math.min(0.42, 1.8 / columns);
    lamps.forEach(({ socket, light }, index) => {
      const x = ((index % columns) - (columns - 1) / 2) * gap;
      const y = 1.36 - Math.floor(index / columns) * 0.36;
      socket.position.x = light.position.x = x;
      socket.position.y = light.position.y = y;
      // 칸 수를 알아내기 전에는 불이 켜진 만큼만 보인다.
      light.visible = index < inside;
      socket.visible = index < slots && (doorKnown || index < inside);
    });
    alarm = damp(alarm, 0, 1.6, dt);
    const full = spilled && alarm > 0.12;
    const tint = full ? bad : cool;
    doorLight.emissive.copy(tint);
    doorLight.color.copy(tint);
    lampOn.emissive.copy(tint);
    doorLight.emissiveIntensity = 0.35 + lit * 0.75 + alarm * (1.4 + Math.sin(now * 24));
    doorGlow.material.uniforms.uColor!.value.copy(tint);
    doorGlow.material.uniforms.uPower!.value = 0.12 + alarm * 0.7;
    write(
      routerState,
      full ? "꽉 찼어요!" : doorKnown ? `${slots}칸` : "?칸",
      full ? hex(bad) : hex(cool),
    );
    const blocked = lost.some(({ why }) => why === "block") && beat !== "reply";
    const down = blocked && !(beat === "wait" && t > 0.8);
    // 위에서 쿵 떨어지고, 치울 때는 그 자리에서 작아진다.
    const size = damp(barrier.scale.x, down ? 1 : 0.001, down ? 40 : 9, dt);
    barrier.scale.setScalar(size);
    barrier.visible = size > 0.02;
    barrier.position.y = barrier.visible ? damp(barrier.position.y, ROAD_Y, 11, dt) : ROAD_Y + 2.4;
  }

  function tick(current: TcpStageView, dt: number, now: number): void {
    const { beat, playing, shaken, round } = current;
    greet(current);
    movePackets(now, dt, current);
    moveAcks(current);
    showDoor(current, dt, now);
    doors.visible = current.rwnd < 16;

    // 연결 인사가 끝날 때마다 길이 한 단계씩 밝아진다.
    lit = damp(lit, shaken / 3, 5, dt);
    cheer = damp(cheer, 0, 3, dt);
    roadLight.emissiveIntensity = 0.04 + lit * (1.1 + Math.sin(now * 3) * 0.12) + cheer * 0.6;
    roadLight.color.copy(seam.color).lerp(cool, lit);
    railLight.emissiveIntensity = 0.05 + lit * 0.4 + cheer * 0.8;
    railLight.color.copy(seam.color).lerp(good, lit);

    const rolling = playing && (beat === "send" || beat === "arrive");
    if (rolling) conveyor = (conveyor + dt * 1.6) % 0.5;
    for (const { mesh, end, length } of slats) {
      const spots = Math.round(length / 0.5);
      for (let i = 0; i < spots; i++) {
        matrix.makeTranslation(end - 0.16 - length + i * 0.5 + conveyor, 0, 0);
        mesh.setMatrixAt(i, matrix);
      }
      mesh.instanceMatrix.needsUpdate = true;
    }

    // 시계: 기다리는 동안 한 바퀴 돌고, 다 돌면 울린다.
    const waiting = beat === "wait";
    const turn = waiting ? clamp01(t / 0.72) : 0;
    hand.rotation.z = -turn * Math.PI * 2;
    if (waiting && turn >= 1) once("ring", () => (ringing = 1));
    ringing = damp(ringing, 0, 2.2, dt);
    // 기다리는 동안에는 시계가 커져서 눈에 띈다.
    clock.scale.setScalar(damp(clock.scale.x, waiting ? 1.4 : 1, 7, dt));
    clock.rotation.z = Math.sin(now * 46) * 0.16 * ringing;
    clock.position.y = 3.82 + clock.scale.x * 0.5 + Math.abs(Math.sin(now * 20)) * 0.1 * ringing;
    bellTint.emissiveIntensity = 0.05 + ringing * 0.9;

    write(senderCwnd, current.cwnd === null ? "안녕!" : `cwnd ${current.cwnd}`, hex(warm));
    write(
      senderLeft,
      waiting ? "ACK를 기다려요" : `남은 ${current.total - current.arrived}개`,
      waiting ? hex(bad) : paper,
    );
    write(
      receiverState,
      round || current.arrived > 0
        ? `${current.arrived} / ${current.total}`
        : `rwnd ${current.rwnd}`,
      hex(good),
    );
  }
  const matrix = new THREE.Matrix4();

  return {
    update(next) {
      if (next.beat !== view?.beat || next.round !== view?.round || next.shaken !== view?.shaken) {
        t = 0;
        fired.clear();
      }
      view = next;
    },
    dispose() {
      scene.traverse((object) => {
        if (object instanceof THREE.InstancedMesh) object.dispose();
      });
      for (const material of [...skins, ...Object.values(ackSkins)]) material.dispose();
      for (const geometry of [boxShape, faceShape, numberShape]) geometry.dispose();
      footprint.geometry.dispose();
      (footprint.material as THREE.Material).dispose();
      decals.dispose();
      numbers.dispose();
      stage.dispose();
    },
  };
}
