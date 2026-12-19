import { mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { beforeAll, describe, expect, it } from "vitest";
import { createMemoryHistory } from "vue-router";

import App from "./App.vue";
import { createCampusRouter } from "./router";

beforeAll(() => {
  window.scrollTo = () => {};
});

describe("App", () => {
  it("switches layout attribute according to route meta.layout", async () => {
    const router = createCampusRouter(createMemoryHistory());
    await router.push("/");
    await router.isReady();

    const wrapper = mount(App, {
      global: {
        plugins: [createPinia(), router],
      },
    });

    expect(wrapper.find("[data-layout='default']").exists()).toBe(true);

    await router.push("/campus/enter/os");
    expect(wrapper.find("[data-layout='fullscreen']").exists()).toBe(true);

    await router.push("/campus/terminal/home");
    expect(wrapper.find("[data-layout='terminal']").exists()).toBe(true);
  });
});
