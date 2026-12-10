import { shouldRetryQuery } from "./queryRetry";

describe("shouldRetryQuery", () => {
  it.each([400, 401, 403, 404, 429])("%i 응답은 재시도하지 않는다", (status) => {
    expect(shouldRetryQuery(0, { status })).toBe(false);
  });

  it("5xx·네트워크 에러는 한 번만 재시도한다", () => {
    expect(shouldRetryQuery(0, { status: 503 })).toBe(true);
    expect(shouldRetryQuery(0, new TypeError("Failed to fetch"))).toBe(true);
    expect(shouldRetryQuery(1, { status: 503 })).toBe(false);
  });
});
