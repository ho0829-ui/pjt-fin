<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useId } from "vue";

import { getConceptVideos } from "@/api/concepts";
import type { LibrarySearchResult } from "@/api/library";
import { LoadingState } from "@/components/states";
import VideoList from "@/components/video/VideoList.vue";

import { httpsUrl } from "./libraryQuery";

/** 위키백과 개념 요약 한 줄. CC BY-SA라서 출처와 라이선스를 항상 함께 보여 준다. */
const props = defineProps<{ result: LibrarySearchResult; building: string | null }>();

const videosId = useId();
const open = ref(false);
const videos = ref<"idle" | "loading" | "ready" | "empty" | "error">("idle");
let disposed = false;

const sourceUrl = computed(() => httpsUrl(props.result.source_url));
const sourceLabel = computed(() =>
  sourceUrl.value && new URL(sourceUrl.value).hostname.startsWith("en.")
    ? "위키백과(영문)"
    : "위키백과",
);
const videoConcepts = computed(() => [
  { slug: props.result.concept_slug ?? "", name: props.result.title },
]);

/** VideoList는 영상이 없으면 아무것도 그리지 않는다. 있는지 먼저 보고 없으면 없다고 말한다. */
async function loadVideos(): Promise<void> {
  videos.value = "loading";
  try {
    const items = await getConceptVideos(props.result.concept_slug ?? "");
    if (disposed) return;
    videos.value = items.length > 0 ? "ready" : "empty";
  } catch {
    if (!disposed) videos.value = "error";
  }
}

function toggleVideos(): void {
  open.value = !open.value;
  if (open.value && (videos.value === "idle" || videos.value === "error")) void loadVideos();
}

onBeforeUnmount(() => {
  disposed = true;
});
</script>

<template>
  <div class="feed__row align-items-start">
    <span class="tile" aria-hidden="true">{{ [...result.title][0] }}</span>
    <div class="feed__text">
      <h2 class="feed__title" data-testid="s21-concept-title">{{ result.title }}</h2>
      <p class="snippet text-ink mb-0" data-testid="s21-snippet">{{ result.snippet }}</p>
      <div class="feed__meta">
        <span class="tag">개념</span>
        <span v-if="building">{{ building }}</span>
        <span data-testid="s21-attribution">
          출처:
          <a
            v-if="sourceUrl"
            :href="sourceUrl"
            target="_blank"
            rel="noopener noreferrer"
            class="source-link touch-target"
            data-testid="s21-source"
            >{{ sourceLabel }}<span class="visually-hidden"> (새 창)</span></a
          >
          <template v-else>{{ sourceLabel }}</template>
          ({{ result.license }})
        </span>
      </div>
      <button
        type="button"
        class="btn btn-outline-light btn-sm align-self-start mt-2"
        :aria-expanded="open"
        :aria-controls="videosId"
        data-testid="s21-videos-toggle"
        @click="toggleVideos"
      >
        {{ open ? "강의 영상 닫기" : "강의 영상 보기" }}
      </button>
      <div v-if="open" :id="videosId" class="mt-2" data-testid="s21-videos">
        <LoadingState v-if="videos === 'loading'" label="강의 영상을 찾는 중…" />
        <p v-else-if="videos === 'empty'" class="small text-ink-muted mb-0" role="status">
          아직 이 개념의 강의 영상이 없어요.
        </p>
        <div
          v-else-if="videos === 'error'"
          class="d-flex flex-wrap align-items-center gap-2"
          role="alert"
        >
          <span class="small text-ink-muted">강의 영상을 불러오지 못했어요.</span>
          <button
            type="button"
            class="btn btn-outline-light btn-sm"
            data-testid="s21-videos-retry"
            @click="loadVideos"
          >
            다시 시도
          </button>
        </div>
        <VideoList v-else :concepts="videoConcepts" title="강의 영상" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.snippet {
  font-size: 0.9375rem;
  overflow-wrap: anywhere;
}

.source-link {
  justify-content: flex-start;
  min-width: auto;
  color: var(--color-ink-strong);
}
</style>
