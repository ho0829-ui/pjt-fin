<script setup lang="ts">
import AdminFrame from "./AdminFrame.vue";
import ContentSyncPanel from "./ContentSyncPanel.vue";
</script>

<template>
  <AdminFrame
    title="콘텐츠 동기화"
    description="실험 글과 퀴즈를 데이터베이스와 검색 자료에 반영해요."
    data-testid="view-a3"
  >
    <ContentSyncPanel />
  </AdminFrame>
</template>
