import * as THREE from "three";

import type { CpuSchedulerResult } from "@/simulators/cpu_scheduler";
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
  flange,
  frame,
  legs,
  repeat,
  roundedBox,
  softFloor,
  turned,
} from "@/three/stageParts";
import { readCssTokenColor } from "@/three/tokens";
import type { ActiveQualityTier } from "@/three/types";

import { PROCESS_COLOR_TOKENS } from "./cpuHelpers";
import { type CpuActor, cpuLaneAt } from "./cpuStageModel";

export interface CpuStageView {
  /** 위에서부터 줄 하나씩. 대결이면 둘이다. */
  lanes: readonly CpuSchedulerResult[];
  /** 줄마다 간판에 적을 이름. 없으면 알고리즘 이름을 쓴다. */
  signs?: readonly string[];
  tick: number;
  playing: boolean;
  intervalMs: number;
}

export interface CpuStageHandle {
  update(view: CpuStageView): void;
  dispose(): void;
}

const CORE_X = 1.1;
const SLOT = 1.22;
const QUEUE_X = -1.15;
const DOCK_X = 3.55;
const BELT_TOP = 0.74;
const CORE_TOP = 0.86;
const HEAD = 0.66;
const MAX_STACK = 1.8;
/** 대결에서는 위아래로 나눠 보이므로 쌓인 높이를 낮춘다. */
const MAX_STACK_DUEL = 1.35;
const MAX_SLABS = 30;
/** 대결할 때 뒤쪽 줄을 올려 두는 자리 */
const BACK_LANE = { y: 5, z: -3.4 };

function moodOf(actor: CpuActor): Mood {
  if (actor.place === "core") return "happy";
  if (actor.waited >= 10) return "angry";
  if (actor.waited >= 5) return "bored";
  return actor.place === "done" ? "happy" : "calm";
}

function slotOf(actor: CpuActor): readonly [number, number] {
  if (actor.place === "core") return [CORE_X, CORE_TOP];
  if (actor.place === "done") return [DOCK_X + actor.order * SLOT, BELT_TOP];
  return [QUEUE_X - actor.order * SLOT, BELT_TOP];
}

interface Paint {
  shell: THREE.MeshStandardMaterial;
  dark: THREE.MeshStandardMaterial;
  belt: THREE.MeshStandardMaterial;
  slat: THREE.MeshStandardMaterial;
  floor: THREE.MeshStandardMaterial;
  pipe: THREE.MeshStandardMaterial;
  steel: THREE.MeshStandardMaterial;
  glass: THREE.MeshStandardMaterial;
  panel: THREE.MeshStandardMaterial;
  seam: THREE.MeshStandardMaterial;
}

/** 작업 하나. 머리 밑에 쌓인 판이 남은 실행 시간이고, CPU 위에서 한 판씩 녹는다. */
class Worker {
  readonly group = new THREE.Group();
  private readonly slabs: THREE.InstancedMesh;
  private readonly head: THREE.Mesh;
  /** 발밑의 어둠. 뛰어오른 동안에는 숨긴다. */
  private readonly footprint: THREE.Mesh;
  private readonly face: THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial>;
  private readonly label = labelSprite(0.44);
  private readonly dummy = new THREE.Object3D();
  private readonly from = new THREE.Vector3();
  private place: CpuActor["place"] = "outside";
  private hop = 1;
  private shown = 0;
  private squash = 0;

