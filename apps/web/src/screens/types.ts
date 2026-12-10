import type { ComponentType } from "react";

/** A = 최재호, B = 최기영 (docs/ownership.md) */
export type ScreenOwner = "A" | "B";

/**
 * 화면 단위 접근 권한 (인증 가드가 이 값을 본다).
 * - public: 비로그인·게스트도 들어올 수 있다 (안의 쓰기 동작은 동작마다 따로 막는다)
 * - user: 로그인 필수
 * - admin: role = admin
 */
export type ScreenAccess = "public" | "user" | "admin";

export interface ScreenMeta {
  /** 화면 ID (docs/spec/05-screens.md) */
  id: string;
  title: string;
  /** React Router 경로. "*" = 일치하는 경로가 없을 때 */
  path: string;
  owner: ScreenOwner;
  access: ScreenAccess;
  /**
   * 별도 라우트 없이 다른 화면 안에서 상태로 고르는 화면이면 그 화면 ID.
   * 예: 골든벨 참가자 G2~G6은 G1 경로(`/golden-bell/:eventId`)에서 WS `phase`로 전환 (D36-6)
   */
  phaseOf?: string;
  load: () => Promise<{ default: ComponentType }>;
}
