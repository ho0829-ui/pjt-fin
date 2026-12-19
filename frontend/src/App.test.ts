import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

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
  it("switches layout attribute according to route meta.layout and renders exactly one main landmark", async () => {
    const router = createCampusRouter(createMemoryHistory());
    await router.push("/");
    await router.isReady();

    const wrapper = mount(App, {
      global: {
        plugins: [createPinia(), router],
      },
    });

    expect(wrapper.find("[data-layout='default']").exists()).toBe(true);
    expect(wrapper.findAll("main")).toHaveLength(1);
    expect(wrapper.find("main#main-content").exists()).toBe(true);

    await router.push("/campus/enter/os");
    expect(wrapper.find("[data-layout='fullscreen']").exists()).toBe(true);
    expect(wrapper.findAll("main")).toHaveLength(1);

    await router.push("/campus/terminal/home");
    expect(wrapper.find("[data-layout='terminal']").exists()).toBe(true);
    expect(wrapper.findAll("main")).toHaveLength(1);
  });

  it("sets Referrer-Policy meta to strict-origin in index.html", () => {
    const indexHtmlPath = resolve(dirname(fileURLToPath(import.meta.url)), "..", "index.html");
    const html = readFileSync(indexHtmlPath, "utf8");
    expect(html).toMatch(/<meta\s+name="referrer"\s+content="strict-origin"\s*\/?>/i);
  });
});
