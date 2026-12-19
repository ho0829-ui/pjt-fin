import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { compile } from "json-schema-to-typescript";
import prettier from "prettier";

const frontendDir = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const schemasDir = resolve(frontendDir, "..", "docs", "openapi", "schemas", "experiment-types");
const outputPath = resolve(frontendDir, "src", "simulators", "config.generated.ts");
const prettierConfigPath = resolve(frontendDir, ".prettierrc");

const SCHEMA_KEYS = [
  "cpu_scheduler",
  "url_journey",
  "db_index",
  "hash_table",
  "cache_toggle",
  "panel",
];

const HEADER = "/* 자동 생성 — 직접 수정 금지, `pnpm gen:config-types`로 갱신하세요. */\n\n";

/**
 * v1 openapi-typescript와 동일하게 default가 선언된 필드는 완성된 설정 타입에서 필수로 취급한다.
 * (부분 입력은 엔진에서 Partial<...Config>로 받는다.)
 */
function markDefaultedPropertiesRequired(node) {
  if (Array.isArray(node)) {
    return node.map(markDefaultedPropertiesRequired);
  }
  if (node === null || typeof node !== "object") {
    return node;
  }

  const copy = { ...node };
  if (copy.properties && typeof copy.properties === "object") {
    const required = new Set(Array.isArray(copy.required) ? copy.required : []);
    const nextProps = {};
    for (const [key, propSchema] of Object.entries(copy.properties)) {
      nextProps[key] = markDefaultedPropertiesRequired(propSchema);
      if (propSchema && typeof propSchema === "object" && "default" in propSchema) {
        required.add(key);
      }
    }
    copy.properties = nextProps;
    if (required.size > 0) {
      copy.required = [...required];
    }
  }
  if (copy.items) {
    copy.items = markDefaultedPropertiesRequired(copy.items);
  }
  for (const combiner of ["oneOf", "anyOf", "allOf"]) {
    if (Array.isArray(copy[combiner])) {
      copy[combiner] = copy[combiner].map(markDefaultedPropertiesRequired);
    }
  }
  return copy;
}

const prettierStyle = JSON.parse(readFileSync(prettierConfigPath, "utf8"));
const sections = [];

for (const key of SCHEMA_KEYS) {
  const schemaPath = resolve(schemasDir, `${key}.json`);
  const rawSchema = JSON.parse(readFileSync(schemaPath, "utf8"));
  const normalizedSchema = markDefaultedPropertiesRequired(rawSchema);
  const title = typeof rawSchema.title === "string" ? rawSchema.title : key;

  const ts = await compile(normalizedSchema, title, {
    additionalProperties: false,
    bannerComment: "",
    ignoreMinAndMaxItems: true,
    format: false,
  });
  sections.push(ts.trim());
}

const formatted = await prettier.format(`${HEADER}${sections.join("\n\n")}\n`, {
  ...prettierStyle,
  parser: "typescript",
});

mkdirSync(dirname(outputPath), { recursive: true });
writeFileSync(outputPath, formatted, "utf8");
console.log(`Generated ${outputPath}`);
