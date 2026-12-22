import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";

import BuildingScene from "./BuildingScene.vue";

describe("BuildingScene", () => {
  beforeEach(() => setActivePinia(createPinia()));

  it("건물 가운데로 그림을 옮기고 화면 낭독기에서는 숨긴다", () => {
    const wrapper = mount(BuildingScene, { props: { place: "lounge" } });
    expect(wrapper.attributes("aria-hidden")).toBe("true");
    const img = wrapper.find("img");
    expect(img.attributes("alt")).toBe("");
    expect(img.attributes("style")).toContain("translate(-57.3%, -51%)");
  });
});
