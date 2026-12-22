<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { SIMULATORS, type SimulatorConfigInput } from "@/simulators";
import NumberInput from "@/simulators/shared/NumberInput.vue";
import PlaybackControls from "@/simulators/shared/PlaybackControls.vue";
import { useFramePlayback } from "@/simulators/shared/useFramePlayback";

import type { HashKey, HashTableConfig, HashTableResult } from "../engine";
import type { HashTableState } from "../state";
import {
  addKey,
  avgProbeAt,
  COLLISION_LABELS,
  describeFrame,
  friendlyConfigError,
  HASH_LABELS,
  hashFormula,
  isSameWall,
  MAX_KEYS,
  probedCells,
  randomKeys,
} from "./hashTableHelpers";

const props = withDefaults(
  defineProps<{
    initialConfig?: SimulatorConfigInput<"hash_table">;
    initialTick?: number;
    predictionSummary?: string | null;
  }>(),
  { initialConfig: undefined, initialTick: 0, predictionSummary: null },
);

const emit = defineEmits<{
  activity: [payload: { tick: number; isFinished: boolean }];
  metricsChange: [metrics: { collisions: number; avg_probe: number; rehashes: number } | null];
}>();

/** 한 칸에 보여 주는 키의 최대 수. 넘으면 먼저 들어온 키를 "외 n개"로 줄인다 */
const MAX_STACK = 8;

const HASH_OPTIONS = Object.entries(HASH_LABELS) as [HashTableConfig["hash"], string][];
const COLLISION_OPTIONS = Object.entries(COLLISION_LABELS) as [
  HashTableConfig["collision"],
  string,
][];

const config = ref<HashTableConfig>(SIMULATORS.hash_table.withDefaults(props.initialConfig ?? {}));
const keyInput = ref("");
const keyError = ref<string | null>(null);

const validationError = computed<string | null>(() => {
  try {
    SIMULATORS.hash_table.validateConfig(config.value);
    return null;
  } catch (err: unknown) {
    return err instanceof Error ? friendlyConfigError(err.message) : "설정을 확인해 주세요.";
  }
});

const result = computed<HashTableResult | null>(() =>
  validationError.value === null ? SIMULATORS.hash_table.run(config.value) : null,
);

const playback = useFramePlayback({
  lastFrame: () => (result.value ? result.value.frames.length - 1 : null),
  initialTick: props.initialTick,
  onChange: (tick, isFinished) => emit("activity", { tick, isFinished }),
});
const { tick, playing, speedIndex, reducedMotion, canPlay, isFinished } = playback;

const frame = computed(() => {
  const res = result.value;
  return res ? res.frames[Math.min(tick.value, res.frames.length - 1)]! : null;
});

const description = computed(() => (result.value ? describeFrame(result.value, tick.value) : ""));

const wall = computed(() => {
  const now = frame.value;
  if (!now) return [];
  const { last } = now;
  const sameWall = isSameWall(now);
  const probed =
    last && sameWall && config.value.collision === "linear_probing" ? probedCells(last) : [];
  return now.buckets.map((bucket, index) => {
    const hidden = Math.max(0, bucket.length - MAX_STACK);
    return {
      index,
      hidden,
      keys: bucket.slice(hidden).map((key) => ({ key, isLast: last !== null && key === last.key })),
      isHome: sameWall && last?.home === index,
      collided: sameWall && last?.collided === true && last.home === index,
      probeOrder: probed.length > 1 ? probed.indexOf(index) + 1 : 0,
    };
  });
});

const rehash = computed(() => {
  const now = frame.value;
  if (!result.value || !now?.last?.rehashed) return null;
  return { before: result.value.frames[now.t - 1]!.capacity, after: now.capacity };
});

const gauges = computed(() => {
  const now = frame.value;
  if (!result.value || !now) return null;
  return {
    collisions: now.collisions,
    avgProbe: avgProbeAt(result.value, now.t).toFixed(2),
    rehashes: now.rehashes,
    loadFactor: (now.t / now.capacity).toFixed(2),
    pending: now.pending_keys.length,
  };
});

