<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import {
  getLibraryIndex,
  searchLibrary,
  type LibraryBuildingDocs,
  type LibrarySearchResponse,
} from "@/api/library";
import AppIcon from "@/components/AppIcon.vue";
import BuildingScene from "@/components/BuildingScene.vue";
import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { difficultyLabel } from "@/views/S12-lab/labHelpers";

import ConceptRow from "./ConceptRow.vue";
import DocRow from "./DocRow.vue";
import { keepIndex, keepSearch, recallIndex, recallSearch } from "./libraryMemory";
import {
  SEARCH_MAX_LENGTH,
  buildLibraryQuery,
  buildingName,
  cleanQuery,
  parseBuilding,
  parseQuery,
} from "./libraryQuery";

const route = useRoute();
const router = useRouter();

/** 주소가 검색어와 연구동의 원천이다(새로고침·뒤로 가기 복원). */
const q = computed(() => parseQuery(route.query));
const building = computed(() => parseBuilding(route.query));

const input = ref(q.value);

const index = ref<LibraryBuildingDocs[]>([]);
const indexLoading = ref(false);
const indexError = ref<ApiError | null>(null);

const search = ref<LibrarySearchResponse | null>(null);
const searching = ref(false);
const searchError = ref<ApiError | null>(null);

let searchSeq = 0;
let disposed = false;

const shownBuildings = computed(() =>
  building.value ? index.value.filter((item) => item.slug === building.value) : index.value,
);
const searchErrorTitle = computed(() => {
  switch (searchError.value?.code) {
    case "RATE_LIMITED":
      return "검색을 너무 자주 했어요";
    case "VALIDATION_FAILED":
      return "검색어를 확인해 주세요";
    default:
      return "검색하지 못했어요";
  }
});

async function loadIndex(): Promise<void> {
  const kept = recallIndex();
  if (kept) {
    index.value = kept;
    return;
  }
  indexLoading.value = true;
  indexError.value = null;
  try {
    const buildings = await getLibraryIndex();
    if (disposed) return;
    index.value = buildings;
    keepIndex(buildings);
  } catch (err: unknown) {
    if (!disposed) indexError.value = normalizeApiError(err);
  } finally {
    if (!disposed) indexLoading.value = false;
  }
}

async function runSearch(options: { fresh?: boolean } = {}): Promise<void> {
  // 늦게 온 이전 응답은 seq가 달라 버려진다
  const seq = ++searchSeq;
  const text = q.value;
  const place = building.value;
  searchError.value = null;
  search.value = text && !options.fresh ? recallSearch(text, place) : null;
  searching.value = text !== "" && search.value === null;
  if (!searching.value) return;

  try {
    const found = await searchLibrary(text, place);
    if (disposed || seq !== searchSeq) return;
    search.value = found;
    keepSearch(text, place, found);
  } catch (err: unknown) {
    if (disposed || seq !== searchSeq) return;
    searchError.value = normalizeApiError(err);
  } finally {
    if (!disposed && seq === searchSeq) searching.value = false;
  }
}

function submitSearch(): void {
  const next = cleanQuery(input.value);
  input.value = next;
  if (next === q.value) {
    if (next && !searching.value) void runSearch({ fresh: true });
    return;
  }
  void router.push({ query: buildLibraryQuery(next, building.value) });
}

function clearSearch(): void {
  input.value = "";
  void router.push({ query: buildLibraryQuery("", building.value) });
}

function selectBuilding(slug: string | null): void {
  if (slug === building.value) return;
  void router.replace({ query: buildLibraryQuery(q.value, slug) });
}

watch(q, (value) => {
  input.value = value;
});
watch([q, building], () => void runSearch(), { immediate: true });
void loadIndex();

onBeforeUnmount(() => {
  disposed = true;
});
</script>

