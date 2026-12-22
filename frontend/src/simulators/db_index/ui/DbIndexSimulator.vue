<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { SIMULATORS, type SimulatorConfigInput } from "@/simulators";
import PlaybackControls from "@/simulators/shared/PlaybackControls.vue";
import { useFramePlayback } from "@/simulators/shared/useFramePlayback";

import type { DbIndexConfig, DbIndexResult, PageRange } from "../engine";
import type { DbIndexState } from "../state";
import {
  describeFrame,
  friendlyConfigError,
  groupCells,
  LOG_STEPS,
  logSliderToValue,
  MAX_NODE_CELLS,
  MAX_PAGE_CELLS,
  overlaps,
  ROWS_RANGE,
  SELECTIVITY_RANGE,
  targetPages,
  valueToLogSlider,
} from "./dbIndexHelpers";

const props = withDefaults(
  defineProps<{
    initialConfig?: SimulatorConfigInput<"db_index">;
    initialTick?: number;
    predictionSummary?: string | null;
  }>(),
  { initialConfig: undefined, initialTick: 0, predictionSummary: null },
);

const emit = defineEmits<{
  activity: [payload: { tick: number; isFinished: boolean }];
  metricsChange: [metrics: { pages_read: number; relative_time: number } | null];
}>();

const INDEX_OPTIONS = [
  { value: "none", label: "인덱스 없음" },
  { value: "btree", label: "B+트리" },
] as const;
const QUERY_OPTIONS = [
  { value: "point", label: "한 건 조회" },
  { value: "range", label: "범위 조회" },
] as const;

const config = ref<DbIndexConfig>(SIMULATORS.db_index.withDefaults(props.initialConfig ?? {}));

const validationError = computed<string | null>(() => {
  try {
    SIMULATORS.db_index.validateConfig(config.value);
    return null;
  } catch (err: unknown) {
    return err instanceof Error ? friendlyConfigError(err.message) : "설정을 확인해 주세요.";
  }
});

