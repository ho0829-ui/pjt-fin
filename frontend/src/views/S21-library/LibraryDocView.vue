<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import { getLibraryDoc, type LibraryDoc } from "@/api/library";
import BuildingScene from "@/components/BuildingScene.vue";
import MarkdownView from "@/components/markdown/MarkdownView.vue";
import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import VideoList from "@/components/video/VideoList.vue";
import { buildingColorVar } from "@/styles/tokens";
import ExperimentPicture from "@/views/S12-lab/ExperimentPicture.vue";
import { buildingAccentSlug, difficultyLabel } from "@/views/S12-lab/labHelpers";

import { buildLibraryQuery, httpsUrl } from "./libraryQuery";

const route = useRoute();
const router = useRouter();

const slug = computed(() => String(route.params.slug ?? ""));
const doc = ref<LibraryDoc | null>(null);
const loading = ref(true);
const notFound = ref(false);
const loadError = ref<ApiError | null>(null);

const bodyEl = ref<HTMLElement | null>(null);
const sections = ref<string[]>([]);

let loadSeq = 0;

/** 검색 결과에서 왔으면 그 결과로 돌아간다. */
const backTo = ((): string => {
  const state = router.options.history.state as { back?: unknown } | null;
  const back = state?.back;
  return typeof back === "string" && back.startsWith("/library?") ? back : "/library";
})();

const experimentPath = computed(() => `/experiments/${encodeURIComponent(slug.value)}`);
const tileStyle = computed(() => {
  const accent = buildingAccentSlug(doc.value?.building_slug);
  return accent ? { "--tile": buildingColorVar(accent) } : undefined;
});
const sources = computed(() =>
  (doc.value?.sources ?? []).map((source) => ({ ...source, href: httpsUrl(source.url) })),
);

function sectionHeadings(): HTMLElement[] {
  return [...(bodyEl.value?.querySelectorAll<HTMLElement>("h2") ?? [])];
}

function headingText(heading: HTMLElement): string {
  return (heading.textContent ?? "").trim();
}

function goToSection(position: number): void {
  const heading = sectionHeadings()[position];
  if (!heading) return;
  heading.tabIndex = -1;
  heading.scrollIntoView({ block: "start" });
  heading.focus({ preventScroll: true });
}

/** 주소의 `#절 제목`으로 간다. 제목이 없거나 겹치면 맨 위에 그대로 둔다. */
function goToLinkedSection(): void {
  const wanted = route.hash.slice(1).trim();
  if (wanted && sections.value.indexOf(wanted) === sections.value.lastIndexOf(wanted)) {
    goToSection(sections.value.indexOf(wanted));
  }
}

async function loadDoc(): Promise<void> {
  const seq = ++loadSeq;
  loading.value = true;
  notFound.value = false;
  loadError.value = null;
  doc.value = null;
  sections.value = [];
  try {
    const found = await getLibraryDoc(slug.value);
    if (seq !== loadSeq) return;
    doc.value = found;
  } catch (err: unknown) {
    if (seq !== loadSeq) return;
    const apiError = normalizeApiError(err);
    if (apiError.status === 404) notFound.value = true;
    else loadError.value = apiError;
    return;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }

  await nextTick();
  if (seq !== loadSeq) return;
  sections.value = sectionHeadings().map(headingText);
  // 목차가 그려지면 본문이 내려가므로 그 뒤에 옮긴다
  await nextTick();
  if (seq === loadSeq) goToLinkedSection();
}

watch(slug, () => void loadDoc(), { immediate: true });

onBeforeUnmount(() => {
  loadSeq += 1;
});
</script>

