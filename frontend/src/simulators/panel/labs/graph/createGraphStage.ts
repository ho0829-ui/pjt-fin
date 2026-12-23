import * as THREE from "three";

import {
  block,
  clay,
  createStage,
  damp,
  DecalLibrary,
  labelSprite,
  setMap,
  Sparks,
} from "@/three/stageKit";
import {
  belt,
  contactShadow,
  legs,
  repeat,
  roundedBox,
  softFloor,
  turned,
} from "@/three/stageParts";
import { readCssTokenColor } from "@/three/tokens";
import type { ActiveQualityTier } from "@/three/types";

import type { GraphMap, SearchStep } from "./engine";
import {
  Bridge,
  Chest,
  CUBE,
  flat,
  Friend,
  Island,
  ISLAND_H,
  type Paint,
  plate,
  put,
  Robot,
  type Tint,
} from "./graphParts";

export interface GraphStageView {
  map: GraphMap;
  /** line: 줄(큐), stack: 탑(스택), pick: 갈 수 있는 방을 직접 고른다 */
  mode: "line" | "stack" | "pick";
  step: SearchStep;
  /** 몇 번째 걸음인지. 하나 늘었을 때만 움직임을 보여 준다. */
  seq: number;
  /** 출발한 방에서 떨어진 칸 수. 명패와 색의 진하기로 보여 준다. */
  distance: Readonly<Record<string, number>>;
  /** 보물까지 찾은 길. 아직이면 빈 목록 */
  path: readonly string[];
  /** 지금 누를 수 있는 방 */
  pickable: readonly string[];
  /** 가장 길게 기다릴 수 있는 수. 줄과 탑의 크기를 맞춘다. */
  capacity: number;
  colorTokens: readonly string[];
}

export interface GraphStageHandle {
  update(view: GraphStageView): void;
  dispose(): void;
}

const BELT_Z = 5.35;
const BELT_TOP = 0.52;
const BELT_GAP = 1.1;
const TOWER_STEP = CUBE + 0.02;
const TOWER_BASE = 0.62;
/** 섬 위에서 상자와 로봇이 서는 자리 */
const HOME = new THREE.Vector3(-0.42, ISLAND_H, -0.08);
const STAND = new THREE.Vector3(0.32, ISLAND_H, 0.4);
/** 떨어진 칸 수에 따른 색의 진하기 */
const DEPTH_FADE = [0, 0.3, 0.55, 0.72, 0.82];

