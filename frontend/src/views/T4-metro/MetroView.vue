<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { getConceptGraph, type ConceptGraphItem } from "@/api/concepts";
import { normalizeApiError, type ApiError } from "@/api/errors";
import { getMyProgress } from "@/api/myLab";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";

import ConceptSheet from "./ConceptSheet.vue";
import MetroMap from "./MetroMap.vue";
import {
  isCore,
  layoutLine,
  lineColorOf,
  lineOf,
  METRO_LINES,
  searchConcepts,
  statusByConcept,
  type MetroLineKey,
  type StationStatus,
} from "./metroGraph";

/** T4 학습 노선도: 개념을 역으로, 선수 관계를 노선으로 보여 준다. `?focus=slug`면 그 역을 연다. */
const RESULT_LIMIT = 30;

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const concepts = ref<ConceptGraphItem[]>([]);
const loading = ref(true);
const error = ref<ApiError | null>(null);
const lineKey = ref<MetroLineKey>("os");
const showAll = ref(false);
const query = ref("");
const status = ref<ReadonlyMap<string, StationStatus>>(new Map());
const progressState = ref<"idle" | "ready" | "error">("idle");
const mapRef = ref<HTMLElement | null>(null);
let alive = true;
let progressSeq = 0;

const bySlug = computed(() => new Map(concepts.value.map((c) => [c.slug, c])));
const nameBySlug = computed(() => new Map(concepts.value.map((c) => [c.slug, c.name])));
const line = computed(() => METRO_LINES.find((l) => l.key === lineKey.value) ?? METRO_LINES[0]);
const lineConcepts = computed(() =>
  concepts.value.filter((c) => lineOf(c.building_slug).key === lineKey.value),
);
const coreConcepts = computed(() => lineConcepts.value.filter(isCore));
/** 공통 노선에는 핵심 역이 없어 언제나 전체를 보인다. */
const visible = computed(() =>
  showAll.value || coreConcepts.value.length === 0 ? lineConcepts.value : coreConcepts.value,
);
const layout = computed(() => layoutLine(visible.value, nameBySlug.value));
const doneCount = computed(
  () => coreConcepts.value.filter((c) => status.value.get(c.slug) === "completed").length,
);

const results = computed(() => searchConcepts(concepts.value, query.value));
const searching = computed(() => query.value.trim() !== "");

const focusSlug = computed(() =>
  typeof route.query.focus === "string" && route.query.focus ? route.query.focus : null,
);
const focused = computed(() =>
  focusSlug.value ? (bySlug.value.get(focusSlug.value) ?? null) : null,
);
const focusMissing = computed(
  () => focusSlug.value !== null && concepts.value.length > 0 && !focused.value,
);

async function loadGraph(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    const data = await getConceptGraph();
    if (alive) concepts.value = data;
  } catch (err) {
    if (alive) error.value = normalizeApiError(err);
  } finally {
    if (alive) loading.value = false;
  }
}

/** 진행 기록은 덧붙이는 정보라 실패해도 노선도는 그대로 보인다. */
async function loadProgress(): Promise<void> {
  const seq = ++progressSeq;
  try {
    const progress = await getMyProgress();
    if (seq !== progressSeq) return;
    status.value = statusByConcept(progress);
    progressState.value = "ready";
  } catch {
    if (seq === progressSeq) progressState.value = "error";
  }
}

function select(slug: string): void {
  query.value = "";
  void router.replace({ query: { ...route.query, focus: slug } });
}

function closeSheet(): void {
  const slug = focusSlug.value;
  const rest = { ...route.query };
  delete rest.focus;
  void router.replace({ query: rest });
  if (slug) stationButton(slug)?.focus({ preventScroll: true });
}

function selectLine(key: MetroLineKey): void {
  lineKey.value = key;
  if (focusSlug.value) closeSheet();
}

function stationButton(slug: string): HTMLElement | null {
  const buttons = mapRef.value?.querySelectorAll<HTMLElement>("[data-station]") ?? [];
  return [...buttons].find((button) => button.dataset.station === slug) ?? null;
}

