import { Outlet } from "react-router";

/** 모든 화면의 바깥 틀. 단말기 오버레이·전역 배너는 이후 PR에서 여기에 붙인다 */
export function RootLayout() {
  return <Outlet />;
}
