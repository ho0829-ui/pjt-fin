<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";

import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";

import { ADMIN_MENU } from "./adminMenu";

/**
 * 관리자 화면 네 개의 공용 틀. 관리자가 아니면 내용(slot)을 만들지 않으므로 관리자 API도 부르지 않는다.
 * 여기서 가리는 것은 안내일 뿐이고, 실제로 막는 것은 서버(403)다.
 */
defineProps<{ title: string; description: string }>();

const route = useRoute();
const auth = useAuthStore();

const isAdmin = computed(() => auth.isAuthenticated && auth.me?.role === "admin");
const loginLink = computed(() => ({ path: "/login", query: { redirect: route.fullPath } }));
</script>

<template>
  <div class="page-shell admin-shell" data-testid="view-admin">
    <PageBar title="관리자" accent="var(--color-building-control-room)" />

    <div class="page-body">
      <Panel v-if="!auth.initialized" data-testid="admin-checking">
        <LoadingState label="로그인 상태를 확인하는 중…" />
      </Panel>

      <Panel v-else-if="!isAdmin" data-testid="admin-denied">
        <EmptyState
          title="관리자만 볼 수 있어요"
          :description="
            auth.isAuthenticated
              ? '지금 로그인한 계정은 관리자가 아니에요.'
              : '관리자 계정으로 로그인해 주세요.'
          "
        >
          <template #action>
            <div class="d-flex flex-wrap justify-content-center gap-2">
              <RouterLink
                v-if="!auth.isAuthenticated"
                :to="loginLink"
                class="btn btn-light"
                data-testid="admin-login"
              >
                로그인
              </RouterLink>
              <RouterLink to="/campus" class="btn btn-outline-light" data-testid="admin-home">
                홈으로 가기
              </RouterLink>
            </div>
          </template>
        </EmptyState>
      </Panel>

      <div v-else class="admin-grid">
        <nav class="admin-menu" aria-label="관리자 메뉴">
          <RouterLink
            v-for="item in ADMIN_MENU"
            :key="item.to"
            :to="item.to"
            class="admin-menu__link"
            active-class="is-active"
          >
            {{ item.label }}
          </RouterLink>
        </nav>
        <div class="admin-content d-flex flex-column gap-4">
          <div>
            <h2 class="section-title">{{ title }}</h2>
            <p class="text-ink-muted mb-0">{{ description }}</p>
          </div>
          <slot />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.admin-shell {
  --accent: var(--color-building-control-room);
}

.admin-grid {
  display: grid;
  gap: 1.5rem;
  max-width: 76rem;
  margin-inline: auto;
}

.admin-content {
  min-width: 0;
  word-break: keep-all;
  overflow-wrap: anywhere;
}

/* 좁은 화면에서는 네 칸이 모두 보이게 두 줄로 둔다. */
.admin-menu {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.25rem;
  align-self: start;
  padding: 0.375rem;
  background-color: var(--fill);
  border-radius: 1.25rem;
}

.admin-menu__link {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: var(--touch-min);
  padding: 0 1rem;
  color: var(--color-ink-muted);
  font-size: 0.9375rem;
  font-weight: 600;
  text-decoration: none;
  border-radius: 0.875rem;
}

.admin-menu__link:hover {
  color: var(--color-ink-strong);
}

.admin-menu__link.is-active {
  color: var(--color-on-accent);
  font-weight: 700;
  background-color: var(--accent);
}

@media (min-width: 576px) {
  .admin-menu {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

@media (min-width: 992px) {
  .admin-grid {
    grid-template-columns: 13rem minmax(0, 1fr);
  }

  .admin-menu {
    position: sticky;
    top: 5.5rem;
    grid-template-columns: 1fr;
  }

  .admin-menu__link {
    justify-content: flex-start;
  }
}
</style>
