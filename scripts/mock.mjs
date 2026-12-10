import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

const rootDir = resolve(import.meta.dirname, "..");
const envPath = resolve(rootDir, ".env");

function readMockPort() {
  if (process.env.MOCK_PORT) {
    return process.env.MOCK_PORT;
  }
  if (existsSync(envPath)) {
    const content = readFileSync(envPath, "utf-8");
    for (const rawLine of content.split(/\r?\n/)) {
      const line = rawLine.trim();
      if (!line || line.startsWith("#")) continue;
      const match = /^MOCK_PORT=(.+)$/.exec(line);
      if (match) {
        return match[1].trim().replace(/^['"]|['"]$/g, "");
      }
    }
  }
  return "4010";
}

const port = readMockPort();
const specPath = resolve(rootDir, "docs/openapi/core.yaml");
const prismBin = resolve(rootDir, "node_modules/.bin/prism");

console.log(`Starting Prism mock server on http://127.0.0.1:${port} (${specPath})`);

const child = spawn(prismBin, ["mock", "-h", "127.0.0.1", "-p", port, specPath], {
  stdio: "inherit",
});

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => {
    if (!child.killed) {
      child.kill(signal);
    }
  });
}

child.on("error", (err) => {
  console.error(`Failed to start Prism mock server: ${err.message}`);
  process.exit(1);
});

child.on("exit", (code, signal) => {
  if (signal) {
    process.exit(0);
  }
  process.exit(code ?? 0);
});
