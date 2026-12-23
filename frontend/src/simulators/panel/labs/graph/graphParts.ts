import * as THREE from "three";

import {
  block,
  clay,
  damp,
  type DecalLibrary,
  glowDisc,
  labelSprite,
  type Mood,
  setMap,
  toy,
} from "@/three/stageKit";
import { contactShadow, repeat, roundedBox, turned } from "@/three/stageParts";

/** 그래프 무대의 물체들: 방(섬), 복도(다리), 이름 상자, 탐험 로봇, 보물 상자 */

export interface Paint {
  shell: THREE.MeshStandardMaterial;
  dark: THREE.MeshStandardMaterial;
  screen: THREE.MeshStandardMaterial;
  steel: THREE.MeshStandardMaterial;
  panel: THREE.MeshStandardMaterial;
  seam: THREE.MeshStandardMaterial;
  belt: THREE.MeshStandardMaterial;
  slat: THREE.MeshStandardMaterial;
  accent: THREE.MeshStandardMaterial;
  gold: THREE.MeshStandardMaterial;
  wood: THREE.MeshStandardMaterial;
}

export interface Tint {
  accent: THREE.Color;
  gold: THREE.Color;
  good: THREE.Color;
  off: THREE.Color;
  white: THREE.Color;
  /** 어두운 화면 위 글자 */
  paper: string;
  /** 색 상자 위 얼굴과 글자 */
  ink: string;
}

export const ISLAND_R = 1.06;
export const ISLAND_H = 0.56;
export const CUBE = 0.68;

export function put<T extends THREE.Object3D>(
  parent: THREE.Object3D,
  mesh: T,
  x: number,
  y: number,
  z: number,
): T {
  mesh.position.set(x, y, z);
  parent.add(mesh);
  return mesh;
}

export function flat<T extends THREE.Object3D>(mesh: T): T {
  mesh.castShadow = false;
  return mesh;
}

export type NameMesh = THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial>;

/** 내려다보는 사람 쪽으로 기울인 명패. 글자는 판에 붙어 있어 다른 물체에 제대로 가린다. */
export function plate(
  parent: THREE.Object3D,
  decals: DecalLibrary,
  paint: Paint,
  size: readonly [number, number],
  at: readonly [number, number, number],
  text: string,
  scale: number,
  ink: string,
  /** 둥근 받침의 옆쪽에 달 때 그 면을 따라 돌린다. */
  turn = 0,
): NameMesh {
  const [width, height] = size;
  const board = put(parent, new THREE.Group(), ...at);
  board.rotation.set(-0.62, turn, 0, "YXZ");
  put(board, block([width + 0.12, height + 0.12, 0.1], paint.steel, 0.05), 0, 0, 0);
  put(board, flat(block([width, height, 0.04], paint.screen, 0.018)), 0, 0, 0.045);
  const name = new THREE.Mesh(
    new THREE.PlaneGeometry(scale * 3, scale),
    new THREE.MeshBasicMaterial({ transparent: true, toneMapped: false }),
  );
  name.raycast = () => {};
  setMap(name.material, decals.label({ text, ink }));
  return put(board, name, 0, 0, 0.072);
}

/** 방 하나. 둥근 받침 위의 판이 방문하면 켜지고, 앞 명패에 이름과 거리가 나온다. */
export class Island {
  readonly group = new THREE.Group();
  readonly cap: THREE.MeshStandardMaterial;
  readonly ring: THREE.MeshStandardMaterial;
  private readonly name: NameMesh;
  private readonly capGoal = new THREE.Color();
  private readonly ringGoal = new THREE.Color();
  private power = 0;
  private bounce = 0;
  hovered = false;