watch(focused, async (concept, previous) => {
  if (!concept) return;
  lineKey.value = lineOf(concept.building_slug).key;
  if (!isCore(concept)) showAll.value = true;
  await nextTick();
  // 링크로 들어왔거나 노선이 바뀌었으면 움직임 없이 바로 그 역을 보인다.
  const sameLine = previous && lineOf(previous.building_slug).key === lineKey.value;
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  stationButton(concept.slug)?.scrollIntoView?.({
    block: "start",
    behavior: sameLine && !reduced ? "smooth" : "auto",
  });
});

watch(
  () => auth.me?.id ?? null,
  (id) => {
    progressSeq += 1;
    status.value = new Map();
    progressState.value = "idle";
    if (id !== null) void loadProgress();
  },
  { immediate: true },
);

void loadGraph();

onBeforeUnmount(() => {
  alive = false;
  progressSeq += 1;
});
</script>

<template>
  <div class="t4 d-flex flex-column gap-3" data-testid="view-t4">
    <header class="d-flex flex-column gap-1">
      <h2 class="ios-title">학습 노선도</h2>
      <p class="small text-ink-muted mb-0">위에서 아래로 갈수록 나중에 배우는 개념이에요.</p>
    </header>

    <LoadingState v-if="loading" label="노선도를 불러오는 중…" variant="skeleton" />
    <div v-else-if="error" class="t4-box" data-testid="t4-error">
      <ErrorState :error="error" title="노선도를 불러오지 못했어요" @retry="loadGraph" />
    </div>
    <div v-else-if="concepts.length === 0" class="t4-box" data-testid="t4-empty">
      <EmptyState title="아직 등록된 개념이 없어요" description="개념이 준비되면 여기에 보여요." />
    </div>

    <template v-else>
      <label class="t4-search">
        <span class="visually-hidden">개념 찾기</span>
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M10.500 4a6.500 6.500 0 1 0 0 13 6.500 6.500 0 0 0 0-13ZM15.500 15.500 20 20" />
        </svg>
        <input
          v-model="query"
          type="search"
          :placeholder="`개념 ${concepts.length}개에서 찾기`"
          autocomplete="off"
          data-testid="t4-search"
        />
      </label>

      <p v-if="focusMissing" class="small mb-0" role="status" data-testid="t4-focus-missing">
        찾는 개념이 노선도에 없어요. 이름으로 찾아보세요.
      </p>

      <template v-if="searching">
        <p class="visually-hidden" role="status">검색 결과 {{ results.length }}개</p>
        <p v-if="results.length === 0" class="t4-box p-3 mb-0" data-testid="t4-no-result">
          “{{ query.trim() }}”에 맞는 개념이 없어요.
        </p>
        <div v-else>
          <ul class="ios-group" data-testid="t4-results">
            <li v-for="concept in results.slice(0, RESULT_LIMIT)" :key="concept.slug">
              <button
                type="button"
                class="ios-row"
                :data-testid="`t4-result-${concept.slug}`"
                @click="select(concept.slug)"
              >
                <span class="t4-dot" :style="{ background: lineColorOf(concept) }" />
                {{ concept.name }}
                <span class="ios-row__value">{{ lineOf(concept.building_slug).label }}</span>
              </button>
            </li>
          </ul>
          <p v-if="results.length > RESULT_LIMIT" class="ios-note">
            {{ results.length - RESULT_LIMIT }}개가 더 있어요. 더 자세히 입력해 보세요.
          </p>
        </div>
      </template>

      <template v-else>
        <div class="t4-lines" role="group" aria-label="노선">
          <button
            v-for="item in METRO_LINES"
            :key="item.key"
            type="button"
            class="t4-line"
            :style="{ '--line': item.color }"
            :aria-pressed="item.key === lineKey"
            :data-testid="`t4-line-${item.key}`"
            @click="selectLine(item.key)"
          >
            {{ item.label }}
          </button>
        </div>

        <div
          v-if="coreConcepts.length > 0"
          class="ios-segments"
          role="group"
          aria-label="보여 줄 역"
        >
          <button
            type="button"
            :aria-pressed="!showAll"
            data-testid="t4-core"
            @click="showAll = false"
          >
            실험 있는 개념 {{ coreConcepts.length }}
          </button>
          <button
            type="button"
            :aria-pressed="showAll"
            data-testid="t4-all"
            @click="showAll = true"
          >
            전체 {{ lineConcepts.length }}
          </button>
        </div>

        <p
          v-if="coreConcepts.length > 0"
          class="small text-ink-muted mb-0"
          data-testid="t4-progress"
        >
          <template v-if="progressState === 'ready'">
            {{ line.label }} 노선 {{ coreConcepts.length }}개 역 중
            <strong class="text-ink-strong">{{ doneCount }}개</strong>를 지났어요.
          </template>
          <template v-else-if="progressState === 'error'">
            내 진행 기록을 불러오지 못했어요.
            <button type="button" class="t4-retry" @click="loadProgress">다시 시도</button>
          </template>
          <template v-else-if="auth.initialized && !auth.isAuthenticated">
            로그인하면 지나온 역이 표시돼요.
          </template>
        </p>

        <div ref="mapRef" :class="{ 't4-map--sheet': focused }">
          <MetroMap
            :layout="layout"
            :color="line.color"
            :selected="focused?.slug ?? null"
            :status="status"
            @select="select"
          />
        </div>
      </template>
    </template>

    <Transition name="t4-sheet">
      <ConceptSheet
        v-if="focused"
        :slug="focused.slug"
        :name="focused.name"
        :building-slug="focused.building_slug"
        @select="select"
        @close="closeSheet"
      />
    </Transition>
  </div>