  constructor(
    readonly color: THREE.Color,
    private readonly decals: DecalLibrary,
    private readonly ink: string,
  ) {
    const skin = toy(color);
    const body = block(
      [1, 1, 0.92],
      clay(readCssTokenColor("--stage-white", "light"), { roughness: 0.55 }),
      0.09,
    );
    this.slabs = new THREE.InstancedMesh(body.geometry, body.material, MAX_SLABS);
    this.slabs.castShadow = true;
    this.slabs.receiveShadow = true;
    this.slabs.frustumCulled = false;
    const pale = readCssTokenColor("--stage-white", "light");
    for (let i = 0; i < MAX_SLABS; i++) {
      this.slabs.setColorAt(i, color.clone().lerp(pale, i % 2 ? 0.34 : 0.2));
    }
    this.head = block([0.98, HEAD, 0.94], skin, 0.22);
    this.face = new THREE.Mesh(
      new THREE.PlaneGeometry(0.66, 0.58),
      new THREE.MeshBasicMaterial({ transparent: true, toneMapped: false }),
    );
    this.face.position.z = 0.475;
    this.head.add(this.face);
    this.footprint = contactShadow(1.36, 1.24, 0.4);
    this.footprint.position.y = 0.012;
    this.group.add(this.footprint, this.slabs, this.head, this.label);
    this.group.visible = false;
  }

  private stack(unit: number, remaining: number): void {
    const count = Math.min(MAX_SLABS, Math.ceil(remaining - 0.001));
    for (let i = 0; i < count; i++) {
      // 맨 아래 판부터 녹는다.
      const part = i === 0 ? remaining - (count - 1) : 1;
      const bottom = i === 0 ? 0 : (part0(remaining, count) + i - 1) * unit;
      this.dummy.position.set(0, bottom + (part * unit) / 2, 0);
      this.dummy.scale.set(1, Math.max(part * unit * 0.86, 0.001), 1);
      this.dummy.updateMatrix();
      this.slabs.setMatrixAt(i, this.dummy.matrix);
    }
    this.slabs.count = count;
    this.slabs.instanceMatrix.needsUpdate = true;
  }

  update(actor: CpuActor, unit: number, dt: number, now: number, hopSeconds: number): void {
    const [x, y] = slotOf(actor);
    const { position } = this.group;
    if (actor.place !== this.place) {
      const entering = this.place === "outside";
      this.place = actor.place;
      if (actor.place === "outside") {
        this.group.visible = false;
        return;
      }
      this.from.copy(position);
      if (entering) {
        // 새로 도착한 작업은 위에서 떨어진다.
        this.from.set(x, y + 4.6, 0);
        this.shown = actor.remaining;
      }
      position.copy(this.from);
      this.hop = 0;
    }
    if (actor.place === "outside") return;
    this.group.visible = true;

    if (this.hop < 1) {
      this.hop = Math.min(1, this.hop + dt / hopSeconds);
      const drop = this.from.y - y > 3;
      const k = drop ? this.hop ** 2 : this.hop * this.hop * (3 - 2 * this.hop);
      position.set(
        THREE.MathUtils.lerp(this.from.x, x, k),
        THREE.MathUtils.lerp(this.from.y, y, k) + (drop ? 0 : Math.sin(k * Math.PI) * 1.5),
        drop ? 0 : Math.sin(k * Math.PI) * 0.9,
      );
      if (this.hop >= 1) this.squash = 1;
    } else {
      position.set(damp(position.x, x, 9, dt), damp(position.y, y, 14, dt), 0);
    }

    this.footprint.visible = this.hop >= 1 && actor.place !== "core";

    this.shown = damp(this.shown, actor.remaining, 16, dt);
    this.stack(unit, this.shown < 0.02 ? 0 : this.shown);
    this.squash = damp(this.squash, 0, 7, dt);
    const wobble = Math.sin(now * 26) * this.squash * 0.16;
    const mood = moodOf(actor);
    const fidget = mood === "angry" && actor.place === "queue" ? Math.sin(now * 30) * 0.022 : 0;
    this.group.scale.set(1 + wobble, 1 - wobble, 1 + wobble);
    this.group.rotation.z = fidget;
    const breathe = Math.sin(now * 2.4 + actor.index) * 0.012;
    const top = this.shown < 0.02 ? 0 : this.shown * unit;
    this.head.position.y = top + HEAD / 2 + breathe;
    this.head.rotation.x = actor.place === "core" ? Math.sin(now * 9) * 0.035 : 0;

    setMap(this.face.material, this.decals.face(mood, this.ink));
    const text =
      actor.place === "core"
        ? `${actor.id} 남은 ${Math.max(1, Math.ceil(actor.remaining))}`
        : actor.waited > 0 || actor.place === "done"
          ? `${actor.id} 대기 ${actor.waited}`
          : actor.id;
    setMap(
      this.label.material,
      this.decals.label({ text, fill: `#${this.color.getHexString()}`, ink: this.ink }),
    );
    this.label.position.y = top + HEAD + 0.36;
  }

