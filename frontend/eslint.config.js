import { defineConfigWithVueTs, vueTsConfigs } from "@vue/eslint-config-typescript";
import prettierConfig from "eslint-config-prettier";
import pluginVue from "eslint-plugin-vue";

export default defineConfigWithVueTs(
  {
    name: "app/ignores",
    ignores: ["**/dist/**", "**/coverage/**", "src/api/schema.d.ts", "public/decoders/**"],
  },
  pluginVue.configs["flat/recommended"],
  vueTsConfigs.recommended,
  prettierConfig,
  {
    name: "app/rules",
    rules: {
      "vue/multi-word-component-names": "off",
    },
  },
);