  constructor(
    readonly room: string,
    at: THREE.Vector3,
    /** 명패를 다는 방향. 앞이 0이고, 다리가 가리지 않는 쪽으로 돌린다. */
    side: number,
    paint: Paint,
    private readonly tint: Tint,
    private readonly decals: DecalLibrary,
  ) {
    const { group } = this;
    group.position.copy(at);
    group.userData.room = room;
    this.cap = clay(paint.panel.color, { roughness: 0.7 });
    this.ring = clay(paint.seam.color, { roughness: 0.4, emissive: 0.01 });
    this.capGoal.copy(this.cap.color);
    this.ringGoal.copy(this.ring.color);
    put(group, contactShadow(3.1, 3.1, 0.46), 0, 0.012, 0).raycast = () => {};
    put(
      group,
      turned(
        [
          [0, 0],
          [ISLAND_R * 0.98, 0],
          [ISLAND_R * 0.98, 0.1],
          [ISLAND_R * 0.84, 0.15],
          [ISLAND_R * 0.86, 0.34],
          [ISLAND_R, 0.4],
          [ISLAND_R, ISLAND_H],
          [ISLAND_R * 0.9, ISLAND_H],
          [ISLAND_R * 0.88, ISLAND_H - 0.04],
          [0, ISLAND_H - 0.04],
        ],
        paint.shell,
        0.04,
      ),
      0,
      0,
      0,
    );
    // 받침 둘레의 나사와 색 띠
    group.add(
      repeat(
        new THREE.CylinderGeometry(0.035, 0.035, 0.03, 6),
        paint.steel,
        Array.from({ length: 12 }, (_, i) => {
          const angle = ((i + 0.5) / 12) * Math.PI * 2;
          const r = ISLAND_R * 0.92;
          return [Math.cos(angle) * r, 0.128, Math.sin(angle) * r] as const;
        }),
      ),
    );
    const band = new THREE.Mesh(
      new THREE.TorusGeometry(ISLAND_R * 0.865, 0.03, 10, 64),
      paint.accent,
    );
    band.rotation.x = Math.PI / 2;
    put(group, band, 0, 0.24, 0);
    const cap = new THREE.Mesh(
      new THREE.CylinderGeometry(ISLAND_R * 0.86, ISLAND_R * 0.86, 0.05, 56),
      this.cap,
    );
    cap.receiveShadow = true;
    put(group, cap, 0, ISLAND_H - 0.035, 0);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(ISLAND_R * 0.9, 0.042, 12, 72), this.ring);
    ring.rotation.x = Math.PI / 2;
    put(group, ring, 0, ISLAND_H, 0);
    this.name = plate(
      group,
      decals,
      paint,
      [1.36, 0.46],
      [Math.sin(side) * (ISLAND_R + 0.1), 0.38, Math.cos(side * 0.75) * (ISLAND_R + 0.14)],
      room,
      0.8,
      tint.paper,
      side * 0.5,
    );
  }

  /** color가 없으면 아직 못 본 방이다. filled는 방문까지 마친 방 */
  show(text: string, color: THREE.Color | null, filled: boolean, paint: Paint): void {
    setMap(this.name.material, this.decals.label({ text, ink: this.tint.paper }));
    this.capGoal.copy(filled && color ? color : paint.panel.color);
    if (!filled && color) this.capGoal.lerp(color, 0.3);
    this.ringGoal.copy(color ?? paint.seam.color);
    this.power = color ? 0.55 : 0.01;
  }

  bump(): void {
    this.bounce = 1;
  }

  update(dt: number, now: number, inviting: boolean): void {
    const follow = 1 - Math.exp(-dt * 7);
    this.cap.color.lerp(this.capGoal, follow);
    this.ring.color.lerp(this.ringGoal, follow);
    const color = inviting ? this.tint.gold : this.ringGoal;
    this.ring.emissive.lerp(color, follow);
    const pulse = inviting
      ? 0.75 + 0.45 * Math.sin(now * 5) + (this.hovered ? 0.8 : 0)
      : this.power;
    this.ring.emissiveIntensity = damp(this.ring.emissiveIntensity, pulse, 9, dt);
    this.bounce = damp(this.bounce, 0, 5, dt);
    // 로봇이 내려앉으면 살짝 눌린다.
    this.group.scale.y = 1 - Math.abs(Math.sin(this.bounce * 7)) * this.bounce * 0.13;
  }
}

