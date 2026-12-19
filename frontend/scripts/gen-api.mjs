import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontendDir = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const backendDir = resolve(frontendDir, "..", "backend");
const outputPath = resolve(frontendDir, "src", "api", "schema.d.ts");
const tempDir = mkdtempSync(join(tmpdir(), "cs-campus-openapi-"));
const schemaFile = join(tempDir, "schema.yml");

const require = createRequire(import.meta.url);
const openapiPkgPath = require.resolve("openapi-typescript/package.json");
const openapiPkg = JSON.parse(readFileSync(openapiPkgPath, "utf8"));
const openapiBinRel =
  typeof openapiPkg.bin === "string" ? openapiPkg.bin : openapiPkg.bin["openapi-typescript"];
const openapiCli = resolve(dirname(openapiPkgPath), openapiBinRel);

const HEADER = "/* 자동 생성 — 직접 수정 금지, `pnpm gen:api`로 갱신하세요. */\n\n";

try {
  execFileSync(
    "uv",
    ["run", "python", "manage.py", "spectacular", "--file", schemaFile, "--validate"],
    {
      cwd: backendDir,
      stdio: "inherit",
    },
  );

  execFileSync(process.execPath, [openapiCli, schemaFile, "-o", outputPath], {
    cwd: frontendDir,
    stdio: "inherit",
  });

  const generated = readFileSync(outputPath, "utf8");
  writeFileSync(outputPath, `${HEADER}${generated}`, "utf8");
  console.log(`Generated ${outputPath}`);
} finally {
  rmSync(tempDir, { recursive: true, force: true });
}
