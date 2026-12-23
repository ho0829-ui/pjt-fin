<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { PROCESS_COLOR_TOKENS } from "@/simulators/cpu_scheduler/ui/cpuHelpers";
import { detectDeviceQuality } from "@/three/quality";
import { readSavedViewMode } from "@/views/S12-lab/labHelpers";

import type { GraphStageHandle } from "./createGraphStage";
import {
  type Finder,
  foundIndex,
  GRAPH_MAPS,
  neighborsOf,
  pathLength,
  pathTo,
  runBfs,
  runSearch,
  runWalk,
  type SearchStep,
} from "./engine";

/**
 * 그래프 탐색 실험. 탐험 로봇이 A에서 보물이 있는 F까지 간다.
 * 줄(큐)로 다음 방을 정하는 BFS와 탑(스택)으로 정하는 DFS를 같은 지도에서 견준다.
 */
const props = defineProps<{
  /** 다른 단계에 다녀왔을 때 하던 곳에서 잇는다. 화면을 여는 동안만 기억하고 저장하지 않는다. */
  initialState?: GraphLabState | null;
}>();
const emit = defineEmits<{ activity: [] }>();

type Player = "ME" | Finder;
const PLAYERS: readonly { key: Player; label: string; rule: string }[] = [
  { key: "ME", label: "내가 고르기", rule: "이어진 방을 눌러 F에 있는 보물을 찾아봐요" },
  { key: "BFS", label: "BFS", rule: "줄 맨 앞부터 가고, 새로 본 방은 맨 뒤에 서요" },
  { key: "DFS", label: "DFS", rule: "갈 수 있는 데까지 가고, 막히면 되돌아와요" },
];
const STEP_MS = 1500;

interface GraphRecord {
  player: Player;
  /** 보물까지 찾은 길 */
  path: string[];
  /** 찾을 때까지 방문한 방 수 */
  rooms: number;
}
export interface GraphLabState {
  player: Player;
  mapKey: string;
  /** 지금 보고 있는 걸음(BFS·DFS) */
  index: number;
  /** 직접 누른 방들 */
  picks: string[];
  records: GraphRecord[];
}

const player = ref<Player>(props.initialState?.player ?? "ME");
const mapKey = ref(props.initialState?.mapKey ?? GRAPH_MAPS[0]!.key);
const index = ref(props.initialState?.index ?? 0);
const picks = ref<string[]>(props.initialState?.picks ?? []);
/** 보물을 찾은 결과. 같은 방법으로 다시 찾으면 새 결과로 바꾼다. */
const records = ref<GraphRecord[]>(props.initialState?.records ?? []);
const playing = ref(false);

const map = computed(() => GRAPH_MAPS.find(({ key }) => key === mapKey.value) ?? GRAPH_MAPS[0]!);
const neighbors = computed(() => neighborsOf(map.value));
const steps = computed<SearchStep[]>(() =>
  player.value === "ME" ? runWalk(map.value, picks.value) : runSearch(map.value, player.value),
);
/** 직접 찾을 때는 누른 만큼이 곧 지금 걸음이다. */
const at = computed(() => (player.value === "ME" ? steps.value.length - 1 : index.value));
const step = computed(() => steps.value[at.value]!);
const finished = computed(() => step.value.order.length === map.value.rooms.length);
const foundAt = computed(() => foundIndex(map.value, steps.value));
const found = computed(() => foundAt.value >= 0 && at.value >= foundAt.value);
const path = computed(() => (found.value ? pathTo(step.value.parent, map.value.goal) : []));
const pickable = computed(() => (player.value === "ME" ? step.value.waiting : []));