  /** 이름표와 표정 그림은 무대가 함께 쓰므로 남겨 둔다. */
  dispose(): void {
    this.slabs.dispose();
    this.group.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return;
      object.geometry.dispose();
      (object.material as THREE.Material).dispose();
    });
    this.label.material.dispose();
  }
}

/** 맨 아래 판이 남은 비율 */
function part0(remaining: number, count: number): number {
  return remaining - (count - 1);
}

function castNoShadow(root: THREE.Object3D): void {
  root.traverse((o) => (o.castShadow = false));
}

class Lane {
  readonly group = new THREE.Group();
  private readonly workers = new Map<string, Worker>();
  private readonly slats: THREE.InstancedMesh;
  private readonly ring: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>;
  private readonly blades = new THREE.Group();
  private readonly glow;
  private readonly sign = labelSprite(0.66);
  private readonly status = labelSprite(0.46);
  private readonly sparks: Sparks;
  private readonly dummy = new THREE.Object3D();
  private belt = 0;
  private power = 0;
  private sparkDebt = 0;
  private ids = "";

  constructor(
    paint: Paint,
    private readonly colors: {
      cool: THREE.Color;
      warm: THREE.Color;
      process: THREE.Color[];
      ink: string;
      light: string;
      dark: string;
    },
    private readonly decals: DecalLibrary,
    /** 뒤쪽 위에 올려 두는 줄이면 받침대를 달고, 아래 줄 뒤에 떨어질 그림자를 끈다. */
    private readonly raised: boolean,
  ) {
    const add = (mesh: THREE.Object3D, x: number, y: number, z: number) => {
      mesh.position.set(x, y, z);
      this.group.add(mesh);
      return mesh;
    };
    if (raised) {
      const deck = block([60, 0.36, 4.6], paint.floor, 0.1);
      add(deck, 0, -0.18, -0.2);
      add(block([60, 0.09, 0.05], paint.pipe, 0.02), 0, -0.12, 2.11);
    } else {
      // 앞쪽 가장자리는 화면 밖, 뒤쪽은 배경으로 스며든다.
      add(softFloor(60, 24), 0, 0, -3);
    }

    // 준비 큐: 컨베이어. 왼쪽은 화면 밖까지 이어지고 오른쪽 끝은 롤러를 감아 돈다.
    const beltEnd = QUEUE_X + 0.68;
    const track = new THREE.Mesh(belt(26, 0.3, 1.38), paint.belt);
    track.castShadow = track.receiveShadow = true;
    add(track, beltEnd, BELT_TOP, 0);
    for (const z of [0.79, -0.79]) {
      add(block([26, 0.2, 0.13], paint.pipe, 0.06), beltEnd - 13.15, BELT_TOP - 0.15, z);
    }
    const hub = new THREE.CylinderGeometry(0.19, 0.19, 0.15, 32).rotateX(Math.PI / 2);
    const axle = new THREE.CylinderGeometry(0.075, 0.075, 0.2, 6).rotateX(Math.PI / 2);
    const ends = [0.79, -0.79].map((z) => [beltEnd - 0.15, BELT_TOP - 0.15, z] as const);
    this.group.add(repeat(hub, paint.pipe, ends), repeat(axle, paint.steel, ends));
    const legsAt = (from: number, step: number) => {
      const xs = Array.from({ length: 9 }, (_, i) => from + i * step);
      return legs(xs, { height: BELT_TOP - 0.28, spread: 1.24, steel: paint.steel });
    };
    this.group.add(legsAt(QUEUE_X, -2.6));
    this.slats = new THREE.InstancedMesh(roundedBox([0.09, 0.05, 1.26], 0.02), paint.slat, 44);
    this.slats.position.y = BELT_TOP - 0.008;
    this.slats.receiveShadow = true;
    this.group.add(this.slats);
    add(contactShadow(27, 2.3, 0.3), beltEnd - 13.1, 0.01, 0);

    // CPU: 연구실의 원형 콘솔과 같은 흰 몸체, 주황 배관, 하늘색 빛
    const drum = turned(
      [
        [0, 0],
        [1.44, 0],
        [1.44, 0.11],
        [1.3, 0.15],
        [1.17, 0.52],
        [1.24, 0.6],
        [1.2, 0.78],
        [1.0, 0.78],
        [0.97, 0.7],
        [0, 0.7],
      ],
      paint.shell,
    );
    add(drum, CORE_X, 0, 0);
    const band = (radius: number, thick: number, y: number, material: THREE.Material) => {
      const mesh = new THREE.Mesh(new THREE.TorusGeometry(radius, thick, 10, 72), material);
      mesh.rotation.x = Math.PI / 2;
      add(mesh, CORE_X, y, 0);
    };
    band(1.31, 0.014, 0.135, paint.seam);
    band(1.185, 0.03, 0.53, paint.pipe);
    add(contactShadow(3.9, 3.9, 0.5), CORE_X, 0.012, 0);
    add(
      new THREE.Mesh(new THREE.CylinderGeometry(0.96, 0.96, 0.06, 64), paint.dark),
      CORE_X,
      0.7,
      0,
    );
    this.ring = new THREE.Mesh(
      new THREE.TorusGeometry(0.88, 0.045, 14, 72),
      clay(colors.cool, { emissive: 1 }),
    );
    this.ring.rotation.x = Math.PI / 2;
    add(this.ring, CORE_X, 0.77, 0);
    const spindle = turned(
      [
        [0, 0],
        [0.2, 0],
        [0.17, 0.07],
        [0, 0.08],
      ],
      paint.steel,
      0.02,
    );
    add(spindle, CORE_X, 0.73, 0);
    const blade = clay(colors.cool, { emissive: 0.7 });
    for (let i = 0; i < 9; i++) {
      const fin = block([0.56, 0.035, 0.13], blade, 0.016);
      fin.castShadow = false;
      fin.position.x = 0.5;
      // 선풍기 날개처럼 살짝 비튼다.
      fin.rotation.x = 0.5;
      const arm = new THREE.Group();
      arm.rotation.y = (i / 9) * Math.PI * 2;
      arm.add(fin);
      this.blades.add(arm);
    }
    add(this.blades, CORE_X, 0.755, 0);
    this.glow = glowDisc(colors.cool, 2.5);
    this.glow.rotation.x = -Math.PI / 2;
    add(this.glow, CORE_X, 0.85, 0);

    this.tower(paint, add);

    // 끝난 작업이 쉬는 자리
    const dockEnd = DOCK_X - 0.72;
    add(block([26, 0.28, 1.56], paint.shell, 0.13), dockEnd + 13, BELT_TOP - 0.155, 0);
    add(block([25.86, 0.045, 0.03], paint.pipe, 0.014), dockEnd + 13.1, BELT_TOP - 0.17, 0.775);
    this.group.add(
      repeat(
        roundedBox([1.06, 0.03, 1.12], 0.014),
        paint.panel,
        Array.from({ length: 9 }, (_, i) => [DOCK_X + i * SLOT, BELT_TOP - 0.014, 0] as const),
      ),
    );
    this.group.add(legsAt(DOCK_X - 0.2, 2.6));
    add(contactShadow(27, 2.4, 0.3), dockEnd + 13.1, 0.01, 0);

    this.sparks = new Sparks(110);
    this.group.add(this.sparks.mesh);
    if (raised) castNoShadow(this.group);
  }

