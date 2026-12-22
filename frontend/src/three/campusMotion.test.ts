import * as THREE from "three";
import { describe, expect, it } from "vitest";

import { clockAngle, createCampusMotion } from "./campusMotion";

function part(userData: Record<string, unknown>): THREE.Object3D {
  const object = new THREE.Object3D();
  object.userData = { axis: [0, 1, 0], ...userData };
  return object;
}

function motionOf(...parts: THREE.Object3D[]) {
  return createCampusMotion(new THREE.Group().add(...parts));
}

describe("campusMotion", () => {
  it("움직임이 적히지 않은 부품은 건드리지 않는다", () => {
    const wall = new THREE.Object3D();
    wall.position.set(1, 2, 3);
    motionOf(wall).update(5);
    expect(wall.position.toArray()).toEqual([1, 2, 3]);
    expect(wall.rotation.y).toBe(0);
  });

  it("도는 부품은 적힌 속도와 방향으로 돌고, 흔들리는 부품은 정한 폭을 넘지 않는다", () => {
    const large = part({ motion: "spin", speed: 0.5 });
    const small = part({ motion: "spin", speed: -1 });
    const bell = part({ motion: "sweep", swing: 0.5, period: 2 });
    const motion = motionOf(large, small, bell);
    motion.update(1);
    expect(large.rotation.y).toBeCloseTo(0.5);
    expect(small.rotation.y).toBeCloseTo(-1);
    const angles = Array.from({ length: 80 }, (_, i) => {
      motion.update(i * 0.05);
      return bell.rotation.y;
    });
    expect(Math.max(...angles)).toBeCloseTo(0.5, 2);
    expect(Math.min(...angles)).toBeCloseTo(-0.5, 2);
  });

  it("컨베이어의 블록은 놓인 방향을 따라 가고, 끝에 닿으면 처음부터 다시 간다", () => {
    const block = part({ motion: "belt", axis: [1, 0, 0], speed: 1, travel: 10 });
    block.position.set(5, 0, 0);
    block.rotation.y = Math.PI / 2;
    const motion = motionOf(block);
    motion.update(4);
    expect(block.position.x).toBeCloseTo(5);
    expect(block.position.z).toBeCloseTo(-4);
    motion.update(12);
    expect(block.position.z).toBeCloseTo(-2);
  });

  it("길을 따라가는 부품은 가는 쪽을 보고 돌며, 끝에서 처음으로 이어진다", () => {
    const square = [0, 0, 0, 10, 0, 0, 10, 0, 10, 0, 0, 10];
    const duck = part({ motion: "path", points: square, period: 40, face: 1, lift: 0.1 });
    const motion = motionOf(duck);
    let last = duck.position.clone();
    for (let t = 0; t <= 80; t += 0.1) {
      motion.update(t);
      if (t > 0) expect(duck.position.distanceTo(last)).toBeLessThan(0.2);
      last = duck.position.clone();
      expect(Math.abs(duck.position.y)).toBeLessThanOrEqual(0.1);
    }
    // 첫 변의 시작에서는 +X를 본다.
    motion.update(0);
    const ahead = new THREE.Vector3(1, 0, 0).applyQuaternion(duck.quaternion);
    expect(ahead.x).toBeCloseTo(1);
    motion.update(35);
    expect(duck.position.x).toBeCloseTo(0);
    expect(duck.position.z).toBeCloseTo(5);
  });

  it("책장은 책 위로 들려서 넘어가고 책 속으로 파고들지 않는다", () => {
    // 모델의 책: 책장은 +X로 펼쳐 있고 Y가 위다(campus.py library).
    const page = part({ motion: "flip", axis: [0, 0, -1], period: 4, tilt: 0.05 });
    const motion = motionOf(page);
    const edge = (t: number) => {
      motion.update(t);
      return new THREE.Vector3(1, 0, 0).applyQuaternion(page.quaternion);
    };
    expect(edge(0).x).toBeGreaterThan(0.99);
    expect(edge(1).y).toBeCloseTo(1);
    expect(edge(2).x).toBeLessThan(-0.99);
    for (let t = 0; t < 4; t += 0.05) expect(edge(t).y).toBeGreaterThan(-0.06);
  });

  it("시계는 지금 시각을 가리킨다", () => {
    const halfPastThree = new Date(2026, 0, 1, 15, 30, 0);
    expect(clockAngle("minute", halfPastThree)).toBeCloseTo(Math.PI);
    expect(clockAngle("hour", halfPastThree)).toBeCloseTo((3.5 / 12) * Math.PI * 2);
  });
});