const comparison = computed(() => {
  const res = result.value;
  if (!res || !isFinished.value || config.value.keys.length === 0) return null;
  const row = (id: string, label: string, r: HashTableResult) => ({
    id,
    label,
    collisions: r.collisions,
    avgProbe: r.avg_probe.toFixed(2),
  });
  const otherCollision =
    config.value.collision === "chaining" ? "linear_probing" : ("chaining" as const);
  const rows = [row("current", "지금 설정", res)];
  if (config.value.hash !== "bad") {
    rows.push(
      row("bad", "해시 함수만 bad로", SIMULATORS.hash_table.run({ ...config.value, hash: "bad" })),
    );
  }
  rows.push(
    row(
      "collision",
      `충돌 처리만 ${otherCollision === "chaining" ? "체이닝으로" : "선형 탐사로"}`,
      SIMULATORS.hash_table.run({ ...config.value, collision: otherCollision }),
    ),
  );
  return rows;
});

function update(patch: Partial<HashTableConfig>): void {
  config.value = { ...config.value, ...patch };
  keyError.value = null;
  playback.reset();
}

function submitKey(): void {
  const next = addKey(config.value, keyInput.value);
  if ("error" in next) {
    keyError.value = next.error;
    return;
  }
  keyInput.value = "";
  update({ keys: next.keys });
}

function removeKey(target: HashKey): void {
  update({ keys: config.value.keys.filter((key) => key !== target) });
}

function getSimulatorState(): HashTableState | null {
  return result.value ? SIMULATORS.hash_table.toSimulatorState(result.value, tick.value) : null;
}

watch(
  result,
  (res) => {
    if (res && tick.value > res.frames.length - 1) tick.value = res.frames.length - 1;
    emit(
      "metricsChange",
      res ? { collisions: res.collisions, avg_probe: res.avg_probe, rehashes: res.rehashes } : null,
    );
  },
  { immediate: true },
);

defineExpose({ getSimulatorState });
</script>

