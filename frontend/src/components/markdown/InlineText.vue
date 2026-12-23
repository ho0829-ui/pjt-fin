<script lang="ts">
import { defineComponent, h, type PropType } from "vue";

import { parseInlineText } from "./inlineText";

/** 퀴즈 문항·선택지·힌트·해설처럼 한 줄짜리 문구에서 `코드`와 **굵게**만 꾸며 보여 준다. */
export default defineComponent({
  name: "InlineText",
  props: { text: { type: String as PropType<string | null>, default: "" } },
  setup(props) {
    // 조각 사이에 빈칸이 생기지 않게 템플릿 대신 렌더 함수로 이어 붙인다.
    return () =>
      h(
        "span",
        parseInlineText(props.text ?? "").map(({ bold, parts }) => {
          const inner = parts.map(({ text, code }) =>
            code ? h("code", { class: "inline-code" }, text) : text,
          );
          return bold ? h("strong", inner) : inner;
        }),
      );
  },
});
</script>

<style scoped>
.inline-code {
  padding: 0.05em 0.3em;
  color: inherit;
  font-size: 0.92em;
  background-color: color-mix(in srgb, currentColor 9%, transparent);
  border-radius: 0.375rem;
  overflow-wrap: anywhere;
}
</style>