/** 두 방을 잇는 구름다리. 널판과 가운데 빛줄이 지나온 길과 찾은 길을 알려 준다. */
export class Bridge {
  readonly group = new THREE.Group();
  readonly curve: THREE.QuadraticBezierCurve3;
  readonly light: THREE.MeshStandardMaterial;
  private readonly deck: THREE.MeshStandardMaterial;
  private readonly plain: THREE.Color;
  private readonly goal = new THREE.Color();
  private readonly deckGoal = new THREE.Color();
  private power = 0;

  constructor(
    readonly a: string,
    readonly b: string,
    from: THREE.Vector3,
    to: THREE.Vector3,
    paint: Paint,
    private readonly tint: Tint,
  ) {
    this.plain = paint.shell.color;
    this.deck = clay(this.plain, { roughness: 0.42, emissive: 0.01 });
    this.deckGoal.copy(this.plain);
    const along = to.clone().sub(from).setY(0);
    const span = along.length() - ISLAND_R * 1.9;
    along.normalize();
    const deck = ISLAND_H - 0.02;
    const start = from
      .clone()
      .addScaledVector(along, ISLAND_R * 0.95)
      .setY(deck);
    const end = to
      .clone()
      .addScaledVector(along, -ISLAND_R * 0.95)
      .setY(deck);
    const middle = start.clone().lerp(end, 0.5);
    middle.y += 0.12 + span * 0.06;
    this.curve = new THREE.QuadraticBezierCurve3(start, middle, end);
    const side = new THREE.Vector3(-along.z, 0, along.x);
    const heading = Math.atan2(along.x, along.z);

    // 널판. 다리의 휜 모양을 따라 기운다.
    const count = Math.max(5, Math.round(span / 0.23));
    const planks = new THREE.InstancedMesh(
      roundedBox([0.62, 0.07, (span / count) * 0.8], 0.025),
      this.deck,
      count,
    );
    planks.castShadow = planks.receiveShadow = true;
    const dummy = new THREE.Object3D();
    dummy.rotation.order = "YXZ";
    for (let i = 0; i < count; i++) {
      const t = (i + 0.5) / count;
      this.curve.getPoint(t, dummy.position);
      const slope = this.curve.getTangent(t);
      dummy.rotation.set(-Math.asin(slope.y), heading, 0);
      dummy.updateMatrix();
      planks.setMatrixAt(i, dummy.matrix);
    }
    this.group.add(planks);

    // 양옆 난간: 기둥 셋과 굽은 손잡이
    const spots: [number, number, number][] = [];
    for (const sign of [-1, 1]) {
      const shift = side.clone().multiplyScalar(sign * 0.3);
      const rail = new THREE.QuadraticBezierCurve3(
        ...([start, middle, end].map((p) =>
          p
            .clone()
            .add(shift)
            .add(new THREE.Vector3(0, 0.25, 0)),
        ) as [THREE.Vector3, THREE.Vector3, THREE.Vector3]),
      );
      const tube = new THREE.Mesh(new THREE.TubeGeometry(rail, 28, 0.034, 10), paint.accent);
      tube.castShadow = true;
      this.group.add(tube);
      for (const t of [0.02, 0.35, 0.65, 0.98]) {
        const p = rail.getPoint(t);
        spots.push([p.x, p.y - 0.12, p.z]);
      }
    }
    this.group.add(
      repeat(new THREE.CylinderGeometry(0.028, 0.034, 0.26, 10), paint.steel, spots),
      repeat(
        new THREE.SphereGeometry(0.052, 14, 10),
        paint.steel,
        spots.filter((_, i) => i % 4 === 0 || i % 4 === 3).map(([x, y, z]) => [x, y + 0.14, z]),
      ),
    );

    this.light = clay(tint.off, { roughness: 0.4, emissive: 0.01 });
    const strip = new THREE.QuadraticBezierCurve3(
      ...([start, middle, end].map((p) => p.clone().add(new THREE.Vector3(0, 0.045, 0))) as [
        THREE.Vector3,
        THREE.Vector3,
        THREE.Vector3,
      ]),
    );
    this.group.add(new THREE.Mesh(new THREE.TubeGeometry(strip, 28, 0.055, 8), this.light));

    const shade = contactShadow(1, span, 0.24);
    shade.rotation.z = heading;
    shade.position.copy(start).lerp(end, 0.5).setY(0.011);
    this.group.add(shade);
    this.goal.copy(tint.off);
  }

