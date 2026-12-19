import { mkdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { compile } from "json-schema-to-typescript";
import prettier from "prettier";

const scriptPath = fileURLToPath(import.meta.url);
const frontendDir = resolve(dirname(scriptPath), "..");
const schemasDir = resolve(frontendDir, "..", "docs", "openapi", "schemas", "experiment-types");
const outputPath = resolve(frontendDir, "src", "simulators", "config.generated.ts");

const SCHEMA_KEYS = [
  "cpu_scheduler",
  "url_journey",
  "db_index",
  "hash_table",
  "cache_toggle",
  "panel",
];

const HEADER = "/* 자동 생성 — 직접 수정 금지, `pnpm gen:config-types`로 갱신하세요. */\n\n";

const UNSUPPORTED_SCHEMA_KEYWORDS = [
  "$defs",
  "definitions",
  "prefixItems",
  "patternProperties",
  "if",
  "then",
  "else",
];

/**
 * v1 openapi-typescript와 동일하게 default가 선언된 필드는 완성된 설정 타입에서 필수로 취급한다.
 * (부분 입력은 엔진에서 Partial<...Config>로 받는다.)
 * 따라가지 않는 JSON Schema 키워드가 등장하면 잘못된 선택 타입 생성을 막기 위해 예외를 던진다.
 */
export function markDefaultedPropertiesRequired(node, path = "$") {
  if (Array.isArray(node)) {
    return node.map((item, idx) => markDefaultedPropertiesRequired(item, `${path}[${idx}]`));
  }
  if (node === null || typeof node !== "object") {
    return node;
  }

  for (const keyword of UNSUPPORTED_SCHEMA_KEYWORDS) {
    if (keyword in node) {
      throw new Error(
        `지원하지 않는 스키마 키워드: ${path}.${keyword} (markDefaultedPropertiesRequired에서 처리 필요)`,
      );
    }
  }
  if (
    "additionalProperties" in node &&
    node.additionalProperties !== null &&
    typeof node.additionalProperties === "object"
  ) {
    throw new Error(
      `지원하지 않는 스키마 키워드: ${path}.additionalProperties (객체 스키마는 markDefaultedPropertiesRequired에서 처리 필요)`,
    );
  }

  const copy = { ...node };
  if (copy.properties && typeof copy.properties === "object") {
    const required = new Set(Array.isArray(copy.required) ? copy.required : []);
    const nextProps = {};
    for (const [key, propSchema] of Object.entries(copy.properties)) {
      nextProps[key] = markDefaultedPropertiesRequired(propSchema, `${path}.properties.${key}`);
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
    copy.items = markDefaultedPropertiesRequired(copy.items, `${path}.items`);
  }
  for (const combiner of ["oneOf", "anyOf", "allOf"]) {
    if (Array.isArray(copy[combiner])) {
      copy[combiner] = copy[combiner].map((sub, idx) =>
        markDefaultedPropertiesRequired(sub, `${path}.${combiner}[${idx}]`),
      );
    }
  }
  return copy;
}

/**
 * 생성된 TS 섹션에서 export interface / export type 이름을 추출한다.
 */
export function extractExportedTypeNames(section) {
  const names = [];
  for (const match of section.matchAll(/^export (?:interface|type) (\w+)/gm)) {
    names.push(match[1]);
  }
  return names;
}

/**
 * 스키마 간·내부에서 같은 이름의 export interface/type이 충돌하면 선언 병합 대신 예외를 던진다.
 */
export function assertUniqueExportedTypeNames(exportedNames, section, schemaKey) {
  for (const name of extractExportedTypeNames(section)) {
    const prev = exportedNames.get(name);
    if (prev !== undefined) {
      throw new Error(
        `생성 타입 이름 충돌: "${name}" (${prev}.json, ${schemaKey}.json — title을 고유하게 지정하세요)`,
      );
    }
    exportedNames.set(name, schemaKey);
  }
}

export async function generateConfigTypes() {
  const prettierStyle = (await prettier.resolveConfig(outputPath)) ?? {};
  const sections = [];
  const exportedNames = new Map();

  for (const key of SCHEMA_KEYS) {
    const schemaPath = resolve(schemasDir, `${key}.json`);
    const rawSchema = JSON.parse(readFileSync(schemaPath, "utf8"));
    const normalizedSchema = markDefaultedPropertiesRequired(rawSchema, key);
    const title = typeof rawSchema.title === "string" ? rawSchema.title : key;

    const ts = await compile(normalizedSchema, title, {
      cwd: schemasDir,
      additionalProperties: false,
      bannerComment: "",
      ignoreMinAndMaxItems: true,
      format: false,
    });
    const trimmed = ts.trim();
    assertUniqueExportedTypeNames(exportedNames, trimmed, key);
    sections.push(trimmed);
  }

  const formatted = await prettier.format(`${HEADER}${sections.join("\n\n")}\n`, {
    ...prettierStyle,
    parser: "typescript",
  });

  mkdirSync(dirname(outputPath), { recursive: true });
  writeFileSync(outputPath, formatted, "utf8");
  console.log(`Generated ${outputPath}`);
}

const isDirectRun =
  typeof process.argv[1] === "string" && realpathSync(process.argv[1]) === realpathSync(scriptPath);

if (isDirectRun) {
  await generateConfigTypes();
}
