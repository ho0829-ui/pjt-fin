import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import { nextTick } from "vue";

import HintLevelPicker from "./HintLevelPicker.vue";

describe("HintLevelPicker", () => {
  it("1·2단계는 바로 고르고 aria-pressed로 현재 단계를 알린다", async () => {
    const wrapper = mount(HintLevelPicker, { props: { modelValue: 1 } });
    expect(wrapper.find("[data-testid='hint-level-1']").attributes("aria-pressed")).toBe("true");

    await wrapper.find("[data-testid='hint-level-2']").trigger("click");
    expect(wrapper.emitted("update:modelValue")).toEqual([[2]]);
    expect(wrapper.find("[data-testid='hint-level-confirm']").exists()).toBe(false);
  });

  it("3단계는 확인 창을 띄우고, '정답 보기'를 눌러야만 선택된다", async () => {
    const wrapper = mount(HintLevelPicker, { props: { modelValue: 1 }, attachTo: document.body });

    await wrapper.find("[data-testid='hint-level-3']").trigger("click");
    await nextTick();
    expect(wrapper.emitted("update:modelValue")).toBeUndefined();
    expect(wrapper.find("[data-testid='hint-level-confirm']").exists()).toBe(true);
    expect(document.activeElement).toBe(
      wrapper.find("[data-testid='hint-level-confirm-yes']").element,
    );

    await wrapper.find("[data-testid='hint-level-confirm-yes']").trigger("click");
    expect(wrapper.emitted("update:modelValue")).toEqual([[3]]);
    expect(wrapper.find("[data-testid='hint-level-confirm']").exists()).toBe(false);
    wrapper.unmount();
  });

  it("취소·Esc는 단계를 바꾸지 않고 3단계 버튼으로 초점을 돌려준다", async () => {
    const wrapper = mount(HintLevelPicker, { props: { modelValue: 2 }, attachTo: document.body });

    await wrapper.find("[data-testid='hint-level-3']").trigger("click");
    await wrapper.find("[data-testid='hint-level-confirm-no']").trigger("click");
    await nextTick();
    expect(wrapper.find("[data-testid='hint-level-confirm']").exists()).toBe(false);
    expect(document.activeElement).toBe(wrapper.find("[data-testid='hint-level-3']").element);

    await wrapper.find("[data-testid='hint-level-3']").trigger("click");
    const esc = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    wrapper.find("[data-testid='hint-level-confirm']").element.dispatchEvent(esc);
    await nextTick();
    expect(esc.defaultPrevented).toBe(true);
    expect(wrapper.find("[data-testid='hint-level-confirm']").exists()).toBe(false);
    expect(wrapper.emitted("update:modelValue")).toBeUndefined();
    wrapper.unmount();
  });

  it("이미 3단계면 확인 없이 다른 단계로 내려갈 수 있고, disabled면 아무것도 바꾸지 않는다", async () => {
    const wrapper = mount(HintLevelPicker, { props: { modelValue: 3 } });
    await wrapper.find("[data-testid='hint-level-1']").trigger("click");
    expect(wrapper.emitted("update:modelValue")).toEqual([[1]]);

    const disabled = mount(HintLevelPicker, { props: { modelValue: 1, disabled: true } });
    expect(disabled.find("[data-testid='hint-level-3']").attributes("disabled")).toBeDefined();
  });
});
