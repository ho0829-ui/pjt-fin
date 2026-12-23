import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import { SERVICE_NAME } from "@/brand";

import ServiceLogo from "./ServiceLogo.vue";

describe("ServiceLogo", () => {
  it("그림은 숨기고 서비스 이름은 글자로 한 번만 읽어 준다", () => {
    const wrapper = mount(ServiceLogo);
    expect(SERVICE_NAME).toBe("컴원정");
    expect(wrapper.text()).toBe("컴원정");
    const pictures = wrapper.findAll("svg");
    expect(pictures).toHaveLength(2);
    expect(pictures.every((svg) => svg.attributes("aria-hidden") === "true")).toBe(true);
  });
});
