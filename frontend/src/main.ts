import { createApp } from "vue";
import { createPinia } from "pinia";

import "./styles/main.css";
import App from "./App.vue";
import { router } from "./router";
import { useAuthStore } from "./stores/auth";
import { useThemeStore } from "./stores/theme";

const app = createApp(App);
const pinia = createPinia();

app.use(pinia);
app.use(router);

// 첫 화면을 그리기 전에 테마를 정한다.
useThemeStore(pinia);

// 앱 시작 시 1회 refresh로 세션 복구 시도. 실패하면 비로그인 상태로 조용히 진행한다.
void useAuthStore(pinia).restoreSession();

app.mount("#app");
