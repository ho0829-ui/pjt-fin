<script setup lang="ts">
const appName = import.meta.env.VITE_APP_NAME || "CS 실험 캠퍼스";
</script>

<template>
  <main class="container py-5">
    <h1 class="h4">{{ appName }}</h1>
  </main>
</template>
