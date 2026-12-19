<script setup lang="ts">
import Panel from "@/components/Panel.vue";

function reloadPage(): void {
  window.location.reload();
}
</script>

<template>
  <section class="container py-5" data-testid="view-e03">
    <Panel as="article">
      <p class="small font-mono text-ink-subtle mb-2">E03</p>
      <h1 class="h3 text-ink-strong mb-2">캠퍼스를 점검하고 있어요</h1>
      <p class="text-ink-muted mb-4">
        보다 안정적인 실험 환경을 위해 잠시 점검 중이에요. 잠시 후 새로고침해 주세요.
      </p>
      <button type="button" class="btn btn-light" @click="reloadPage">새로고침</button>
    </Panel>
  </section>
</template>
