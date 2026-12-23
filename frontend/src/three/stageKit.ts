import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

import { disposeObject3D } from "./dispose";
import { readCssTokenColor } from "./tokens";
import type { ActiveQualityTier } from "./types";

/** 실험 조작 화면의 작은 3D 무대. 조명·그림자·크기 맞추기·정리를 한곳에서 맡는다. */
export interface Stage {
  readonly renderer: THREE.WebGLRenderer;
  readonly scene: THREE.Scene;
  readonly camera: THREE.PerspectiveCamera;
  /** 처음부터 다 보여야 하는 범위. 화면 비율이 바뀌면 카메라가 스스로 물러난다. */
  frame(view: StageView): void;
  /** 화면 좌표에서 맞은 물체들 */
  pick(
    event: { clientX: number; clientY: number },
    targets: THREE.Object3D[],
  ): THREE.Object3D | null;
  dispose(): void;
}

export interface StageView {
  target: readonly [number, number, number];
  /** 대상에서 카메라로 향하는 방향 */
  direction: readonly [number, number, number];
  width: number;
  height: number;
}

export interface StageOptions {
  quality: ActiveQualityTier;
  onUpdate: (dt: number, now: number) => void;
  onLost: () => void;
}

const FOV = 28;
const MAX_DT = 0.05;

export function createStage(canvas: HTMLCanvasElement, options: StageOptions): Stage {
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
  const ratioLimit = options.quality === "high" ? 2 : options.quality === "medium" ? 1.5 : 1;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, ratioLimit));
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 0.92;
  renderer.shadowMap.enabled = options.quality !== "low";
  renderer.shadowMap.type = THREE.PCFShadowMap;

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  const environment = pmrem.fromScene(room, 0.04);
  scene.environment = environment.texture;
  scene.environmentIntensity = 0.38;
  disposeObject3D(room);
  pmrem.dispose();

  const key = new THREE.DirectionalLight(readCssTokenColor("--stage-sun", "light"), 2.7);
  key.position.set(-7, 14, 9);
  key.castShadow = true;
  const shadowSize = options.quality === "high" ? 2048 : 1024;
  key.shadow.mapSize.set(shadowSize, shadowSize);
  Object.assign(key.shadow.camera, {
    left: -19,
    right: 19,
    top: 14,
    bottom: -12,
    near: 1,
    far: 48,
  });
  key.shadow.radius = 6;
  key.shadow.normalBias = 0.03;
  scene.add(
    key,
    new THREE.HemisphereLight(
      readCssTokenColor("--stage-white", "light"),
      readCssTokenColor("--stage-bounce", "light"),
      0.5,
    ),
  );

  const camera = new THREE.PerspectiveCamera(FOV, 2, 0.5, 120);
  const goal = { target: new THREE.Vector3(), position: new THREE.Vector3() };
  const lookAt = new THREE.Vector3();
  let view: StageView = { target: [0, 0, 0], direction: [0, 0.4, 1], width: 10, height: 5 };
  let settled = false;

  function aim(): void {
    const tan = Math.tan(THREE.MathUtils.degToRad(FOV / 2));
    const distance = Math.max(view.height / 2 / tan, view.width / 2 / (tan * camera.aspect));
    goal.target.set(...view.target);
    goal.position
      .set(...view.direction)
      .normalize()
      .multiplyScalar(distance)
      .add(goal.target);
    if (!settled) {
      camera.position.copy(goal.position);
      lookAt.copy(goal.target);
    }
  }

  function resize(): void {
    const { clientWidth: width, clientHeight: height } = canvas;
    if (width <= 0 || height <= 0) return;
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    renderer.setSize(width, height, false);
    settled = false;
    aim();
    settled = true;
  }
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  resize();

  const handleLost = (event: Event) => {
    event.preventDefault();
    options.onLost();
  };
  canvas.addEventListener("webglcontextlost", handleLost);

  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  let rafId = 0;
  let last: number | null = null;
  let disposed = false;

  function tick(now: number): void {
    if (disposed) return;
    rafId = requestAnimationFrame(tick);
    const dt = last === null ? 0 : Math.min((now - last) / 1000, MAX_DT);
    last = now;
    const follow = 1 - Math.exp(-dt * 4);
    camera.position.lerp(goal.position, follow);
    lookAt.lerp(goal.target, follow);
    camera.lookAt(lookAt);
    options.onUpdate(dt, now / 1000);
    renderer.render(scene, camera);
  }
  rafId = requestAnimationFrame(tick);

  return {
    renderer,
    scene,
    camera,
    frame(next) {
      view = next;
      aim();
    },
    pick({ clientX, clientY }, targets) {
      const rect = canvas.getBoundingClientRect();
      pointer.set(
        ((clientX - rect.left) / rect.width) * 2 - 1,
        1 - ((clientY - rect.top) / rect.height) * 2,
      );
      raycaster.setFromCamera(pointer, camera);
      return raycaster.intersectObjects(targets, true)[0]?.object ?? null;
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      cancelAnimationFrame(rafId);
      observer.disconnect();
      canvas.removeEventListener("webglcontextlost", handleLost);
      disposeObject3D(scene);
      environment.dispose();
      renderer.forceContextLoss();
      renderer.dispose();
    },
  };
}