  show(state: "off" | "walked" | "found"): void {
    this.goal.copy(
      state === "found" ? this.tint.gold : state === "walked" ? this.tint.accent : this.tint.off,
    );
    this.deckGoal.copy(state === "off" ? this.plain : this.goal);
    if (state === "walked") this.deckGoal.lerp(this.tint.white, 0.55);
    this.power = state === "found" ? 1.1 : state === "walked" ? 0.6 : 0.01;
  }

  update(dt: number, now: number): void {
    const follow = 1 - Math.exp(-dt * 6);
    this.deck.color.lerp(this.deckGoal, follow);
    this.deck.emissive.lerp(this.deckGoal, follow);
    this.deck.emissiveIntensity = damp(this.deck.emissiveIntensity, this.power * 0.22, 8, dt);
    this.light.color.lerp(this.goal, follow);
    this.light.emissive.lerp(this.goal, follow);
    const pulse = this.power > 1 ? this.power + 0.35 * Math.sin(now * 5) : this.power;
    this.light.emissiveIntensity = damp(this.light.emissiveIntensity, pulse, 8, dt);
  }
}

export type SeatKind = "home" | "belt" | "tower";

/** 방마다 사는 이름 상자. 자기 방에서 자다가 차례를 기다리러 줄이나 탑으로 나온다. */
export class Friend {
  readonly group = new THREE.Group();
  private readonly body: THREE.Mesh;
  private readonly face: THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial>;
  private readonly label = labelSprite(0.6);
  private readonly footprint = contactShadow(CUBE * 1.5, CUBE * 1.5, 0.42);
  private readonly from = new THREE.Vector3();
  private readonly to = new THREE.Vector3();
  private fly = 1;
  private delay = 0;
  private hop = 0;
  private squash = 0;
  private lastWobble = 0;
  private landed: (() => void) | null = null;
  seat: SeatKind = "home";
  mood: Mood = "asleep";
  awake = false;

  constructor(
    readonly room: string,
    readonly color: THREE.Color,
    private readonly index: number,
    private readonly decals: DecalLibrary,
    private readonly ink: string,
  ) {
    this.group.userData.room = room;
    this.body = block([CUBE, CUBE, CUBE], toy(color), 0.15);
    this.face = new THREE.Mesh(
      new THREE.PlaneGeometry(CUBE * 0.74, CUBE * 0.65),
      new THREE.MeshBasicMaterial({ transparent: true, toneMapped: false }),
    );
    this.face.position.set(0, -0.03, CUBE / 2 + 0.005);
    this.face.raycast = () => {};
    this.body.add(this.face);
    setMap(
      this.label.material,
      decals.label({ text: room, fill: `#${color.getHexString()}`, ink }),
    );
    this.label.raycast = () => {};
    this.label.material.opacity = 0;
    this.footprint.position.y = 0.012;
    this.footprint.raycast = () => {};
    this.group.add(this.footprint, this.body, this.label);
  }

  place(at: THREE.Vector3): void {
    this.group.position.copy(at);
    this.to.copy(at);
  }