/** BFS에서만 보여 주는, A에서 떨어진 칸 수 */
const distance = computed<Record<string, number>>(() => {
  if (player.value !== "BFS") return {};
  const { parent } = step.value;
  return Object.fromEntries(
    Object.keys(parent).map((room) => [room, pathLength(pathTo(parent, room))]),
  );
});
const shortest = computed(() =>
  pathLength(pathTo(runBfs(map.value).at(-1)!.parent, map.value.goal)),
);
const capacity = computed(() =>
  player.value === "ME"
    ? Math.min(5, map.value.rooms.length - 1)
    : Math.max(...steps.value.map(({ waiting }) => waiting.length)),
);

const foundText = computed(() => {
  const count = pathLength(path.value);
  if (player.value !== "ME") return `찾았어요! ${player.value}가 찾은 길은 ${count}칸이에요`;
  return count === shortest.value
    ? `찾았어요! 내가 찾은 길은 ${count}칸, 가장 짧은 길이에요`
    : `찾았어요! 내가 찾은 길은 ${count}칸이에요. ${shortest.value}칸짜리 길도 있어요`;
});
const message = computed(() => {
  const { kind, at: room, from, added, order } = step.value;
  if (found.value && at.value === foundAt.value) return foundText.value;
  if (finished.value) return `${order.length}곳을 모두 방문했어요`;
  if (player.value === "ME") {
    if (kind === "ready") return PLAYERS[0]!.rule;
    const next = neighbors.value[room]!.filter((name) => !order.includes(name));
    return next.length > 0
      ? `${room}에 왔어요. 바로 옆 ${next.join(", ")}로 갈 수 있어요`
      : `${room} 옆에는 새로 갈 방이 없어요. 다른 방을 골라요`;
  }
  if (kind === "ready") return PLAYERS.find(({ key }) => key === player.value)!.rule;
  if (kind === "back") return `${from}에서 막혔어요. 탑 맨 위를 내리고 ${room}로 돌아가요`;
  if (player.value === "DFS") return `${room}로 들어가고, 탑 맨 위에 ${room}를 쌓아요`;
  if (added.length > 0) {
    return `줄 맨 앞 ${room}로 가요. 새로 본 ${added.join(", ")}에 표시하고 맨 뒤에 세워요`;
  }
  const marked = neighbors.value[room]!.filter((name) => name !== step.value.parent[room]);
  return marked.length > 0
    ? `줄 맨 앞 ${room}로 가요. 이웃 ${marked.join(", ")}는 이미 표시해서 다시 세우지 않아요`
    : `줄 맨 앞 ${room}로 가요. 새로 본 방은 없어요`;
});

const recordOf = (key: Player) => records.value.find((record) => record.player === key);
const lengthOf = (record: GraphRecord) => pathLength(record.path);
const longest = computed(() => Math.max(1, ...records.value.map(lengthOf)));
const verdict = computed(() => {
  const [bfs, dfs] = [recordOf("BFS"), recordOf("DFS")];
  if (!bfs || !dfs) return null;
  return lengthOf(bfs) === lengthOf(dfs) ? "same" : "different";
});

let timer: ReturnType<typeof setTimeout> | undefined;

function schedule(delay = STEP_MS): void {
  clearTimeout(timer);
  if (playing.value) timer = setTimeout(advance, delay);
}

/** 보물을 막 찾았으면 견주기에 적는다. */
function record(): void {
  if (at.value !== foundAt.value) return;
  const result = { player: player.value, path: path.value, rooms: step.value.order.length };
  records.value = PLAYERS.flatMap(({ key }) => {
    const kept = key === result.player ? result : recordOf(key);
    return kept ? [kept] : [];
  });
}

function advance(): void {
  if (finished.value) return;
  index.value += 1;
  emit("activity");
  record();
  // 보물을 찾으면 멈춰서 길을 보여 준다. 나머지는 '끝까지'로 이어 본다.
  if (finished.value || at.value === foundAt.value) playing.value = false;
  schedule();
}

function pause(): void {
  playing.value = false;
  clearTimeout(timer);
}

function reset(): void {
  pause();
  index.value = 0;
  picks.value = [];
}