<template>
  <div
    class="hash-simulator sim"
    :class="{ 'reduced-motion': reducedMotion }"
    data-testid="hash-table-simulator"
  >
    <!-- 설정 -->
    <div class="sim-side">
      <div class="settings p-3 d-flex flex-column gap-3">
        <div class="d-flex flex-wrap gap-3 align-items-end">
          <div class="field">
            <label for="ht-hash" class="small text-ink">해시 함수</label>
            <select
              id="ht-hash"
              class="form-select form-select-sm"
              :value="config.hash"
              data-testid="ht-hash-select"
              @change="
                update({
                  hash: ($event.target as HTMLSelectElement).value as HashTableConfig['hash'],
                })
              "
            >
              <option v-for="[value, label] in HASH_OPTIONS" :key="value" :value="value">
                {{ label }}
              </option>
            </select>
          </div>

          <div class="field">
            <span class="small text-ink">충돌 처리</span>
            <div class="choice-group p-1" role="group" aria-label="충돌 처리">
              <button
                v-for="[value, label] in COLLISION_OPTIONS"
                :key="value"
                type="button"
                class="btn btn-sm choice-btn"
                :class="{ 'choice-btn-active': config.collision === value }"
                :aria-pressed="config.collision === value"
                :data-testid="`ht-collision-${value}`"
                @click="update({ collision: value })"
              >
                {{ label }}
              </button>
            </div>
          </div>

          <div class="field">
            <label for="ht-capacity" class="small text-ink">사물함 수 (4~64)</label>
            <NumberInput
              id="ht-capacity"
              min="4"
              max="64"
              class="form-control form-control-sm num-input font-mono"
              :value="config.capacity"
              data-testid="ht-capacity-input"
              @commit="update({ capacity: $event })"
            />
          </div>

          <div class="field">
            <label for="ht-load" class="small text-ink">최대 적재율 (0.5~1)</label>
            <NumberInput
              id="ht-load"
              min="0.5"
              max="1"
              step="0.05"
              class="form-control form-control-sm num-input font-mono"
              :value="config.max_load_factor"
              data-testid="ht-load-input"
              @commit="update({ max_load_factor: $event })"
            />
          </div>
        </div>

        <div class="d-flex flex-column gap-2">
          <span id="ht-keys-label" class="small text-ink">
            넣을 키 {{ config.keys.length }} / {{ MAX_KEYS }}개 (정수 또는 10자 이하 글자)
          </span>
          <ul
            class="key-list list-unstyled mb-0"
            aria-labelledby="ht-keys-label"
            data-testid="ht-key-list"
          >
            <li v-for="key in config.keys" :key="`${typeof key}:${key}`">
              <button
                type="button"
                class="key-chip key-chip-btn font-mono"
                :aria-label="`키 ${key} 삭제`"
                @click="removeKey(key)"
              >
                {{ key }} <span aria-hidden="true">×</span>
              </button>
            </li>
            <li v-if="config.keys.length === 0" class="small text-ink-muted">아직 키가 없어요.</li>
          </ul>
          <form class="d-flex flex-wrap gap-2" novalidate @submit.prevent="submitKey">
            <input
              v-model="keyInput"
              type="text"
              class="form-control form-control-sm key-input font-mono"
              placeholder="예: 42"
              aria-label="추가할 키"
              :aria-invalid="keyError !== null"
              aria-describedby="ht-key-error"
              data-testid="ht-key-input"
            />
            <button type="submit" class="btn btn-outline-light btn-sm" data-testid="ht-add-key">
              추가
            </button>
            <button
              type="button"
              class="btn btn-outline-light btn-sm"
              data-testid="ht-random-keys"
              @click="update({ keys: randomKeys() })"
            >
              무작위 10개로 바꾸기
            </button>
            <button
              type="button"
              class="btn btn-outline-light btn-sm"
              :disabled="config.keys.length === 0"
              @click="update({ keys: [] })"
            >
              모두 지우기
            </button>
          </form>
          <p id="ht-key-error" class="key-error small mb-0" role="alert" data-testid="ht-key-error">
            {{ keyError }}
          </p>
        </div>
      </div>
    </div>

    <div class="sim-main">
      <PlaybackControls
        v-model:speed-index="speedIndex"
        test-prefix="ht"
        :playing="playing"
        :can-play="canPlay"
        :is-finished="isFinished"
        @toggle="playback.toggle"
        @step="playback.step"
        @finish="playback.finish"
        @reset="playback.reset"
      />

      <p
        v-if="validationError"
        role="alert"
        class="config-error p-2 px-3 small mb-0"
        data-testid="ht-config-error"
      >
        {{ validationError }}
      </p>

      <template v-if="result && frame && gauges">
        <div class="scene sim-scene p-3 p-md-4 d-flex flex-column gap-3" data-testid="ht-scene">
          <p
            class="scene-description mb-0 text-ink-strong"
            aria-live="polite"
            data-testid="ht-description"
          >
            {{ description }}
          </p>

          <div class="scene-grid">
            <!-- 해시 기계 -->
            <div class="machine p-3" data-testid="ht-machine">
              <span class="small text-ink-muted">해시 기계</span>
              <template v-if="frame.last">
                <span :key="frame.t" class="key-chip key-chip-last machine-key font-mono">
                  {{ frame.last.key }}
                </span>
                <span class="small font-mono text-ink formula">
                  {{ hashFormula(frame.last, config.hash) }}
                </span>
                <strong class="text-ink-strong">사물함 {{ frame.last.home }}번</strong>
                <!-- 자리를 늘 비워 두어 재생 중에 아래가 밀리지 않게 한다 -->
                <span
                  class="collision-badge small"
                  :class="{ invisible: !frame.last.collided }"
                  data-testid="ht-collision-badge"
                >
                  충돌
                </span>
              </template>
              <span v-else class="text-ink-muted">대기 중</span>

              <div class="pending small">
                <span class="text-ink-muted">기다리는 키</span>
                <span class="font-mono text-ink" data-testid="ht-pending">
                  {{ frame.pending_keys.length > 0 ? frame.pending_keys.join(", ") : "없음" }}
                </span>
              </div>
            </div>

            <!-- 사물함 벽 -->
            <div class="d-flex flex-column gap-2">
              <ol
                :key="frame.capacity"
                class="wall list-unstyled mb-0"
                :class="{ 'wall-grown': rehash }"
                :aria-label="`사물함 ${frame.capacity}칸`"
                data-testid="ht-wall"
              >
                <li
                  v-for="cell in wall"
                  :key="cell.index"
                  class="locker"
                  :class="{
                    'locker-home': cell.isHome,
                    'locker-probed': cell.probeOrder > 0,
                    'locker-collided': cell.collided,
                  }"
                  :data-testid="`ht-bucket-${cell.index}`"
                >
                  <span class="locker-head small">
                    <span>{{ cell.index }}</span>
                    <span v-if="cell.probeOrder > 0" class="probe-order">
                      {{ cell.probeOrder }}번째 확인
                    </span>
                  </span>
                  <span v-if="cell.hidden > 0" class="small text-ink-muted">
                    먼저 온 {{ cell.hidden }}개
                  </span>
                  <span
                    v-for="item in cell.keys"
                    :key="`${typeof item.key}:${item.key}`"
                    class="key-chip font-mono"
                    :class="{ 'key-chip-last': item.isLast }"
                  >
                    {{ item.key }}
                  </span>
                </li>
              </ol>
              <!-- 벽 아래에 자리를 늘 비워 두어 리해시 때 벽이 밀리지 않게 한다 -->
              <p
                class="rehash-note small p-2 px-3 mb-0"
                :class="{ invisible: !rehash }"
                data-testid="ht-rehash-note"
              >
                <template v-if="rehash">
                  리해시: 사물함 {{ rehash.before }}칸 → {{ rehash.after }}칸
                </template>
                <template v-else>&nbsp;</template>
              </p>
            </div>
          </div>
        </div>

        <dl class="gauges mb-0" data-testid="ht-gauges">
          <div class="gauge p-3">
            <dt class="small">충돌</dt>
            <dd data-testid="ht-collisions">{{ gauges.collisions }}회</dd>
          </div>
          <div class="gauge p-3">
            <dt class="small">평균 탐색 길이</dt>
            <dd class="font-mono" data-testid="ht-avg-probe">{{ gauges.avgProbe }}</dd>
          </div>
          <div class="gauge p-3">
            <dt class="small">적재율 (최대 {{ config.max_load_factor }})</dt>
            <dd class="font-mono" data-testid="ht-load-factor">{{ gauges.loadFactor }}</dd>
          </div>
          <div class="gauge p-3">
            <dt class="small">리해시</dt>
            <dd data-testid="ht-rehashes">{{ gauges.rehashes }}회</dd>
          </div>
          <div class="gauge p-3">
            <dt class="small">남은 키</dt>
            <dd data-testid="ht-pending-count">{{ gauges.pending }}개</dd>
          </div>
          <div v-if="predictionSummary" class="gauge p-3">
            <dt class="small">내 예측</dt>
            <dd>{{ predictionSummary }}</dd>
          </div>
        </dl>

        <section class="compare p-3 d-flex flex-column gap-2" data-testid="ht-compare">
          <h3 class="h6 mb-0 text-ink-strong">같은 키, 규칙만 바꾸면</h3>
          <p v-if="!comparison" class="small text-ink-muted mb-0">
            키를 모두 넣으면 다른 규칙의 결과와 비교해요.
          </p>
          <div v-else class="table-responsive">
            <table class="table table-dark table-sm align-middle mb-0 small compare-table">
              <thead>
                <tr>
                  <th scope="col">규칙</th>
                  <th scope="col" class="text-end">충돌</th>
                  <th scope="col" class="text-end">평균 탐색 길이</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in comparison" :key="row.id" :data-testid="`ht-compare-${row.id}`">
                  <th scope="row">{{ row.label }}</th>
                  <td class="text-end">{{ row.collisions }}회</td>
                  <td class="text-end font-mono">{{ row.avgProbe }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </div>
  </div>
</template>

<style scoped>
.hash-simulator {
  --sim-accent: var(--exp-accent, var(--color-building-ds));
}

.settings,
.scene,
.gauge,
.compare {
  background-color: var(--color-card);
  border-radius: 1.125rem;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}

.choice-group {
  display: inline-flex;
  gap: 0.25rem;
  background-color: var(--fill);
  border-radius: 1.125rem;
}

.choice-btn {
  border: 0;
  color: var(--color-ink-muted);
}

.choice-btn-active {
  background-color: var(--sim-accent);
  color: var(--color-on-accent);
  font-weight: 700;
}

.num-input {
  width: 6rem;
}

.key-input {
  width: 9rem;
}

.key-list {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
}

.key-chip {
  display: inline-block;
  max-width: 100%;
  padding: 0.125rem 0.5rem;
  overflow-wrap: anywhere;
  text-align: center;
  color: var(--color-ink-strong);
  font-weight: 700;
  background-color: color-mix(in srgb, var(--sim-accent) 28%, var(--color-card));
  border: 0;
  border-radius: 0.625rem;
}

.key-chip-btn {
  min-height: 2rem;
}

.key-chip-btn:hover {
  background-color: color-mix(in srgb, var(--sim-accent) 45%, var(--color-base));
}

.key-chip-last {
  background-color: var(--sim-accent);
  color: var(--color-on-accent);
  font-weight: 700;
}

.key-error:empty {
  display: none;
}

.key-error {
  color: color-mix(
    in srgb,
    var(--color-building-lounge) var(--accent-text-mix),
    var(--color-ink-strong)
  );
}

.config-error {
  background-color: color-mix(in srgb, var(--color-building-lounge) 18%, transparent);
  border-radius: 1rem;
  color: var(--color-ink-strong);
}

.scene-grid {
  display: grid;
  grid-template-columns: 13rem minmax(0, 1fr);
  gap: 1rem;
  align-items: start;
}

.machine {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.5rem;
  min-height: 15rem;
  text-align: center;
  background-color: var(--color-device);
  border-radius: 1.25rem;
}

.machine-key {
  font-size: 1.25rem;
  animation: key-in 0.25s ease-out;
}

.formula {
  overflow-wrap: anywhere;
}

.pending {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  width: 100%;
  margin-top: auto;
  overflow-wrap: anywhere;
}

.collision-badge {
  padding: 0.125rem 0.625rem;
  color: var(--color-on-accent);
  font-weight: 700;
  background-color: var(--color-building-lounge);
  border-radius: 6px;
}

.wall {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(5.25rem, 1fr));
  gap: 0.5rem;
}

