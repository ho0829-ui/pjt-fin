/** 단말기 홈 화면의 앱. 그림은 24×24 칸에 선으로 그린다. */
export interface TerminalApp {
  /** 단말기 화면은 T2~T6, 밖으로 나가는 바로가기는 경로 이름 */
  id: string;
  label: string;
  to: string;
  tile: string;
  glyph: string;
  /** 그림 색. 기본은 흰색 */
  ink?: string;
}

function circle(x: number, y: number, r: number): string {
  return `M${x - r} ${y}a${r} ${r} 0 1 0 ${r * 2} 0a${r} ${r} 0 1 0 ${-r * 2} 0`;
}

const DARK_INK = "var(--color-on-accent)";

function building(name: string): string {
  const color = `var(--color-building-${name})`;
  return `linear-gradient(color-mix(in srgb, ${color} 78%, white), ${color})`;
}

/** 홈 화면 맨 아래 고정 줄 */
export const DOCK_APPS: readonly TerminalApp[] = [
  {
    id: "T2",
    label: "조교",
    to: "/campus/terminal/ta",
    tile: "linear-gradient(var(--ios-green-top), var(--ios-green-bottom))",
    glyph:
      "M12 4.500c-4.700 0-8.300 2.900-8.300 6.700 0 2.200 1.200 4.200 3.200 5.400-.1 1-.6 2-1.400 2.800 1.800-.1 3.200-.7 4.300-1.600.7.1 1.400.2 2.200.2 4.700 0 8.300-3 8.300-6.800S16.700 4.500 12 4.500Z",
    ink: DARK_INK,
  },
  {
    id: "T3",
    label: "과제",
    to: "/campus/terminal/assignments",
    tile: "linear-gradient(white, color-mix(in srgb, white 88%, black))",
    glyph:
      "M10.500 7h9M10.500 12h9M10.500 17h9M4 7l1.300 1.300L7.800 5.600M4 12l1.300 1.300 2.500-2.700M4 17l1.300 1.300 2.500-2.700",
    ink: DARK_INK,
  },
  {
    id: "map",
    label: "지도",
    to: "/campus",
    tile: building("network"),
    glyph: `M12 21s-6.500-5.600-6.500-10.700a6.500 6.500 0 0 1 13 0C18.500 15.400 12 21 12 21Z${circle(12, 10.2, 2.2)}`,
    ink: DARK_INK,
  },
  {
    id: "T6",
    label: "설정",
    to: "/campus/terminal/settings",
    tile: "linear-gradient(color-mix(in srgb, var(--ios-gray) 75%, white), var(--ios-gray))",
    glyph: `${circle(12, 12, 5.8)}${circle(12, 12, 1.8)}M12 3v3.200M12 17.800V21M3 12h3.200M17.800 12H21M5.600 5.600l2.300 2.300M16.100 16.100l2.300 2.300M5.600 18.400l2.300-2.300M16.100 7.900l2.300-2.300`,
  },
];

export const HOME_APPS: readonly TerminalApp[] = [
  {
    id: "os",
    label: "운영체제",
    to: "/labs/os",
    tile: building("os"),
    glyph:
      "M7 7h10v10H7ZM10.300 10.300h3.400v3.400h-3.400ZM9.500 4v3M14.500 4v3M9.500 17v3M14.500 17v3M4 9.500h3M4 14.500h3M17 9.500h3M17 14.500h3",
    ink: DARK_INK,
  },
  {
    id: "network",
    label: "네트워크",
    to: "/labs/network",
    tile: building("network"),
    glyph: `${circle(12, 12, 8)}M4 12h16M12 4c2.300 2.300 3.300 5 3.300 8s-1 5.700-3.300 8c-2.300-2.300-3.300-5-3.300-8S9.700 6.300 12 4Z`,
    ink: DARK_INK,
  },
  {
    id: "db",
    label: "DB",
    to: "/labs/db",
    tile: building("db"),
    glyph:
      "M5 6.500c0-1.700 3.100-3 7-3s7 1.300 7 3-3.100 3-7 3-7-1.300-7-3ZM5 6.500v11c0 1.700 3.100 3 7 3s7-1.300 7-3v-11M5 12c0 1.700 3.100 3 7 3s7-1.300 7-3",
    ink: DARK_INK,
  },
  {
    id: "ds",
    label: "자료구조",
    to: "/labs/ds",
    tile: building("ds"),
    glyph: `${circle(12, 5.5, 2.3)}${circle(6, 17.5, 2.3)}${circle(18, 17.5, 2.3)}M10.800 7.600 7.100 15.400M13.200 7.600l3.700 7.800`,
    ink: DARK_INK,
  },
  {
    id: "lounge",
    label: "라운지",
    to: "/lounge",
    tile: building("lounge"),
    glyph:
      "M5 9h11v5a5 5 0 0 1-5 5h-1a5 5 0 0 1-5-5ZM16 10.500h1.500a2.200 2.200 0 0 1 0 4.400H16M8.500 3.500V6M12.500 3.500V6",
    ink: DARK_INK,
  },
  {
    id: "conference",
    label: "학회장",
    to: "/conference",
    tile: building("conference"),
    glyph:
      "M8 4h8v5a4 4 0 0 1-8 0ZM8 5.500H5V7a3 3 0 0 0 3 3M16 5.500h3V7a3 3 0 0 1-3 3M12 13v4M8.500 20h7M10 17h4",
    ink: DARK_INK,
  },
  {
    id: "T4",
    label: "노선도",
    to: "/campus/terminal/metro",
    tile: building("control-room"),
    glyph: `${circle(6, 18, 2.2)}${circle(18, 6, 2.2)}M8.200 18H13a3 3 0 0 0 3-3v-1.500M8 6h7.800M8 6a3 3 0 0 0-3 3v4`,
    ink: DARK_INK,
  },
  {
    id: "T5",
    label: "내 연구실",
    to: "/campus/terminal/my-lab",
    tile: building("hall"),
    glyph:
      "M9 4h6M10.200 4v6l-4.700 8a1.500 1.500 0 0 0 1.300 2.200h10.400a1.500 1.500 0 0 0 1.300-2.200l-4.700-8V4M7.800 15h8.400",
    ink: DARK_INK,
  },
];
