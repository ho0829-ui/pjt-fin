import { resolve } from "node:path";
import { fileURLToPath, URL } from "node:url";

import vue from "@vitejs/plugin-vue";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => {
  const frontendDir = fileURLToPath(new URL(".", import.meta.url));
  const repoRootDir = resolve(frontendDir, "..");

  // 우선순위: 프로세스 환경 > frontend/.env*(빈 값 제외) > 루트 .env*
  const rootEnv = loadEnv(mode, repoRootDir, "");
  const frontendEnv = loadEnv(mode, frontendDir, "");
  const nonEmptyFrontendEnv = Object.fromEntries(
    Object.entries(frontendEnv).filter(([, value]) => value !== ""),
  );
  const env = { ...rootEnv, ...nonEmptyFrontendEnv };

  const backendPort = Number(env.BACKEND_PORT || 8000);
  const vitePort = Number(env.VITE_PORT || env.WEB_PORT || 5173);

  return {
    plugins: [vue()],
    resolve: {
      alias: {
        "@": fileURLToPath(new URL("./src", import.meta.url)),
      },
    },
    server: {
      port: Number.isFinite(vitePort) ? vitePort : 5173,
      strictPort: true,
      proxy: {
        "/api": {
          target: `http://localhost:${Number.isFinite(backendPort) ? backendPort : 8000}`,
          changeOrigin: true,
        },
        "/ws": {
          target: `ws://localhost:${Number.isFinite(backendPort) ? backendPort : 8000}`,
          ws: true,
          changeOrigin: true,
        },
      },
    },
    test: {
      environment: "jsdom",
      globals: false,
      include: ["src/**/*.test.ts"],
    },
  };
});