.wall-grown {
  animation: wall-grow 0.35s ease-out;
}

.locker {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  min-height: 4.25rem;
  padding: 0.375rem;
  background-color: var(--color-device);
  border: 2px solid transparent;
  border-radius: 0.875rem;
}

.locker-head {
  display: flex;
  justify-content: space-between;
  gap: 0.25rem;
  color: var(--color-ink-muted);
}

.locker-home {
  border-color: var(--sim-accent);
}

.locker-probed {
  border-style: dashed;
  border-color: var(--color-building-hall);
}

.probe-order {
  color: color-mix(
    in srgb,
    var(--color-building-hall) var(--accent-text-mix),
    var(--color-ink-strong)
  );
  font-size: 0.75rem;
}

.locker-collided {
  border-color: var(--color-building-lounge);
  animation: shake 0.3s ease-in-out;
}

.rehash-note {
  color: var(--color-ink-strong);
  background-color: color-mix(in srgb, var(--sim-accent) 22%, transparent);
  border-radius: 1rem;
}

.gauges {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(6.75rem, 100%), 1fr));
  gap: 0.75rem;
}

.gauge dt {
  color: var(--color-ink-muted);
  font-weight: 400;
}

.gauge dd {
  margin: 0;
  color: var(--color-ink-strong);
  font-size: 1.25rem;
  font-weight: 700;
}

