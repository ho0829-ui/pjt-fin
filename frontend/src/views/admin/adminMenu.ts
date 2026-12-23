/** 관리자 메뉴. 첫 항목이 `/admin`으로 들어왔을 때 열리는 화면이다. */
export const ADMIN_MENU = [
  { to: "/admin/conference", label: "학회 검수" },
  { to: "/admin/golden-bell", label: "골든벨 회차" },
  { to: "/admin/content", label: "콘텐츠 동기화" },
  { to: "/admin/ai", label: "AI 연결" },
] as const;