  goTo(seat: SeatKind, at: THREE.Vector3, delay: number, landed: (() => void) | null): void {
    const same = seat === this.seat;
    this.seat = seat;
    if (this.to.distanceToSquared(at) < 0.0001) return;
    this.to.copy(at);
    // 줄 안에서 앞으로 당겨 서는 것은 미끄러지고, 나머지는 뛰어간다.
    if (same && this.fly >= 1) return;
    this.from.copy(this.group.position);
    this.fly = 0;
    this.delay = delay;
    this.landed = landed;
  }

  cheer(): void {
    this.hop = 1;
  }

  update(dt: number, now: number): void {
    const { position } = this.group;
    if (this.fly < 1) {
      if (this.delay > 0) this.delay -= dt;
      else {
        this.fly = Math.min(1, this.fly + dt / 0.62);
        const k = this.fly * this.fly * (3 - 2 * this.fly);
        position.lerpVectors(this.from, this.to, k);
        position.y += Math.sin(k * Math.PI) * 1.7;
        this.body.rotation.y = k * Math.PI * 2;
        if (this.fly >= 1) {
          this.body.rotation.y = 0;
          this.squash = 1;
          this.landed?.();
          this.landed = null;
        }
      }
    } else {
      position.set(
        damp(position.x, this.to.x, 9, dt),
        damp(position.y, this.to.y, 12, dt),
        damp(position.z, this.to.z, 9, dt),
      );
    }
    this.hop = Math.max(0, this.hop - dt * 1.5);
    this.squash = damp(this.squash, 0, 7, dt);
    const lift = Math.abs(Math.sin(this.hop * Math.PI * 3)) * 0.45 * this.hop;
    const wobble = Math.sin(now * 26) * this.squash * 0.16;
    const size = damp(
      this.body.scale.x / (1 + this.lastWobble),
      this.awake ? (this.seat === "belt" ? 1.08 : 1) : 0.8,
      8,
      dt,
    );
    this.lastWobble = wobble;
    this.body.scale.set(size * (1 + wobble), size * (1 - wobble), size * (1 + wobble));
    const breathe = this.awake ? Math.sin(now * 2.4 + this.index) * 0.012 : 0;
    this.body.position.y = (CUBE / 2) * size + lift + breathe;
    this.footprint.visible = this.fly >= 1 && this.hop === 0 && this.seat !== "tower";
    setMap(this.face.material, this.decals.face(this.mood, this.ink));

    // 자기 방에서는 명패가 이름을 알려 주므로 밖에 나왔을 때만 이름표를 단다.
    const beside = this.seat === "tower";
    const { label } = this;
    label.material.opacity = damp(label.material.opacity, this.seat === "home" ? 0 : 1, 10, dt);
    label.visible = label.material.opacity > 0.02;
    label.position.x = damp(label.position.x, beside ? -0.74 : 0, 10, dt);
    label.position.y = damp(label.position.y, beside ? CUBE / 2 : CUBE * 1.08 + 0.4, 10, dt);
  }
}

/** 탐험 로봇. 흰 몸에 짙은 화면 얼굴을 하고, 다리가 있으면 걷고 없으면 날아간다. */
export class Robot {
  readonly group = new THREE.Group();
  private readonly body = new THREE.Group();
  private readonly feet: THREE.Mesh[];
  private readonly arms: THREE.Mesh[];
  private readonly face: THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial>;
  private readonly bulb: THREE.MeshStandardMaterial;
  private readonly flame: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>;
  private readonly footprint = contactShadow(1.05, 0.95, 0.42);
  private route: THREE.Curve<THREE.Vector3> | null = null;
  private walking = false;
  private k = 1;
  private span = 0.8;
  private delay = 0;
  private joy = 0;
  private landed: (() => void) | null = null;
  private readonly paper: string;
  mood: Mood = "calm";

