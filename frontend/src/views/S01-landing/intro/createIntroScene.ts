import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js";

import { LOGO_WORD_PATH } from "@/brand";
import { assertBakedTextures } from "@/three/assets";
import { CAMPUS_CAMERA, campusCameraFov } from "@/three/campusLayout";
import { type CampusMotion, createCampusMotion } from "@/three/campusMotion";
import { disposeObject3D } from "@/three/dispose";
import { readCssTokenColor } from "@/three/tokens";

import { addSeats, addSharedSeat } from "./seats";
import {
  BEAT,
  easeInOut,
  easeOut,
  easeOutBack,
  INTRO,
  type Key,
  REVEAL,
  revealRadius,
  sampleTrack,
  smooth,
  span,
} from "./timeline";

export interface IntroSceneOptions {
  /** 빛 번짐을 켤지. 약한 기기에서는 끈다. */
  bloom: boolean;
  pixelRatio: number;
  /** 낮 화면이면 마지막에 새벽이 밝아 온다. */
  endsInDay: boolean;
  loadModel: (renderer: THREE.WebGLRenderer) => Promise<THREE.Group>;
  loadNightTextures: (renderer: THREE.WebGLRenderer) => Promise<Map<string, THREE.Texture>>;
}

export interface IntroSceneHandle {
  /** 시각 t(초)의 장면을 그린다. 같은 t는 언제나 같은 그림이다. */
  render(t: number): void;
  resize(width: number, height: number): void;
  /** 처음 나오는 물체마다 한 번씩 그려 본다. 재생하다 멈추지 않게 시작 전에 부른다. */
  warmUp(): void;
  /** 느리면 화질을 낮춘다. */
  setPixelRatio(ratio: number): void;
  dispose(): void;
}

/** 새로운 물체가 처음 나타나는 순간들 */
const WARM_UP_TIMES = [0, 0.8, 1.55, 4, 7, 9.8, 11.4, 12.6, 14.4, 0];

/** 블록이 떨어지는 호수 위의 한 점 */
const ORIGIN = new THREE.Vector2(6, 106);

const CAMERA_TRACK: readonly Key[] = [
  // 시각, 위치 xyz, 보는 곳 xyz
  [0, 14, 6, 134, 6, 15, 106],
  [INTRO.impact, 11, 3.6, 128, 6, 4.2, 106],
  [3.4, 8, 5.5, 121, 2, 13, 60],
  [5.9, -14, 33, 84, 2, 15, -14],
  [8.3, -34, 58, 52, 4, 6, -40],
  [10.3, -44, 128, 150, 0, 4, -12],
  [INTRO.assembled - 0.2, ...CAMPUS_CAMERA.position, ...CAMPUS_CAMERA.target],
];

interface LogoBlock {
  /** 로고에서 네모의 왼쪽 위 (ServiceLogo의 viewBox 좌표) */
  at: readonly [number, number];
  /** 튀어 나가기 전, 2×2로 모인 자리 */
  grid: readonly [number, number];
  color: string;
  zone: string;
}

const LOGO_BLOCKS: readonly LogoBlock[] = [
  { zone: "ZONE_os-lab", color: "--logo-orange", at: [40, 4], grid: [32, 12] },
  { zone: "ZONE_network-lab", color: "--logo-blue", at: [4, 12], grid: [4, 12] },
  { zone: "ZONE_db-lab", color: "--logo-green", at: [4, 40], grid: [4, 40] },
  { zone: "ZONE_ds-lab", color: "--logo-purple", at: [32, 40], grid: [32, 40] },
];

const SKY_VERTEX = /* glsl */ `
  varying vec3 vDir;
  void main() {
    vDir = position;
    vec4 p = projectionMatrix * mat4(mat3(viewMatrix)) * vec4(position, 1.0);
    gl_Position = p.xyww;
  }`;

/** 밤하늘과 아침 하늘. 안개와 같은 식을 써서 도시 끝이 하늘로 이어진다. */
const SKY_COLOR = /* glsl */ `
  uniform float uDay;
  uniform float uGlow;
  vec3 skyColor(float h) {
    float up = clamp(h, 0.0, 1.0);
    vec3 night = mix(vec3(0.007, 0.013, 0.034), vec3(0.0012, 0.0022, 0.0075), pow(up, 0.45));
    night += vec3(0.050, 0.026, 0.075) * exp(-up * 8.0) * uGlow;
    vec3 day = mix(vec3(0.86, 0.90, 0.95), vec3(0.42, 0.62, 0.88), pow(up, 0.6));
    return mix(night, day, uDay);
  }`;

