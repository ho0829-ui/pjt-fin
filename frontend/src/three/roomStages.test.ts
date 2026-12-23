import * as THREE from "three";
import { describe, expect, it } from "vitest";

import { applyRoomShadows } from "./roomShadows";
import type { RoomStage } from "./roomStageData";
import { createRoomStages } from "./roomStages";

const STAGES: RoomStage[] = [
  { label: "서버랙", props: true },
  { label: "연구원", nodes: ["Researcher1"] },
  { label: "화이트보드", nodes: ["Whiteboard"] },
];

function makeRoom() {
  const model = new THREE.Group();
  const add = (name: string, scale = 1) => {
    const object = new THREE.Object3D();
    object.name = name;
    object.scale.setScalar(scale);
    model.add(object);
    return object;
  };
  return {
    model,
    racks: [add("STAGE1_1"), add("STAGE1_2")],
    researcher: add("INT_OS_Researcher1", 2),
    board: add("INT_OS_Whiteboard"),
    robot: add("INT_OS_AiNpc"),
  };
}

describe("createRoomStages", () => {
  it("단계가 오르면 이름대로 차례로 들어오고, 그림자도 함께 짙어진다", () => {
    const { model, racks, researcher, board, robot } = makeRoom();
    const shadowAmounts = [1, 1, 1];
    const room = createRoomStages(model, STAGES, { reducedMotion: false, shadowAmounts });
    room.jumpTo(0);
    expect([...racks, researcher, board].some(({ visible }) => visible)).toBe(false);
    expect(robot.visible).toBe(true);
    expect(shadowAmounts).toEqual([0, 0, 0]);

    room.setStage(2, 1000);
    room.update(1200);
    expect(racks.every(({ visible }) => visible)).toBe(true);
    expect(shadowAmounts[0]).toBeGreaterThan(0);
    expect(shadowAmounts[0]).toBeLessThan(1);
    expect(researcher.visible).toBe(false);

    room.update(5000);
    expect(racks[0]!.scale.x).toBe(1);
    // 원래 크기를 지킨다
    expect(researcher.scale.x).toBe(2);
    expect(board.visible).toBe(false);
    expect(shadowAmounts).toEqual([1, 1, 0]);
  });

  it("모션 줄이기에서는 차례를 기다리지 않고 바로 들어온다", () => {
    const { model, researcher, board } = makeRoom();
    const shadowAmounts = [1, 1, 1];
    const room = createRoomStages(model, STAGES, {
      reducedMotion: true,
      shadowAmounts,
    });
    room.jumpTo(0);
    expect(board.visible).toBe(false);
    expect(shadowAmounts).toEqual([0, 0, 0]);
    room.setStage(2, 1000);
    expect(researcher.visible).toBe(true);
    expect(researcher.scale.x).toBe(2);
    expect(board.visible).toBe(false);
    expect(shadowAmounts).toEqual([1, 1, 0]);
  });
});

describe("applyRoomShadows", () => {
  it("three.js 기본 재질의 셰이더에 그림자 계산을 끼워 넣는다", () => {
    const material = new THREE.MeshBasicMaterial();
    const map = new THREE.Texture();
    const amounts = applyRoomShadows(material, map);
    const { vertexShader, fragmentShader } = THREE.ShaderLib.basic;
    const shader = { uniforms: {} as Record<string, THREE.IUniform>, vertexShader, fragmentShader };
    material.onBeforeCompile(
      shader as unknown as THREE.WebGLProgramParametersWithUniforms,
      {} as THREE.WebGLRenderer,
    );
    // three.js를 올려 끼워 넣을 자리가 사라지면 여기서 알 수 있다
    expect(shader.vertexShader).toContain("vRoomPosition = ");
    expect(shader.fragmentShader).toContain("diffuseColor.rgb *= roomShadow();");
    expect(shader.fragmentShader).toContain("uniform sampler2D roomShadowMap;");
    expect(shader.uniforms.roomShadowMap!.value).toBe(map);
    // 배열을 바꾸면 셰이더 값도 바뀐다
    expect(shader.uniforms.roomShadowAmount!.value).toBe(amounts);
    expect(amounts).toEqual(Array(8).fill(1));
  });
});