const result = computed<DbIndexResult | null>(() =>
  validationError.value === null ? SIMULATORS.db_index.run(config.value) : null,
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

// ── 데이터 페이지 띠 ──
const pageCells = computed(() => {
  const res = result.value;
  if (!res || !frame.value) return [];
  const target = [targetPages(res)];
  const visited = frame.value.visited_pages;
  return groupCells(res.data_pages, MAX_PAGE_CELLS).map((cell) => ({
    range: cell,
    visited: overlaps(cell, visited),
    target: overlaps(cell, target),
  }));
});

const pagesPerCell = computed(() => {
  const res = result.value;
  return res ? res.data_pages / Math.min(res.data_pages, MAX_PAGE_CELLS) : 1;
});

const scanPercent = computed(() => {
  const res = result.value;
  if (!res || !frame.value || res.config.index !== "none") return 0;
  return (frame.value.pages_read / res.data_pages) * 100;
});

// ── 트리 안내판 ──
const treeLevels = computed(() => {
  const res = result.value;
  const now = frame.value;
  if (!res || !now) return [];
  return res.level_nodes.map((nodes, level) => {
    const isLeaf = level === res.height - 1;
    const node = now.path[level];
    const read: PageRange[] =
      isLeaf && now.leaf_range ? [now.leaf_range] : node === undefined ? [] : [[node, node]];
    const span = read[0];
    return {
      level,
      nodes,
      name: isLeaf ? "리프" : level === 0 ? "루트" : "안내",
      reached: node !== undefined,
      current: now.phase === "descend" && now.path.length - 1 === level,
      readLabel: !span
        ? "아직 안 읽음"
        : span[0] === span[1]
          ? `노드 #${formatNumber(span[0] + 1)}`
          : `노드 #${formatNumber(span[0] + 1)}~${formatNumber(span[1] + 1)}`,
      cells: groupCells(nodes, MAX_NODE_CELLS).map((cell) => overlaps(cell, read)),
    };
  });
});

// ── 계기판 ──
const fetchedRows = computed(() => {
  const res = result.value;
  if (!res || !frame.value) return "—";
  // 전체 스캔은 끝까지 훑어야 결과가 확정된다
  if (res.config.index === "none") {
    return isFinished.value ? formatNumber(res.result_rows) : "확인 중";
  }
  return formatNumber(frame.value.rows_fetched);
});

// ── 비교: 같은 조건, 인덱스만 반대로 ──
const comparison = computed(() => {
  const res = result.value;
  if (!res || !isFinished.value) return null;
  const opposite = SIMULATORS.db_index.run({
    ...config.value,
    index: config.value.index === "none" ? "btree" : "none",
  });
  const rows = [res, opposite];
  const metric = (key: "pages_read" | "relative_time", label: string) => {
    const max = Math.max(...rows.map((r) => r[key]));
    return {
      key,
      label,
      bars: rows.map((r, i) => ({
        name: r.config.index === "none" ? "인덱스 없음" : "B+트리",
        value: r[key],
        percent: (r[key] / max) * 100,
        opposite: i === 1,
      })),
    };
  };
  const winner = rows[res.relative_time <= opposite.relative_time ? 0 : 1]!;
  const loser = winner === res ? opposite : res;
  return {
    metrics: [metric("pages_read", "읽은 페이지"), metric("relative_time", "상대 소요 시간")],
    summary:
      winner.relative_time === loser.relative_time
        ? "두 방법의 소요 시간이 같아요."
        : `이 조건에서는 ${winner.config.index === "none" ? "전체 스캔이" : "B+트리가"} 약 ${formatNumber(
            Number((loser.relative_time / winner.relative_time).toPrecision(2)),
          )}배 빨라요.`,
  };
});

function formatNumber(value: number): string {
  return value.toLocaleString("ko-KR");
}

function update(patch: Partial<DbIndexConfig>): void {
  config.value = { ...config.value, ...patch };
  playback.reset();
}

function numberFrom(event: Event): number {
  const raw = (event.target as HTMLInputElement).value;
  return raw.trim() === "" ? Number.NaN : Number(raw);
}

function getSimulatorState(): DbIndexState | null {
  return result.value ? SIMULATORS.db_index.toSimulatorState(result.value, tick.value) : null;
}

watch(
  result,
  (res) => {
    if (res && tick.value > res.frames.length - 1) tick.value = res.frames.length - 1;
    emit(
      "metricsChange",
      res ? { pages_read: res.pages_read, relative_time: res.relative_time } : null,
    );
  },
  { immediate: true },
);

defineExpose({ getSimulatorState });
</script>

<template>
  <div
    class="db-simulator sim"
    :class="{ 'reduced-motion': reducedMotion }"
    data-testid="db-index-simulator"
  >
    <!-- 설정 -->
    <div class="sim-side">
      <div class="settings p-3 d-flex flex-column gap-3">
        <div class="d-flex flex-wrap gap-3">
          <div class="choice-group p-1" role="group" aria-label="인덱스">
            <button
              v-for="option in INDEX_OPTIONS"
              :key="option.value"
              type="button"
              class="btn btn-sm choice-btn"
              :class="{ 'choice-btn-active': config.index === option.value }"
              :aria-pressed="config.index === option.value"
              :data-testid="`db-index-${option.value}`"
              @click="update({ index: option.value })"
            >
              {{ option.label }}
            </button>
          </div>
          <div class="choice-group p-1" role="group" aria-label="조회 방식">
            <button
              v-for="option in QUERY_OPTIONS"
              :key="option.value"
              type="button"
              class="btn btn-sm choice-btn"
              :class="{ 'choice-btn-active': config.query === option.value }"
              :aria-pressed="config.query === option.value"
              :data-testid="`db-query-${option.value}`"
              @click="update({ query: option.value })"
            >
              {{ option.label }}
            </button>
          </div>
        </div>

        <div class="settings-grid">
          <div class="field">
            <label for="db-rows" class="small text-ink">행 수 (1,000~1,000,000)</label>
            <div class="d-flex align-items-center gap-2">
              <input
                type="range"
                class="form-range accent-range"
                min="0"
                :max="LOG_STEPS"
                step="1"
                :value="valueToLogSlider(config.rows, ROWS_RANGE.min, ROWS_RANGE.max)"
                :aria-valuetext="`${formatNumber(config.rows)}행`"
                aria-label="행 수 슬라이더"
                data-testid="db-rows-slider"
                @input="
                  update({
                    rows: logSliderToValue(numberFrom($event), ROWS_RANGE.min, ROWS_RANGE.max),
                  })
                "
              />
              <input
                id="db-rows"
                type="number"
                class="form-control form-control-sm num-input num-input-wide font-mono"
                :min="ROWS_RANGE.min"
                :max="ROWS_RANGE.max"
                :value="config.rows"
                data-testid="db-rows-input"
                @change="update({ rows: numberFrom($event) })"
              />
            </div>
          </div>

          <div class="field" :class="{ 'field-off': config.query !== 'range' }">
            <label for="db-selectivity" class="small text-ink">
              선택도 (0.0001~1)
              <span class="text-ink-muted">
                {{
                  config.query !== "range"
                    ? "· 범위 조회에서만 써요"
                    : result
                      ? `· 결과 ${formatNumber(result.result_rows)}행`
                      : ""
                }}
              </span>
            </label>
            <div class="d-flex align-items-center gap-2">
              <input
                type="range"
                class="form-range accent-range"
                min="0"
                :max="LOG_STEPS"
                step="1"
                :disabled="config.query !== 'range'"
                :value="
                  valueToLogSlider(config.selectivity, SELECTIVITY_RANGE.min, SELECTIVITY_RANGE.max)
                "
                :aria-valuetext="String(config.selectivity)"
                aria-label="선택도 슬라이더"
                data-testid="db-selectivity-slider"
                @input="
                  update({
                    selectivity: logSliderToValue(
                      numberFrom($event),
                      SELECTIVITY_RANGE.min,
                      SELECTIVITY_RANGE.max,
                    ),
                  })
                "
              />
              <input
                id="db-selectivity"
                type="number"
                class="form-control form-control-sm num-input num-input-wide font-mono"
                :min="SELECTIVITY_RANGE.min"
                :max="SELECTIVITY_RANGE.max"
                step="any"
                :disabled="config.query !== 'range'"
                :value="config.selectivity"
                data-testid="db-selectivity-input"
                @change="update({ selectivity: numberFrom($event) })"
              />
            </div>
          </div>

          <div class="field">
            <label for="db-fanout" class="small text-ink">노드당 키 수 (4~200)</label>
            <input
              id="db-fanout"
              type="number"
              class="form-control form-control-sm num-input font-mono"
              min="4"
              max="200"
              :value="config.fanout"
              data-testid="db-fanout-input"
              @change="update({ fanout: numberFrom($event) })"
            />
          </div>

          <div class="field">
            <label for="db-rpp" class="small text-ink">페이지당 행 수 (10~200)</label>
            <input
              id="db-rpp"
              type="number"
              class="form-control form-control-sm num-input font-mono"
              min="10"
              max="200"
              :value="config.rows_per_page"
              data-testid="db-rpp-input"
              @change="update({ rows_per_page: numberFrom($event) })"
            />
          </div>
        </div>
      </div>
    </div>

    <div class="sim-main">
      <PlaybackControls
        v-model:speed-index="speedIndex"
        test-prefix="db"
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
        data-testid="db-config-error"
      >
        {{ validationError }}
      </p>

      <template v-if="result && frame">
        <!-- 장면: 안내판(트리) → 서고(데이터 페이지) -->
        <div class="scene sim-scene p-3 p-md-4 d-flex flex-column gap-3" data-testid="db-scene">
          <p class="mb-0 text-ink-strong" aria-live="polite" data-testid="db-description">
            {{ description }}
          </p>

          <ol
            v-if="treeLevels.length > 0"
            class="tree list-unstyled mb-0"
            aria-label="B+트리 안내판"
            data-testid="db-tree"
          >
            <li
              v-for="row in treeLevels"
              :key="row.level"
              class="tree-level"
              :class="{ 'tree-level-reached': row.reached, 'tree-level-current': row.current }"
              :data-testid="`db-level-${row.level}`"
            >
              <span class="tree-name small">
                <strong>{{ row.level + 1 }}층 {{ row.name }}</strong>
                <span class="text-ink-muted"> 노드 {{ formatNumber(row.nodes) }}개</span>
              </span>
              <span class="tree-cells" aria-hidden="true">
                <span
                  v-for="(read, idx) in row.cells"
                  :key="idx"
                  class="node-cell"
                  :class="{ 'cell-visited': read }"
                ></span>
              </span>
              <span class="tree-read small">{{ row.readLabel }}</span>
            </li>
          </ol>

          <div class="stacks d-flex flex-column gap-2">
            <div class="d-flex flex-wrap justify-content-between gap-2 small">
              <span class="text-ink">
                서고: 데이터 페이지 {{ formatNumber(result.data_pages) }}쪽
              </span>
              <span class="text-ink-muted" data-testid="db-cell-scale">
                한 칸 = {{ !Number.isInteger(pagesPerCell) ? "약 " : ""
                }}{{ formatNumber(Math.round(pagesPerCell)) }}페이지
              </span>
            </div>

            <div v-if="config.index === 'none'" class="aisle" aria-hidden="true">
              <svg
                class="librarian"
                viewBox="0 0 24 32"
                :style="{ left: `${scanPercent}%` }"
                data-testid="db-librarian"
              >
                <circle cx="12" cy="7" r="5" />
                <path d="M4 31v-9a8 8 0 0 1 16 0v9z" />
              </svg>
            </div>

            <div
              class="page-grid"
              role="img"
              :aria-label="`데이터 페이지 ${formatNumber(result.data_pages)}쪽 중 읽은 곳과 찾는 곳을 나타낸 그림`"
              data-testid="db-page-grid"
            >
              <span
                v-for="cell in pageCells"
                :key="cell.range[0]"
                class="page-cell"
                :class="{ 'cell-visited': cell.visited, 'cell-target': cell.target }"
                :title="`${formatNumber(cell.range[0] + 1)}~${formatNumber(cell.range[1] + 1)}쪽`"
              ></span>
            </div>

            <div class="d-flex flex-wrap gap-3 small text-ink-muted" aria-hidden="true">
              <span><span class="page-cell legend-cell cell-visited"></span> 읽은 페이지</span>
              <span><span class="page-cell legend-cell cell-target"></span> 찾는 행이 있는 곳</span>
            </div>
          </div>
        </div>

        <!-- 계기판 -->
        <dl class="gauges mb-0" data-testid="db-gauges">
          <div class="gauge p-3">
            <dt class="small">읽은 페이지</dt>
            <dd class="font-mono" data-testid="db-pages-read">
              {{ formatNumber(frame.pages_read) }}
            </dd>
          </div>
          <div class="gauge p-3">
            <dt class="small">순차 / 무작위 읽기</dt>
            <dd class="font-mono" data-testid="db-reads">
              {{ formatNumber(frame.seq_reads) }} / {{ formatNumber(frame.random_reads) }}
            </dd>
          </div>
          <div class="gauge p-3">
            <dt class="small">상대 소요 시간</dt>
            <dd class="font-mono" data-testid="db-time">{{ formatNumber(frame.relative_time) }}</dd>
          </div>
          <div class="gauge p-3">
            <dt class="small">가져온 행</dt>
            <dd class="font-mono" data-testid="db-rows-fetched">{{ fetchedRows }}</dd>
          </div>
          <div v-if="predictionSummary" class="gauge p-3">
            <dt class="small">내 예측</dt>
            <dd>{{ predictionSummary }}</dd>
          </div>
        </dl>
        <p class="small text-ink-muted mb-0">
          상대 소요 시간은 순차 읽기 1번을 1, 무작위 읽기 1번을 4로 계산해요.
        </p>

        <!-- 비교 -->
        <section class="compare p-3 d-flex flex-column gap-3" data-testid="db-compare">
          <h3 class="h6 mb-0 text-ink-strong">같은 조건, 인덱스만 반대로</h3>
          <p v-if="!comparison" class="small text-ink-muted mb-0">
            실행이 끝나면 두 방법을 나란히 비교해요.
          </p>
          <template v-else>
            <div
              v-for="metric in comparison.metrics"
              :key="metric.key"
              class="d-flex flex-column gap-1"
            >
              <span class="small text-ink">{{ metric.label }}</span>
              <div v-for="bar in metric.bars" :key="bar.name" class="bar-row small">
                <span>{{ bar.name }}</span>
                <span class="bar-track">
                  <span
                    class="bar-fill"
                    :class="{ 'bar-fill-opposite': bar.opposite }"
                    :style="{ width: `${bar.percent}%` }"
                  ></span>
                </span>
                <strong
                  class="font-mono"
                  :data-testid="`db-compare-${metric.key}-${bar.opposite ? 'opposite' : 'current'}`"
                  >{{ formatNumber(bar.value) }}</strong
                >
              </div>
            </div>
            <p class="mb-0 text-ink-strong" data-testid="db-compare-summary">
              {{ comparison.summary }}
            </p>
          </template>
        </section>
      </template>
    </div>
  </div>
</template>

<style scoped>
.db-simulator {
  --sim-accent: var(--exp-accent, var(--color-building-db));
}

.settings,
.scene,
.gauge,
.compare {
  background-color: var(--color-card);
  border-radius: 1.125rem;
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

.settings-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(16rem, 100%), 1fr));
  gap: 1rem;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}