/** 방과 다리로 된 지도 위를 로봇이 다니고, 앞의 줄이나 옆의 탑이 다음에 갈 곳을 기억한다. */
export function createGraphStage(
  canvas: HTMLCanvasElement,
  options: { quality: ActiveQualityTier; onLost: () => void; onPick: (room: string) => void },
): GraphStageHandle {
  const decals = new DecalLibrary();
  const faces = new DecalLibrary();
  const sparks = new Sparks(180);
  const token = (name: string, theme: "dark" | "light" = "light") =>
    readCssTokenColor(name, "light", theme);
  const stageToken = (name: string) => readCssTokenColor(name, "light");
  const accent = token("--color-building-ds");
  const gold = token("--color-building-hall");
  const tint: Tint = {
    accent,
    gold,
    good: token("--color-live"),
    off: stageToken("--stage-seam"),
    white: stageToken("--stage-white"),
    paper: `#${token("--color-ink-strong", "dark").getHexString()}`,
    ink: `#${token("--color-on-accent").getHexString()}`,
  };
  const paint: Paint = {
    shell: clay(stageToken("--stage-shell"), { roughness: 0.42 }),
    dark: clay(stageToken("--stage-cabinet"), { roughness: 0.5 }),
    screen: clay(stageToken("--stage-screen"), { roughness: 0.85 }),
    steel: clay(stageToken("--stage-steel"), { roughness: 0.42, metalness: 0.55 }),
    panel: clay(stageToken("--stage-panel"), { roughness: 0.6 }),
    seam: clay(stageToken("--stage-seam"), { roughness: 0.8 }),
    belt: clay(stageToken("--stage-belt"), { roughness: 0.75 }),
    slat: clay(stageToken("--stage-slat"), { roughness: 0.7 }),
    accent: clay(accent, { roughness: 0.38 }),
    gold: clay(gold, { roughness: 0.32, metalness: 0.45 }),
    wood: clay(token("--color-building-library"), { roughness: 0.6 }),
  };

  let view: GraphStageView | null = null;
  let seenSeq = -1;
  let hovered: string | null = null;
  let found = false;
  /** 로봇이 마지막 걸음의 방에 닿았는지. 빨리 넘기면 닿기 전에 다음 걸음이 온다. */
  let arrived = true;
  const friends = new Map<string, Friend>();
  const islands = new Map<string, Island>();
  const bridges: Bridge[] = [];
  let chest: Chest | null = null;

  const stage = createStage(canvas, {
    quality: options.quality,
    onLost: options.onLost,
    onUpdate(dt, now) {
      if (!view) return;
      const { pickable, step, mode } = view;
      for (const island of islands.values()) {
        island.hovered = hovered === island.room;
        island.update(dt, now, pickable.includes(island.room));
      }
      for (const bridge of bridges) bridge.update(dt, now);
      for (const friend of friends.values()) friend.update(dt, now);
      robot.update(dt, now);
      chest?.update(dt, now);
      sparks.update(dt);

      grow(line, mode !== "stack", dt);
      grow(tower, mode === "stack", dt);
      const top = step.waiting.length;
      crown.position.y = damp(crown.position.y, TOWER_BASE + top * TOWER_STEP + 0.3, 8, dt);
      crown.visible = mode === "stack" && top > 0;

      ripple.scale.setScalar(ripple.scale.x + dt * 2);
      ripple.material.opacity = Math.max(0, ripple.material.opacity - dt * 1.1);
      ripple.visible = ripple.material.opacity > 0.01;
    },
  });
  const { scene } = stage;
  const floor = softFloor(64, 28);
  floor.position.z = -3;
  scene.add(floor, sparks.mesh);

  const robot = new Robot(paint, tint, faces);
  scene.add(robot.group);

  /** 이웃을 살필 때 방에서 퍼져 나가는 물결 */
  const ripple = new THREE.Mesh(
    new THREE.RingGeometry(0.95, 1, 72).rotateX(-Math.PI / 2),
    new THREE.MeshBasicMaterial({ color: accent, transparent: true, depthWrite: false }),
  );
  ripple.material.opacity = 0;
  scene.add(ripple);

  const world = new THREE.Group();
  const line = new THREE.Group();
  const tower = new THREE.Group();
  scene.add(world, line, tower);
  const crown = labelSprite(0.44);
  crown.raycast = () => {};
  setMap(crown.material, decals.label({ text: "맨 위", fill: tint.paper, ink: tint.ink }));
  tower.add(crown);

  function grow(group: THREE.Group, on: boolean, dt: number): void {
    const size = damp(group.scale.x, on ? 1 : 0.001, 9, dt);
    group.scale.setScalar(size);
    group.visible = size > 0.02;
  }

  /** 지도를 바꾸면 앞 지도의 도형과 이 지도만의 재질을 버린다. 나머지 재질은 돌려쓴다. */
  function clear(group: THREE.Group): void {
    const shared = new Set<THREE.Material>(Object.values(paint));
    for (const child of [...group.children]) {
      if (child === crown) continue;
      group.remove(child);
      child.traverse((object) => {
        const mesh = object as THREE.Mesh;
        if (object instanceof THREE.Sprite) object.material.dispose();
        if (!mesh.isMesh) return;
        mesh.geometry.dispose();
        if (mesh instanceof THREE.InstancedMesh) mesh.dispose();
        if (!shared.has(mesh.material as THREE.Material)) {
          (mesh.material as THREE.Material).dispose();
        }
      });
    }
  }

  const spots = new Map<string, THREE.Vector3>();
  let edges = { left: 0, right: 0, front: 0 };
  const beltAt = (index: number, capacity: number) =>
    new THREE.Vector3(center() + (index - (capacity - 1) / 2) * BELT_GAP, BELT_TOP + 0.01, BELT_Z);
  const towerAt = (index: number) =>
    new THREE.Vector3(edges.right + 2.35, TOWER_BASE + index * TOWER_STEP, 2.2);
  const center = () => (edges.left + edges.right) / 2;

  // --- 줄 ---
  function buildLine(mode: GraphStageView["mode"], capacity: number): void {
    clear(line);
    const middle = center();
    const width = capacity * BELT_GAP + 0.7;
    const right = middle + width / 2;
    const track = put(
      line,
      new THREE.Mesh(belt(width, 0.3, 1.16), paint.belt),
      right,
      BELT_TOP,
      BELT_Z,
    );
    track.castShadow = track.receiveShadow = true;
    for (const z of [-0.67, 0.67]) {
      put(
        line,
        block([width - 0.16, 0.2, 0.13], paint.accent, 0.06),
        middle,
        BELT_TOP - 0.15,
        BELT_Z + z,
      );
    }
    const hub = new THREE.CylinderGeometry(0.19, 0.19, 0.15, 32).rotateX(Math.PI / 2);
    const axle = new THREE.CylinderGeometry(0.075, 0.075, 0.2, 6).rotateX(Math.PI / 2);
    const ends = [-0.67, 0.67].flatMap((z) =>
      [-1, 1].map(
        (side) => [middle + side * (width / 2 - 0.15), BELT_TOP - 0.15, BELT_Z + z] as const,
      ),
    );
    line.add(repeat(hub, paint.accent, ends), repeat(axle, paint.steel, ends));
    const slats = Math.floor((width - 0.3) / 0.29);
    line.add(
      flat(
        repeat(
          roundedBox([0.07, 0.04, 1.06], 0.018),
          paint.slat,
          Array.from(
            { length: slats },
            (_, i) => [middle + (i - (slats - 1) / 2) * 0.29, BELT_TOP - 0.008, BELT_Z] as const,
          ),
        ),
      ),
    );
    const stand = legs(
      [-1, 1].map((side) => middle + side * (width / 2 - 0.7)),
      { height: BELT_TOP - 0.28, spread: 1.02, steel: paint.steel },
    );
    put(line, stand, 0, 0, BELT_Z);
    put(line, contactShadow(width + 0.9, 2.5, 0.42), middle, 0.012, BELT_Z);
    const face = BELT_Z + 0.78;
    const queue = mode === "line";
    plate(
      line,
      decals,
      paint,
      [queue ? 1.9 : 2.2, 0.42],
      [middle, 0.2, face + 0.12],
      queue ? "줄 = 큐" : "갈 수 있는 방",
      0.6,
      tint.paper,
    );
    if (!queue) return;
    const tag = (text: string, x: number, fill: string) => {
      const sprite = labelSprite(0.44);
      sprite.raycast = () => {};
      setMap(sprite.material, decals.label({ text, fill, ink: tint.ink }));
      put(line, sprite, x, BELT_TOP + 0.36, BELT_Z);
    };
    tag("먼저 나가요", middle - width / 2 - 0.85, `#${gold.getHexString()}`);
    tag("새로 서요", right + 0.75, tint.paper);
  }

  // --- 탑 ---
  function buildTower(capacity: number): void {
    clear(tower);
    const { x, z } = towerAt(0);
    const height = capacity * TOWER_STEP + 0.12;
    put(tower, contactShadow(3.5, 3, 0.48), x, 0.012, z);
    put(
      tower,
      turned(
        [
          [0, 0],
          [1.12, 0],
          [1.12, 0.1],
          [0.98, 0.15],
          [0.9, 0.42],
          [0.98, 0.48],
          [0.95, TOWER_BASE],
          [0.76, TOWER_BASE],
          [0.73, TOWER_BASE - 0.05],
          [0, TOWER_BASE - 0.05],
        ],
        paint.shell,
      ),
      x,
      0,
      z,
    );
    const band = new THREE.Mesh(new THREE.TorusGeometry(0.915, 0.03, 10, 64), paint.accent);
    band.rotation.x = Math.PI / 2;
    put(tower, band, x, 0.42, z);
    put(tower, flat(block([0.92, 0.06, 0.92], paint.panel, 0.028)), x, TOWER_BASE - 0.032, z);
    // 뒤에서 상자를 받쳐 주는 기둥 둘과 눈금
    const back = z - 0.52;
    for (const side of [-1, 1]) {
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.07, height, 18), paint.steel);
      post.castShadow = true;
      put(tower, post, x + side * 0.42, TOWER_BASE + height / 2 - 0.1, back);
      put(
        tower,
        block([0.2, 0.16, 0.2], paint.accent, 0.06),
        x + side * 0.42,
        TOWER_BASE + 0.06,
        back,
      );
    }
    tower.add(
      repeat(
        roundedBox([0.8, 0.055, 0.07], 0.02),
        paint.shell,
        Array.from(
          { length: capacity },
          (_, i) => [x, TOWER_BASE + (i + 1) * TOWER_STEP - 0.03, back] as const,
        ),
      ),
    );
    put(tower, block([1.16, 0.2, 0.26], paint.accent, 0.09), x, TOWER_BASE + height - 0.08, back);
    plate(tower, decals, paint, [1.9, 0.42], [x, 0.24, z + 1.3], "탑 = 스택", 0.6, tint.paper);
    crown.position.set(x - 0.95, TOWER_BASE, z + 0.1);
  }

  /** 다리와 가장 덜 겹치는 앞쪽 방향. 정면이 비어 있으면 정면에 단다. */
  function clearSide(map: GraphMap, room: string): number {
    const here = spots.get(room)!;
    const taken = map.edges
      .filter((edge) => edge.includes(room))
      .map(([a, b]) => {
        const other = spots.get(a === room ? b : a)!;
        return Math.atan2(other.x - here.x, other.z - here.z);
      });
    const gap = (side: number) => Math.min(...taken.map((angle) => Math.abs(angle - side)));
    const sides = [0, 0.25, -0.25, 0.5, -0.5, 0.75, -0.75];
    return sides.find((side) => gap(side) > 0.95) ?? sides.sort((a, b) => gap(b) - gap(a))[0]!;
  }

  function buildWorld(map: GraphMap): void {
    for (const friend of friends.values()) scene.remove(friend.group);
    clear(world);
    islands.clear();
    bridges.length = 0;
    spots.clear();
    for (const { name, x, z } of map.rooms) spots.set(name, new THREE.Vector3(x, 0, z));
    const xs = map.rooms.map(({ x }) => x);
    edges = {
      left: Math.min(...xs),
      right: Math.max(...xs),
      front: Math.max(...map.rooms.map(({ z }) => z)),
    };
    for (const [name, at] of spots) {
      const island = new Island(name, at, clearSide(map, name), paint, tint, decals);
      islands.set(name, island);
      world.add(island.group);
    }
    for (const [a, b] of map.edges) {
      const bridge = new Bridge(a, b, spots.get(a)!, spots.get(b)!, paint, tint);
      bridges.push(bridge);
      world.add(bridge.group);
    }
    chest = new Chest(paint, tint);
    put(islands.get(map.goal)!.group, chest.group, 0.4, ISLAND_H - 0.01, -0.36);
  }

  function clearFriends(): void {
    const holder = new THREE.Group();
    for (const friend of friends.values()) holder.add(friend.group);
    clear(holder);
    friends.clear();
  }

  function aim(next: GraphStageView): void {
    const { left, right } = edges;
    if (next.mode === "stack") {
      stage.frame({
        target: [(left + right + 3.1) / 2, 0.5 + Math.max(0, next.capacity - 5) * 0.2, 0.2],
        direction: [0, 0.74, 1],
        width: right - left + 7.4,
        height: 8,
      });
    } else {
      stage.frame({
        target: [(left + right) / 2, 0.2, 1.62],
        direction: [0, 1, 1],
        width: right - left + 3.2,
        height: 8.9,
      });
    }
  }

  const homeAt = (room: string) => spots.get(room)!.clone().add(HOME);
  const standAt = (room: string) => spots.get(room)!.clone().add(STAND);

  function moveRobot(from: string, at: string, delay: number, landed: () => void): void {
    if (from === at) {
      robot.place(standAt(at));
      landed();
      return;
    }
    const bridge = bridges.find(({ a, b }) => (a === from && b === at) || (a === at && b === from));
    const [start, end] = [standAt(from), standAt(at)];
    if (!bridge) {
      // 이어진 다리가 없으면 다음 방으로 날아간다.
      const top = start.clone().lerp(end, 0.5);
      top.y += 2.4 + start.distanceTo(end) * 0.16;
      robot.go(
        new THREE.QuadraticBezierCurve3(start, top, end),
        { walking: false, seconds: 0.72, delay },
        landed,
      );
      return;
    }
    const middle = [0, 0.25, 0.5, 0.75, 1].map((t) =>
      bridge.curve.getPoint(bridge.a === from ? t : 1 - t).add(new THREE.Vector3(0, 0.05, 0)),
    );
    robot.go(
      new THREE.CatmullRomCurve3([start, ...middle, end], false, "centripetal"),
      { walking: true, seconds: 0.78, delay },
      landed,
    );
  }

  /** 방의 불빛과 명패. 로봇이 도착했을 때 켠다. */
  function paintRooms(next: GraphStageView): void {
    const { step, path, distance, mode } = next;
    for (const [room, island] of islands) {
      const visited = step.order.includes(room);
      const marked = room in step.parent;
      const steps = distance[room];
      const onPath = path.includes(room);
      const fade = mode === "stack" ? (step.waiting.includes(room) ? 0 : 0.55) : 0;
      const color = onPath
        ? gold
        : visited || marked
          ? accent
              .clone()
              .lerp(tint.white, steps === undefined ? fade : DEPTH_FADE[Math.min(steps, 4)]!)
          : null;
      const text = steps === undefined || !marked ? room : `${room} · ${steps}칸`;
      island.show(text, color, visited, paint);
    }
    for (const bridge of bridges) {
      const { a, b } = bridge;
      const step1 = path.indexOf(a);
      const step2 = path.indexOf(b);
      const walked = step.parent[a] === b || step.parent[b] === a;
      bridge.show(
        step1 >= 0 && step2 >= 0 && Math.abs(step1 - step2) === 1
          ? "found"
          : walked
            ? "walked"
            : "off",
      );
    }
  }

  function seat(next: GraphStageView, room: string, delay: number, landed: (() => void) | null) {
    const friend = friends.get(room)!;
    const index = next.step.waiting.indexOf(room);
    if (index < 0) friend.goTo("home", homeAt(room), delay, landed);
    else if (next.mode === "stack") friend.goTo("tower", towerAt(index), delay, landed);
    else friend.goTo("belt", beltAt(index, next.capacity), delay, landed);
  }

  // --- 고르기 ---
  function roomUnder(event: MouseEvent): string | null {
    if (!view?.pickable.length) return null;
    const { pickable } = view;
    const targets = pickable.flatMap((room) => [
      islands.get(room)!.group,
      friends.get(room)!.group,
    ]);
    let object = stage.pick(event, targets);
    while (object && object.userData.room === undefined) object = object.parent;
    return (object?.userData.room as string | undefined) ?? null;
  }
  const handleMove = (event: PointerEvent) => {
    hovered = roomUnder(event);
    canvas.style.cursor = hovered === null ? "" : "pointer";
  };
  const handleClick = (event: MouseEvent) => {
    const room = roomUnder(event);
    if (room !== null) options.onPick(room);
  };
  canvas.addEventListener("pointermove", handleMove);
  canvas.addEventListener("click", handleClick);

  let layout = "";
  let shape = "";
  return {
    update(next) {
      const { map, step, seq, mode, capacity } = next;
      const rebuilt = map.key !== layout;
      if (rebuilt) {
        layout = map.key;
        clearFriends();
        buildWorld(map);
        map.rooms.forEach(({ name }, index) => {
          const color = token(next.colorTokens[index % next.colorTokens.length]!);
          const friend = new Friend(name, color, index, decals, tint.ink);
          friend.place(homeAt(name));
          friends.set(name, friend);
          scene.add(friend.group);
        });
      }
      const nextShape = `${map.key}:${mode}:${capacity}`;
      if (nextShape !== shape) {
        shape = nextShape;
        if (mode === "stack") buildTower(capacity);
        else buildLine(mode, capacity);
        aim(next);
      }
      // 로봇이 닿기 전에 다음 걸음이 오면, 닿았을 때 보여 주려던 모습을 지금 마저 보여 준다.
      if (!arrived && view && !rebuilt) {
        paintRooms(view);
        if (chest) chest.open = found;
      }
      arrived = true;
      view = next;

      // 한 걸음 나아갔을 때만 이야기를 차례로 보여 주고, 그 밖에는 바로 그 모습으로 간다.
      const live = !rebuilt && seq === seenSeq + 1 && step.kind !== "ready";
      seenSeq = seq;
      const reached = next.path.length > 0;
      const justFound = reached && !found && live;
      found = reached;

      for (const [room, friend] of friends) {
        const waiting = step.waiting.includes(room);
        const visited = step.order.includes(room);
        friend.awake = waiting || visited;
        friend.mood = !friend.awake
          ? "asleep"
          : visited || (mode === "line" && step.waiting[0] === room)
            ? "happy"
            : "calm";
      }

      if (!live) {
        robot.place(standAt(step.at));
        robot.mood = reached ? "happy" : "calm";
        if (chest) chest.open = reached;
        for (const room of friends.keys()) seat(next, room, 0, null);
        paintRooms(next);
        return;
      }

      // 줄이나 탑에서 빠지는 상자가 먼저 움직이고, 로봇이 따라가고, 새 상자가 나중에 온다.
      for (const [room, friend] of friends) {
        const at = step.added.indexOf(room);
        const entering = mode === "stack" && step.kind === "visit";
        const delay = at < 0 ? 0 : entering ? 0.12 : 0.72 + at * 0.14;
        seat(next, room, delay, () => {
          sparks.emit(friend.group.position, friend.color, { count: 14, speed: 2, up: 2.2 });
        });
      }
      robot.mood = step.kind === "back" ? "bored" : "calm";
      arrived = false;
      moveRobot(step.from ?? step.at, step.at, 0.1, () => {
        const island = islands.get(step.at);
        if (!island || view !== next) return;
        arrived = true;
        island.bump();
        paintRooms(next);
        const at = standAt(step.at);
        if (mode === "line") {
          ripple.position.copy(at).setY(ISLAND_H + 0.1);
          ripple.scale.setScalar(1);
          ripple.material.opacity = 0.8;
        }
        if (justFound) {
          robot.mood = "happy";
          robot.cheer();
          if (chest) chest.open = true;
          for (const room of next.path) friends.get(room)?.cheer();
          for (const [color, count] of [
            [gold, 46],
            [accent, 24],
          ] as const) {
            sparks.emit(at.clone().setY(ISLAND_H + 0.5), color, {
              count,
              speed: 3.2,
              up: 5,
              size: 0.12,
              span: 1.3,
            });
          }
        }
      });
    },
    dispose() {
      canvas.removeEventListener("pointermove", handleMove);
      canvas.removeEventListener("click", handleClick);
      canvas.style.cursor = "";
      clearFriends();
      for (const group of [world, line, tower]) clear(group);
      sparks.mesh.dispose();
      decals.dispose();
      faces.dispose();
      stage.dispose();
    },
  };
}
