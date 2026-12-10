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

const rawPort = readMockPort();
if (!/^\d+$/.test(rawPort)) {
  console.error(`Invalid MOCK_PORT: ${rawPort}`);
  process.exit(1);
}
const corePort = Number.parseInt(rawPort, 10);
if (corePort < 1 || corePort > 65534) {
  console.error(`Invalid MOCK_PORT: ${rawPort} (must be between 1 and 65534)`);
  process.exit(1);
}
const aiPort = corePort + 1;

const prismBin = resolve(rootDir, "node_modules/.bin/prism");
const targets = [
  { name: "core", port: corePort, specPath: resolve(rootDir, "docs/openapi/core.yaml") },
  { name: "ai", port: aiPort, specPath: resolve(rootDir, "docs/openapi/ai.yaml") },
];

const children = [];
const exitedChildren = new Set();
let shuttingDown = false;
let terminationSignal = null;
let firstExit = null;
let forceKillTimer = null;

function finalizeExit() {
  if (forceKillTimer) {
    clearTimeout(forceKillTimer);
    forceKillTimer = null;
  }
  if (terminationSignal) {
    process.removeAllListeners(terminationSignal);
    process.kill(process.pid, terminationSignal);
    return;
  }
  if (firstExit?.signal) {
    process.removeAllListeners(firstExit.signal);
    process.kill(process.pid, firstExit.signal);
    return;
  }
  process.exit(firstExit?.code ?? 0);
}

function stopChildren(signal) {
  for (const child of children) {
    if (!exitedChildren.has(child) && child.pid !== undefined) {
      try {
        child.kill(signal);
      } catch {
        // Already exited.
      }
    }
  }
  if (!forceKillTimer) {
    forceKillTimer = setTimeout(() => {
      for (const child of children) {
        if (!exitedChildren.has(child) && child.pid !== undefined) {
          try {
            child.kill("SIGKILL");
          } catch {
            // Already exited.
          }
        }
      }
    }, 5000);
    forceKillTimer.unref();
  }
}

for (const { name, port, specPath } of targets) {
  console.log(`Starting Prism ${name} mock server on http://127.0.0.1:${port} (${specPath})`);
  const child = spawn(prismBin, ["mock", "-h", "127.0.0.1", "-p", String(port), specPath], {
    stdio: "inherit",
  });
  children.push(child);

  child.on("error", (err) => {
    console.error(`Failed to start Prism ${name} mock server:`, err);
    exitedChildren.add(child);
    if (!shuttingDown) {
      shuttingDown = true;
      firstExit = { code: 1, signal: null };
      stopChildren("SIGTERM");
    }
    if (exitedChildren.size === targets.length) {
      finalizeExit();
    }
  });

  child.on("exit", (code, signal) => {
    exitedChildren.add(child);
    if (!shuttingDown) {
      shuttingDown = true;
      firstExit = { code, signal };
      stopChildren("SIGTERM");
    }
    if (exitedChildren.size === targets.length) {
      finalizeExit();
    }
  });
}

for (const sig of ["SIGINT", "SIGTERM"]) {
  process.on(sig, () => {
    if (shuttingDown) return;
    shuttingDown = true;
    terminationSignal = sig;
    stopChildren(sig);
    if (exitedChildren.size === targets.length) {
      finalizeExit();
    }
  });
}
