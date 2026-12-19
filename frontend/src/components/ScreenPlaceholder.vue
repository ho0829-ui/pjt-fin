<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";

import type { ScreenOwner } from "@/router/routes";

interface Props {
  screenIds?: string[];
  title?: string;
  owner?: ScreenOwner;
  path?: string;
}

const props = defineProps<Props>();
const route = useRoute();

const resolvedScreenIds = computed(() => props.screenIds ?? route.meta.screenIds ?? []);
const resolvedTitle = computed(() => props.title ?? route.meta.title ?? "화면");
const resolvedOwner = computed(() => props.owner ?? route.meta.owner ?? "-");
const resolvedPath = computed(() => props.path ?? route.fullPath);
</script>

<template>
  <section class="container py-5" data-testid="screen-placeholder">
    <div class="panel p-4">
      <div class="d-flex flex-wrap align-items-center gap-2 mb-2">
        <span
          v-for="screenId in resolvedScreenIds"
          :key="screenId"
          class="badge text-bg-secondary font-mono"
        >
          {{ screenId }}
        </span>
        <span class="small text-ink-subtle font-mono">담당 {{ resolvedOwner }}</span>
      </div>
      <h1 class="h4 text-ink-strong mb-2">{{ resolvedTitle }}</h1>
      <p class="text-ink-muted mb-3">이 화면은 준비 중이에요.</p>
      <p class="small text-ink-subtle font-mono mb-0">{{ resolvedPath }}</p>
    </div>
  </section>
</template>