function toggle(): void {
  if (playing.value) {
    pause();
    return;
  }
  if (finished.value) index.value = 0;
  playing.value = true;
  emit("activity");
  schedule(index.value === 0 ? 700 : 250);
}

function stepOnce(): void {
  pause();
  advance();
}

function pick(room: string): void {
  if (!pickable.value.includes(room)) return;
  picks.value = [...picks.value, room];
  emit("activity");
  record();
}

function choosePlayer(next: Player): void {
  reset();
  player.value = next;
  if (next === "ME") emit("activity");
  else toggle();
}

function chooseMap(key: string): void {
  if (key === mapKey.value) return;
  reset();
  records.value = [];
  mapKey.value = key;
  emit("activity");
}

/** 돌아왔을 때는 멈춘 채로 보여 주고, ▶ 시작을 누르면 이어서 간다. */
function getLabState(): GraphLabState {
  return {
    player: player.value,
    mapKey: mapKey.value,
    index: index.value,
    picks: picks.value,
    records: records.value,
  };
}

defineExpose({ getLabState });

// --- 3D 무대. 못 열면 아래 지도 버튼만으로 같은 실험을 한다. ---
const canvasRef = ref<HTMLCanvasElement | null>(null);
const stageOn = ref(false);
let stage: GraphStageHandle | null = null;
let unmounted = false;

function push(): void {
  stage?.update({
    map: map.value,
    mode: player.value === "BFS" ? "line" : player.value === "DFS" ? "stack" : "pick",
    step: step.value,
    seq: at.value,
    distance: distance.value,
    path: path.value,
    pickable: pickable.value,
    capacity: capacity.value,
    colorTokens: PROCESS_COLOR_TOKENS,
  });
}

function dropStage(): void {
  stage?.dispose();
  stage = null;
  stageOn.value = false;
}

onMounted(async () => {
  if (
    typeof ResizeObserver === "undefined" ||
    typeof window.matchMedia !== "function" ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
    !window.matchMedia("(min-width: 768px)").matches
  ) {
    return;
  }
  try {
    const { quality } = await detectDeviceQuality({
      isMobile: false,
      userPref: readSavedViewMode(),
    });
    if (unmounted || quality === "2d") return;
    const { createGraphStage } = await import("./createGraphStage");
    const canvas = canvasRef.value;
    if (unmounted || !canvas) return;
    stage = createGraphStage(canvas, { quality, onLost: dropStage, onPick: pick });
    stageOn.value = true;
    push();
  } catch {
    dropStage();
  }
});

watch([step, player, mapKey], push);

onBeforeUnmount(() => {
  unmounted = true;
  clearTimeout(timer);
  dropStage();
});

// --- 평면 지도 ---
const colorOf = (room: string) => {
  const order = map.value.rooms.findIndex(({ name }) => name === room);
  return `var(${PROCESS_COLOR_TOKENS[order % PROCESS_COLOR_TOKENS.length]})`;
};
/** 방의 자리를 지도 상자 안의 비율로 바꾼다. */
const spots = computed(() => {
  const { rooms } = map.value;
  const place = (values: number[], value: number, from: number, to: number) => {
    const [low, high] = [Math.min(...values), Math.max(...values)];
    return from + ((value - low) / (high - low)) * (to - from);
  };
  const [xs, zs] = [rooms.map(({ x }) => x), rooms.map(({ z }) => z)];
  return Object.fromEntries(
    rooms.map(({ name, x, z }) => [name, { x: place(xs, x, 11, 89), y: place(zs, z, 13, 87) }]),
  );
});
const lines = computed(() =>
  map.value.edges.map(([a, b]) => {
    const [i, j] = [path.value.indexOf(a), path.value.indexOf(b)];
    const { parent } = step.value;
    return {
      key: a + b,
      from: spots.value[a]!,
      to: spots.value[b]!,
      found: i >= 0 && j >= 0 && Math.abs(i - j) === 1,
      walked: parent[a] === b || parent[b] === a,
    };
  }),
);
function roomLabel(room: string): string {
  const parts = [`${room} 방`];
  if (step.value.at === room) parts.push("로봇이 있음");
  if (step.value.order.includes(room)) parts.push("방문함");
  if (distance.value[room] !== undefined) parts.push(`A에서 ${distance.value[room]}칸`);
  if (room === map.value.goal) parts.push(found.value ? "보물을 찾음" : "보물이 있음");
  if (pickable.value.includes(room)) parts.push("여기로 가기");
  return parts.join(", ");
}
const boardTitle = computed(() =>
  player.value === "BFS"
    ? "줄 = 큐(Queue)"
    : player.value === "DFS"
      ? "탑 = 스택(Stack)"
      : "갈 수 있는 방",
);
</script>