/** 파문이 닿는 시각. timeline.ts의 arrivalTime과 같은 식이다. */
const ARRIVAL = /* glsl */ `
  float arrivalTime(float d) {
    return ${INTRO.impact.toFixed(3)} + ${(INTRO.revealEnd - INTRO.impact).toFixed(3)}
      * pow(d / ${REVEAL.radius.toFixed(1)}, ${(1 / REVEAL.power).toFixed(4)});
  }`;

const SKY_FRAGMENT = /* glsl */ `
  varying vec3 vDir;
  ${SKY_COLOR}
  float hash(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
  void main() {
    vec3 dir = normalize(vDir);
    vec3 color = skyColor(dir.y) * mix(1.0, 0.25, (1.0 - smoothstep(-0.12, 0.0, dir.y)) * (1.0 - uDay));
    vec3 cell = floor(dir * 170.0);
    float star = step(0.9972, hash(cell));
    float spark = 1.0 - smoothstep(0.0, 0.55, length(fract(dir * 170.0) - 0.5));
    color += star * spark * hash(cell + 3.0) * smoothstep(0.02, 0.25, dir.y) * (1.0 - uDay);
    gl_FragColor = vec4(color, 1.0);
    #include <colorspace_fragment>
  }`;

/** 아직 아무것도 없는 바닥. 파문이 지나가는 자리에서만 회로 같은 격자가 빛난다. */
const FLOOR_VERTEX = /* glsl */ `
  varying vec2 vXZ;
  void main() {
    vec4 world = modelMatrix * vec4(position, 1.0);
    vXZ = world.xz;
    gl_Position = projectionMatrix * viewMatrix * world;
  }`;
const FLOOR_FRAGMENT = /* glsl */ `
  varying vec2 vXZ;
  uniform vec2 uOrigin;
  uniform float uRadius;
  uniform float uImpact;
  uniform float uBlock;
  uniform float uTime;
  uniform vec3 uWarm;
  uniform vec3 uCool;
  ${ARRIVAL}
  float line(float x, float cell, float width) {
    float d = abs(fract(x / cell - 0.5) - 0.5) * cell;
    float aa = fwidth(x) * 1.2;
    return (1.0 - smoothstep(width, width + aa, d)) * min(1.0, width * 6.0 / max(aa, 0.001));
  }
  void main() {
    float d = distance(vXZ, uOrigin);
    float ahead = d - uRadius;
    float grid = max(line(vXZ.x, 8.0, 0.07), line(vXZ.y, 8.0, 0.07));
    grid = max(grid, 0.45 * max(line(vXZ.x, 2.0, 0.03), line(vXZ.y, 2.0, 0.03)));
    float reach = exp(-max(ahead, 0.0) / (10.0 + uRadius * 0.16)) * step(0.001, uRadius);
    // 땅이 굳으면 격자는 스르르 꺼진다.
    float asleep = smoothstep(1.4, 3.6, uTime - arrivalTime(d));
    vec3 color = mix(uCool, uWarm, exp(-abs(ahead) / 5.0)) * grid * reach * 1.6 * (1.0 - asleep);
    // 떨어지는 블록이 바닥을 비춘다.
    color += uWarm * (0.35 + grid) * exp(-d * d / 26.0) * uBlock;
    // 닿는 순간 퍼지는 물결
    float ripple = sin(d * 2.1 - uImpact * 26.0) * exp(-d * 0.16) * exp(-uImpact * 2.2);
    color += uWarm * max(ripple, 0.0) * step(0.0001, uImpact) * 1.4;
    gl_FragColor = vec4(color, 1.0);
    #include <colorspace_fragment>
  }`;

const BLOCK_VERTEX = /* glsl */ `
  varying vec3 vNormalW;
  varying vec3 vView;
  void main() {
    vec4 world = modelMatrix * vec4(position, 1.0);
    vNormalW = normalize(mat3(modelMatrix) * normal);
    vView = normalize(cameraPosition - world.xyz);
    gl_Position = projectionMatrix * viewMatrix * world;
  }`;
const BLOCK_FRAGMENT = /* glsl */ `
  varying vec3 vNormalW;
  varying vec3 vView;
  uniform vec3 uColor;
  uniform float uFlat;
  uniform float uPower;
  uniform float uAlpha;
  void main() {
    // 가장자리 픽셀에서는 보간된 방향이 1보다 길어질 수 있다. 그대로 쓰면 빛 번짐이 화면을 하얗게 태운다.
    vec3 normal = normalize(vNormalW);
    float light = 0.45 + 0.55 * max(dot(normal, normalize(vec3(0.35, 0.85, 0.45))), 0.0);
    float rim = pow(clamp(1.0 - dot(normal, normalize(vView)), 0.0, 1.0), 3.0);
    vec3 lit = uColor * light * uPower + uColor * rim * 1.2 * uPower;
    gl_FragColor = vec4(mix(lit, uColor, uFlat), uAlpha);
    #include <colorspace_fragment>
  }`;

