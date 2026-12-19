import { fileURLToPath, URL } from "node:url";

import vue from "@vitejs/plugin-vue";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const backendPort = Number(env.BACKEND_PORT || 8000);
  const vitePort = Number(env.VITE_PORT || 5173);

  return {
    plugins: [vue()],
    resolve: {
      alias: {
        "@": fileURLToPath(new URL("./src", import.meta.url)),
      },
    },
    server: {
      port: Number.isFinite(vitePort) ? vitePort : 5173,
      strictPort: false,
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