<template>
  <div class="sim graph" data-testid="graph-lab">
    <div class="sim-main">
      <div class="graph__top">
        <div class="graph__players" role="group" aria-label="누가 찾을까요">
          <button
            v-for="option in PLAYERS"
            :key="option.key"
            type="button"
            class="graph__player"
            :class="{ 'graph__player--on': player === option.key }"
            :aria-pressed="player === option.key"
            :data-testid="`graph-player-${option.key}`"
            @click="choosePlayer(option.key)"
          >
            {{ option.label }}
          </button>
        </div>
        <div class="d-flex gap-2">
          <template v-if="player !== 'ME'">
            <button type="button" class="btn graph__play" data-testid="graph-play" @click="toggle">
              {{ playing ? "일시정지" : finished ? "다시 하기" : found ? "▶ 끝까지" : "▶ 시작" }}
            </button>
            <button
              type="button"
              class="btn btn-outline-light"
              :disabled="finished"
              data-testid="graph-step"
              @click="stepOnce"
            >
              한 걸음
            </button>
          </template>
          <button
            type="button"
            class="btn btn-outline-light"
            data-testid="graph-reset"
            @click="reset"
          >
            초기화
          </button>
        </div>
      </div>

      <p
        class="graph__message"
        :class="{ 'graph__message--found': found && at === foundAt }"
        aria-live="polite"
        data-testid="graph-message"
      >
        {{ message }}
        <span v-if="found && at === foundAt" class="graph__route">{{ path.join("-") }}</span>
      </p>

      <div class="graph__stage sim-scene" :class="{ 'graph__stage--flat': !stageOn }">
        <canvas ref="canvasRef" class="graph__canvas" aria-hidden="true" />
        <div class="graph__map" role="group" aria-label="연구실 지도">
          <svg
            v-if="!stageOn"
            class="graph__lines"
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <line
              v-for="line in lines"
              :key="line.key"
              :x1="line.from.x"
              :y1="line.from.y"
              :x2="line.to.x"
              :y2="line.to.y"
              class="graph__line"
              :class="{ 'graph__line--walked': line.walked, 'graph__line--found': line.found }"
            />
          </svg>
          <button
            v-for="room in map.rooms"
            :key="room.name"
            type="button"
            class="graph__room"
            :class="{
              'graph__room--seen': room.name in step.parent,
              'graph__room--visited': step.order.includes(room.name),
              'graph__room--found': path.includes(room.name),
              'graph__room--here': step.at === room.name,
              'graph__room--open': pickable.includes(room.name),
            }"
            :style="{
              '--x': `${spots[room.name]!.x}%`,
              '--y': `${spots[room.name]!.y}%`,
              '--fade': `${100 - Math.min(distance[room.name] ?? 0, 3) * 24}%`,
            }"
            :disabled="!pickable.includes(room.name)"
            :aria-label="roomLabel(room.name)"
            :data-testid="`graph-room-${room.name}`"
            @click="pick(room.name)"
          >
            <strong>{{ room.name }}</strong>
            <small v-if="room.name === map.goal || room.name in distance">
              {{ room.name === map.goal ? "보물" : "" }}
              {{ room.name in distance ? `${distance[room.name]}칸` : "" }}
            </small>
          </button>
        </div>
        <div class="graph__board" data-testid="graph-board">
          <strong>{{ boardTitle }}</strong>
          <span v-if="step.waiting.length === 0" class="graph__empty">비어 있어요</span>
          <span v-else class="graph__row">
            <small v-if="player !== 'ME'">{{ player === "BFS" ? "앞" : "맨 아래" }}</small>
            <ol class="graph__waiting">
              <li v-for="room in step.waiting" :key="room" :style="{ '--room': colorOf(room) }">
                {{ room }}
              </li>
            </ol>
            <small v-if="player !== 'ME'">{{ player === "BFS" ? "뒤" : "맨 위" }}</small>
          </span>
        </div>
      </div>
    </div>

    <div class="sim-side">
      <section>
        <h3 class="graph__title">지도</h3>
        <div class="graph__options">
          <button
            v-for="option in GRAPH_MAPS"
            :key="option.key"
            type="button"
            class="graph__option"
            :class="{ 'graph__option--on': mapKey === option.key }"
            :aria-pressed="mapKey === option.key"
            :data-testid="`graph-map-${option.key}`"
            @click="chooseMap(option.key)"
          >
            {{ option.label }}
          </button>
        </div>
      </section>

      <section>
        <h3 class="graph__title">방문 순서</h3>
        <ol class="graph__order" data-testid="graph-order">
          <li
            v-for="(_, i) in map.rooms"
            :key="i"
            :class="{ 'graph__order--on': step.order[i] }"
            :style="{ '--room': step.order[i] ? colorOf(step.order[i]!) : undefined }"
          >
            {{ step.order[i] ?? "" }}
          </li>
        </ol>
      </section>

      <section>
        <h3 class="graph__title">보물까지 찾은 길</h3>
        <p v-if="records.length === 0" class="text-ink-muted mb-0">
          보물을 찾으면 여기서 견줄 수 있어요.
        </p>
        <TransitionGroup v-else name="record" tag="ul" class="records" data-testid="graph-records">
          <li
            v-for="item in records"
            :key="item.player"
            class="record"
            :data-testid="`graph-record-${item.player}`"
          >
            <span class="record__name">{{ item.player === "ME" ? "나" : item.player }}</span>
            <span class="record__body">
              <span class="record__track">
                <span
                  class="record__bar"
                  :class="{ 'record__bar--mine': item.player === 'ME' }"
                  :style="{ width: `${(lengthOf(item) / longest) * 100}%` }"
                />
              </span>
              <small>{{ item.path.join("-") }} · 방 {{ item.rooms }}곳 방문</small>
            </span>
            <strong>{{ lengthOf(item) }}칸</strong>
          </li>
        </TransitionGroup>
        <p v-if="verdict" class="graph__verdict" role="status" data-testid="graph-verdict">
          <template v-if="verdict === 'different'">
            같은 지도인데 길이가 달라요. 간선 길이가 같을 때 최단 경로를 보장하는 것은
            <strong>BFS</strong>예요.
          </template>
          <template v-else>
            나무는 길이 하나뿐이라 찾은 길이 같아요. 대신 <strong>방문한 방 수</strong>가 달라요.
          </template>
        </p>
      </section>

      <section>
        <h3 class="graph__title">이웃 목록 (인접 리스트)</h3>
        <ul class="graph__neighbors" data-testid="graph-neighbors">
          <li
            v-for="(names, room) in neighbors"
            :key="room"
            :class="{ 'graph__neighbors--here': step.at === room }"
          >
            <strong>{{ room }}</strong>
            <span
              v-for="name in names"
              :key="name"
              :class="{ 'graph__neighbor--seen': name in step.parent }"
              >{{ name }}</span
            >
          </li>
        </ul>
      </section>

      <slot />
    </div>
  </div>