const BEAM_VERTEX = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vNormalV;
  void main() {
    vUv = uv;
    vNormalV = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }`;
const BEAM_FRAGMENT = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vNormalV;
  uniform vec3 uColor;
  uniform float uPower;
  uniform float uTime;
  void main() {
    float core = pow(clamp(abs(vNormalV.z), 0.0, 1.0), 2.5);
    float flow = 0.75 + 0.25 * sin(vUv.y * 60.0 - uTime * 14.0);
    float a = core * pow(clamp(1.0 - vUv.y, 0.0, 1.0), 1.6) * flow * uPower;
    gl_FragColor = vec4(uColor * a, a);
    #include <colorspace_fragment>
  }`;

const MOTES_VERTEX = /* glsl */ `
  attribute float aSeed;
  attribute vec3 aColor;
  uniform vec2 uOrigin;
  uniform float uTime;
  uniform float uRadius;
  uniform float uScale;
  uniform float uFade;
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    vec3 p = position;
    float since = uRadius - distance(p.xz, uOrigin);
    // 파문이 지나간 자리에서 떠올랐다가 사라진다.
    float life = clamp(since / (90.0 + 160.0 * aSeed), 0.0, 1.0);
    p.y += life * (16.0 + 34.0 * aSeed);
    p.x += sin(uTime * 1.3 + aSeed * 40.0) * 1.6;
    p.z += cos(uTime * 1.1 + aSeed * 63.0) * 1.6;
    vAlpha = smoothstep(0.0, 0.08, life) * (1.0 - smoothstep(0.55, 1.0, life)) * uFade;
    vColor = aColor;
    vec4 mv = viewMatrix * vec4(p, 1.0);
    gl_Position = projectionMatrix * mv;
    gl_PointSize = clamp(uScale * (0.35 + 0.65 * aSeed) / -mv.z, 1.0, 11.0) * smoothstep(3.0, 16.0, -mv.z);
  }`;
const MOTES_FRAGMENT = /* glsl */ `
  varying vec3 vColor;
  varying float vAlpha;
  void main() {
    // 네모난 빛 알갱이. 로고의 블록과 모양을 맞춘다.
    vec2 q = abs(gl_PointCoord - 0.5);
    float box = 1.0 - smoothstep(0.16, 0.5, max(q.x, q.y));
    gl_FragColor = vec4(vColor * box * vAlpha * 1.7, box * vAlpha);
    #include <colorspace_fragment>
  }`;

/** 늘 같은 자리에 흩어지게 하는 난수 */
function seededRandom(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 16807) % 2147483647;
    return state / 2147483647;
  };
}