.compare-table th[scope="row"] {
  font-weight: 400;
}

@keyframes key-in {
  from {
    opacity: 0;
    transform: translateY(-0.75rem);
  }
}

@keyframes shake {
  25% {
    transform: translateX(-4px);
  }
  75% {
    transform: translateX(4px);
  }
}

@keyframes wall-grow {
  from {
    transform: scale(0.92);
  }
}

@media (max-width: 767.98px) {
  .scene-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  /* 키가 들어오거나 설명이 석 줄로 늘어도 아래가 밀리지 않게 자리를 잡아 둔다. */
  .machine {
    min-height: 15.25rem;
  }

  .scene-description {
    min-height: 4.5rem;
  }
}

.reduced-motion .machine-key,
.reduced-motion .wall-grown,
.reduced-motion .locker-collided {
  animation: none;
}

@media (min-width: 992px) {
  /* 사물함을 실제 사물함처럼 세로로 길게 세워 남는 높이를 채운다. */
  .scene-grid {
    flex: 1 0 auto;
    grid-template-columns: 17rem minmax(0, 1fr);
    align-items: stretch;
  }

  .wall {
    flex: 1 0 auto;
    grid-template-columns: repeat(auto-fit, minmax(6.5rem, 1fr));
    grid-auto-rows: minmax(6rem, 1fr);
  }

  .locker {
    padding: 0.625rem;
  }

  .locker .key-chip {
    padding-block: 0.375rem;
    font-size: 1.25rem;
  }

  .machine {
    justify-content: center;
    font-size: 1.125rem;
  }

  .machine-key {
    font-size: 2.25rem;
  }
}
</style>