</template>

<style scoped>
.graph {
  --graph-accent: var(--exp-accent, var(--color-building-ds));
}

.graph__top {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
  justify-content: space-between;
}

.graph__players {
  display: inline-flex;
  gap: 0.25rem;
  padding: 0.25rem;
  background-color: var(--color-device);
  border-radius: 1.125rem;
}

.graph__player {
  min-height: 2.5rem;
  padding: 0 1rem;
  font-weight: 600;
  color: var(--color-ink-muted);
  background: none;
  border: 0;
  border-radius: 0.875rem;
}

.graph__player--on,
.graph__play {
  font-weight: 700;
  color: var(--color-on-accent);
  background-color: var(--graph-accent);
}

.graph__message {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem 0.75rem;
  align-items: center;
  align-self: center;
  justify-content: center;
  min-height: 2.875rem;
  padding: 0.5rem 1.25rem;
  margin: 0;
  font-weight: 700;
  color: var(--color-ink-strong);
  word-break: keep-all;
  background-color: var(--color-card);
  border-radius: 1.5rem;
}

.graph__message--found {
  font-size: 1.125rem;
  color: var(--color-on-accent);
  background-color: var(--color-building-hall);
}

.graph__route {
  font-family: var(--font-mono);
}

.graph__stage {
  position: relative;
  min-height: 22rem;
  overflow: hidden;
  border-radius: 1.5rem;
}

