import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

import { readCssTokenColor } from "./tokens";

/** 3D 무대의 가구를 다듬는 부품: 둥근 모서리, 이음매, 다리, 바닥에 닿는 그림자. */

type Size = readonly [number, number, number];
type Spot = readonly [number, number, number];

function solid<T extends THREE.Object3D>(object: T): T {
  object.castShadow = true;
  object.receiveShadow = true;
  return object;
}

/** 뒤와 양옆이 배경으로 스며드는 바닥. 잘린 자리가 보이지 않는다. */
export function softFloor(width: number, depth: number): THREE.Mesh {
  const material = new THREE.MeshStandardMaterial({
    color: readCssTokenColor("--stage-floor", "light"),
    roughness: 0.95,
    transparent: true,
    depthWrite: false,
  });
  material.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nvarying vec2 vSpread;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvSpread = uv;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nvarying vec2 vSpread;")
      .replace(
        "#include <opaque_fragment>",
        `#include <opaque_fragment>
        float side = smoothstep(0.0, 0.22, vSpread.x) * smoothstep(0.0, 0.22, 1.0 - vSpread.x);
        gl_FragColor.a *= side * smoothstep(0.0, 0.62, 1.0 - vSpread.y);`,
      );
  };
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(width, depth), material);
  mesh.rotation.x = -Math.PI / 2;
  mesh.receiveShadow = true;
  mesh.renderOrder = -2;
  return mesh;
}

