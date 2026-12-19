<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

const props = defineProps<{
  wrongCount: number;
  isAuthenticated: boolean;
  emailVerified: boolean;
  isAdvisorContext: boolean;
}>();

const mode = computed<"none" | "advisor_done" | "verified_wrong" | "unverified_wrong">(() => {
  if (!props.isAuthenticated) return "none";
  if (props.isAdvisorContext) return "advisor_done";
  if (props.wrongCount <= 0) return "none";
  return props.emailVerified ? "verified_wrong" : "unverified_wrong";
});
</script>

<template>
  <section
    v-if="mode !== 'none'"
    class="advisor-notice p-3 p-md-4"
    aria-label="지도교수 안내"
    data-testid="advisor-notice"
  >
    <div
      v-if="mode === 'advisor_done'"
      class="d-flex flex-wrap align-items-center justify-content-between gap-3"
      data-testid="advisor-notice-assignment"
    >
      <div class="d-flex flex-column gap-1">
        <h2 class="h6 mb-0 text-ink-strong">지도교수 과제 안내</h2>
        <p class="small text-ink mb-0">과제를 마쳤어요 — 과제함에서 완료 처리하세요.</p>
      </div>
      <RouterLink
        to="/campus/terminal/assignments"
        class="btn accent-btn advisor-cta"
        data-testid="advisor-t3-link"
      >
        단말기 과제함으로 →
      </RouterLink>
    </div>

    <div
      v-else-if="mode === 'verified_wrong'"
      class="d-flex flex-wrap align-items-center justify-content-between gap-3"
      data-testid="advisor-notice-verified"
    >
      <div class="d-flex flex-column gap-1">
        <h2 class="h6 mb-0 text-ink-strong">지도교수 복습 안내</h2>
        <p class="small text-ink mb-0">
          지도교수가 이 오답을 보고 복습 과제를 준비해요. 단말기 과제함에서 확인하세요.
        </p>
      </div>
      <RouterLink
        to="/campus/terminal/assignments"
        class="btn accent-btn advisor-cta"
        data-testid="advisor-t3-link"
      >
        단말기 과제함 보기 →
      </RouterLink>
    </div>

    <div
      v-else
      class="d-flex flex-wrap align-items-center justify-content-between gap-3"
      data-testid="advisor-notice-unverified"
    >
      <div class="d-flex flex-column gap-1">
        <h2 class="h6 mb-0 text-ink-strong">이메일 인증이 필요해요</h2>
        <p class="small text-ink mb-0">
          이메일 인증을 마치면 지도교수가 오답을 보고 복습 과제를 준비해 줘요.
        </p>
      </div>
      <RouterLink
        to="/auth/verify-email"
        class="btn btn-outline-light advisor-cta"
        data-testid="advisor-verify-link"
      >
        이메일 인증하기 →
      </RouterLink>
    </div>
  </section>
</template>

<style scoped>
.advisor-notice {
  background-color: color-mix(
    in srgb,
    var(--exp-accent, var(--color-building-os)) 10%,
    var(--color-card)
  );
  border: 1px solid
    color-mix(in srgb, var(--exp-accent, var(--color-building-os)) 45%, var(--color-line));
  border-radius: var(--panel-radius-sm);
}

.advisor-cta {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
}
</style>