.graph__stage--flat {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  min-height: 0;
}

.graph__canvas {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
}

.graph__stage--flat .graph__canvas {
  display: none;
}

/* 3D 무대에서는 방을 직접 누르므로 방 버튼은 키보드로 갔을 때만 드러난다. */
.graph__map {
  position: absolute;
  bottom: 0.75rem;
  left: 50%;
  display: flex;
  gap: 0.5rem;
  opacity: 0;
  transform: translateX(-50%);
  pointer-events: none;
}

.graph__map:focus-within {
  opacity: 1;
  pointer-events: auto;
}

.graph__stage--flat .graph__map {
  position: relative;
  bottom: auto;
  left: auto;
  display: block;
  flex: 1 0 20rem;
  opacity: 1;
  transform: none;
  pointer-events: auto;
}

.graph__lines {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}

.graph__line {
  stroke: var(--color-line);
  stroke-width: 6px;
  vector-effect: non-scaling-stroke;
}

.graph__line--walked {
  stroke: var(--graph-accent);
}

.graph__line--found {
  stroke: var(--color-building-hall);
  stroke-width: 10px;
}

.graph__room {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  width: 3.5rem;
  height: 3.5rem;
  padding: 0;
  line-height: 1.1;
  color: var(--color-ink-strong);
  background-color: var(--color-card);
  border: 3px solid var(--color-line);
  border-radius: 50%;
}

.graph__stage--flat .graph__room {
  position: absolute;
  top: var(--y);
  left: var(--x);
  transform: translate(-50%, -50%);
}

.graph__room small {
  font-size: 0.75rem;
  white-space: nowrap;
}

.graph__room strong {
  font-size: 1.125rem;
}

.graph__room--seen {
  border-color: var(--graph-accent);
}

.graph__room--visited {
  color: var(--color-on-accent);
  background-color: color-mix(in srgb, var(--graph-accent) var(--fade), var(--stage-white));
}

.graph__room--found {
  background-color: var(--color-building-hall);
  border-color: var(--color-building-hall);
}

.graph__room--open {
  border-color: var(--color-building-hall);
  border-style: dashed;
}

