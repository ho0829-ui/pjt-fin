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
} from "@/three/stageKit";
import { readCssTokenColor } from "@/three/tokens";
import type { ActiveQualityTier } from "@/three/types";

export interface PagingStageView {
  /** 창고에 있는 모든 페이지 */
  pages: readonly number[];
  frames: readonly (number | null)[];
  /** 지금 요청한 페이지. 자리가 없어 고르는 중에도 보인다. */
  wanted: number | null;
  /** 방금 처리한 요청. seq가 바뀔 때마다 한 번씩 반응한다. */
  last: { seq: number; hit: boolean; page: number } | null;
  /** 내보낼 페이지를 고르는 중 */
  choosing: boolean;
  colorTokens: readonly string[];
}

export interface PagingStageHandle {
  update(view: PagingStageView): void;
  dispose(): void;
}

const CUBE = 1.08;
const PAD_GAP = 1.95;
const DESK_Y = 1.02;
const DESK_Z = 1.7;
const SHELF_Z = -2.5;
const SHELF_Y = 3.05;
const SHELF_GAP = 1.6;
const FLY_S = 0.62;

class Page {
  readonly group = new THREE.Group();
  readonly body: THREE.Mesh;
  private readonly face: THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial>;
  private readonly label = labelSprite(0.62);
  private readonly from = new THREE.Vector3();
  private readonly to = new THREE.Vector3();
  private fly = 1;
  private delay = 0;
  private jump = 0;
  private landed: (() => void) | null = null;
  mood: Mood = "asleep";

  constructor(
    readonly page: number,
    readonly color: THREE.Color,
    private readonly decals: DecalLibrary,
    private readonly ink: string,
  ) {
    this.body = block([CUBE, CUBE, CUBE], clay(color, { roughness: 0.46 }), 0.2);
    this.body.position.y = CUBE / 2;
    this.body.userData.page = page;
    this.face = new THREE.Mesh(
      new THREE.PlaneGeometry(0.76, 0.67),
      new THREE.MeshBasicMaterial({ transparent: true, toneMapped: false }),
    );
    this.face.position.set(0, -0.06, CUBE / 2 + 0.006);
    this.face.raycast = () => {};
    this.body.add(this.face);
    setMap(
      this.label.material,
      decals.label({ text: String(page), fill: `#${color.getHexString()}`, ink }),
    );
    this.label.position.y = CUBE + 0.4;
    this.label.raycast = () => {};
    this.group.add(this.body, this.label);
  }

  place(at: THREE.Vector3): void {
    this.group.position.copy(at);
    this.to.copy(at);
  }

  goTo(at: THREE.Vector3, delay: number, landed: (() => void) | null): void {
    if (this.to.distanceToSquared(at) < 0.0001) return;
    this.from.copy(this.group.position);
    this.to.copy(at);
    this.fly = 0;
    this.delay = delay;
    this.landed = landed;
  }

  hop(): void {
    this.jump = 1;
  }

  update(dt: number, now: number, tremble: boolean, asleep: boolean): void {
    const { position } = this.group;
    if (this.fly < 1) {
      if (this.delay > 0) this.delay -= dt;
      else {
        this.fly = Math.min(1, this.fly + dt / FLY_S);
        const k = this.fly * this.fly * (3 - 2 * this.fly);
        position.lerpVectors(this.from, this.to, k);
        position.y += Math.sin(k * Math.PI) * 1.5;
        this.body.rotation.y = k * Math.PI * 2;
        if (this.fly >= 1) {
          this.body.rotation.y = 0;
          this.landed?.();
          this.landed = null;
        }
      }
    }
    this.jump = Math.max(0, this.jump - dt * 2);
    const lift = Math.abs(Math.sin(this.jump * Math.PI * 2)) * 0.55 * this.jump;
    this.body.position.y = CUBE / 2 + lift + Math.sin(now * 2.2 + this.page) * 0.012;
    this.body.rotation.z = tremble ? Math.sin(now * 26 + this.page) * 0.045 : 0;
    const size = damp(this.body.scale.x, asleep ? 0.82 : 1, 8, dt);
    this.body.scale.setScalar(size);
    setMap(this.face.material, this.decals.face(this.mood, this.ink));
  }
}

