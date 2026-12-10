import { fileURLToPath, URL } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

// 포트·모드는 저장소 루트 .env (worktree마다 scripts/setup-worktree.sh가 슬롯별로 적는다)
const rootDir = fileURLToPath(new URL("../..", import.meta.url));

export default defineConfig(({ mode }) => {
  // 접두어 "" = 모든 키를 읽는다. 이 값들은 설정 파일(Node)에서만 쓰고 브라우저 번들에는 넣지 않는다
  const env = loadEnv(mode, rootDir, "");
  const port = (key: string, fallback: number) => Number(env[key] ?? fallback);

  const apiTarget =
    env.API_MODE === "real"
      ? `http://127.0.0.1:${port("CORE_PORT", 8000)}`
      : `http://127.0.0.1:${port("MOCK_PORT", 4010)}`;

  return {
    // 브라우저에 노출되는 값은 VITE_ 접두어만 (루트 .env의 비밀값은 노출되지 않는다)
    envDir: rootDir,
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
    },
    server: {
      port: port("WEB_PORT", 5173),
      strictPort: true,
      // 운영(CloudFront 경로 분기)과 같은 출처를 만든다 — 02-architecture.md
      // 키 끝의 "/"가 중요: 접두어 일치라서 "/ai"면 "/airport" 같은 프론트 경로도 넘어간다 (CloudFront "/ai/*"와 같게)
      proxy: {
        "/api/": { target: apiTarget, changeOrigin: true },
        "/ai/": { target: `http://127.0.0.1:${port("AI_PORT", 8001)}`, changeOrigin: true },
        "/rt/": { target: `ws://127.0.0.1:${port("RT_PORT", 8002)}`, ws: true, changeOrigin: true },
      },
    },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/test/setup.ts"],
      css: false,
    },
  };
});