  /** 뒤쪽 계기판: 받침, 이음매가 있는 앞판, 안으로 들어간 화면, 양옆의 배관 */
  private tower(
    paint: Paint,
    add: (mesh: THREE.Object3D, x: number, y: number, z: number) => THREE.Object3D,
  ): void {
    const back = -1.78;
    const face = back + 0.3;
    add(block([3.16, 0.3, 0.92], paint.steel, 0.08), CORE_X, 0.15, back);
    add(block([2.92, 4.3, 0.6], paint.shell, 0.16), CORE_X, 2.42, back);
    add(block([3.04, 0.16, 0.72], paint.shell, 0.07), CORE_X, 4.62, back);
    add(block([2.96, 0.05, 0.64], paint.pipe, 0.02), CORE_X, 4.51, back);
    add(contactShadow(4.2, 2.2, 0.42), CORE_X, 0.011, back);

    // 앞판. 둘레의 홈과 네 귀퉁이 나사로 뜯어낼 수 있는 덮개처럼 보인다.
    add(block([2.44, 1.98, 0.02], paint.seam, 0.009), CORE_X, 1.86, face + 0.002);
    add(block([2.38, 1.92, 0.05], paint.panel, 0.022), CORE_X, 1.86, face + 0.012);
    const screw = new THREE.CylinderGeometry(0.045, 0.045, 0.03, 6).rotateX(Math.PI / 2);
    this.group.add(
      repeat(
        screw,
        paint.steel,
        [-1, 1].flatMap((sx) =>
          [-1, 1].map((sy) => [CORE_X + sx * 1.06, 1.86 + sy * 0.83, face + 0.045] as const),
        ),
      ),
      repeat(
        roundedBox([0.36, 0.05, 0.03], 0.014),
        paint.dark,
        [-1, 1].flatMap((side) =>
          Array.from(
            { length: 7 },
            (_, i) => [CORE_X + side * 0.82, 1.4 + i * 0.13, face + 0.035] as const,
          ),
        ),
      ),
    );

    // 화면: 두꺼운 틀 안쪽에 유리가 한 단 들어가 있다.
    add(frame([2.72, 1.32, 0.24], 0.13, paint.dark, 0.14), CORE_X, 3.7, face + 0.08);
    const glass = block([2.5, 1.1, 0.03], paint.glass, 0.014);
    glass.castShadow = false;
    add(glass, CORE_X, 3.7, face + 0.02);
    const lamp = block([0.52, 0.04, 0.03], this.ring.material, 0.014);
    lamp.castShadow = false;
    add(lamp, CORE_X, 3.105, face + 0.2);
    this.sign.material.depthTest = this.status.material.depthTest = true;
    this.sign.renderOrder = this.status.renderOrder = 2;
    add(this.sign, CORE_X, 3.87, face + 0.12);
    add(this.status, CORE_X, 3.4, face + 0.12);

    for (const side of [-1, 1]) {
      const at = (x: number, y: number, z: number) => new THREE.Vector3(CORE_X + side * x, y, z);
      const curve = new THREE.CatmullRomCurve3([
        at(1.08, 0.36, -0.55),
        at(1.62, 0.36, -0.86),
        at(1.88, 0.75, -1.45),
        at(1.9, 1.6, back),
        at(1.9, 3.1, back),
        at(1.8, 3.62, back),
        at(1.4, 3.78, back),
      ]);
      const pipe = new THREE.Mesh(new THREE.TubeGeometry(curve, 72, 0.13, 18), paint.pipe);
      pipe.castShadow = pipe.receiveShadow = true;
      this.group.add(
        pipe,
        flange(
          at(1.1, 0.36, -0.56),
          at(2.05, 0.36, -1.08).sub(at(1.1, 0.36, -0.56)),
          0.13,
          paint.steel,
        ),
        flange(at(1.44, 3.78, back), new THREE.Vector3(side, 0, 0), 0.13, paint.steel),
      );
      for (const y of [1.75, 2.9]) {
        add(block([0.36, 0.1, 0.34], paint.steel, 0.045), CORE_X + side * 1.9, y, back);
        add(block([0.4, 0.07, 0.12], paint.steel, 0.03), CORE_X + side * 1.62, y, back);
      }
    }
  }

