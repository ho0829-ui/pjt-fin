<script setup lang="ts">
import AdminFrame from "./AdminFrame.vue";
import AiCheckPanel from "./AiCheckPanel.vue";
</script>

<template>
  <AdminFrame
    title="AI 연결"
    description="조교와 지도교수가 쓰는 AI가 잘 연결됐는지 확인해요."
    data-testid="view-a4"
  >
    <AiCheckPanel />
  </AdminFrame>
</template>
