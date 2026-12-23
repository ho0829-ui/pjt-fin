<script setup lang="ts">
import LeaveButton from "@/components/LeaveButton.vue";

interface Props {
  title: string;
  subtitle?: string;
}

defineProps<Props>();
</script>

<template>
  <section class="campus-backdrop stage">
    <article class="stage__card">
      <LeaveButton />
      <div class="stage__body">
        <header class="mb-4 pe-5">
          <h1 class="stage__title">{{ title }}</h1>
          <p v-if="subtitle" class="stage__lead mb-0">{{ subtitle }}</p>
        </header>

        <slot />

        <footer v-if="$slots.footer" class="mt-4">
          <slot name="footer" />
        </footer>
      </div>
    </article>
  </section>
</template>
