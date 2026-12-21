import type { BuildingSlug } from "@/styles/tokens";

export const SERVICE_NAME: string = import.meta.env.VITE_APP_NAME || "CS 실험 캠퍼스";

export const SERVICE_TAGLINE =
  "신입 연구원이 되어 캠퍼스 연구동에서 시뮬레이터로 CS를 실험하며 배워요";

export interface LandingFeature {
  key: "simulator" | "ai" | "recommendation" | "community";
  title: string;
  description: string;
  /** 연결할 화면. 없으면 설명만 보여 준다. */
  to: string | null;
  linkLabel: string | null;
  accent: BuildingSlug;
}

export const LANDING_FEATURES: readonly LandingFeature[] = [
  {
    key: "simulator",
    title: "시뮬레이터 실험",
    description:
      "운영체제·네트워크·DB·자료구조 연구동에서 CPU 스케줄링, URL 여정 같은 시뮬레이터를 직접 돌려 봐요.",
    to: "/campus",
    linkLabel: "연구동 들어가기",
    accent: "os",
  },
  {
    key: "ai",
    title: "AI 조교·지도교수",
    description:
      "조교는 바로 답을 주지 않고 되묻기부터 힌트를 줘요. 지도교수는 틀린 오개념을 다시 실험할 과제를 보내요.",
    to: "/campus/terminal/ta",
    linkLabel: "조교에게 묻기",
    accent: "network",
  },
  {
    key: "recommendation",
    title: "다음 실험 추천",
    description: "퀴즈 결과와 학습 기록을 보고 지금 해 볼 만한 다음 실험을 골라 줘요.",
    to: null,
    linkLabel: null,
    accent: "db",
  },
  {
    key: "community",
    title: "연구원 커뮤니티",
    description: "라운지에서 다른 연구원과 실험 결과와 질문을 나눠요.",
    to: "/lounge",
    linkLabel: "라운지 가기",
    accent: "lounge",
  },
] as const;