/** 프레임 속도와 상관없이 같은 빠르기로 다가간다. */
export const damp = (from: number, to: number, speed: number, dt: number) =>
  to + (from - to) * Math.exp(-speed * dt);

export interface BlockMaterialOptions {
  roughness?: number;
  metalness?: number;
  emissive?: number;
}

export function clay(
  color: THREE.ColorRepresentation,
  { roughness = 0.62, metalness = 0, emissive = 0 }: BlockMaterialOptions = {},
): THREE.MeshStandardMaterial {
  const material = new THREE.MeshStandardMaterial({ color, roughness, metalness });
  if (emissive > 0) {
    material.emissive.set(color);
    material.emissiveIntensity = emissive;
  }
  return material;
}

/** 장난감처럼 겉에 얇은 광택이 도는 재질. 캐릭터에 쓴다. */
export function toy(color: THREE.ColorRepresentation): THREE.MeshPhysicalMaterial {
  return new THREE.MeshPhysicalMaterial({
    color,
    roughness: 0.52,
    clearcoat: 0.5,
    clearcoatRoughness: 0.32,
  });
}

export function block(
  size: readonly [number, number, number],
  material: THREE.Material,
  radius = 0.1,
): THREE.Mesh<THREE.BufferGeometry, THREE.Material> {
  const limit = Math.min(...size) / 2 - 0.001;
  const mesh = new THREE.Mesh(
    new RoundedBoxGeometry(...size, 4, Math.min(radius, limit)),
    material,
  );
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/** 캐릭터의 기분. 기다릴수록 나빠진다. */
export type Mood = "happy" | "calm" | "bored" | "angry" | "asleep";

function drawFace(ctx: CanvasRenderingContext2D, mood: Mood): void {
  ctx.lineCap = "round";
  ctx.lineWidth = 13;
  const eye = (x: number) => {
    ctx.beginPath();
    if (mood === "asleep") ctx.arc(x, 88, 18, 0.15 * Math.PI, 0.85 * Math.PI);
    else if (mood === "happy") ctx.arc(x, 102, 20, 1.12 * Math.PI, 1.88 * Math.PI);
    else {
      ctx.ellipse(x, 94, 13, mood === "bored" ? 9 : 19, 0, 0, Math.PI * 2);
      ctx.fill();
      if (mood !== "bored") {
        // 눈에 맺힌 빛
        ctx.save();
        ctx.fillStyle = "white";
        ctx.beginPath();
        ctx.arc(x + 4, 86, 5, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
      if (mood === "angry") {
        const inward = x < 128 ? 1 : -1;
        ctx.beginPath();
        ctx.moveTo(x - 26 * inward, 52);
        ctx.lineTo(x + 20 * inward, 68);
      }
    }
    ctx.stroke();
  };
  eye(78);
  eye(178);
  ctx.beginPath();
  if (mood === "happy") {
    ctx.arc(128, 122, 34, 0.08 * Math.PI, 0.92 * Math.PI);
    ctx.closePath();
    ctx.fill();
  } else if (mood === "calm") ctx.arc(128, 124, 22, 0.15 * Math.PI, 0.85 * Math.PI);
  else if (mood === "bored" || mood === "asleep") {
    ctx.moveTo(108, 146);
    ctx.lineTo(148, 146);
  } else ctx.arc(128, 170, 26, 1.15 * Math.PI, 1.85 * Math.PI);
  ctx.stroke();
}

export interface LabelStyle {
  text: string;
  /** 알약 바탕색. 없으면 글자만 쓴다. */
  fill?: string;
  ink: string;
}

/** 글자표와 얼굴 그림을 한 번만 그려 돌려쓴다. 다 쓰면 한꺼번에 버린다. */
export class DecalLibrary {
  private readonly textures = new Map<string, THREE.CanvasTexture>();

  private make(
    key: string,
    width: number,
    height: number,
    draw: (ctx: CanvasRenderingContext2D) => void,
  ): THREE.CanvasTexture {
    let texture = this.textures.get(key);
    if (!texture) {
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext("2d");
      if (ctx) draw(ctx);
      texture = new THREE.CanvasTexture(canvas);
      texture.colorSpace = THREE.SRGBColorSpace;
      texture.anisotropy = 4;
      this.textures.set(key, texture);
    }
    return texture;
  }

  face(mood: Mood, ink: string): THREE.CanvasTexture {
    return this.make(`face:${mood}`, 256, 224, (ctx) => {
      ctx.fillStyle = ink;
      ctx.strokeStyle = ink;
      drawFace(ctx, mood);
    });
  }

  label({ text, fill, ink }: LabelStyle): THREE.CanvasTexture {
    return this.make(`label:${text}:${fill}:${ink}`, 384, 128, (ctx) => {
      ctx.font = `700 66px ${getComputedStyle(document.body).fontFamily || "sans-serif"}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      const width = Math.min(ctx.measureText(text).width + 64, 380);
      if (fill) {
        ctx.fillStyle = fill;
        ctx.beginPath();
        ctx.roundRect(192 - width / 2, 14, width, 100, 50);
        ctx.fill();
      }
      ctx.fillStyle = ink;
      ctx.fillText(text, 192, 68, 350);
    });
  }

  dispose(): void {
    for (const texture of this.textures.values()) texture.dispose();
    this.textures.clear();
  }
}

/** 늘 카메라를 보는 글자표. 다른 물체에 가려지지 않는다. */
export function labelSprite(scale: number): THREE.Sprite {
  const sprite = new THREE.Sprite(
    new THREE.SpriteMaterial({ transparent: true, depthTest: false, toneMapped: false }),
  );
  sprite.scale.set(scale * 3, scale, 1);
  sprite.renderOrder = 10;
  return sprite;
}

export function setMap(
  material: THREE.SpriteMaterial | THREE.MeshBasicMaterial,
  map: THREE.Texture,
): void {
  if (material.map === map) return;
  const first = material.map === null;
  material.map = map;
  if (first) material.needsUpdate = true;
}

/** 부드러운 빛 웅덩이. 후처리 없이 빛나는 느낌을 낸다. */
export function glowDisc(
  color: THREE.Color,
  radius: number,
): THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial> {
  const mesh = new THREE.Mesh(
    new THREE.PlaneGeometry(radius * 2, radius * 2),
    new THREE.ShaderMaterial({
      uniforms: { uColor: { value: color.clone() }, uPower: { value: 1 } },
      vertexShader: `varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      fragmentShader: `varying vec2 vUv; uniform vec3 uColor; uniform float uPower;
        void main() {
          float d = length(vUv - 0.5) * 2.0;
          float a = pow(max(1.0 - d, 0.0), 2.0) * uPower;
          gl_FragColor = vec4(uColor, a);
          #include <colorspace_fragment>
        }`,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    }),
  );
  return mesh;
}

/** 톡톡 튀는 네모 조각들. 정해진 개수를 돌려쓴다. */
export class Sparks {
  readonly mesh: THREE.InstancedMesh;
  private readonly items: {
    position: THREE.Vector3;
    velocity: THREE.Vector3;
    life: number;
    span: number;
    size: number;
    spin: number;
  }[];
  private next = 0;
  private readonly dummy = new THREE.Object3D();

  constructor(count: number) {
    const material = new THREE.MeshBasicMaterial({ toneMapped: false });
    this.mesh = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), material, count);
    this.mesh.frustumCulled = false;
    this.items = Array.from({ length: count }, () => ({
      position: new THREE.Vector3(),
      velocity: new THREE.Vector3(),
      life: 0,
      span: 1,
      size: 0,
      spin: 0,
    }));
    const white = readCssTokenColor("--stage-white", "light");
    for (let i = 0; i < count; i++) this.mesh.setColorAt(i, white);
    this.update(0);
  }

  emit(
    at: THREE.Vector3,
    color: THREE.Color,
    { count = 1, speed = 2, up = 2, size = 0.09, spread = 0.4, span = 0.8 } = {},
  ): void {
    for (let i = 0; i < count; i++) {
      const index = this.next;
      this.next = (this.next + 1) % this.items.length;
      const item = this.items[index]!;
      const angle = Math.random() * Math.PI * 2;
      item.position
        .copy(at)
        .add(new THREE.Vector3(Math.cos(angle) * spread, 0, Math.sin(angle) * spread));
      const push = speed * (0.4 + Math.random() * 0.6);
      item.velocity.set(Math.cos(angle) * push, up * (0.5 + Math.random()), Math.sin(angle) * push);
      item.span = span * (0.6 + Math.random() * 0.6);
      item.life = item.span;
      item.size = size * (0.6 + Math.random() * 0.8);
      item.spin = Math.random() * 6;
      this.mesh.setColorAt(index, color);
    }
    if (this.mesh.instanceColor) this.mesh.instanceColor.needsUpdate = true;
  }

  update(dt: number): void {
    this.items.forEach((item, index) => {
      if (item.life > 0) {
        item.life -= dt;
        item.velocity.y -= 7 * dt;
        item.position.addScaledVector(item.velocity, dt);
      }
      const k = Math.max(0, item.life / item.span);
      this.dummy.position.copy(item.position);
      this.dummy.rotation.set(item.spin + k * 5, item.spin + k * 3, 0);
      this.dummy.scale.setScalar(item.size * k);
      this.dummy.updateMatrix();
      this.mesh.setMatrixAt(index, this.dummy.matrix);
    });
    this.mesh.instanceMatrix.needsUpdate = true;
  }
}
