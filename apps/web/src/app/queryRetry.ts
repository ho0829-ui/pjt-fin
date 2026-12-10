/** 실패한 쿼리를 다시 시도할지. 4xx(401·403·404 등)는 다시 해도 결과가 같으므로 재시도하지 않는다 */
export const MAX_QUERY_RETRIES = 1;

function httpStatus(error: unknown): number | undefined {
  // API 클라이언트의 ApiError처럼 숫자 status를 가진 에러
  if (typeof error === "object" && error !== null && "status" in error) {
    const { status } = error as { status: unknown };
    return typeof status === "number" ? status : undefined;
  }
  return undefined;
}

export function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  const status = httpStatus(error);
  if (status !== undefined && status >= 400 && status < 500) return false;
  return failureCount < MAX_QUERY_RETRIES;
}
