import type { RouteRecordRaw } from "vue-router";

export type ScreenOwner = "A" | "B";
export type RouteLayout = "default" | "fullscreen" | "terminal";

declare module "vue-router" {
  interface RouteMeta {
    screenIds: string[];
    title: string;
    owner: ScreenOwner;
    layout: RouteLayout;
  }
}

export const placeholderView = () => import("@/components/ScreenPlaceholder.vue");
const loginView = () => import("@/views/S02-login/LoginView.vue");
const signupView = () => import("@/views/S03-signup/SignupView.vue");
const verifyEmailView = () => import("@/views/S04-verify-email/VerifyEmailView.vue");
const passwordResetView = () => import("@/views/S05-password/PasswordResetView.vue");
const googleDoneView = () => import("@/views/S06-google-done/GoogleDoneView.vue");
const campusMapView = () => import("@/views/S10-campus-map/CampusMapView.vue");
const terminalFrameView = () => import("@/components/terminal/TerminalFrame.vue");
const notFoundView = () => import("@/views/E01-not-found/NotFoundView.vue");
const aiBudgetView = () => import("@/views/E02-ai-budget/AiBudgetView.vue");
const maintenanceView = () => import("@/views/E03-maintenance/MaintenanceView.vue");

/**
 * 05-screens.md 기준 43개 화면 사전 등록 라우트 표.
 * 각 화면 PR은 이 표의 해당 항목 component만 자기 src/views/<화면 폴더>로 교체한다.
 */