  update(
    result: CpuSchedulerResult,
    sign: string,
    tick: number,
    fraction: number,
    unit: number,
    moving: boolean,
    seconds: number,
    dt: number,
    now: number,
  ): void {
    const state = cpuLaneAt(result, tick, fraction);
    const ids = state.actors.map(({ id }) => id).join();
    if (ids !== this.ids) {
      this.ids = ids;
      const keep = new Set(state.actors.map(({ id }) => id));
      for (const [id, worker] of this.workers) {
        if (keep.has(id)) continue;
        this.group.remove(worker.group);
        worker.dispose();
        this.workers.delete(id);
      }
    }
    for (const actor of state.actors) {
      let worker = this.workers.get(actor.id);
      if (!worker) {
        const color = this.colors.process[actor.index % this.colors.process.length]!;
        worker = new Worker(color, this.decals, this.colors.ink);
        this.workers.set(actor.id, worker);
        this.group.add(worker.group);
        if (this.raised) castNoShadow(worker.group);
      }
      worker.update(actor, unit, dt, now, Math.min(0.5, seconds * 1.1));
    }

    const running = state.running !== null;
    this.power = damp(this.power, running ? 1 : state.switching ? 0.7 : 0.12, 8, dt);
    const blink = state.switching ? 0.55 + 0.45 * Math.sin(now * 22) : 1;
    const tint = state.switching ? this.colors.warm : this.colors.cool;
    this.ring.material.emissive.lerp(tint, 1 - Math.exp(-dt * 14));
    this.ring.material.emissiveIntensity = this.power * blink * 2.4;
    this.glow.material.uniforms.uColor!.value.lerp(tint, 1 - Math.exp(-dt * 14));
    this.glow.material.uniforms.uPower!.value = this.power * blink * 0.42;
    this.blades.rotation.y -= dt * (running && moving ? 9 : 0.5);

    if (running && moving) {
      const color = this.workers.get(state.running!)?.color ?? this.colors.cool;
      this.sparkDebt += dt * 34;
      while (this.sparkDebt > 1) {
        this.sparkDebt -= 1;
        this.sparks.emit(new THREE.Vector3(CORE_X, CORE_TOP + 0.05, 0), color, {
          speed: 1.5,
          up: 1.9,
          spread: 0.62,
        });
      }
    }
    this.sparks.update(dt);

    if (moving) this.belt = (this.belt + dt * 0.9) % 0.6;
    for (let i = 0; i < this.slats.count; i++) {
      this.dummy.position.set(QUEUE_X + 0.45 - i * 0.6 + (this.belt - 0.6), 0, 0);
      this.dummy.updateMatrix();
      this.slats.setMatrixAt(i, this.dummy.matrix);
    }
    this.slats.instanceMatrix.needsUpdate = true;

    setMap(this.sign.material, this.decals.label({ text: sign, ink: this.colors.light }));
    const status = state.finished
      ? "모두 끝!"
      : state.switching
        ? "작업 바꾸는 중"
        : running
          ? `${state.running} 실행 중`
          : "쉬는 중";
    setMap(
      this.status.material,
      this.decals.label({ text: status, ink: `#${tint.getHexString()}` }),
    );
  }