/** 물체가 바닥에 닿은 자리의 부드러운 어둠. 조명 그림자만으로는 떠 보인다. */
export function contactShadow(width: number, depth: number, strength = 0.34): THREE.Mesh {
  const mesh = new THREE.Mesh(
    new THREE.PlaneGeometry(width, depth),
    new THREE.ShaderMaterial({
      uniforms: {
        uColor: { value: readCssTokenColor("--stage-shade", "light") },
        uPower: { value: strength },
        uSize: { value: new THREE.Vector2(width, depth) },
      },
      vertexShader: `varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      fragmentShader: `varying vec2 vUv; uniform vec3 uColor; uniform float uPower; uniform vec2 uSize;
        void main() {
          // 가장자리까지의 거리로 흐려서, 긴 물체 밑에서도 폭이 고르다.
          vec2 edge = min(vUv, 1.0 - vUv) * uSize;
          float soft = min(uSize.x, uSize.y) * 0.5;
          vec2 k = clamp(edge / soft, 0.0, 1.0);
          gl_FragColor = vec4(uColor, smoothstep(0.0, 1.0, k.x) * smoothstep(0.0, 1.0, k.y) * uPower);
          #include <colorspace_fragment>
        }`,
      transparent: true,
      depthWrite: false,
      polygonOffset: true,
      polygonOffsetFactor: -2,
    }),
  );
  mesh.rotation.x = -Math.PI / 2;
  mesh.renderOrder = -1;
  return mesh;
}

/** 같은 부품을 여러 자리에 한 번에 그린다. */
export function repeat(
  geometry: THREE.BufferGeometry,
  material: THREE.Material,
  spots: readonly Spot[],
): THREE.InstancedMesh {
  const mesh = solid(new THREE.InstancedMesh(geometry, material, spots.length));
  const matrix = new THREE.Matrix4();
  spots.forEach((spot, index) => mesh.setMatrixAt(index, matrix.makeTranslation(...spot)));
  mesh.frustumCulled = false;
  return mesh;
}

export const roundedBox = (size: Size, radius: number) =>
  new RoundedBoxGeometry(...size, 4, Math.min(radius, Math.min(...size) / 2 - 0.001));

/** [반지름, 높이] 꺾은선을 돌려 만든 원통. 모서리마다 둥글게 깎는다. */
export function turned(
  profile: readonly (readonly [number, number])[],
  material: THREE.Material,
  bevel = 0.05,
): THREE.Mesh {
  const points: THREE.Vector2[] = [];
  profile.forEach(([x, y], i) => {
    const here = new THREE.Vector2(x, y);
    const [before, after] = [profile[i - 1], profile[i + 1]];
    if (!before || !after) {
      points.push(here);
      return;
    }
    const cut = (other: readonly [number, number]) => {
      const to = new THREE.Vector2(...other).sub(here);
      return here.clone().add(to.setLength(Math.min(bevel, to.length() / 2)));
    };
    points.push(...new THREE.QuadraticBezierCurve(cut(before), here, cut(after)).getPoints(5));
  });
  return solid(new THREE.Mesh(new THREE.LatheGeometry(points, 64), material));
}

/** 다리 한 쌍: 가는 기둥 둘, 가로대, 바닥 발판 */
export function legs(
  xs: readonly number[],
  { height, spread, steel }: { height: number; spread: number; steel: THREE.Material },
): THREE.Group {
  const group = new THREE.Group();
  const post = new THREE.CylinderGeometry(0.085, 0.062, height, 16);
  const foot = new THREE.CylinderGeometry(0.13, 0.16, 0.07, 20);
  const pairs = (y: number) =>
    xs.flatMap((x) => [-1, 1].map((side): Spot => [x, y, (side * spread) / 2]));
  group.add(
    repeat(post, steel, pairs(height / 2)),
    repeat(foot, steel, pairs(0.035)),
    repeat(
      roundedBox([0.07, 0.07, spread], 0.03),
      steel,
      xs.map((x): Spot => [x, height * 0.42, 0]),
    ),
  );
  return group;
}

/** 배관이 몸체에 꽂히는 자리의 테 */
export function flange(
  at: THREE.Vector3,
  toward: THREE.Vector3,
  radius: number,
  material: THREE.Material,
): THREE.Mesh {
  const mesh = turned(
    [
      [0, 0],
      [radius * 1.55, 0],
      [radius * 1.55, radius * 0.55],
      [radius * 1.12, radius * 0.55],
      [radius * 1.12, radius * 1.1],
      [0, radius * 1.1],
    ],
    material,
    radius * 0.16,
  );
  mesh.position.copy(at);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), toward.clone().normalize());
  return mesh;
}

function roundedRect<T extends THREE.Path>(path: T, w: number, h: number, r: number): T {
  const [x, y] = [w / 2, h / 2];
  path.moveTo(-x + r, -y);
  path.lineTo(x - r, -y);
  path.quadraticCurveTo(x, -y, x, -y + r);
  path.lineTo(x, y - r);
  path.quadraticCurveTo(x, y, x - r, y);
  path.lineTo(-x + r, y);
  path.quadraticCurveTo(-x, y, -x, y - r);
  path.lineTo(-x, -y + r);
  path.quadraticCurveTo(-x, -y, -x + r, -y);
  return path;
}

/** 가운데가 뚫린 틀. 화면이나 칸을 안쪽으로 들여 보이게 한다. 앞면이 +z를 본다. */
export function frame<M extends THREE.Material>(
  [width, height, depth]: Size,
  border: number,
  material: M,
  radius = 0.1,
): THREE.Mesh<THREE.BufferGeometry, M> {
  const bevel = Math.min(0.03, border / 3);
  const shape = roundedRect(new THREE.Shape(), width - bevel * 2, height - bevel * 2, radius);
  shape.holes.push(
    roundedRect(
      new THREE.Path(),
      width - border * 2 + bevel * 2,
      height - border * 2 + bevel * 2,
      radius * 0.7,
    ),
  );
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth: Math.max(depth - bevel * 2, 0.001),
    bevelThickness: bevel,
    bevelSize: bevel,
    bevelSegments: 3,
    curveSegments: 6,
  });
  geometry.translate(0, 0, -depth / 2 + bevel);
  return solid(new THREE.Mesh(geometry, material));
}

/** 끝이 둥글게 말린 벨트. 오른쪽 끝이 x = 0이고 왼쪽으로 뻗는다. 윗면이 y = 0이다. */
export function belt(length: number, thickness: number, depth: number): THREE.BufferGeometry {
  const r = thickness / 2;
  const shape = new THREE.Shape();
  shape.moveTo(-length + r, -thickness);
  shape.lineTo(-r, -thickness);
  shape.absarc(-r, -r, r, -Math.PI / 2, Math.PI / 2, false);
  shape.lineTo(-length + r, 0);
  shape.absarc(-length + r, -r, r, Math.PI / 2, (Math.PI * 3) / 2, false);
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth,
    bevelEnabled: false,
    curveSegments: 12,
  });
  return geometry.translate(0, 0, -depth / 2);
}