.field-off {
  opacity: 0.6;
}

.accent-range {
  accent-color: var(--sim-accent);
}

.accent-range::-webkit-slider-runnable-track {
  background-color: var(--color-line);
}

.accent-range::-webkit-slider-thumb {
  background-color: var(--sim-accent);
}

.accent-range::-moz-range-track {
  background-color: var(--color-line);
}

.accent-range::-moz-range-thumb {
  background-color: var(--sim-accent);
}

.num-input {
  width: 6rem;
}

.num-input-wide {
  width: 7.5rem;
  flex-shrink: 0;
}

.config-error {
  background-color: color-mix(in srgb, var(--color-building-lounge) 18%, transparent);
  border-radius: 1rem;
  color: var(--color-ink-strong);
}

.tree {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}

.tree-level {
  display: grid;
  grid-template-columns: 11rem minmax(0, 1fr) 11rem;
  gap: 0.75rem;
  align-items: center;
  padding: 0.5rem 0.75rem;
  background-color: var(--color-device);
  border-radius: 1.125rem;
  color: var(--color-ink);
}

.tree-level-reached {
  background-color: color-mix(in srgb, var(--sim-accent) 26%, var(--color-card));
}

.tree-level-current {
  outline: 2px solid var(--sim-accent);
}

.tree-cells {
  display: flex;
  gap: 2px;
}