.graph__room--here {
  outline: 4px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.graph__board {
  position: absolute;
  bottom: 0;
  left: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 0.75rem;
  align-items: center;
  justify-content: center;
  opacity: 0;
  pointer-events: none;
}

.graph__stage--flat .graph__board {
  position: static;
  min-height: 3.5rem;
  padding: 0.5rem 1rem;
  background-color: var(--color-card);
  border-radius: 1rem;
  opacity: 1;
}

.graph__row {
  display: inline-flex;
  gap: 0.5rem;
  align-items: center;
}

.graph__empty,
.graph__board small {
  color: var(--color-ink-muted);
}

.graph__waiting,
.graph__order,
.graph__neighbors {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
  padding: 0;
  margin: 0;
  list-style: none;
}

.graph__waiting li,
.graph__order li {
  display: grid;
  place-items: center;
  width: 2.25rem;
  height: 2.25rem;
  font-weight: 800;
  color: var(--color-on-accent);
  background-color: var(--room);
  border-radius: 0.7rem;
}

.graph__order li {
  flex: 1 1 0;
  width: auto;
  max-width: 2.75rem;
  background-color: var(--color-line);
  transition: background-color 0.3s ease;
}

.graph__order li.graph__order--on {
  background-color: var(--room);
}

.graph__title {
  margin-bottom: 0.625rem;
  font-size: 1rem;
  font-weight: 700;
}

.graph__options {
  display: grid;
  grid-auto-columns: minmax(0, 1fr);
  grid-auto-flow: column;
  gap: 0.5rem;
}

.graph__option {
  min-height: 3.25rem;
  padding: 0.5rem 0.25rem;
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--color-ink-strong);
  word-break: keep-all;
  background-color: var(--color-device);
  border: 2px solid transparent;
  border-radius: 1rem;
}

.graph__option--on {
  background-color: color-mix(in srgb, var(--graph-accent) 16%, var(--color-card));
  border-color: var(--graph-accent);
}

.graph__neighbors {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.25rem 0.75rem;
}

.graph__neighbors li {
  display: flex;
  gap: 0.25rem;
  align-items: center;
  padding: 0.25rem 0.5rem;
  border-radius: 0.625rem;
}

.graph__neighbors li > strong {
  width: 1.5rem;
}

.graph__neighbors li > span {
  width: 1.625rem;
  font-weight: 600;
  line-height: 1.625rem;
  color: var(--color-ink-strong);
  text-align: center;
  background-color: var(--color-line);
  border-radius: 0.5rem;
}

.graph__neighbors li > .graph__neighbor--seen {
  color: var(--color-on-accent);
  background-color: color-mix(in srgb, var(--graph-accent) 70%, var(--stage-white));
}

.graph__neighbors li.graph__neighbors--here {
  background-color: color-mix(in srgb, var(--graph-accent) 20%, var(--color-card));
}

.records {
  display: flex;
  flex-direction: column;
  gap: 0.625rem;
  padding: 0;
  margin: 0;
  list-style: none;
}

.record {
  display: grid;
  grid-template-columns: 2.5rem minmax(0, 1fr) 2.25rem;
  gap: 0.5rem;
  align-items: center;
  font-weight: 700;
}

.record > strong {
  text-align: right;
}

.record__body {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.record__body small {
  font-weight: 500;
  color: var(--color-ink-muted);
}

.record__track {
  height: 0.75rem;
  overflow: hidden;
  background-color: var(--color-line);
  border-radius: 999px;
}

.record__bar {
  display: block;
  height: 100%;
  background-color: var(--color-building-hall);
  border-radius: inherit;
}

.record__bar--mine {
  background-color: var(--graph-accent);
}

.record-enter-active {
  transition:
    transform 0.4s cubic-bezier(0.2, 1.5, 0.4, 1),
    opacity 0.3s ease;
}

.record-enter-from {
  opacity: 0;
  transform: translateX(1.5rem);
}

.graph__verdict {
  padding: 0.75rem 1rem;
  margin: 0.75rem 0 0;
  color: var(--color-on-accent);
  word-break: keep-all;
  background-color: var(--color-building-hall);
  border-radius: 1rem;
}
</style>
