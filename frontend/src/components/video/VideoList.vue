<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { getConceptVideos } from "@/api/concepts";
import Panel from "@/components/Panel.vue";

export interface VideoConceptInput {
  slug: string;
  name: string;
}

interface ResolvedVideoItem {
  youtube_id: string;
  title: string;
  channel: string;
  conceptName: string;
}

const YOUTUBE_ID_RE = /^[A-Za-z0-9_-]{11}$/;
const MAX_CONCEPT_REQUESTS = 3;
const MAX_VIDEOS = 3;

const props = withDefaults(
  defineProps<{
    concepts: VideoConceptInput[];
    title?: string;
  }>(),
  {
    title: "관련 강의 영상",
  },
);

const loading = ref(false);
const hasError = ref(false);
const videos = ref<ResolvedVideoItem[]>([]);
const activeEmbedIds = ref<Record<string, boolean>>({});

let fetchSeq = 0;

const targetConcepts = computed(() => props.concepts.slice(0, MAX_CONCEPT_REQUESTS));
const conceptsKey = computed(() =>
  targetConcepts.value.map((c) => `${c.slug}:${c.name}`).join("|"),
);

const shouldShowSection = computed(() => hasError.value || videos.value.length > 0);

function thumbnailUrl(youtubeId: string): string {
  return `https://i.ytimg.com/vi/${youtubeId}/hqdefault.jpg`;
}

function embedUrl(youtubeId: string): string {
  return `https://www.youtube-nocookie.com/embed/${youtubeId}?autoplay=1`;
}

function activateEmbed(youtubeId: string): void {
  activeEmbedIds.value = {
    ...activeEmbedIds.value,
    [youtubeId]: true,
  };
}

async function loadVideos(): Promise<void> {
  const list = targetConcepts.value;
  const mySeq = ++fetchSeq;
  activeEmbedIds.value = {};
  hasError.value = false;

  if (list.length === 0) {
    videos.value = [];
    loading.value = false;
    return;
  }

  loading.value = true;
  const settled = await Promise.allSettled(
    list.map(async (concept) => ({
      conceptName: concept.name,
      items: await getConceptVideos(concept.slug),
    })),
  );
  if (mySeq !== fetchSeq) return;

  const seen = new Set<string>();
  const collected: ResolvedVideoItem[] = [];
  let succeededCount = 0;

  for (const outcome of settled) {
    if (outcome.status !== "fulfilled") continue;
    succeededCount += 1;
    for (const item of outcome.value.items) {
      if (!YOUTUBE_ID_RE.test(item.youtube_id)) continue;
      if (seen.has(item.youtube_id)) continue;
      seen.add(item.youtube_id);
      collected.push({
        youtube_id: item.youtube_id,
        title: item.title,
        channel: item.channel,
        conceptName: outcome.value.conceptName,
      });
      if (collected.length >= MAX_VIDEOS) break;
    }
    if (collected.length >= MAX_VIDEOS) break;
  }

  videos.value = collected;
  hasError.value = succeededCount === 0;
  loading.value = false;
}

watch(
  conceptsKey,
  () => {
    void loadVideos();
  },
  { immediate: true },
);
</script>

<template>
  <Panel
    v-if="shouldShowSection"
    as="section"
    class="video-section d-flex flex-column gap-3"
    :aria-label="title"
    data-testid="video-list"
  >
    <h2 class="h5 mb-0 text-ink-strong">{{ title }}</h2>

    <div
      v-if="hasError"
      class="video-error-box p-3 d-flex flex-wrap align-items-center justify-content-between gap-2"
      role="alert"
      data-testid="video-error"
    >
      <span class="small text-ink-muted">관련 강의 영상을 불러오지 못했어요.</span>
      <button
        type="button"
        class="btn btn-outline-light btn-sm video-retry-btn"
        data-testid="video-retry-btn"
        @click="loadVideos"
      >
        다시 시도
      </button>
    </div>

    <div v-else class="row g-3" data-testid="video-grid">
      <div
        v-for="video in videos"
        :key="video.youtube_id"
        class="col-12 col-md-6 col-lg-4"
        :data-testid="`video-card-${video.youtube_id}`"
      >
        <article class="video-card h-100 d-flex flex-column overflow-hidden">
          <div class="video-media ratio ratio-16x9">
            <iframe
              v-if="activeEmbedIds[video.youtube_id]"
              :src="embedUrl(video.youtube_id)"
              :title="video.title"
              allow="
                accelerometer;
                autoplay;
                clipboard-write;
                encrypted-media;
                gyroscope;
                picture-in-picture;
              "
              allowfullscreen
              referrerpolicy="strict-origin-when-cross-origin"
              class="video-iframe"
              :data-testid="`video-iframe-${video.youtube_id}`"
            />
            <button
              v-else
              type="button"
              class="video-thumb-btn p-0 border-0"
              :aria-label="`${video.title} 재생`"
              :data-testid="`video-play-${video.youtube_id}`"
              @click="activateEmbed(video.youtube_id)"
            >
              <img
                :src="thumbnailUrl(video.youtube_id)"
                :alt="video.title"
                loading="lazy"
                class="video-thumb-img w-100 h-100"
              />
              <span class="video-play-badge" aria-hidden="true">▶ 재생</span>
            </button>
          </div>

          <div class="p-3 d-flex flex-column gap-1 flex-grow-1">
            <span class="small text-ink-subtle" data-testid="video-concept">
              {{ video.conceptName }}
            </span>
            <h3 class="h6 mb-0 text-ink-strong" data-testid="video-title">
              {{ video.title }}
            </h3>
            <span class="small text-ink-muted mt-auto" data-testid="video-channel">
              {{ video.channel }}
            </span>
          </div>
        </article>
      </div>
    </div>
  </Panel>
</template>

<style scoped>
.video-error-box,
.video-card {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.video-retry-btn {
  min-height: 44px;
}

.video-media {
  background-color: var(--color-device);
}

.video-iframe {
  border: 0;
  width: 100%;
  height: 100%;
}

.video-thumb-btn {
  width: 100%;
  height: 100%;
  min-height: 44px;
  background-color: var(--color-device);
  cursor: pointer;
}

.video-thumb-img {
  object-fit: cover;
  display: block;
}

.video-play-badge {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  padding: 0.5rem 1rem;
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  border-radius: 999px;
  background-color: color-mix(in srgb, var(--color-base) 82%, transparent);
  border: 1px solid var(--color-ink-strong);
  color: var(--color-ink-strong);
  font-weight: 700;
  font-size: 0.9rem;
}

.video-thumb-btn:focus-visible {
  outline: 2px solid var(--color-building-os);
  outline-offset: -2px;
}
</style>
