<script setup lang="ts">
import { storeToRefs } from "pinia";
import { computed } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { isPlaceholderTarget } from "@/router/readiness";
import { useAuthStore } from "@/stores/auth";
import { useThemeStore } from "@/stores/theme";

/** 모든 화면 맨 위에 놓는 서비스 이름·낮밤 전환·로그인 줄. */
const SERVICE_NAME = import.meta.env.VITE_APP_NAME || "CS 실험 캠퍼스";

withDefaults(
  defineProps<{
    /** 캠퍼스 지도에서는 서비스 이름이 화면 제목이다. */
    brandAs?: "h1" | "span";
    /** 서비스 이름을 누르면 캠퍼스 지도로 간다. 나갈 때 묻는 화면에서는 끈다. */
    brandLink?: boolean;
  }>(),
  { brandAs: "span", brandLink: false },
);

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const themeStore = useThemeStore();
const { time } = storeToRefs(themeStore);

const myLabReady = computed(() => !isPlaceholderTarget(router, "/my-lab"));
/** 관리자에게만 보이는 길. 권한을 막는 것은 서버다. */
const isAdmin = computed(() => auth.isAuthenticated && auth.me?.role === "admin");
const themeLabel = computed(() =>
  time.value === "day" ? "밤 풍경으로 바꾸기" : "낮 풍경으로 바꾸기",
);

/** 로그인·가입 화면에서는 로그인 버튼이 필요 없다. */
const isAuthPage = computed(
  () => /^\/(login|signup)$/.test(route.path) || route.path.startsWith("/auth/"),
);
const loginTarget = computed(() => {
  const target = route.path === "/" ? "/campus" : route.fullPath;
  return `/login?redirect=${encodeURIComponent(target).replaceAll("%2F", "/")}`;
});
</script>

<template>
  <header
    class="app-header px-3 px-md-4 py-2 d-flex align-items-center justify-content-between gap-2"
    data-testid="app-header"
  >
    <component
      :is="brandLink ? RouterLink : 'div'"
      :to="brandLink ? '/campus' : undefined"
      class="app-header__brand d-flex align-items-center gap-2"
      data-testid="app-header-brand"
    >
      <span class="app-header__dot" aria-hidden="true" />
      <component
        :is="brandAs"
        class="h5 mb-0 fw-bold text-ink-strong text-truncate"
        data-testid="campus-service-name"
      >
        {{ SERVICE_NAME }}
      </component>
    </component>

    <nav class="app-header__nav d-flex align-items-center gap-2" aria-label="상단 메뉴">
      <button
        type="button"
        class="btn btn-outline-light btn-sm app-header__time"
        :aria-label="themeLabel"
        :title="themeLabel"
        data-testid="campus-time-toggle"
        @click="themeStore.toggle"
      >
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
          <path v-if="time === 'day'" d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z" />
          <template v-else>
            <circle cx="12" cy="12" r="4.5" />
            <path
              d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"
            />
          </template>
        </svg>
      </button>
      <RouterLink
        v-if="isAdmin"
        to="/admin"
        class="btn btn-outline-light btn-sm px-3 flex-shrink-0 app-header__admin"
        data-testid="app-header-admin"
      >
        관리자
      </RouterLink>
      <!-- 세션 복구가 끝나기 전에는 로그인·닉네임 모두 숨기고 같은 크기의 자리만 둔다(깜빡임 방지) -->
      <span
        v-if="!auth.initialized"
        class="btn btn-outline-light btn-sm px-3 campus-auth-placeholder"
        aria-hidden="true"
        data-testid="campus-auth-placeholder"
      >
        로그인
      </span>
      <template v-else-if="!auth.isAuthenticated">
        <RouterLink
          v-if="!isAuthPage"
          :to="loginTarget"
          class="btn btn-outline-light btn-sm px-3"
          data-testid="campus-login-link"
        >
          로그인
        </RouterLink>
      </template>
      <RouterLink
        v-else-if="myLabReady"
        to="/my-lab"
        class="btn btn-outline-light btn-sm px-3 app-header__user"
        data-testid="campus-mylab-link"
      >
        <span class="text-truncate">{{ auth.me?.nickname ?? "내 연구실" }}</span>
      </RouterLink>
      <span
        v-else
        class="app-header__user text-truncate small fw-semibold text-ink-strong px-2"
        data-testid="campus-nickname"
      >
        {{ auth.me?.nickname ?? "연구원" }}
      </span>
      <!-- 화면이 더하는 버튼 -->
      <slot />
    </nav>
  </header>
</template>

<style scoped>
.app-header {
  position: relative;
  z-index: 20;
  flex-shrink: 0;
  min-height: 3.75rem;
  background-color: var(--panel-bg);
  border-bottom: 1px solid var(--panel-border);
  backdrop-filter: blur(12px);
}

/* 좁은 화면에서 줄이 바뀌지 않게 닉네임부터 말줄임한다. */
.app-header__brand,
.app-header__nav,
.app-header__user {
  min-width: 0;
}

.app-header__user {
  max-width: 14rem;
}

.app-header__brand {
  flex-shrink: 0;
  max-width: 50%;
  min-height: var(--touch-min);
  text-decoration: none;
}

.app-header__dot {
  flex-shrink: 0;
  width: 0.6rem;
  height: 0.6rem;
  background-color: var(--color-live);
  border-radius: 50%;
}

.app-header__time {
  display: inline-grid;
  place-items: center;
  width: var(--touch-min);
  height: var(--touch-min);
  padding: 0;
}

.app-header__time svg {
  fill: none;
  stroke: currentcolor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

/* 관리자 화면은 데스크톱용이다. 좁은 화면에서는 닉네임·로그아웃 자리를 지키려고 숨긴다. */
@media (max-width: 575.98px) {
  .app-header__admin {
    display: none;
  }
}

.campus-auth-placeholder {
  visibility: hidden;
  pointer-events: none;
}
</style>