export const routes: RouteRecordRaw[] = [
  // A. 진입·인증 (6개)
  {
    path: "/",
    name: "S01",
    component: () => import("@/views/S01-landing/LandingView.vue"),
    meta: { screenIds: ["S01"], title: "랜딩", owner: "A", layout: "default" },
  },
  {
    path: "/login",
    name: "S02",
    component: loginView,
    meta: { screenIds: ["S02"], title: "로그인", owner: "A", layout: "default" },
  },
  {
    path: "/signup",
    name: "S03",
    component: signupView,
    meta: { screenIds: ["S03"], title: "회원가입", owner: "A", layout: "default" },
  },
  {
    path: "/auth/verify-email",
    name: "S04",
    component: verifyEmailView,
    meta: { screenIds: ["S04"], title: "이메일 인증 결과", owner: "A", layout: "default" },
  },
  {
    path: "/auth/password",
    name: "S05",
    component: passwordResetView,
    meta: { screenIds: ["S05"], title: "비밀번호 찾기·재설정", owner: "A", layout: "default" },
  },
  {
    path: "/auth/google/done",
    name: "S06",
    component: googleDoneView,
    meta: { screenIds: ["S06"], title: "Google 로그인 처리", owner: "A", layout: "default" },
  },

  // B. 캠퍼스·실험 (5개) + C. 연구원 단말기 (7개 — S10 자식 라우트)
  {
    path: "/campus",
    name: "S10",
    component: campusMapView,
    meta: { screenIds: ["S10"], title: "캠퍼스 지도", owner: "B", layout: "default" },
    children: [
      {
        path: "terminal",
        name: "terminal",
        component: terminalFrameView,
        redirect: "/campus/terminal/home",
        meta: { screenIds: [], title: "연구원 단말기", owner: "B", layout: "terminal" },
        children: [
          {
            path: "home",
            name: "T1",
            component: () => import("@/views/T1-home/TerminalHomeView.vue"),
            meta: { screenIds: ["T1"], title: "단말기 홈", owner: "B", layout: "terminal" },
          },
          {
            path: "ta",
            name: "T2",
            component: () => import("@/views/T2-ta/TaChatView.vue"),
            meta: { screenIds: ["T2"], title: "조교 채팅", owner: "A", layout: "terminal" },
          },
          {
            path: "assignments",
            name: "T3",
            component: () => import("@/views/T3-assignments/AssignmentsView.vue"),
            meta: { screenIds: ["T3"], title: "지도교수 과제함", owner: "A", layout: "terminal" },
          },
          {
            path: "metro",
            name: "T4",
            component: () => import("@/views/T4-metro/MetroView.vue"),
            meta: { screenIds: ["T4"], title: "학습 노선도", owner: "B", layout: "terminal" },
          },
          {
            path: "my-lab",
            name: "T5",
            component: () => import("@/views/T5-my-lab/MyLabSummaryView.vue"),
            meta: { screenIds: ["T5"], title: "내 연구실 요약", owner: "B", layout: "terminal" },
          },
          {
            path: "settings",
            name: "T6",
            component: () => import("@/views/T6-settings/SettingsView.vue"),
            meta: { screenIds: ["T6"], title: "설정", owner: "B", layout: "terminal" },
          },
          {
            path: "onboarding",
            name: "T7",
            component: () => import("@/views/T7-onboarding/InterestOnboardingView.vue"),
            meta: { screenIds: ["T7"], title: "관심사 문답", owner: "B", layout: "terminal" },
          },
        ],
      },
    ],
  },
  {
    path: "/campus/enter/:slug",
    name: "S11",
    component: placeholderView,
    meta: { screenIds: ["S11"], title: "진입 전환", owner: "B", layout: "fullscreen" },
  },
  {
    path: "/labs/:slug",
    name: "S12",
    component: () => import("@/views/S12-lab/LabView.vue"),
    meta: { screenIds: ["S12"], title: "3D 연구실", owner: "B", layout: "default" },
  },
  {
    path: "/experiments/:slug",
    name: "S13",
    component: () => import("@/views/S13-experiment/ExperimentView.vue"),
    meta: { screenIds: ["S13"], title: "실험", owner: "B", layout: "default" },
  },
  {
    path: "/experiments/:slug/result",
    name: "S14",
    component: () => import("@/views/S14-experiment-result/ExperimentResultView.vue"),
    meta: {
      screenIds: ["S14"],
      title: "퀴즈 결과 및 다음 실험 추천",
      owner: "B",
      layout: "default",
    },
  },

  // D. 시설·커뮤니티 (11개)
  {
    path: "/my-lab",
    name: "S20",
    component: () => import("@/views/S20-my-lab/MyLabView.vue"),
    meta: { screenIds: ["S20"], title: "내 연구실", owner: "B", layout: "default" },
  },
  {
    path: "/library",
    name: "S21",
    component: () => import("@/views/S21-library/LibraryView.vue"),
    meta: { screenIds: ["S21"], title: "도서관", owner: "A", layout: "default" },
  },
  {
    path: "/library/docs/:slug",
    name: "S21-docs",
    component: () => import("@/views/S21-library/LibraryDocView.vue"),
    meta: { screenIds: ["S21"], title: "도서관 문서", owner: "A", layout: "default" },
  },
  {
    path: "/lounge",
    name: "S22",
    component: () => import("@/views/S22-lounge/LoungeListView.vue"),
    meta: { screenIds: ["S22"], title: "라운지 목록", owner: "A", layout: "default" },
  },
  {
    path: "/lounge/write",
    name: "S27-write",
    component: () => import("@/views/S27-lounge-write/PostWriteView.vue"),
    meta: { screenIds: ["S27"], title: "라운지 글 작성", owner: "A", layout: "default" },
  },
  {
    path: "/lounge/posts/:id",
    name: "S26",
    component: () => import("@/views/S26-lounge-post/PostDetailView.vue"),
    meta: { screenIds: ["S26"], title: "라운지 글 상세", owner: "A", layout: "default" },
  },
  {
    path: "/lounge/posts/:id/edit",
    name: "S27-edit",
    component: () => import("@/views/S27-lounge-write/PostWriteView.vue"),
    meta: { screenIds: ["S27"], title: "라운지 글 수정", owner: "A", layout: "default" },
  },
  {
    path: "/conference",
    name: "S23",
    component: () => import("@/views/S23-conference/ConferenceGalleryView.vue"),
    meta: { screenIds: ["S23"], title: "학회장 갤러리", owner: "B", layout: "default" },
  },
  {
    path: "/conference/submit",
    name: "S29",
    component: () => import("@/views/S29-submit/SubmissionFormView.vue"),
    meta: { screenIds: ["S29"], title: "학회 제출", owner: "B", layout: "default" },
  },
  {
    path: "/conference/:id",
    name: "S28",
    component: () => import("@/views/S28-submission/SubmissionDetailView.vue"),
    meta: { screenIds: ["S28"], title: "학회 제출물 상세·실행", owner: "B", layout: "default" },
  },
  {
    path: "/researchers/:nickname",
    name: "S30",
    component: () => import("@/views/S30-researcher/ResearcherProfileView.vue"),
    meta: { screenIds: ["S30"], title: "연구원 프로필·팔로우", owner: "B", layout: "default" },
  },
  {
    path: "/control-room",
    name: "S24",
    component: () => import("@/views/S24-control-room/ControlRoomView.vue"),
    meta: { screenIds: ["S24"], title: "관제실", owner: "A", layout: "default" },
  },
  {
    path: "/campus/sites/:slug",
    name: "S25",
    component: placeholderView,
    meta: { screenIds: ["S25"], title: "공사 부지", owner: "B", layout: "default" },
  },

  // E. 골든벨 (7개)
  {
    path: "/golden-bell/:eventId",
    name: "G1-G6",
    component: placeholderView,
    meta: {
      screenIds: ["G1", "G2", "G3", "G4", "G5", "G6"],
      title: "골든벨",
      owner: "A",
      layout: "default",
    },
  },
  {
    path: "/golden-bell/:eventId/host",
    name: "G7",
    component: placeholderView,
    meta: { screenIds: ["G7"], title: "골든벨 호스트 스크린", owner: "A", layout: "fullscreen" },
  },

  // F. 관리자 (4개)
  { path: "/admin", redirect: "/admin/conference" },
  {
    path: "/admin/golden-bell",
    name: "A1",
    component: () => import("@/views/admin/AdminGoldenBellView.vue"),
    meta: { screenIds: ["A1"], title: "골든벨 회차 관리", owner: "A", layout: "default" },
  },
  {
    path: "/admin/conference",
    name: "A2",
    component: () => import("@/views/admin/AdminConferenceView.vue"),
    meta: { screenIds: ["A2"], title: "학회 검수", owner: "B", layout: "default" },
  },
  {
    path: "/admin/content",
    name: "A3",
    component: () => import("@/views/admin/AdminContentView.vue"),
    meta: { screenIds: ["A3"], title: "콘텐츠·데이터 동기화", owner: "A", layout: "default" },
  },
  {
    path: "/admin/ai",
    name: "A4",
    component: () => import("@/views/admin/AdminAiView.vue"),
    meta: { screenIds: ["A4"], title: "AI 연결 상태", owner: "A", layout: "default" },
  },

  // G. 공통 (3개)
  {
    path: "/errors/ai-budget",
    name: "E02",
    component: aiBudgetView,
    meta: { screenIds: ["E02"], title: "AI 예산 초과", owner: "B", layout: "default" },
  },
  {
    path: "/maintenance",
    name: "E03",
    component: maintenanceView,
    meta: { screenIds: ["E03"], title: "점검 중", owner: "B", layout: "default" },
  },
  {
    path: "/:pathMatch(.*)*",
    name: "E01",
    component: notFoundView,
    meta: { screenIds: ["E01"], title: "페이지를 찾을 수 없어요", owner: "B", layout: "default" },
  },
];
