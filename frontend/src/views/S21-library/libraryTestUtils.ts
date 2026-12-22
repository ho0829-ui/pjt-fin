/** S21 테스트 공용 도구(테스트 파일에서만 가져다 쓴다). */
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import type { Component } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { ApiError, type ErrorCode } from "@/api/errors";
import type { LibraryBuildingDocs, LibraryDoc, LibrarySearchResult } from "@/api/library";

export const INDEX: LibraryBuildingDocs[] = [
  {
    slug: "os",
    name: "운영체제 연구동",
    color: "#F28C38",
    docs: [
      {
        slug: "cpu-scheduling",
        title: "CPU 스케줄링 실험실",
        type_key: "cpu_scheduler",
        difficulty: 2,
        is_flagship: true,
      },
    ],
  },
  {
    slug: "network",
    name: "네트워크 연구동",
    color: "#3B8BEB",
    docs: [
      {
        slug: "dns-and-caching",
        title: "DNS 질의와 캐싱",
        type_key: "panel",
        difficulty: 1,
        is_flagship: false,
      },
    ],
  },
];

export function docResult(overrides: Partial<LibrarySearchResult> = {}): LibrarySearchResult {
  return {
    kind: "doc",
    title: "동기화와 교착 상태",
    building_slug: "os",
    heading: "교착 상태의 발생과 해결",
    snippet: "…서로가 쥔 자원을 기다린다…",
    score: 0.016,
    doc_slug: "synchronization-and-deadlock",
    concept_slug: null,
    source_url: null,
    license: null,
    ...overrides,
  };
}

export function conceptResult(overrides: Partial<LibrarySearchResult> = {}): LibrarySearchResult {
  return {
    kind: "concept",
    title: "교착 상태",
    building_slug: "db",
    heading: null,
    snippet: "교착 상태 또는 데드락은…",
    score: 0.015,
    doc_slug: null,
    concept_slug: "deadlock",
    source_url: "https://ko.wikipedia.org/wiki/%EA%B5%90%EC%B0%A9",
    license: "CC BY-SA 4.0",
    ...overrides,
  };
}

export function makeDoc(overrides: Partial<LibraryDoc> = {}): LibraryDoc {
  return {
    slug: "paging",
    title: "가상 메모리와 페이지 교체",
    building_slug: "os",
    building_name: "운영체제 연구동",
    type_key: "panel",
    difficulty: 2,
    content: "## 개념 소개\n본문\n\n## `LRU` 교체\n본문\n\n## 실험 방법\n본문",
    sources: [],
    concepts: [{ id: 1, slug: "page-fault", name: "페이지 폴트" }],
    videos: [],
    updated_at: "2026-12-21T12:00:00Z",
    ...overrides,
  };
}

export function apiError(status: number, code: ErrorCode, retryAfter?: number): ApiError {
  return new ApiError({ status, code, message: "오류", retryAfter });
}

export async function mountAt(view: Component, path: string, state?: Record<string, string>) {
  const stub = { template: "<div />" };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/library", component: stub },
      { path: "/library/docs/:slug", component: stub },
      { path: "/experiments/:slug", component: stub },
      { path: "/campus", component: stub },
    ],
  });
  await router.push(state ? { path, state } : path);
  await router.isReady();
  const wrapper = mount(view, {
    global: { plugins: [createPinia(), router] },
    attachTo: document.body,
  });
  await flushPromises();
  return { wrapper, router };
}
