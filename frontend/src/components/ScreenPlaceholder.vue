<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import BuildingScene from "@/components/BuildingScene.vue";
import LeaveButton from "@/components/LeaveButton.vue";
import type { ScreenOwner } from "@/router/routes";
import type { BuildingSlug } from "@/styles/tokens";

interface Props {
  screenIds?: string[];
  title?: string;
  owner?: ScreenOwner;
  path?: string;
  /** 개발용 정보(화면 ID·담당·경로)를 보일지. 기본은 개발 서버(`import.meta.env.DEV`)에서만. */
  showDevInfo?: boolean;
}

const props = withDefaults(defineProps<Props>(), {
  screenIds: undefined,
  title: undefined,
  owner: undefined,
  path: undefined,
  showDevInfo: () => import.meta.env.DEV,
});

const route = useRoute();
const router = useRouter();

const resolvedScreenIds = computed(() => props.screenIds ?? route.meta.screenIds ?? []);
const resolvedTitle = computed(() => props.title ?? route.meta.title ?? "화면");
const resolvedOwner = computed(() => props.owner ?? route.meta.owner ?? "-");
const resolvedPath = computed(() => props.path ?? route.fullPath);
/** 주소에 맞는 건물 사진. 건물이 정해지지 않은 화면은 공사 중인 건물을 보인다. */
const PLACES: readonly [string, BuildingSlug][] = [
  ["/library", "library"],
  ["/control-room", "control-room"],
  ["/conference", "conference"],
  ["/golden-bell", "hall"],
  ["/admin/golden-bell", "hall"],
  ["/admin/conference", "conference"],
  ["/admin", "control-room"],
];
const place = computed<BuildingSlug>(
  () => PLACES.find(([prefix]) => resolvedPath.value.startsWith(prefix))?.[1] ?? "interview-hall",
);
const isTerminal = computed(() => route.meta.layout === "terminal");

/** 앱 안에서 이전 화면이 있을 때만 "이전 화면"을 보인다(외부 링크·주소창 직접 진입이면 숨김). */
const canGoBack = computed(() => {
  // route에 의존시켜 화면이 바뀔 때마다 다시 읽는다.
  void route.fullPath;
  const state = router.options.history.state as { back?: unknown } | null;
  return typeof state?.back === "string" && state.back !== "";
});

function goBack(): void {
  router.back();
}
</script>

<template>
  <section
    class="screen-placeholder"
    :class="isTerminal ? 'screen-placeholder--terminal py-2' : 'campus-backdrop stage'"
    aria-labelledby="screen-placeholder-title"
    data-testid="screen-placeholder"
  >
    <div :class="isTerminal ? 'panel' : 'stage__card'">
      <LeaveButton v-if="!isTerminal" />
      <div v-if="!isTerminal" class="stage__picture">
        <BuildingScene :place="place" variant="card" />
      </div>
      <div class="stage__body d-flex flex-column gap-4">
        <div>
          <span class="tag tag--wait mb-2">준비 중</span>
          <h1 id="screen-placeholder-title" class="stage__title">
            {{ resolvedTitle }}
          </h1>
          <p class="text-ink-muted mb-0" data-testid="screen-placeholder-message">
            아직 준비 중인 기능이에요.
          </p>
        </div>

        <div class="d-grid gap-2">
          <RouterLink
            to="/campus"
            class="btn btn-light touch-btn"
            data-testid="screen-placeholder-campus"
          >
            캠퍼스로 가기
          </RouterLink>
          <button
            v-if="canGoBack"
            type="button"
            class="btn btn-outline-light touch-btn"
            data-testid="screen-placeholder-back"
            @click="goBack"
          >
            이전 화면
          </button>
        </div>

        <div
          v-if="showDevInfo"
          class="screen-placeholder__dev d-flex flex-wrap align-items-center gap-2 pt-2"
          data-testid="screen-placeholder-dev"
        >
          <span v-for="screenId in resolvedScreenIds" :key="screenId" class="tag font-mono">
            {{ screenId }}
          </span>
          <span class="small text-ink-subtle font-mono">담당 {{ resolvedOwner }}</span>
          <span class="small text-ink-subtle font-mono text-break">{{ resolvedPath }}</span>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.screen-placeholder--terminal {
  width: 100%;
}
</style>