/** 앞은 자리가 몇 개뿐인 책상(RAM), 뒤는 모든 페이지가 사는 창고(디스크)다. */
export function createPagingStage(
  canvas: HTMLCanvasElement,
  options: { quality: ActiveQualityTier; onLost: () => void; onPick: (page: number) => void },
): PagingStageHandle {
  const decals = new DecalLibrary();
  const pages = new Map<number, Page>();
  const sparks = new Sparks(140);
  const token = (name: string, theme: "dark" | "light" = "light") =>
    readCssTokenColor(name, "light", theme);
  const orange = token("--color-building-os");
  const cool = token("--color-building-control-room");
  const good = token("--color-live");
  const bad = token("--color-building-lounge");
  const ink = `#${token("--color-on-accent").getHexString()}`;
  const paper = `#${token("--color-ink-strong", "dark").getHexString()}`;

  let view: PagingStageView | null = null;
  let seenSeq = 0;
  let alarm = 0;
  let cheer = 0;
  const pads: {
    group: THREE.Group;
    ring: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>;
    glow: ReturnType<typeof glowDisc>;
  }[] = [];

  const stage = createStage(canvas, {
    quality: options.quality,
    onLost: options.onLost,
    onUpdate(dt, now) {
      if (!view) return;
      const { frames, choosing, wanted } = view;
      for (const page of pages.values()) {
        const inside = frames.includes(page.page);
        page.mood = inside
          ? choosing
            ? "angry"
            : "happy"
          : page.page === wanted
            ? "calm"
            : "asleep";
        page.update(dt, now, inside && choosing, !inside && page.page !== wanted);
      }
      alarm = damp(alarm, 0, 2.6, dt);
      cheer = damp(cheer, 0, 2.6, dt);
      lampLight.emissive.copy(alarm > cheer ? bad : cheer > 0.05 ? good : cool);
      lampLight.emissiveIntensity = 0.7 + Math.max(alarm, cheer) * 3;
      pads.forEach((pad, index) => {
        const pulse = choosing ? 0.6 + 0.4 * Math.sin(now * 7 + index) : 0;
        pad.ring.material.emissive.copy(choosing ? bad : cool);
        pad.ring.material.emissiveIntensity = choosing ? 1 + pulse * 2 : 0.9;
        pad.glow.material.uniforms.uColor!.value.copy(choosing ? bad : cool);
        pad.glow.material.uniforms.uPower!.value = choosing ? 0.3 + pulse * 0.4 : 0.22;
      });
      sparks.update(dt);
    },
  });
  const { scene } = stage;
  scene.add(sparks.mesh);

  // --- 방 ---
  const white = clay(readCssTokenColor("--stage-shell", "light"), { roughness: 0.42 });
  const dark = clay(readCssTokenColor("--stage-cabinet", "light"), { roughness: 0.5 });
  const pipe = clay(orange, { roughness: 0.38 });
  const steel = clay(readCssTokenColor("--stage-steel", "light"), {
    roughness: 0.5,
    metalness: 0.4,
  });
  const floor = block(
    [60, 0.5, 13],
    clay(readCssTokenColor("--stage-floor", "light"), { roughness: 0.92 }),
  );
  floor.position.set(0, -0.25, -1);
  scene.add(floor);

  const furniture = new THREE.Group();
  scene.add(furniture);
  const lampLight = clay(cool, { emissive: 1 });
  const lamp = block([1, 0.14, 0.14], lampLight, 0.06);
  lamp.castShadow = false;
  scene.add(lamp);

  const padAt = (index: number, count: number) =>
    new THREE.Vector3((index - (count - 1) / 2) * PAD_GAP, DESK_Y + 0.06, DESK_Z);
  const homeAt = (index: number, count: number) =>
    new THREE.Vector3((index - (count - 1) / 2) * SHELF_GAP, SHELF_Y + 0.02, SHELF_Z + 0.1);

  function sign(text: string, x: number, y: number, z: number, scale: number): void {
    const sprite = labelSprite(scale);
    sprite.material.depthTest = true;
    sprite.renderOrder = 2;
    setMap(sprite.material, decals.label({ text, ink: paper }));
    sprite.position.set(x, y, z);
    furniture.add(sprite);
  }

  function put(mesh: THREE.Object3D, x: number, y: number, z: number): void {
    mesh.position.set(x, y, z);
    furniture.add(mesh);
  }

  /** 자리 수나 페이지 수가 바뀌면 가구를 다시 맞춘다. */
  function build(frameCount: number, pageCount: number): void {
    for (const child of [...furniture.children]) {
      furniture.remove(child);
      child.traverse((object) => {
        const mesh = object as THREE.Mesh;
        if (mesh.isMesh) mesh.geometry.dispose();
      });
    }
    pads.length = 0;

    const deskWidth = frameCount * PAD_GAP + 0.7;
    put(block([deskWidth, 0.34, 2.3], white, 0.15), 0, DESK_Y - 0.17, DESK_Z);
    put(block([deskWidth + 0.08, 0.12, 2.38], pipe, 0.05), 0, DESK_Y - 0.36, DESK_Z);
    for (const side of [-1, 1]) {
      put(block([0.3, 0.72, 1.7], steel, 0.08), side * (deskWidth / 2 - 0.45), 0.34, DESK_Z);
    }
    put(block([2.5, 0.5, 0.1], dark, 0.08), 0, 0.42, DESK_Z + 1.1);
    sign("책상 = RAM", 0, 0.42, DESK_Z + 1.2, 0.42);
    for (let i = 0; i < frameCount; i++) {
      const group = new THREE.Group();
      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(0.82, 0.045, 10, 4),
        clay(cool, { emissive: 0.9 }),
      );
      ring.rotation.set(-Math.PI / 2, 0, Math.PI / 4);
      ring.scale.setScalar(1.08);
      const glow = glowDisc(cool, 1.25);
      glow.rotation.x = -Math.PI / 2;
      glow.position.y = 0.012;
      group.add(ring, glow);
      const { x, z } = padAt(i, frameCount);
      put(group, x, DESK_Y + 0.02, z);
      pads.push({ group, ring, glow });
    }

    const shelfWidth = pageCount * SHELF_GAP + 0.5;
    put(block([shelfWidth, 5.1, 0.3], white, 0.12), 0, 2.45, SHELF_Z - 0.85);
    put(block([shelfWidth, 0.22, 1.7], white, 0.08), 0, SHELF_Y - 0.11, SHELF_Z);
    put(block([shelfWidth, 0.24, 1.7], pipe, 0.08), 0, 5.02, SHELF_Z);
    put(block([shelfWidth - 0.3, 2.5, 1.5], dark, 0.1), 0, 1.62, SHELF_Z);
    sign("창고 = 디스크", 0, 2.35, SHELF_Z + 0.85, 0.52);
    for (let i = 0; i <= pageCount; i++) {
      const x = (i - pageCount / 2) * SHELF_GAP;
      put(block([0.12, 1.9, 1.55], white, 0.04), x, 3.95, SHELF_Z);
    }
    lamp.position.set(0, 5.24, SHELF_Z + 0.6);
    lamp.scale.x = shelfWidth * 0.7;

    stage.frame({
      target: [0, 2.2, -0.3],
      direction: [0, 0.34, 1],
      width: Math.max(shelfWidth, deskWidth) + 1,
      height: 7.1,
    });
  }

  // --- 고르기 ---
  function pageUnder(event: MouseEvent): number | null {
    if (!view?.choosing) return null;
    const { frames } = view;
    const targets = [...pages.values()]
      .filter((page) => frames.includes(page.page))
      .map((page) => page.body);
    return (stage.pick(event, targets)?.userData.page as number | undefined) ?? null;
  }
  const handleMove = (event: PointerEvent) => {
    canvas.style.cursor = pageUnder(event) === null ? "" : "pointer";
  };
  const handleClick = (event: MouseEvent) => {
    const page = pageUnder(event);
    if (page !== null) options.onPick(page);
  };
  canvas.addEventListener("pointermove", handleMove);
  canvas.addEventListener("click", handleClick);

  let layout = "";
  return {
    update(next) {
      const { pages: all, frames, last } = next;
      const key = `${frames.length}:${all.join()}`;
      const rebuilt = key !== layout;
      if (rebuilt) {
        layout = key;
        build(frames.length, all.length);
        for (const [number, page] of pages) {
          if (all.includes(number)) continue;
          scene.remove(page.group);
          pages.delete(number);
        }
      }
      view = next;
      all.forEach((number, index) => {
        let page = pages.get(number);
        const home = homeAt(index, all.length);
        if (!page) {
          const color = token(next.colorTokens[index % next.colorTokens.length]!);
          page = new Page(number, color, decals, ink);
          page.place(home);
          pages.set(number, page);
          scene.add(page.group);
        }
        const slot = frames.indexOf(number);
        const current = page;
        if (slot >= 0) {
          const target = padAt(slot, frames.length);
          // 나가는 페이지가 자리를 비운 다음에 들어온다.
          current.goTo(target, rebuilt ? 0 : 0.22, () => {
            sparks.emit(target, current.color, { count: 16, speed: 2.4, up: 2.4, spread: 0.5 });
          });
        } else current.goTo(home, 0, null);
      });
      if (last && last.seq !== seenSeq) {
        if (last.hit) {
          cheer = 1;
          const page = pages.get(last.page);
          page?.hop();
          if (page) {
            const at = page.group.position.clone().setY(DESK_Y + CUBE);
            sparks.emit(at, good, { count: 22, speed: 2.2, up: 3.2, spread: 0.3 });
          }
        } else alarm = 1;
      }
      seenSeq = last?.seq ?? 0;
      if (!next.choosing) canvas.style.cursor = "";
    },
    dispose() {
      canvas.removeEventListener("pointermove", handleMove);
      canvas.removeEventListener("click", handleClick);
      sparks.mesh.dispose();
      decals.dispose();
      stage.dispose();
    },
  };
}
