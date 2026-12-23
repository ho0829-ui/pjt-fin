<script setup lang="ts">
import { LOGO_WORD_PATH, SERVICE_NAME } from "@/brand";

/**
 * 서비스 로고. 네모 넷은 연구동 네 곳이고, 떨어져 나간 주황 칸이 "원정"이다.
 * 크기는 글자 크기(em)를 따른다. 글자는 그림이라 화면 낭독기에는 이름을 따로 읽어 준다.
 */
</script>

<template>
  <span class="service-logo" data-testid="service-logo">
    <svg class="service-logo__mark" viewBox="4 4 60 60" aria-hidden="true">
      <path class="service-logo__blue" d="M4 12h24v24H4z" />
      <path class="service-logo__green" d="M4 40h24v24H4z" />
      <path class="service-logo__purple" d="M32 40h24v24H32z" />
      <path class="service-logo__orange" d="M40 4h24v24H40z" />
    </svg>
    <svg class="service-logo__word" viewBox="40 30 2560 960" aria-hidden="true">
      <path fill="currentColor" :d="LOGO_WORD_PATH" />
    </svg>
    <span class="visually-hidden">{{ SERVICE_NAME }}</span>
  </span>
</template>

<style scoped>
.service-logo {
  display: inline-flex;
  gap: 0.35em;
  align-items: center;
  color: var(--logo-word);
}

.service-logo__mark {
  flex-shrink: 0;
  width: 1.05em;
  height: 1.05em;
}

.service-logo__word {
  flex-shrink: 0;
  width: 2.667em;
  height: 1em;
}

.service-logo__blue {
  fill: var(--logo-blue);
}

.service-logo__green {
  fill: var(--logo-green);
}

.service-logo__purple {
  fill: var(--logo-purple);
}

.service-logo__orange {
  fill: var(--logo-orange);
}
</style>