<template>
  <div class="page-shell library-accent" data-testid="view-s21-doc">
    <PageBar
      title="도서관"
      title-as="p"
      accent="var(--color-building-library)"
      :back-to="backTo"
      :back-label="/[?&]q=/.test(backTo) ? '검색 결과' : '문서 목록'"
      back-testid="s21-back"
    >
      <RouterLink v-if="doc" :to="experimentPath" class="btn btn-light" data-testid="s21-try">
        이 실험 해 보기
      </RouterLink>
    </PageBar>

    <BuildingScene place="library" />
    <div class="page-body page-body--read page-body--scene d-flex flex-column gap-4">
      <Panel v-if="loading" data-testid="s21-doc-loading">
        <LoadingState label="문서를 펼치는 중…" variant="skeleton" />
      </Panel>

      <Panel v-else-if="notFound" data-testid="s21-doc-not-found">
        <EmptyState
          title="문서를 찾을 수 없어요"
          description="아직 공개되지 않았거나 주소가 잘못된 문서예요."
        >
          <template #action>
            <RouterLink to="/library" class="btn btn-light" data-testid="s21-go-library">
              도서관으로 가기
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="loadError" data-testid="s21-doc-error">
        <ErrorState :error="loadError" title="문서를 불러오지 못했어요" @retry="loadDoc" />
      </Panel>

      <template v-else-if="doc">
        <Panel as="article" class="d-flex flex-column gap-4" data-testid="s21-doc">
          <header class="d-flex align-items-center gap-3">
            <span class="tile tile--lg" :style="tileStyle">
              <ExperimentPicture :slug="doc.slug" />
            </span>
            <div class="feed__text">
              <h1 class="doc-title mb-0" data-testid="s21-doc-title">{{ doc.title }}</h1>
              <div class="feed__meta">
                <span>{{ doc.building_name }}</span>
                <span>{{ difficultyLabel(doc.difficulty) }}</span>
              </div>
            </div>
          </header>

          <nav v-if="sections.length > 1" class="soft-box p-3" aria-label="목차">
            <ol class="toc" data-testid="s21-toc">
              <li v-for="(section, position) in sections" :key="position">
                <button type="button" class="toc__item" @click="goToSection(position)">
                  {{ section }}
                </button>
              </li>
            </ol>
          </nav>

          <div ref="bodyEl">
            <MarkdownView v-if="doc.content" :source="doc.content" class="doc-body" />
            <p v-else class="text-ink-muted mb-0">본문을 준비하고 있어요.</p>
          </div>

          <section v-if="sources.length > 0" aria-label="출처" data-testid="s21-doc-sources">
            <h2 class="h6 text-ink-muted mb-2">출처</h2>
            <ul class="list-unstyled d-flex flex-column gap-2 mb-0 small">
              <li
                v-for="(source, position) in sources"
                :key="position"
                class="d-flex flex-wrap align-items-center gap-2"
              >
                <a
                  v-if="source.href"
                  :href="source.href"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="source-link touch-target"
                  >{{ source.title }}<span class="visually-hidden"> (새 창)</span></a
                >
                <span v-else>{{ source.title }}</span>
                <span v-if="source.license" class="tag">{{ source.license }}</span>
              </li>
            </ul>
          </section>
        </Panel>

        <Panel
          v-if="doc.concepts.length > 0"
          as="section"
          class="d-flex flex-column gap-3"
          aria-label="관련 개념"
          data-testid="s21-doc-concepts"
        >
          <h2 class="section-title">관련 개념</h2>
          <div class="d-flex flex-wrap gap-2">
            <RouterLink
              v-for="concept in doc.concepts"
              :key="concept.id"
              :to="{ path: '/library', query: buildLibraryQuery(concept.name, null) }"
              class="btn btn-outline-light btn-sm"
            >
              {{ concept.name }}
            </RouterLink>
          </div>
        </Panel>

        <VideoList v-if="doc.videos.length > 0" :concepts="doc.concepts" />

        <RouterLink
          :to="experimentPath"
          class="btn btn-light align-self-center"
          data-testid="s21-try-bottom"
        >
          이 실험 해 보기
        </RouterLink>
      </template>
    </div>
  </div>
</template>

<style scoped>
.library-accent {
  --accent: var(--color-building-library);
  --exp-accent: var(--color-building-library);
}

.doc-title {
  color: var(--color-ink-strong);
  font-family: var(--font-body);
  font-size: clamp(1.5rem, 3vw, 1.875rem);
  font-weight: 800;
  line-height: 1.35;
  word-break: keep-all;
  overflow-wrap: anywhere;
}

.doc-body {
  font-size: 1.0625rem;
  overflow-wrap: anywhere;
}

/* 넓은 화면에서 위에 붙는 PageBar에 제목이 가리지 않게 한다. */
.doc-body :deep(h2) {
  scroll-margin-top: 6rem;
}

.doc-body :deep(h2:focus) {
  outline: none;
}

.toc {
  display: grid;
  margin: 0;
  padding-left: 1.5rem;
  color: var(--color-ink-muted);
}

.toc__item {
  min-height: var(--touch-min);
  padding: 0;
  color: var(--color-ink-strong);
  font-weight: 600;
  text-align: left;
  background: none;
  border: 0;
}

.toc__item:hover {
  text-decoration: underline;
}

.source-link {
  justify-content: flex-start;
  min-width: auto;
  color: var(--color-ink-strong);
}
</style>