.node-cell {
  flex: 1 1 0;
  max-width: 2rem;
  height: 0.875rem;
  background-color: var(--color-line);
  border-radius: 4px;
}

.tree-read {
  text-align: right;
}

.aisle {
  position: relative;
  height: 2rem;
  margin: 0 0.625rem;
  border-bottom: 2px dashed var(--color-line);
}

.librarian {
  position: absolute;
  bottom: 0;
  width: 1.25rem;
  height: 1.75rem;
  margin-left: -0.625rem;
  fill: var(--sim-accent);
  transition: left 0.2s linear;
}

.page-grid {
  display: grid;
  grid-template-columns: repeat(40, minmax(0, 1fr));
  gap: 3px;
}

.page-cell {
  height: 1.125rem;
  background-color: var(--color-device);
  border-radius: 4px;
}

.cell-visited {
  background: repeating-linear-gradient(
    -45deg,
    var(--sim-accent) 0 4px,
    color-mix(in srgb, var(--sim-accent) 60%, var(--color-base)) 4px 6px
  );
}

.cell-target {
  outline: 2px solid var(--color-building-hall);
  outline-offset: 0;
}

.legend-cell {
  display: inline-block;
  width: 1.125rem;
  height: 0.875rem;
  margin-right: 0.25rem;
  vertical-align: -0.125rem;
}