<template>
  <div class="page-shell library-accent" data-testid="view-s21">
    <PageBar
      title="도서관"
      eyebrow="실험 문서와 CS 개념을 찾아 읽는 곳이에요."
      accent="var(--color-building-library)"
    />

    <BuildingScene place="library" />
    <div class="page-body page-body--scene d-flex flex-column gap-4">
      <section class="d-flex flex-column gap-3" aria-label="도서관 검색">
        <form
          class="d-flex gap-2"
          role="search"
          data-testid="s21-search"
          @submit.prevent="submitSearch"
        >
          <label for="s21-search-input" class="visually-hidden">문서·개념 검색</label>
          <span class="search-field">
            <AppIcon name="search" />
            <input
              id="s21-search-input"
              v-model="input"
              type="search"
              class="form-control"
              placeholder="문서·개념 검색"
              autocomplete="off"
              :maxlength="SEARCH_MAX_LENGTH"
              data-testid="s21-search-input"
            />
          </span>
          <button type="submit" class="btn btn-light text-nowrap" data-testid="s21-search-submit">
            검색
          </button>
          <button
            v-if="q"
            type="button"
            class="btn btn-outline-light text-nowrap"
            data-testid="s21-search-clear"
            @click="clearSearch"
          >
            지우기
          </button>
        </form>
        <div
          v-if="index.length > 0"
          class="segment align-self-start"
          role="group"
          aria-label="연구동"
        >
          <button
            type="button"
            :class="{ 'is-active': building === null }"
            :aria-pressed="building === null"
            data-testid="s21-building-all"
            @click="selectBuilding(null)"
          >
            전체
          </button>
          <button
            v-for="item in index"
            :key="item.slug"
            type="button"
            :class="{ 'is-active': building === item.slug }"
            :aria-pressed="building === item.slug"
            :data-testid="`s21-building-${item.slug}`"
            @click="selectBuilding(item.slug)"
          >
            {{ item.name }}
          </button>
        </div>
      </section>

      <template v-if="q">
        <Panel v-if="searching" data-testid="s21-searching">
          <LoadingState label="도서관에서 찾는 중…" variant="skeleton" />
        </Panel>

        <Panel v-else-if="searchError" data-testid="s21-search-error">
          <ErrorState
            :error="searchError"
            :title="searchErrorTitle"
            :show-retry="searchError.code !== 'VALIDATION_FAILED'"
            @retry="runSearch()"
          />
        </Panel>

        <Panel v-else-if="search && search.results.length === 0" data-testid="s21-no-results">
          <EmptyState
            title="맞는 결과가 없어요"
            :description="
              building
                ? '연구동을 전체로 바꾸거나 다른 낱말로 찾아보세요.'
                : '다른 낱말로 찾아보세요.'
            "
          >
            <template #action>
              <button
                v-if="building"
                type="button"
                class="btn btn-light"
                data-testid="s21-search-everywhere"
                @click="selectBuilding(null)"
              >
                전체에서 찾기
              </button>
              <button v-else type="button" class="btn btn-light" @click="clearSearch">
                문서 목록 보기
              </button>
            </template>
          </EmptyState>
        </Panel>

        <section v-else-if="search" class="d-flex flex-column gap-3" aria-label="검색 결과">
          <p class="small text-ink-muted mb-0" role="status" data-testid="s21-count">
            ‘{{ search.query }}’ 검색 결과 {{ search.results.length }}개
          </p>
          <ul class="feed" data-testid="s21-results">
            <li
              v-for="(result, position) in search.results"
              :key="`${position}-${result.doc_slug ?? result.concept_slug}`"
              :data-testid="`s21-result-${result.kind}`"
            >
              <DocRow
                v-if="result.kind === 'doc' && result.doc_slug"
                :slug="result.doc_slug"
                :title="result.title"
                :building-slug="result.building_slug"
                :heading="result.heading"
                :snippet="result.snippet"
              >
                <span class="tag">실험 문서</span>
                <span>{{ buildingName(result.building_slug, index) }}</span>
              </DocRow>
              <ConceptRow
                v-else
                :result="result"
                :building="buildingName(result.building_slug, index)"
              />
            </li>
          </ul>
        </section>
      </template>

      <template v-else>
        <Panel v-if="indexLoading" data-testid="s21-index-loading">
          <LoadingState label="문서 목록을 불러오는 중…" variant="skeleton" />
        </Panel>

        <Panel v-else-if="indexError" data-testid="s21-index-error">
          <ErrorState
            :error="indexError"
            title="문서 목록을 불러오지 못했어요"
            @retry="loadIndex"
          />
        </Panel>

        <Panel v-else-if="shownBuildings.length === 0" data-testid="s21-index-empty">
          <EmptyState
            title="아직 읽을 문서가 없어요"
            :description="
              building ? '다른 연구동의 문서를 먼저 읽어 보세요.' : '문서가 준비되면 여기에 모여요.'
            "
          >
            <template #action>
              <button
                v-if="building"
                type="button"
                class="btn btn-light"
                @click="selectBuilding(null)"
              >
                전체 보기
              </button>
              <RouterLink v-else to="/campus" class="btn btn-light">캠퍼스로 가기</RouterLink>
            </template>
          </EmptyState>
        </Panel>

        <section
          v-for="item in shownBuildings"
          v-else
          :key="item.slug"
          class="d-flex flex-column gap-3"
          :aria-labelledby="`s21-lab-${item.slug}`"
          data-testid="s21-lab"
        >
          <h2 :id="`s21-lab-${item.slug}`" class="section-title">{{ item.name }}</h2>
          <ul class="feed">
            <li v-for="doc in item.docs" :key="doc.slug">
              <DocRow :slug="doc.slug" :title="doc.title" :building-slug="item.slug">
                <span>{{ difficultyLabel(doc.difficulty) }}</span>
              </DocRow>
            </li>
          </ul>
        </section>
      </template>
    </div>
  </div>
</template>

<style scoped>
.library-accent {
  --accent: var(--color-building-library);
}

.search-field {
  position: relative;
  flex: 1 1 auto;
  min-width: 0;
}

.search-field > svg {
  position: absolute;
  top: 50%;
  left: 1rem;
  color: var(--color-ink-subtle);
  translate: 0 -50%;
}

.search-field > input {
  padding-left: 2.75rem;
  background-color: var(--color-card);
}
</style>