function wordTexture(): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 1600;
  canvas.height = 600;
  const ctx = canvas.getContext("2d");
  if (ctx) {
    ctx.scale(1600 / 2560, 600 / 960);
    ctx.translate(-40, -30);
    ctx.fillStyle = "white";
    ctx.fill(new Path2D(LOGO_WORD_PATH));
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

/**
 * 첫 화면 인트로. 지도에 쓰는 캠퍼스 모델을 그대로 쓰고, 빛의 파문이 지나간 곳만 땅에서 솟게 한다.
 * 마지막 시점은 캠퍼스 지도의 기본 시점과 같다.
 */
export async function createIntroScene(
  canvas: HTMLCanvasElement,
  options: IntroSceneOptions,
): Promise<IntroSceneHandle> {
  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: !options.bloom,
    powerPreference: "high-performance",
  });
  renderer.setPixelRatio(options.pixelRatio);

  const fail = (error: unknown): never => {
    renderer.forceContextLoss();
    renderer.dispose();
    throw error;
  };
  const [model, nightMaps] = await Promise.all([
    options.loadModel(renderer),
    options.loadNightTextures(renderer),
  ]).catch(fail);
  try {
    assertBakedTextures(model);
  } catch (error) {
    disposeObject3D(model);
    for (const texture of nightMaps.values()) texture.dispose();
    fail(error);
  }

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(50, 16 / 9, 1, 1600);
  scene.add(camera);

  const warm = readCssTokenColor("--logo-orange", "light");
  const cool = readCssTokenColor("--color-building-control-room", "light");
  const shared = {
    uOrigin: { value: ORIGIN },
    uRadius: { value: 0 },
    uDayRadius: { value: 0 },
    uDay: { value: 0 },
    uGlow: { value: 0 },
    uTime: { value: 0 },
    uImpact: { value: 0 },
    uBlock: { value: 0 },
    uWarm: { value: warm },
    uCool: { value: cool },
  };

  // --- 하늘과 바닥 ---
  const sky = new THREE.Mesh(
    new THREE.SphereGeometry(1, 32, 24),
    new THREE.ShaderMaterial({
      uniforms: shared,
      vertexShader: SKY_VERTEX,
      fragmentShader: SKY_FRAGMENT,
      side: THREE.BackSide,
      depthWrite: false,
      depthTest: false,
    }),
  );
  sky.frustumCulled = false;
  sky.renderOrder = -2;
  scene.add(sky);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(1600, 1600),
    new THREE.ShaderMaterial({
      uniforms: shared,
      vertexShader: FLOOR_VERTEX,
      fragmentShader: FLOOR_FRAGMENT,
      transparent: true,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    }),
  );
  floor.rotation.x = -Math.PI / 2;
  // 호수와 산책로보다 살짝 위에 그려 물 위에도 격자가 보인다.
  floor.position.y = 0.75;
  scene.add(floor);

  // --- 캠퍼스 ---
  /** 땅은 파문을 따라 굳고, 나무는 자라고, 건물은 바닥부터 층층이 지어진다. */
  type Growth = "GROUND" | "TREE" | "BUILDING";
  const patched = new Map<string, THREE.MeshBasicMaterial>();
  function growMaterial(source: THREE.MeshBasicMaterial, growth: Growth): THREE.MeshBasicMaterial {
    const key = `${source.uuid}:${growth}`;
    const known = patched.get(key);
    if (known) return known;
    const material = source.clone();
    patched.set(key, material);
    material.name = source.name;
    material.toneMapped = false;
    material.defines = { ...source.defines, [`GROW_${growth}`]: "" };
    // 짓는 동안에는 위가 열려 있어 안쪽 벽이 보인다.
    if (growth === "BUILDING") material.side = THREE.DoubleSide;
    const night = nightMaps.get(material.name);
    const day = material.map;
    if (night && day) {
      night.colorSpace = day.colorSpace;
      night.channel = day.channel;
      night.wrapS = day.wrapS;
      night.wrapT = day.wrapT;
      night.needsUpdate = true;
    }
    material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, shared, { uNightMap: { value: night ?? day } });
      shader.vertexShader = shader.vertexShader
        .replace(
          "#include <common>",
          `#include <common>
          uniform vec2 uOrigin;
          uniform float uTime;
          attribute vec3 aSeat;
          varying vec3 vWorld;
          varying vec4 vGrow;
          ${ARRIVAL}`,
        )
        .replace(
          "#include <project_vertex>",
          `vec4 world = modelMatrix * vec4(transformed, 1.0);
          float luck = fract(sin(dot(aSeat.xy, vec2(12.9898, 78.233))) * 43758.5453);
          // 이웃한 건물도 조금씩 어긋나게 시작하고, 높을수록 오래 걸린다.
          float age = uTime - arrivalTime(distance(aSeat.xy, uOrigin)) - luck * 0.8;
          vGrow = vec4(age, 1.1 + min(aSeat.z, 70.0) * 0.026, aSeat.z, luck);
          #ifdef GROW_TREE
            float k = clamp(age / 1.3, 0.0, 1.0) - 1.0;
            float size = max(0.0, 1.0 + 2.0 * k * k * k + 1.0 * k * k);
            world.xz = mix(aSeat.xy, world.xz, size);
            world.y *= size;
          #endif
          vWorld = world.xyz;
          vec4 mvPosition = viewMatrix * world;
          gl_Position = projectionMatrix * mvPosition;`,
        );
      shader.fragmentShader = shader.fragmentShader
        .replace(
          "#include <common>",
          `#include <common>
          uniform sampler2D uNightMap;
          uniform vec2 uOrigin;
          uniform float uTime;
          uniform float uDayRadius;
          uniform vec3 uWarm;
          uniform vec3 uCool;
          varying vec3 vWorld;
          varying vec4 vGrow;
          ${ARRIVAL}
          ${SKY_COLOR}`,
        )
        .replace(
          "#include <map_fragment>",
          `#include <map_fragment>
          // since: 이 점이 지어진 뒤 지난 시간(초)
          #if defined(GROW_GROUND)
            float since = uTime - arrivalTime(distance(vWorld.xz, uOrigin));
          #elif defined(GROW_TREE)
            float since = vGrow.x;
          #else
            float level = clamp(vWorld.y / max(vGrow.z, 0.1), 0.0, 1.0);
            // 바닥에 붙은 면은 넓은 판이라, 한꺼번에 나타나지 않게 땅처럼 파문을 따라 굳힌다.
            float since = vGrow.z < 0.05 || vWorld.y < 1.2
              ? uTime - arrivalTime(distance(vWorld.xz, uOrigin)) - 0.4
              : vGrow.x - vGrow.y * (1.0 - sqrt(1.0 - level * 0.999));
          #endif
          if (since < 0.0) discard;
          #ifdef GROW_BUILDING
            bool inside = !gl_FrontFacing;
            if (inside && vGrow.x > vGrow.y + 0.3) discard;
          #endif
          float dawn = uDayRadius - distance(vWorld.xz, vec2(0.0, -20.0));
          #ifdef USE_MAP
            vec3 nightColor = texture2D(uNightMap, vMapUv).rgb;
            // 막 지어진 곳은 빛으로만 그려졌다가 재질이 굳고, 마지막에 창마다 불이 켜진다.
            float solid = smoothstep(0.15, 1.5, since);
            float scan = 0.62 + 0.38 * step(0.5, fract(vWorld.y * 0.55));
            float shape = dot(diffuseColor.rgb, vec3(0.33));
            vec3 hologram = uCool * (0.10 + shape * 0.50) * scan;
            #ifdef GROW_BUILDING
              float lamp = max(nightColor.r, max(nightColor.g, nightColor.b));
              float lit = smoothstep(0.0, 1.1, vGrow.x - vGrow.y - 0.35 - vGrow.w * 0.9);
              nightColor *= mix(1.0, mix(0.16, 1.0, lit), smoothstep(0.22, 0.5, lamp));
            #endif
            nightColor = mix(hologram, nightColor * 1.12, solid);
            #ifdef GROW_BUILDING
              if (inside) nightColor = uCool * 0.07;
            #endif
            diffuseColor.rgb = mix(nightColor, diffuseColor.rgb, smoothstep(0.0, 60.0, dawn));
          #endif`,
        )
        .replace(
          "#include <opaque_fragment>",
          `vec3 toEye = vWorld - cameraPosition;
          float far = length(toEye);
          outgoingLight = mix(
            outgoingLight,
            skyColor(max(toEye.y / far, 0.0)),
            smoothstep(300.0, 640.0, far) * 0.92
          );
          // 지어지는 가장자리의 빛. 카메라 바로 앞에서 화면이 하얗게 타지 않게 가까운 곳은 약하게 비춘다.
          #ifdef GROW_GROUND
            vec3 spark = uWarm * exp(-since * 11.0) * 1.7 + uCool * exp(-since * 2.4) * 0.30;
          #else
            // 옥상처럼 넓은 면이 한 번에 드러날 때 번쩍이지 않을 만큼만 밝힌다.
            vec3 spark = mix(uCool, vec3(1.0), 0.25) * exp(-since * 9.0) * 0.55 + uCool * exp(-since * 2.6) * 0.20;
          #endif
          outgoingLight += spark * smoothstep(4.0, 60.0, far);
          outgoingLight += (vec3(1.0, 0.62, 0.30) * exp(-abs(dawn) / 9.0) * 1.1 + vec3(1.0, 0.8, 0.55) * exp(-max(dawn, 0.0) / 70.0) * step(0.0, dawn) * 0.22) * step(0.01, uDayRadius);
          #include <opaque_fragment>`,
        );
    };
    return material;
  }
  model.updateMatrixWorld(true);
  const zoneBox = new THREE.Box3();
  for (const root of model.children) {
    const growth: Growth = /Ground$|_Park$/.test(root.name)
      ? "GROUND"
      : root.name.includes("Trees")
        ? "TREE"
        : "BUILDING";
    /** 도시와 나무는 한 모델에 합쳐져 있어 한 채씩 나눠 짓는다. */
    const merged = /_City$|Trees$|Lamps$/.test(root.name);
    zoneBox.setFromObject(root);
    root.traverse((object) => {
      const mesh = object as THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>;
      if (!mesh.isMesh) return;
      if (merged) addSeats(mesh.geometry, mesh.matrixWorld);
      else addSharedSeat(mesh.geometry, zoneBox);
      mesh.material = growMaterial(mesh.material, growth);
      // 땅은 넓은 한 장이라 원래 크기로 판정해도 된다.
    });
  }
  scene.add(model);
  const motion: CampusMotion = createCampusMotion(model);
  motion.update(0);

  // --- 떨어지는 블록과 로고 블록 ---
  const blockGeometry = new RoundedBoxGeometry(1, 1, 1, 4, 0.07);
  function createBlock(color: THREE.Color) {
    const uniforms = {
      uColor: { value: color },
      uFlat: { value: 0 },
      uPower: { value: 1 },
      uAlpha: { value: 1 },
    };
    const mesh = new THREE.Mesh(
      blockGeometry,
      new THREE.ShaderMaterial({
        uniforms,
        vertexShader: BLOCK_VERTEX,
        fragmentShader: BLOCK_FRAGMENT,
        transparent: true,
      }),
    );
    mesh.visible = false;
    scene.add(mesh);
    return { mesh, uniforms };
  }
  const seed = createBlock(warm);
  const box = new THREE.Box3();
  const beamGeometry = new THREE.CylinderGeometry(1, 1, 1, 40, 1, true).translate(0, 0.5, 0);
  const labs = LOGO_BLOCKS.map((logo) => {
    const color = readCssTokenColor(logo.color, "light");
    const node = model.getObjectByName(logo.zone);
    if (node) box.setFromObject(node);
    const top = box.getCenter(new THREE.Vector3()).setY(box.max.y);
    const beam = new THREE.Mesh(
      beamGeometry,
      new THREE.ShaderMaterial({
        uniforms: { uColor: { value: color }, uPower: { value: 0 }, uTime: shared.uTime },
        vertexShader: BEAM_VERTEX,
        fragmentShader: BEAM_FRAGMENT,
        transparent: true,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        side: THREE.DoubleSide,
      }),
    );
    beam.position.set(top.x, 2, top.z);
    scene.add(beam);
    return { logo, top, beam, color, ...createBlock(color) };
  });

  // --- 빛 알갱이 ---
  const MOTES = options.bloom ? 2600 : 1200;
  const random = seededRandom(20261224);
  const motePositions = new Float32Array(MOTES * 3);
  const moteColors = new Float32Array(MOTES * 3);
  const moteSeeds = new Float32Array(MOTES);
  for (let i = 0; i < MOTES; i++) {
    const x = (random() - 0.5) * 300;
    const z = 130 - random() * 250;
    motePositions.set([x, random() * 8, z], i * 3);
    moteSeeds[i] = random();
    const near = labs.reduce((a, b) =>
      Math.hypot(a.top.x - x, a.top.z - z) < Math.hypot(b.top.x - x, b.top.z - z) ? a : b,
    );
    near.color.toArray(moteColors, i * 3);
  }
  const moteGeometry = new THREE.BufferGeometry();
  moteGeometry.setAttribute("position", new THREE.BufferAttribute(motePositions, 3));
  moteGeometry.setAttribute("aColor", new THREE.BufferAttribute(moteColors, 3));
  moteGeometry.setAttribute("aSeed", new THREE.BufferAttribute(moteSeeds, 1));
  const moteUniforms = { ...shared, uScale: { value: 900 }, uFade: { value: 1 } };
  const motes = new THREE.Points(
    moteGeometry,
    new THREE.ShaderMaterial({
      uniforms: moteUniforms,
      vertexShader: MOTES_VERTEX,
      fragmentShader: MOTES_FRAGMENT,
      transparent: true,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    }),
  );
  motes.frustumCulled = false;
  scene.add(motes);

  // --- 로고 글자: 카메라 바로 앞에 세워 둔다 ---
  const wordUniforms = {
    uMap: { value: wordTexture() },
    uWipe: { value: 0 },
    uAlpha: { value: 1 },
    uWarm: { value: warm },
  };
  const word = new THREE.Mesh(
    new THREE.PlaneGeometry(1, 1),
    new THREE.ShaderMaterial({
      uniforms: wordUniforms,
      vertexShader: `varying vec2 vUv;
        void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      fragmentShader: `varying vec2 vUv;
        uniform sampler2D uMap; uniform float uWipe; uniform float uAlpha; uniform vec3 uWarm;
        void main() {
          float a = texture2D(uMap, vUv).a;
          float edge = uWipe * 1.25 - vUv.x;
          float shown = smoothstep(0.0, 0.06, edge);
          vec3 color = mix(uWarm * 2.0, vec3(0.62), smoothstep(0.0, 0.25, edge));
          gl_FragColor = vec4(color, a * shown * uAlpha);
          #include <colorspace_fragment>
        }`,
      transparent: true,
      depthTest: false,
      depthWrite: false,
    }),
  );
  word.renderOrder = 5;
  camera.add(word);
  /** 로고가 놓이는 자리 뒤를 살짝 어둡게 눌러 글자가 떠 보이게 한다. */
  const shade = new THREE.Mesh(
    new THREE.PlaneGeometry(2, 2),
    new THREE.ShaderMaterial({
      uniforms: { uAmount: { value: 0 } },
      vertexShader: `varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`,
      fragmentShader: `varying vec2 vUv; uniform float uAmount;
        void main() {
          vec2 q = (vUv - 0.5) * vec2(1.0, 1.35);
          gl_FragColor = vec4(0.008, 0.014, 0.035, uAmount * (0.50 + 0.40 * exp(-dot(q, q) * 7.0)));
        }`,
      transparent: true,
      depthTest: false,
      depthWrite: false,
    }),
  );
  shade.frustumCulled = false;
  shade.renderOrder = 3;
  scene.add(shade);
  for (const { mesh } of labs) mesh.renderOrder = 4;

  // --- 후처리 ---
  const composer = options.bloom ? new EffectComposer(renderer) : null;
  const bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), 0.6, 0.55, 0.62);
  if (composer) {
    composer.renderTarget1.samples = 2;
    composer.renderTarget2.samples = 2;
    composer.addPass(new RenderPass(scene, camera));
    composer.addPass(bloom);
    composer.addPass(new OutputPass());
  }

  const LOGO_DISTANCE = 60;
  const local = new THREE.Vector3();
  const lookAt = new THREE.Vector3();
  const start = new THREE.Vector3();
  const spin = new THREE.Quaternion();
  const spinEuler = new THREE.Euler();

  function placeLogo(t: number): void {
    const halfHeight = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * LOGO_DISTANCE;
    const halfWidth = halfHeight * camera.aspect;
    /** 글자 높이 1em. 로고 전체 폭은 4.07em이다. */
    const em = Math.min(halfHeight * 0.52, (halfWidth * 1.6) / 4.07);
    const left = -2.035 * em;
    const unit = (1.05 * em) / 60;
    const leave = options.endsInDay ? 1 - smooth(span(t, INTRO.dawn + 0.12, INTRO.dawn + 0.85)) : 1;

    for (const [index, lab] of labs.entries()) {
      const { mesh, uniforms, logo, top, beam } = lab;
      const at = INTRO.ignite + (index * BEAT) / 2;
      const rise = span(t, at, at + 1.1);
      const pull = easeInOut(span(t, INTRO.assemble + index * 0.07, INTRO.assembled));
      const power =
        smooth(span(t, at, at + 0.3)) *
        (1 - smooth(span(t, INTRO.assemble + 0.5, INTRO.assembled - 0.1)));
      const beamMaterial = beam.material.uniforms;
      beamMaterial.uPower!.value = power * 1.7;
      beam.scale.set(7 * power + 0.01, 190 * easeOut(rise) + 0.01, 7 * power + 0.01);
      beam.visible = power > 0.001;

      mesh.visible = rise > 0 && leave > 0.001;
      if (!mesh.visible) continue;
      const hop = index === 0 ? span(t, INTRO.hop, INTRO.hop + 0.5) : 1;
      const hopped = index === 0 ? easeOutBack(hop) : 1;
      const x = THREE.MathUtils.lerp(logo.grid[0], logo.at[0], hopped) + 12 - 4;
      const y = THREE.MathUtils.lerp(logo.grid[1], logo.at[1], hopped) + 12 - 4;
      const arc = index === 0 ? Math.sin(hop * Math.PI) * 5 : 0;
      // 앞면이 로고 평면에 오게 반 칸 뒤로 물린다.
      local.set(left + x * unit, (30 - y + arc) * unit, -LOGO_DISTANCE - 12 * unit);
      camera.localToWorld(local);

      start.copy(top);
      start.y += 6 + easeOut(rise) * 17 + Math.sin(t * 2 + index) * 0.8;
      mesh.position.lerpVectors(start, local, pull);
      // 곧장 가지 않고 살짝 휘어 돌아 들어온다.
      mesh.position.x += Math.sin(pull * Math.PI) * (index % 2 ? 14 : -14);
      spinEuler.set(t * 1.7 + index, t * 2.1 + index * 2, 0);
      spin.setFromEuler(spinEuler);
      mesh.quaternion.slerpQuaternions(spin, camera.quaternion, easeInOut(span(pull, 0.25, 1)));
      const settle =
        1 + 0.12 * Math.sin(span(t, INTRO.assembled, INTRO.assembled + 0.35) * Math.PI);
      const size = THREE.MathUtils.lerp(9 * easeOutBack(rise), 24 * unit, pull) * settle;
      mesh.scale.setScalar(Math.max(size, 0.001));
      uniforms.uFlat.value = smooth(span(pull, 0.75, 1)) * 0.96;
      uniforms.uPower.value = 1.6;
      uniforms.uAlpha.value = leave;
    }

    word.visible = t > INTRO.word && leave > 0.001;
    word.scale.set(2.667 * em, em, 1);
    word.position.set(left + (1.05 + 0.35 + 1.3335) * em, 0, -LOGO_DISTANCE);
    wordUniforms.uWipe.value = easeOut(span(t, INTRO.word, INTRO.word + 0.75));
    wordUniforms.uAlpha.value = leave;
    shade.material.uniforms.uAmount!.value =
      smooth(span(t, INTRO.assemble + 0.5, INTRO.assembled)) * leave;
    shade.visible = shade.material.uniforms.uAmount!.value > 0.001;
  }

  const handle: IntroSceneHandle = {
    render(t) {
      const [px, py, pz, lx, ly, lz] = sampleTrack(CAMERA_TRACK, t) as [
        number,
        number,
        number,
        number,
        number,
        number,
      ];
      // 부딪히는 순간 화면이 짧게 흔들린다.
      const since = t - INTRO.impact;
      const shake = since > 0 ? Math.exp(-since * 5) * 0.5 : 0;
      camera.position.set(px + Math.sin(t * 71) * shake, py + Math.cos(t * 83) * shake, pz);
      const wide = smooth(span(t, 8.6, INTRO.assembled - 0.2));
      camera.fov = THREE.MathUtils.lerp(52, campusCameraFov(camera.aspect), wide);
      camera.updateProjectionMatrix();
      camera.lookAt(lookAt.set(lx, ly, lz));
      camera.updateMatrixWorld(true);

      const dawn = options.endsInDay ? span(t, INTRO.dawn, INTRO.end - 0.2) : 0;
      shared.uTime.value = t;
      shared.uRadius.value = revealRadius(t);
      shared.uImpact.value = Math.max(0, since);
      shared.uGlow.value = smooth(span(t, 2.4, 7));
      shared.uDayRadius.value = dawn > 0 ? 520 * dawn ** 1.6 + 0.02 : 0;
      shared.uDay.value = smooth(dawn);
      model.visible = shared.uRadius.value > 0;
      floor.visible = t < INTRO.revealEnd + 3.6;
      moteUniforms.uFade.value = 1 - smooth(span(t, INTRO.assemble + 0.5, INTRO.hop + 0.2));
      motes.visible = moteUniforms.uFade.value > 0.001;
      motion.update(t);

      // 떨어지는 주황 블록: 중력으로 빨라지고, 물에 닿으면 빛으로 흩어진다.
      const fall = span(t, 0.1, INTRO.impact);
      seed.mesh.visible = t > 0.1 && since < 0.3;
      seed.mesh.position.set(ORIGIN.x, 1 + 23 * (1 - fall ** 2.2), ORIGIN.y);
      seed.mesh.rotation.set(t * 2.3, t * 3.1, t * 1.2);
      seed.mesh.scale.setScalar(2.4 * (1 + Math.max(0, since) * 9));
      seed.uniforms.uPower.value = 1.8;
      seed.uniforms.uAlpha.value = since > 0 ? Math.max(0, 1 - since / 0.3) : 1;
      shared.uBlock.value = since < 0 ? fall ** 3 * 1.4 : Math.exp(-since * 4) * 6;

      placeLogo(t);

      bloom.strength =
        (0.55 +
          Math.exp(-Math.abs(since) * 5) * 0.6 -
          smooth(span(t, INTRO.assembled - 0.5, INTRO.hop + 0.2)) * 0.33) *
        (1 - shared.uDay.value);
      if (composer) composer.render();
      else renderer.render(scene, camera);
    },
    resize(width, height) {
      if (width <= 0 || height <= 0) return;
      camera.aspect = width / height;
      renderer.setSize(width, height, false);
      composer?.setSize(width, height);
      moteUniforms.uScale.value = height * renderer.getPixelRatio() * 1.15;
    },
    warmUp() {
      // 새 재질과 그림은 처음 그릴 때 그래픽카드로 올라가며 화면이 멈춘다. 볼 수 없을 때 미리 겪어 둔다.
      const pixel = new Uint8Array(4);
      const gl = renderer.getContext();
      for (const t of WARM_UP_TIMES) {
        handle.render(t);
        gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
      }
    },
    setPixelRatio(ratio) {
      renderer.setPixelRatio(ratio);
      composer?.setPixelRatio(ratio);
      moteUniforms.uScale.value = renderer.domElement.clientHeight * ratio * 1.15;
    },
    dispose() {
      disposeObject3D(scene);
      wordUniforms.uMap.value.dispose();
      for (const texture of nightMaps.values()) texture.dispose();
      bloom.dispose();
      composer?.dispose();
      renderer.forceContextLoss();
      renderer.dispose();
    },
  };
  return handle;
}
