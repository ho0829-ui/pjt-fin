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
} from "@/three/stageKit";
import { readCssTokenColor } from "@/three/tokens";
import type { ActiveQualityTier } from "@/three/types";

import { PROCESS_COLOR_TOKENS } from "./cpuHelpers";
import { type CpuActor, cpuLaneAt } from "./cpuStageModel";

export interface CpuStageView {
  /** 위에서부터 줄 하나씩. 대결이면 둘이다. */
  lanes: readonly CpuSchedulerResult[];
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
}

/** 작업 하나. 머리 밑에 쌓인 판이 남은 실행 시간이고, CPU 위에서 한 판씩 녹는다. */
class Worker {
  readonly group = new THREE.Group();
  private readonly slabs: THREE.InstancedMesh;
  private readonly head: THREE.Mesh;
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
    const skin = clay(color, { roughness: 0.48 });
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
    this.head = block([0.98, HEAD, 0.94], skin, 0.2);
    this.face = new THREE.Mesh(
      new THREE.PlaneGeometry(0.66, 0.58),
      new THREE.MeshBasicMaterial({ transparent: true, toneMapped: false }),
    );
    this.face.position.z = 0.475;
    this.head.add(this.face);
    this.group.add(this.slabs, this.head, this.label);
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

  dispose(): void {
    this.slabs.dispose();
  }
}

/** 맨 아래 판이 남은 비율 */
function part0(remaining: number, count: number): number {
  return remaining - (count - 1);
}

class Lane {
  readonly group = new THREE.Group();
  private readonly workers = new Map<string, Worker>();
  private readonly slats: THREE.InstancedMesh;
  private readonly ring: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>;
  private readonly blades = new THREE.Group();
  private readonly glow;
  private readonly sign = labelSprite(0.62);
  private readonly status = labelSprite(0.4);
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
  ) {
    const add = (mesh: THREE.Object3D, x: number, y: number, z: number) => {
      mesh.position.set(x, y, z);
      this.group.add(mesh);
      return mesh;
    };
    add(block([60, 0.5, 5.2], paint.floor, 0.12), 0, -0.25, -0.35);

    // 준비 큐: 컨베이어. 왼쪽은 화면 밖까지 이어진다.
    add(block([26, 0.3, 1.5], paint.belt, 0.14), QUEUE_X - 12.4, BELT_TOP - 0.17, 0);
    for (const z of [0.82, -0.82]) {
      add(block([26, 0.2, 0.14], paint.pipe, 0.06), QUEUE_X - 12.4, BELT_TOP - 0.08, z);
    }
    for (let i = 0; i < 9; i++) {
      add(block([0.24, 0.6, 1.3], paint.steel, 0.05), QUEUE_X + 0.1 - i * 3, 0.28, 0);
    }
    this.slats = new THREE.InstancedMesh(new THREE.BoxGeometry(0.07, 0.03, 1.36), paint.slat, 44);
    this.slats.position.y = BELT_TOP - 0.015;
    this.slats.receiveShadow = true;
    this.group.add(this.slats);

    // CPU: 연구실의 원형 콘솔과 같은 흰 몸체, 주황 배관, 하늘색 빛
    const drum = new THREE.Mesh(new THREE.CylinderGeometry(1.12, 1.3, 0.62, 48), paint.shell);
    const collar = new THREE.Mesh(new THREE.TorusGeometry(1.08, 0.11, 16, 56), paint.shell);
    collar.rotation.x = Math.PI / 2;
    for (const mesh of [drum, collar]) mesh.castShadow = mesh.receiveShadow = true;
    add(drum, CORE_X, 0.33, 0);
    add(collar, CORE_X, 0.68, 0);
    add(
      new THREE.Mesh(new THREE.CylinderGeometry(0.98, 0.98, 0.1, 48), paint.dark),
      CORE_X,
      0.68,
      0,
    );
    this.ring = new THREE.Mesh(
      new THREE.TorusGeometry(0.86, 0.05, 12, 64),
      clay(colors.cool, { emissive: 1 }),
    );
    this.ring.rotation.x = Math.PI / 2;
    add(this.ring, CORE_X, 0.78, 0);
    for (let i = 0; i < 6; i++) {
      const blade = block([0.5, 0.05, 0.12], clay(colors.cool, { emissive: 0.7 }), 0.02);
      blade.castShadow = false;
      blade.position.x = 0.5;
      const arm = new THREE.Group();
      arm.rotation.y = (i / 6) * Math.PI * 2;
      arm.add(blade);
      this.blades.add(arm);
    }
    add(this.blades, CORE_X, 0.76, 0);
    this.glow = glowDisc(colors.cool, 2.5);
    this.glow.rotation.x = -Math.PI / 2;
    add(this.glow, CORE_X, 0.85, 0);

    // 뒤쪽 계기판과 배관
    add(block([2.9, 4.6, 0.55], paint.shell, 0.18), CORE_X, 2.3, -1.75);
    add(block([2.55, 1.05, 0.1], paint.dark, 0.1), CORE_X, 3.92, -1.44);
    for (const side of [-1, 1]) {
      const curve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(CORE_X + side * 1.1, 0.35, -0.5),
        new THREE.Vector3(CORE_X + side * 1.75, 0.4, -0.95),
        new THREE.Vector3(CORE_X + side * 1.85, 1.5, -1.7),
        new THREE.Vector3(CORE_X + side * 1.85, 3.3, -1.75),
        new THREE.Vector3(CORE_X + side * 1.3, 3.75, -1.75),
      ]);
      const pipe = new THREE.Mesh(new THREE.TubeGeometry(curve, 40, 0.13, 12), paint.pipe);
      pipe.castShadow = true;
      this.group.add(pipe);
    }
    this.sign.material.depthTest = this.status.material.depthTest = true;
    this.sign.renderOrder = this.status.renderOrder = 2;
    add(this.sign, CORE_X, 4.1, -1.3);
    add(this.status, CORE_X, 3.62, -1.3);

    // 끝난 작업이 쉬는 자리
    add(block([26, 0.3, 1.5], paint.shell, 0.14), DOCK_X + 12.2, BELT_TOP - 0.16, 0);
    for (let i = 0; i < 9; i++) {
      add(block([0.24, 0.6, 1.3], paint.steel, 0.05), DOCK_X + 0.2 + i * 3, 0.28, 0);
    }

    this.sparks = new Sparks(110);
    this.group.add(this.sparks.mesh);
  }

  update(
    result: CpuSchedulerResult,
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

    setMap(
      this.sign.material,
      this.decals.label({ text: result.config.algorithm, ink: this.colors.light }),
    );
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
      const unit = Math.min(0.17, MAX_STACK / longest);
      view.lanes.forEach((result, index) => {
        lanes[index]?.update(result, view.tick, fraction, unit, view.playing, seconds, dt, now);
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
    steel: clay(readCssTokenColor("--stage-steel", "light"), { roughness: 0.5, metalness: 0.4 }),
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
      target: [(left + right) / 2, duel ? 4.35 : 2.2, duel ? -1.6 : 0],
      direction: [0, duel ? 0.3 : 0.36, 1],
      width: right - left + (duel ? 2.4 : 1.2),
      height: duel ? 11 : 5.5,
    });
  }

  let layoutKey = "";
  return {
    update(next) {
      if (next.tick !== view.tick || !next.playing) fraction = 0;
      view = next;
      while (lanes.length < next.lanes.length) {
        const lane = new Lane(paint, colors, decals);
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
