import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { describe, expect, it, vi } from "vitest";

import { copyDetail, fillHoles } from "./roomCovers";
import type { RoomStage } from "./roomStageData";
import { createRoomStages, findComponents } from "./roomStages";

const box = (x: number, z: number, size = 1) =>
  new THREE.BoxGeometry(size, size, size).translate(x, size / 2, z);

/** 상자 셋이 한 메시로 합쳐진 소품과 연구원·화이트보드 */
function makeRoom() {
  const material = new THREE.MeshBasicMaterial();
  const model = new THREE.Group();
  const props = new THREE.Mesh(mergeGeometries([box(-3, 0), box(3, 0), box(3, 4, 0.4)]), material);
  props.name = "OS_Props";
  model.add(props);
  for (const name of ["INT_OS_Researcher1", "INT_OS_Whiteboard"]) {
    const object = new THREE.Mesh(box(0, 0), material);
    object.name = name;
    object.scale.setScalar(2);
    model.add(object);
  }
  return { model, props };
}

const STAGES: RoomStage[] = [
  { label: "왼쪽 상자", regions: [{ box: [-4, -2, -1, 1] }] },
  { label: "연구원", nodes: ["Researcher1"] },
  { label: "화이트보드", nodes: ["Whiteboard"] },
];

const renderer = {} as THREE.WebGLRenderer;

describe("findComponents", () => {
  it("합쳐진 메시에서 떨어진 조각을 찾고, 면마다 나뉜 꼭짓점은 이어 붙인다", () => {
    const components = findComponents(mergeGeometries([box(-3, 0), box(3, 0)]));
    expect(components.map(({ box: { min, max } }) => [min.x, max.x])).toEqual([
      [-3.5, -2.5],
      [2.5, 3.5],
    ]);
    expect(components.map(({ indices }) => indices.length)).toEqual([36, 36]);
  });
});

describe("createRoomStages", () => {
  it("배정된 물건만 떼어 숨기고, 단계가 오르면 차례로 들어온다", () => {
    const { model, props } = makeRoom();
    const triangles = props.geometry.index!.count;
    const researcher = model.getObjectByName("INT_OS_Researcher1")!;
    const board = model.getObjectByName("INT_OS_Whiteboard")!;
    const room = createRoomStages(model, STAGES, { renderer, reducedMotion: false });
    const split = model.children.at(-1)!.children[0]!;
    // 왼쪽 상자만 빠지고 나머지는 원래 메시에 남는다
    expect(props.geometry.index!.count).toBe(triangles - 36);

    room.jumpTo(0);
    expect([split.visible, researcher.visible, board.visible]).toEqual([false, false, false]);

    room.setStage(2, 1000);
    room.update(1000);
    expect(split.visible).toBe(false);
    room.update(1200);
    expect(split.visible).toBe(true);
    expect(researcher.visible).toBe(false);
    room.update(5000);
    expect(split.scale.x).toBe(1);
    // 원래 크기를 지킨다
    expect(researcher.scale.x).toBe(2);
    expect(board.visible).toBe(false);
  });

  it("이 실험을 맡은 물체는 숨기지 않고, 모션 줄이기에서는 바로 들어온다", () => {
    const { model } = makeRoom();
    const board = model.getObjectByName("INT_OS_Whiteboard")!;
    const researcher = model.getObjectByName("INT_OS_Researcher1")!;
    const room = createRoomStages(model, STAGES, {
      renderer,
      keepObject: board,
      reducedMotion: true,
    });
    room.jumpTo(0);
    expect(board.visible).toBe(true);
    room.setStage(2, 1000);
    expect(researcher.visible).toBe(true);
    expect(researcher.scale.x).toBe(2);
  });

  it("그림자 덮개를 만들지 못해도 물건은 단계대로 들어온다", () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const { model } = makeRoom();
    const shell = new THREE.Mesh(box(0, 0), new THREE.MeshBasicMaterial());
    shell.name = "OS_Shell";
    model.add(shell);
    const room = createRoomStages(model, STAGES, { renderer, reducedMotion: true });
    room.jumpTo(3);
    expect(model.getObjectByName("INT_OS_Researcher1")!.visible).toBe(true);
    expect(model.getObjectByName("OS_Shell")).toBeDefined();
  });
});

describe("roomCovers", () => {
  const SIZE = 64;
  /** 10칸마다 어두운 줄이 있는 바닥 */
  function stripes(): Float32Array {
    const pixels = new Float32Array(SIZE * SIZE * 4);
    for (let i = 0; i < SIZE * SIZE; i += 1) {
      pixels.fill((i % SIZE) % 10 === 0 ? 0.3 : 0.5, i * 4, i * 4 + 3);
      pixels[i * 4 + 3] = 1;
    }
    return pixels;
  }
  const hole = { x0: 20, x1: 35, y0: 20, y1: 35 };
  function punch(pixels: Float32Array) {
    for (let y = hole.y0; y <= hole.y1; y += 1) {
      for (let x = hole.x0; x <= hole.x1; x += 1)
        pixels.fill(0, (y * SIZE + x) * 4, (y * SIZE + x + 1) * 4);
    }
    return pixels;
  }

  it("빈 화소를 둘레 색으로 메우고 나머지는 그대로 둔다", () => {
    const pixels = punch(stripes());
    const filled = fillHoles(pixels, SIZE);
    const at = (x: number, y: number) => filled[(y * SIZE + x) * 4]!;
    expect(at(28, 28)).toBeGreaterThan(0.4);
    expect(at(28, 28)).toBeLessThan(0.52);
    expect(at(0, 0)).toBeCloseTo(0.3);
    expect(at(1, 0)).toBeCloseTo(0.5);
  });

  it("바닥 줄무늬를 메운 자리까지 이어 준다", () => {
    const pixels = punch(stripes());
    const filled = fillHoles(pixels, SIZE);
    copyDetail(pixels, filled, hole, SIZE);
    const at = (x: number) => filled[(28 * SIZE + x) * 4]!;
    expect(at(30)).toBeLessThan(at(33) * 0.9);
    expect(at(20)).toBeLessThan(at(23) * 0.9);
  });
});
