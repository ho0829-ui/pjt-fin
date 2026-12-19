<script setup lang="ts">
import { RouterLink, type RouteLocationRaw } from "vue-router";

import type { AdvisorAssignmentDetail } from "@/api/advisor";

defineProps<{
  mode: "loaded" | "unauthenticated" | "error" | "mismatch";
  assignment?: AdvisorAssignmentDetail | null;
  loginLink?: RouteLocationRaw;
}>();
</script>

<template>
  <aside
    class="assignment-banner p-3 mb-3 d-flex flex-column gap-1"
    role="region"
    aria-label="지도교수 과제"
    data-testid="assignment-banner"
  >
    <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
      <div class="d-flex flex-wrap align-items-center gap-2">
        <strong class="assignment-label small">지도교수 과제</strong>
        <span v-if="mode === 'loaded' && assignment" class="text-ink-strong small">
          {{ assignment.reason }}
        </span>
        <span v-else-if="mode === 'unauthenticated'" class="text-ink small">
          로그인하면 과제를 볼 수 있어요.
        </span>
        <span v-else-if="mode === 'mismatch'" class="text-ink small">
          이 실험의 과제가 아니에요. 기본 설정으로 실험을 열었어요.
        </span>
        <span v-else class="text-ink small">
          과제를 불러오지 못했어요. 기본 설정으로 실험을 열었어요.
        </span>
      </div>

      <RouterLink
        v-if="mode === 'unauthenticated' && loginLink"
        :to="loginLink"
        class="btn btn-outline-light btn-sm"
        data-testid="assignment-login-link"
      >
        로그인
      </RouterLink>
    </div>

    <p
      v-if="mode === 'loaded' && assignment?.misconception"
      class="small text-ink-muted mb-0"
      data-testid="assignment-misconception"
    >
      오개념 포인트: {{ assignment.misconception }}
    </p>
  </aside>
</template>

<style scoped>
.assignment-banner {
  background-color: color-mix(
    in srgb,
    var(--exp-accent, var(--color-building-os)) 14%,
    transparent
  );
  border: 1px solid color-mix(in srgb, var(--exp-accent, var(--color-building-os)) 50%, transparent);
  border-radius: var(--panel-radius-sm);
}

.assignment-label {
  color: var(--exp-accent, var(--color-building-os));
}
</style>