</template>

<style scoped>
.t4-box {
  background-color: var(--ios-card);
  border-radius: var(--ios-radius);
}

.t4-search {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  min-height: var(--touch-min);
  padding: 0 0.8rem;
  background-color: var(--ios-fill);
  border-radius: 12px;
}

.t4-search:focus-within {
  outline: 2px solid var(--ios-tint);
}

.t4-search svg {
  flex-shrink: 0;
  width: 1.1rem;
  fill: none;
  stroke: var(--ios-label-2);
  stroke-width: 2.2;
  stroke-linecap: round;
}

.t4-search input {
  width: 100%;
  min-width: 0;
  color: var(--ios-label);
  font-size: 1rem;
  background: none;
  border: 0;
  outline: none;
}

.t4-search input::placeholder {
  color: var(--ios-label-2);
}

.t4-lines {
  position: sticky;
  top: -0.5rem;
  z-index: 1;
  display: flex;
  gap: 0.3rem;
  margin: 0 -1rem;
  padding: 0.6rem 1rem 0.4rem;
  overflow-x: auto;
  background-color: var(--ios-bg);
  scrollbar-width: none;
}

.t4-line {
  flex: 1 0 auto;
  min-height: var(--touch-min);
  padding: 0 0.55rem;
  color: var(--ios-label);
  font-size: 0.8125rem;
  font-weight: 600;
  background: none;
  border: 2.5px solid var(--line);
  border-radius: 999px;
}

.t4-line[aria-pressed="true"] {
  color: var(--color-on-accent);
  background-color: var(--line);
}

.t4-dot {
  flex-shrink: 0;
  width: 0.75rem;
  height: 0.75rem;
  border-radius: 50%;
}

.t4-retry {
  padding: 0;
  color: var(--ios-tint);
  font-weight: 600;
  background: none;
  border: 0;
}

/* 설명 창이 열려 있을 때 마지막 역도 위로 올릴 수 있게 자리를 남긴다. */
.t4-map--sheet {
  padding-bottom: 60vh;
}

.t4-sheet-enter-active,
.t4-sheet-leave-active {
  transition: transform 280ms cubic-bezier(0.2, 0.9, 0.25, 1);
}

.t4-sheet-enter-from,
.t4-sheet-leave-to {
  transform: translateY(100%);
}

@media (prefers-reduced-motion: reduce) {
  .t4-sheet-enter-active,
  .t4-sheet-leave-active {
    transition: none;
  }
}
</style>