  dispose(): void {
    for (const worker of this.workers.values()) worker.dispose();
    this.slats.dispose();
    this.sparks.mesh.dispose();
  }
}

export function createCpuStage(
  canvas: HTMLCanvasElement,
  options: { quality: ActiveQualityTier; onLost: () => void },
): CpuStageHandle {
  let view: CpuStageView = { lanes: [], tick: 0, playing: false, intervalMs: 450 };
  /** 지금 칸이 시작된 뒤 지난 비율 */
  let fraction = 0;
  const decals = new DecalLibrary();
  const stage = createStage(canvas, {
    quality: options.quality,
    onLost: options.onLost,
    onUpdate(dt, now) {
      const seconds = view.intervalMs / 1000;
      if (view.playing) fraction = Math.min(1, fraction + dt / seconds);
      const longest = Math.max(1, ...view.lanes.flatMap((r) => r.processes.map((p) => p.burst)));
      const highest = view.lanes.length > 1 ? MAX_STACK_DUEL : MAX_STACK;
      const unit = Math.min(0.17, highest / longest);
      view.lanes.forEach((result, index) => {
        const sign = view.signs?.[index] ?? result.config.algorithm;
        lanes[index]?.update(
          result,
          sign,
          view.tick,
          fraction,
          unit,
          view.playing,
          seconds,
          dt,
          now,
        );
      });
    },
  });

  const token = (name: string, theme: "dark" | "light" = "light") =>
    readCssTokenColor(name, "light", theme);
  const white = readCssTokenColor("--stage-shell", "light");
  const orange = token("--color-building-os");
  const paint: Paint = {
    shell: clay(white, { roughness: 0.42 }),
    dark: clay(readCssTokenColor("--stage-screen", "light"), { roughness: 0.3 }),
    belt: clay(readCssTokenColor("--stage-belt", "light"), { roughness: 0.75 }),
    slat: clay(readCssTokenColor("--stage-slat", "light"), { roughness: 0.7 }),
    floor: clay(readCssTokenColor("--stage-floor", "light"), { roughness: 0.92 }),
    pipe: clay(orange, { roughness: 0.38 }),
    steel: clay(readCssTokenColor("--stage-steel", "light"), { roughness: 0.42, metalness: 0.55 }),
    glass: clay(readCssTokenColor("--stage-screen", "light"), { roughness: 0.18, emissive: 0.12 }),
    panel: clay(readCssTokenColor("--stage-panel", "light"), { roughness: 0.6 }),
    seam: clay(readCssTokenColor("--stage-seam", "light"), { roughness: 0.8 }),
  };
  const colors = {
    cool: token("--color-building-control-room"),
    warm: orange,
    process: PROCESS_COLOR_TOKENS.map((name) => token(name)),
    ink: `#${token("--color-on-accent").getHexString()}`,
    light: `#${token("--color-ink-strong", "dark").getHexString()}`,
    dark: `#${token("--color-ink-strong").getHexString()}`,
  };
  const lanes: Lane[] = [];

  function frameView(): void {
    const count = Math.max(2, ...view.lanes.map((r) => r.processes.length));
    const left = QUEUE_X - (count - 1) * SLOT + 0.45;
    const right = DOCK_X + count * SLOT - 0.45;
    const duel = view.lanes.length > 1;
    stage.frame({
      target: [(left + right) / 2, duel ? 4.5 : 2.28, duel ? -1.6 : 0],
      direction: [0, duel ? 0.3 : 0.36, 1],
      width: right - left + (duel ? 2.4 : 1.2),
      height: duel ? 11.7 : 5.75,
    });
  }

  let layoutKey = "";
  return {
    update(next) {
      if (next.tick !== view.tick || !next.playing) fraction = 0;
      view = next;
      while (lanes.length < next.lanes.length) {
        const lane = new Lane(paint, colors, decals, lanes.length > 0);
        lanes.push(lane);
        stage.scene.add(lane.group);
      }
      lanes.forEach((lane, index) => {
        lane.group.visible = index < next.lanes.length;
        // 첫째 줄이 앞, 견줄 줄이 뒤쪽 위에 놓인다.
        if (index === 1) lane.group.position.set(0, BACK_LANE.y, BACK_LANE.z);
      });
      const key = `${next.lanes.length}:${Math.max(...next.lanes.map((r) => r.processes.length))}`;
      if (key !== layoutKey) {
        layoutKey = key;
        frameView();
      }
    },
    dispose() {
      for (const lane of lanes) lane.dispose();
      decals.dispose();
      stage.dispose();
    },
  };
}
