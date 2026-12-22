import { describe, expect, it } from "vitest";

import { apiClient } from "./client";
import { createSubmission, deleteSubmission, getSubmission, updateSubmission } from "./conference";

const PAYLOAD = {
  type_key: "hash_table",
  title: "충돌 실험",
  abstract: "키 두 개",
  config: { capacity: 4 },
} as const;

describe("제출물 API", () => {
  it("상세·제출·수정·삭제를 명세의 경로와 메서드로 부르고 data만 돌려준다", async () => {
    const calls: Array<[string, string, unknown]> = [];
    const adapter = apiClient.defaults.adapter;
    apiClient.defaults.adapter = async (config) => {
      calls.push([
        config.method ?? "",
        config.url ?? "",
        config.data ? JSON.parse(config.data as string) : undefined,
      ]);
      return {
        data: config.method === "delete" ? "" : { data: { id: 7 }, meta: {} },
        status: config.method === "delete" ? 204 : 200,
        statusText: "OK",
        headers: {},
        config,
      };
    };
    try {
      expect(await getSubmission(7)).toEqual({ id: 7 });
      expect(await createSubmission(PAYLOAD)).toEqual({ id: 7 });
      expect(await updateSubmission(7, { title: "새 제목" })).toEqual({ id: 7 });
      expect(await deleteSubmission(7)).toBeUndefined();
    } finally {
      apiClient.defaults.adapter = adapter;
    }

    expect(calls).toEqual([
      ["get", "/submissions/7", undefined],
      ["post", "/submissions", PAYLOAD],
      ["patch", "/submissions/7", { title: "새 제목" }],
      ["delete", "/submissions/7", undefined],
    ]);
  });
});
