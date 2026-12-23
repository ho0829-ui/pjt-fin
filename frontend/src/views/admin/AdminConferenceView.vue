<script setup lang="ts">
import AdminFrame from "./AdminFrame.vue";
import SubmissionReviewPanel from "./SubmissionReviewPanel.vue";
</script>

<template>
  <AdminFrame
    title="학회 검수"
    description="연구원이 제출한 실험 설정을 보고 채택하거나 반려해요."
    data-testid="view-a2"
  >
    <SubmissionReviewPanel />
  </AdminFrame>
</template>
