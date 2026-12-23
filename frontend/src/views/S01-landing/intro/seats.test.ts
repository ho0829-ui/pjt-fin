import * as THREE from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { describe, expect, it } from "vitest";

import { addSeats, addSharedSeat } from "./seats";

const box = (w: number, h: number, d: number, x: number, bottom: number, z: number) =>
  new THREE.BoxGeometry(w, h, d).translate(x, bottom + h / 2, z);

/** 꼭짓점 하나의 [바닥 중심 x, z, 높이] */
const seatAt = (geometry: THREE.BufferGeometry, vertex: number) => {
  const seat = geometry.getAttribute("aSeat");
  return [seat.getX(vertex), seat.getY(vertex), seat.getZ(vertex)].map((v) => Math.round(v));
};

describe("건물을 한 채씩 알아내기", () => {
  it("본체 위의 옥상 조각은 같은 건물로, 떨어진 건물은 따로 센다", () => {
    const merged = mergeGeometries([
      box(10, 20, 10, 0, 0, 0),
      // 옥상 물탱크: 본체와 닿지 않아도 바닥이 겹친다
      box(3, 2, 3, 3, 20.5, 3),
      box(10, 40, 10, 50, 0, 0),
    ]);
    expect(addSeats(merged, new THREE.Matrix4())).toBe(2);
    expect(seatAt(merged, 0)).toEqual([0, 0, 23]);
    expect(seatAt(merged, 24)).toEqual([0, 0, 23]);
    expect(seatAt(merged, 48)).toEqual([50, 0, 40]);
  });

  it("넓은 바닥판은 건물을 하나로 이어 붙이지 않고, 땅으로 다루게 높이를 0으로 둔다", () => {
    const merged = mergeGeometries([
      box(300, 0.5, 300, 0, 0, 0),
      box(10, 20, 10, -40, 0, 0),
      box(10, 20, 10, 40, 0, 0),
    ]);
    expect(addSeats(merged, new THREE.Matrix4())).toBe(3);
    expect(seatAt(merged, 0)).toEqual([0, 0, 0]);
    expect(seatAt(merged, 24)).toEqual([-40, 0, 20]);
  });

  it("모델이 놓인 자리를 반영하고, 연구동은 부품까지 한 덩어리로 짓는다", () => {
    const moved = box(10, 20, 10, 0, 0, 0);
    addSeats(moved, new THREE.Matrix4().makeTranslation(100, 0, -30));
    expect(seatAt(moved, 0)).toEqual([100, -30, 20]);

    const part = box(1, 1, 1, 8, 12, 0);
    addSharedSeat(part, new THREE.Box3(new THREE.Vector3(0, 0, 0), new THREE.Vector3(20, 15, 10)));
    expect(seatAt(part, 0)).toEqual([10, 5, 15]);
  });
});
