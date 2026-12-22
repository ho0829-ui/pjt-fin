import type { Stage } from "../engine";

/**
 * 단계 이름 (색과 함께 항상 글자로 표시). 화면과 상태 요약(simulatorState.ts)이 함께 쓴다.
 * 조교 화면도 받는 코드라 엔진은 타입만 가져온다
 */
export const STAGE_LABELS: Record<Stage, string> = {
  dns: "DNS 조회",
  tcp: "TCP 3-way",
  tls: "TLS 핸드셰이크",
  http: "HTTP 요청/응답",
};
