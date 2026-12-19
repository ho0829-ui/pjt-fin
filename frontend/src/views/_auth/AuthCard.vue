<script setup lang="ts">
import Panel from "@/components/Panel.vue";

interface Props {
  title: string;
  subtitle?: string;
}

defineProps<Props>();
</script>

<template>
  <section class="container py-5 d-flex justify-content-center align-items-start">
    <div class="auth-card-shell w-100">
      <Panel as="article" class="p-4">
        <header class="mb-4">
          <h1 class="h4 text-ink-strong mb-1">{{ title }}</h1>
          <p v-if="subtitle" class="small text-ink-muted mb-0">{{ subtitle }}</p>
        </header>

        <slot />

        <footer v-if="$slots.footer" class="mt-4 pt-3 border-top border-line">
          <slot name="footer" />
        </footer>
      </Panel>
    </div>
  </section>
</template>

<style scoped>
.auth-card-shell {
  max-width: 420px;
}
</style>
