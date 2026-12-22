import * as THREE from "three";

import { ROOM_STAGE_COUNT } from "./roomStageData";

/**
 * 벽·바닥 텍스처에는 빈 방의 빛만 구워져 있고, 단계마다 생기는 그림자는 따로 구운 그림 한 장에 있다.
 * 그림(2048×2048)의 배치: 위 절반은 바닥 8칸(512×512, 4×2), 그 아래로 x벽 8칸과 z벽 8칸(512×213).
 * 칸의 값은 "앞 단계까지의 빛에 대한 비율"이라, 들어온 단계만큼 차례로 곱하면 원래 빛이 된다.
 */
const SHADOW_GLSL = /* glsl */ `
uniform sampler2D roomShadowMap;
uniform float roomShadowAmount[${ROOM_STAGE_COUNT}];
varying vec3 vRoomPosition;

vec3 roomShadowAt(vec2 origin, vec2 cell, vec2 at, float stage) {
  vec2 corner = origin + vec2(mod(stage, 4.0), floor(stage / 4.0)) * cell;
  // 옆 칸이 섞이지 않게 칸 가장자리의 반 화소 안쪽에서만 읽는다.
  return texture2D(roomShadowMap, (corner + clamp(at * cell, vec2(0.5), cell - 0.5)) / 2048.0).rgb;
}

vec3 roomShadow() {
  vec3 p = vRoomPosition;
  vec3 n = abs(normalize(cross(dFdx(p), dFdy(p))));
  vec2 origin;
  vec2 cell;
  vec2 at;
  if (n.y > 0.7 && p.y < 0.06) {
    origin = vec2(0.0);
    cell = vec2(512.0);
    at = (p.xz + 6.0) / 12.0;
  } else if (n.x > 0.7 && p.x < -5.9) {
    origin = vec2(0.0, 1024.0);
    cell = vec2(512.0, 213.0);
    at = vec2((6.0 - p.z) / 12.0, 1.0 - p.y / 5.0);
  } else if (n.z > 0.7 && p.z < -5.9) {
    origin = vec2(0.0, 1450.0);
    cell = vec2(512.0, 213.0);
    at = vec2((p.x + 6.0) / 12.0, 1.0 - p.y / 5.0);
  } else {
    return vec3(1.0);
  }
  if (any(lessThan(at, vec2(0.0))) || any(greaterThan(at, vec2(1.0)))) return vec3(1.0);
  vec3 light = vec3(1.0);
  for (int i = 0; i < ${ROOM_STAGE_COUNT}; i++) {
    light *= mix(vec3(1.0), roomShadowAt(origin, cell, at, float(i)), roomShadowAmount[i]);
  }
  return light;
}
`;

/**
 * 벽·바닥 재질에 단계별 그림자를 입힌다. 돌려준 배열의 값(0~1)을 바꾸면 그 단계의 그림자가 옅어지거나 짙어진다.
 */
export function applyRoomShadows(material: THREE.Material, map: THREE.Texture): number[] {
  const amounts = Array.from({ length: ROOM_STAGE_COUNT }, () => 1);
  material.onBeforeCompile = (shader) => {
    shader.uniforms.roomShadowMap = { value: map };
    shader.uniforms.roomShadowAmount = { value: amounts };
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nvarying vec3 vRoomPosition;")
      .replace(
        "#include <project_vertex>",
        "#include <project_vertex>\nvRoomPosition = (modelMatrix * vec4(transformed, 1.0)).xyz;",
      );
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>\n${SHADOW_GLSL}`)
      .replace(
        "#include <map_fragment>",
        "#include <map_fragment>\ndiffuseColor.rgb *= roomShadow();",
      );
  };
  material.customProgramCacheKey = () => "room-shadows";
  material.needsUpdate = true;
  return amounts;
}
