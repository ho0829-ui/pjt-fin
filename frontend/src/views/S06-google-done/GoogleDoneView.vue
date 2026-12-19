<script setup lang="ts">
import { onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";

import { googleExchange } from "@/api/auth";
import { normalizeApiError } from "@/api/errors";
import LoadingState from "@/components/states/LoadingState.vue";
import { useAuthStore } from "@/stores/auth";
import AuthCard from "@/views/_auth/AuthCard.vue";
import type { AuthNoticeCode } from "@/views/_auth/notices";
import { consumeAuthRedirect } from "@/views/_auth/redirect";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

let started = false;

async function redirectToLogin(notice: AuthNoticeCode, message?: string): Promise<void> {
  const state: Record<string, string> = { authNotice: notice };
  if (notice === "GOOGLE_FORBIDDEN" && message) {
    state.authNoticeMessage = message;
  }
  const savedRedirect = consumeAuthRedirect("");
  await router.replace({
    name: "S02",
    query: savedRedirect ? { redirect: savedRedirect } : undefined,
    state,
  });
}

onMounted(async () => {
  if (started) return;
  started = true;

  const oauthError = typeof route.query.error === "string" ? route.query.error.trim() : "";
  const code = typeof route.query.code === "string" ? route.query.code.trim() : "";
  const state = typeof route.query.state === "string" ? route.query.state.trim() : "";

  if (Object.keys(route.query).length > 0) {
    await router.replace({ path: route.path, query: {} });
  }

  if (oauthError || !code || !state) {
    await redirectToLogin("GOOGLE_CANCELED");
    return;
  }

  try {
    const { session, created } = await googleExchange(code, state);
    auth.setSession(session);
    const savedRedirect = consumeAuthRedirect("/campus");
    if (created) {
      await router.replace("/campus/terminal/onboarding");
    } else {
      await router.replace(savedRedirect);
    }
  } catch (rawErr) {
    const err = normalizeApiError(rawErr);
    if (err.code === "CANCELED") {
      return;
    }
    if (err.status === 409 || err.code === "EMAIL_TAKEN") {
      await redirectToLogin("GOOGLE_EMAIL_TAKEN");
      return;
    }
    if (err.status === 403 || err.code === "FORBIDDEN") {
      await redirectToLogin("GOOGLE_FORBIDDEN", err.message);
      return;
    }
    if (err.status === 400 || err.code === "VALIDATION_FAILED") {
      await redirectToLogin("GOOGLE_STATE");
      return;
    }
    if (err.status === 503 || err.code === "SERVICE_UNAVAILABLE") {
      await redirectToLogin("GOOGLE_UNAVAILABLE");
      return;
    }
    await redirectToLogin("GOOGLE_FAILED");
  }
});
</script>

<template>
  <AuthCard title="Google 로그인" data-testid="view-s06">
    <LoadingState label="Google 계정을 확인하고 있어요…" />
  </AuthCard>
</template>
