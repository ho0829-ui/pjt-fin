import * as THREE from "three";
import { SVGLoader } from "three/examples/jsm/loaders/SVGLoader.js";

import { block, createStage, damp, toy } from "@/three/stageKit";
import { readCssTokenColor } from "@/three/tokens";
import type { ActiveQualityTier } from "@/three/types";

import type { TechIcon } from "./techIcons";

/** 로고를 새긴 블록이 하나씩 떨어져 자리를 잡는다. 이름표는 화면(HTML)이 맡고 놓을 자리만 알려 준다. */
export interface TechStageHandle {
  /** 블록이 차례로 아래로 떨어져 화면을 비운다. */
  setThanks(on: boolean): void;
  dispose(): void;
}

export interface TechStageOptions {
  quality: ActiveQualityTier;
  icons: readonly TechIcon[];
  /** 블록 아래 이름표가 놓일 자리(px) */
  onPlace(index: number, x: number, y: number): void;
  /** 묶음 이름이 놓일 자리(px) */
  onGroup(name: string, x: number, y: number): void;
  onLost(): void;
}

const PER_ROW = 5;
const SIZE = 2;
const DEPTH = 0.8;
const GAP_X = 2.95;
const GAP_Y = 4.3;
/** 같은 줄에서 묶음이 바뀌는 자리를 벌린다. */
const GROUP_GAP = 1.5;
const DROP_EVERY_S = 0.16;
const GRAVITY = 42;

/** 24 × 24 로고를 가운데 맞춰 두께를 준다. */
function logoGeometry(path: string): THREE.BufferGeometry {
  const { paths } = new SVGLoader().parse(
    `<svg xmlns="http://www.w3.org/2000/svg"><path d="${path}"/></svg>`,
  );
  const shapes = paths.flatMap((item) => SVGLoader.createShapes(item));
  const scale = (SIZE * 0.6) / 24;
  const geometry = new THREE.ExtrudeGeometry(shapes, {
    depth: 0.16 / scale,
    bevelEnabled: true,
    bevelThickness: 0.03 / scale,
    bevelSize: 0.008 / scale,
    bevelSegments: 2,
    curveSegments: 10,
  });
  // SVG는 아래로 갈수록 y가 커진다. 뒤집지 않고 돌려야 면의 앞뒤가 유지된다.
  geometry.translate(-12, -12, 0);
  geometry.rotateX(Math.PI);
  geometry.translate(0, 0, 0.16 / scale);
  geometry.scale(scale, scale, scale);
  return geometry;
}

export function createTechStage(
  canvas: HTMLCanvasElement,
  { quality, icons, onPlace, onGroup, onLost }: TechStageOptions,
): TechStageHandle {
  let thanks = false;
  let clock = 0;
  const white = toy(readCssTokenColor("--stage-white", "light"));
  const point = new THREE.Vector3();

  const tiles = icons.map((icon, index) => {
    const row = Math.floor(index / PER_ROW);
    const column = index % PER_ROW;
    const inRow = icons.slice(row * PER_ROW, (row + 1) * PER_ROW);
    const second = inRow.findIndex(({ group }) => group !== inRow[0]!.group);
    const shift = column >= second ? GROUP_GAP / 2 : -GROUP_GAP / 2;
    const group = new THREE.Group();
    const logo = new THREE.Mesh(logoGeometry(icon.path), white);
    logo.position.z = DEPTH / 2 - 0.02;
    logo.castShadow = true;
    group.add(block([SIZE, SIZE, DEPTH], toy(icon.color), 0.26), logo);
    const home = new THREE.Vector3((column - 2) * GAP_X + shift, GAP_Y * (0.5 - row), 0);
    group.position.copy(home).setY(home.y + 14);
    group.visible = false;
    return { group, home, start: 0.35 + index * DROP_EVERY_S, speed: 0, landed: 0, squash: 0 };
  });

  const groups = [...new Set(icons.map(({ group }) => group))].map((name) => {
    const homes = tiles.filter((_, i) => icons[i]!.group === name).map(({ home }) => home);
    const x = homes.reduce((sum, home) => sum + home.x, 0) / homes.length;
    return { name, x, y: homes[0]!.y + SIZE * 0.5 + 0.62 };
  });

  const stage = createStage(canvas, { quality, onUpdate, onLost });
  stage.scene.add(...tiles.map(({ group }) => group));
  const wall = new THREE.Mesh(
    new THREE.PlaneGeometry(80, 50),
    new THREE.ShadowMaterial({ opacity: 0.16 }),
  );
  wall.position.z = -0.9;
  wall.receiveShadow = true;
  stage.scene.add(wall);
  stage.frame({ target: [0, 0.1, 0], direction: [0, 0.06, 1], width: 17.4, height: 9.6 });

  function onUpdate(dt: number): void {
    clock += dt;
    tiles.forEach((tile, index) => {
      const { group, home } = tile;
      if (clock < tile.start) return;
      group.visible = true;
      if (tile.landed === 0) {
        tile.speed += GRAVITY * dt;
        group.position.y -= tile.speed * dt;
        group.rotation.z = (group.position.y - home.y) * 0.05 * (index % 2 ? 1 : -1);
        if (group.position.y <= home.y) {
          group.position.y = home.y;
          tile.landed = clock;
          tile.squash = 1;
        }
      } else {
        const pace = thanks ? 4.5 - (index % PER_ROW) * 0.3 : 7;
        group.position.y = damp(group.position.y, thanks ? home.y - 13 : home.y, pace, dt);
        const age = clock - tile.landed;
        const bounce = tile.squash * Math.exp(-age * 7) * Math.cos(age * 24) * 0.22;
        group.scale.y = 1 - bounce;
        group.rotation.z = damp(group.rotation.z, 0, 14, dt);
        // 자리를 잡은 뒤에는 물결처럼 천천히 고개를 돌려 두께가 보인다.
        const sway = Math.min(1, age / 1.5);
        group.rotation.y = Math.sin(clock * 1.1 - index * 0.55) * 0.34 * sway;
        group.rotation.x = Math.sin(clock * 0.8 - index * 0.4) * 0.07 * sway;
      }
      point.set(home.x, home.y - SIZE * 0.62, 0).project(stage.camera);
      onPlace(
        index,
        ((point.x + 1) / 2) * canvas.clientWidth,
        ((1 - point.y) / 2) * canvas.clientHeight,
      );
    });
    for (const { name, x, y } of groups) {
      point.set(x, y, 0).project(stage.camera);
      onGroup(
        name,
        ((point.x + 1) / 2) * canvas.clientWidth,
        ((1 - point.y) / 2) * canvas.clientHeight,
      );
    }
  }

  return {
    setThanks(on) {
      thanks = on;
    },
    dispose: () => stage.dispose(),
  };
}