.gauges {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(9.5rem, 100%), 1fr));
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

.bar-row {
  display: grid;
  grid-template-columns: 5.5rem minmax(0, 1fr) 5rem;
  gap: 0.75rem;
  align-items: center;
  color: var(--color-ink);
}

.bar-row strong {
  color: var(--color-ink-strong);
  text-align: right;
}

.bar-track {
  height: 0.875rem;
  background-color: var(--color-device);
  border-radius: 4px;
}

.bar-fill {
  display: block;
  min-width: 2px;
  height: 100%;
  background-color: var(--sim-accent);
  border-radius: 4px;
}

.bar-fill-opposite {
  background-color: var(--color-ink-subtle);
}

@media (max-width: 767.98px) {
  .page-grid {
    grid-template-columns: repeat(20, minmax(0, 1fr));
  }

  .tree-level {
    grid-template-columns: minmax(0, 1fr) auto;
  }

  .tree-cells {
    grid-column: 1 / -1;
    grid-row: 2;
  }
}

.reduced-motion .librarian {
  transition: none;
}

@media (min-width: 992px) {
  .stacks,
  .page-grid {
    flex: 1 0 auto;
  }

  .page-grid {
    grid-auto-rows: minmax(1.125rem, 1fr);
  }

  .page-grid .page-cell {
    height: auto;
  }

  .aisle {
    height: 3rem;
  }

  .librarian {
    width: 1.875rem;
    height: 2.625rem;
    margin-left: -0.9375rem;
  }

  .node-cell {
    height: 1.25rem;
  }
}
</style>