  constructor(
    paint: Paint,
    tint: Tint,
    /** 얼굴 색이 상자들과 달라 그림을 따로 둔다. */
    private readonly faces: DecalLibrary,
  ) {
    this.paper = tint.paper;
    const { body } = this;
    const white = clay(paint.shell.color, { roughness: 0.36 });
    this.feet = [-1, 1].map((side) => {
      const foot = put(body, block([0.2, 0.13, 0.3], paint.dark, 0.06), side * 0.15, 0.065, 0.02);
      return foot;
    });
    put(body, block([0.46, 0.36, 0.38], white, 0.13), 0, 0.31, 0);
    put(body, block([0.49, 0.06, 0.41], paint.accent, 0.028), 0, 0.25, 0);
    put(body, flat(block([0.16, 0.12, 0.03], paint.screen, 0.014)), 0, 0.37, 0.19);
    // 등에 멘 가방
    put(body, block([0.34, 0.3, 0.16], paint.accent, 0.06), 0, 0.34, -0.24);
    this.arms = [-1, 1].map((side) => {
      const arm = block([0.11, 0.25, 0.13], white, 0.05);
      return put(body, arm, side * 0.29, 0.32, 0.02);
    });
    const head = put(body, new THREE.Group(), 0, 0.72, 0);
    head.add(block([0.72, 0.5, 0.54], white, 0.17));
    put(head, flat(block([0.6, 0.38, 0.05], paint.screen, 0.023)), 0, 0, 0.255);
    this.face = new THREE.Mesh(
      new THREE.PlaneGeometry(0.4, 0.35),
      new THREE.MeshBasicMaterial({ transparent: true, toneMapped: false }),
    );
    put(head, this.face, 0, 0.0, 0.286);
    const ear = new THREE.CylinderGeometry(0.1, 0.12, 0.08, 24).rotateZ(Math.PI / 2);
    head.add(
      repeat(ear, paint.accent, [
        [-0.38, 0, 0],
        [0.38, 0, 0],
      ]),
    );
    put(
      head,
      new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.022, 0.18, 10), paint.steel),
      0,
      0.33,
      0,
    );
    this.bulb = clay(tint.gold, { emissive: 1 });
    put(head, new THREE.Mesh(new THREE.SphereGeometry(0.062, 18, 14), this.bulb), 0, 0.44, 0);
    this.flame = new THREE.Mesh(
      new THREE.ConeGeometry(0.11, 0.34, 18).rotateX(Math.PI),
      clay(tint.gold, { emissive: 1.4 }),
    );
    put(body, this.flame, 0, -0.14, -0.2);
    this.flame.visible = false;
    this.footprint.position.y = 0.014;
    this.group.add(this.footprint, body);
    this.group.traverse((object) => {
      object.raycast = () => {};
    });
  }

  place(at: THREE.Vector3): void {
    this.group.position.copy(at);
    this.route = null;
    this.k = 1;
    this.landed = null;
  }

  go(
    route: THREE.Curve<THREE.Vector3>,
    { walking, seconds, delay }: { walking: boolean; seconds: number; delay: number },
    landed: () => void,
  ): void {
    this.route = route;
    this.walking = walking;
    this.span = seconds;
    this.delay = delay;
    this.k = 0;
    this.landed = landed;
  }

  cheer(): void {
    this.joy = 1;
  }

  update(dt: number, now: number): void {
    let turn = 0;
    let stride = 0;
    let flying = false;
    if (this.route && this.k < 1) {
      if (this.delay > 0) this.delay -= dt;
      else {
        this.k = Math.min(1, this.k + dt / this.span);
        const t = this.k * this.k * (3 - 2 * this.k);
        this.route.getPoint(t, this.group.position);
        const heading = this.route.getTangent(Math.min(0.999, Math.max(0.001, t)));
        // 뒤로 걸을 때도 얼굴이 조금은 보이게 덜 돌린다.
        turn = THREE.MathUtils.clamp(Math.atan2(heading.x, heading.z), -1.15, 1.15);
        flying = !this.walking;
        if (this.walking) stride = Math.sin(this.k * this.span * 26);
        if (this.k >= 1) {
          this.landed?.();
          this.landed = null;
        }
      }
    }
    const { body } = this;
    body.rotation.y = damp(body.rotation.y, turn, 10, dt);
    body.rotation.x = damp(body.rotation.x, flying ? 0.22 : 0, 8, dt);
    this.joy = Math.max(0, this.joy - dt * 0.55);
    const jump = Math.abs(Math.sin(this.joy * Math.PI * 5)) * 0.42 * Math.min(1, this.joy * 2);
    body.position.y = jump + Math.abs(stride) * 0.05;
    this.feet.forEach((foot, i) => {
      const swing = stride * (i ? 1 : -1);
      foot.position.z = 0.02 + swing * 0.1;
      foot.position.y = 0.065 + Math.max(0, swing) * 0.07;
    });
    this.arms.forEach((arm, i) => {
      const swing = stride * (i ? -1 : 1);
      arm.rotation.x = swing * 0.6;
      const up = this.joy > 0.05 || flying ? 1 : 0;
      arm.rotation.z = damp(arm.rotation.z, (i ? 1 : -1) * (0.12 + up * 0.9), 10, dt);
    });
    this.flame.visible = flying;
    this.flame.scale.y = 1 + Math.sin(now * 40) * 0.25;
    this.footprint.visible = !flying && this.joy === 0;
    this.bulb.emissiveIntensity = 0.9 + 0.5 * Math.sin(now * 4);
    setMap(this.face.material, this.faces.face(this.mood, this.paper));
  }
}

/** 보물 상자. 로봇이 닿으면 뚜껑이 열린다. */
export class Chest {
  readonly group = new THREE.Group();
  private readonly lid = new THREE.Group();
  private readonly glow;
  open = false;

  constructor(paint: Paint, tint: Tint) {
    const { group, lid } = this;
    const [w, h, d] = [0.74, 0.34, 0.5];
    put(group, contactShadow(1.15, 0.9, 0.42), 0, 0.012, 0);
    put(group, block([w, h, d], paint.wood, 0.05), 0, h / 2, 0);
    put(group, block([w + 0.03, 0.07, d + 0.03], paint.gold, 0.03), 0, h - 0.03, 0);
    put(group, flat(block([w - 0.12, 0.02, d - 0.12], paint.screen, 0.009)), 0, h + 0.005, 0);
    put(
      lid,
      new THREE.Mesh(
        new THREE.CylinderGeometry(d / 2, d / 2, w, 32, 1, false, 0, Math.PI).rotateZ(Math.PI / 2),
        paint.wood,
      ),
      0,
      0,
      d / 2,
    ).castShadow = true;
    for (const x of [-0.24, 0.24]) {
      const strap = new THREE.CylinderGeometry(
        d / 2 + 0.018,
        d / 2 + 0.018,
        0.08,
        32,
        1,
        false,
        0,
        Math.PI,
      );
      put(lid, new THREE.Mesh(strap.rotateZ(Math.PI / 2), paint.gold), x, 0, d / 2).castShadow =
        true;
      put(group, block([0.08, h - 0.05, 0.03], paint.gold, 0.012), x, h / 2, d / 2 + 0.012);
    }
    put(lid, block([0.15, 0.17, 0.05], paint.gold, 0.022), 0, 0.01, d + 0.02);
    put(lid, flat(block([w - 0.03, 0.02, d - 0.03], paint.screen, 0.009)), 0, 0.012, d / 2);
    lid.position.set(0, h + 0.01, -d / 2);
    group.add(lid);
    this.glow = glowDisc(tint.gold, 0.9);
    this.glow.material.uniforms.uPower!.value = 0;
    put(group, this.glow, 0, h + 0.3, 0.1);
    group.traverse((object) => {
      object.raycast = () => {};
    });
  }

  update(dt: number, now: number): void {
    this.lid.rotation.x = damp(this.lid.rotation.x, this.open ? -1.75 : 0, this.open ? 7 : 12, dt);
    const power = this.glow.material.uniforms.uPower!;
    power.value = damp(
      power.value as number,
      this.open ? 0.85 + 0.15 * Math.sin(now * 5) : 0,
      5,
      dt,
    );
  }
}
