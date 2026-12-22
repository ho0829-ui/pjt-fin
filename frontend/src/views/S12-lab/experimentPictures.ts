/** 실험 내용을 나타내는 그림. 64×64 칸에 선(line)과 면(solid)으로 그린다. */
export interface ExperimentPictureShape {
  line: string;
  solid: string;
}

function dot(x: number, y: number, r: number): string {
  return `M${x - r} ${y}a${r} ${r} 0 1 0 ${r * 2} 0a${r} ${r} 0 1 0 ${-r * 2} 0Z`;
}

function box(x: number, y: number, w: number, h: number): string {
  return `M${x} ${y}h${w}v${h}h${-w}Z`;
}

const PICTURES: Record<string, ExperimentPictureShape> = {
  // 운영체제
  "cpu-scheduling": {
    line: `M8 8v48h48${box(38, 12, 14, 9)}`,
    solid: `${box(14, 12, 18, 9)}${box(26, 27, 14, 9)}${box(38, 42, 16, 9)}`,
  },
  "process-and-thread": {
    line: `${box(8, 10, 48, 44)}M20 26c6 4-6 7 0 11s-6 7 0 11M32 26c6 4-6 7 0 11s-6 7 0 11M44 26c6 4-6 7 0 11s-6 7 0 11`,
    solid: box(8, 10, 48, 9),
  },
  "synchronization-and-deadlock": {
    line: "M24 14h16l-5-5M40 14l-5 5M50 24v16l-5-5M50 40l5-5M40 50H24l5-5M24 50l5 5M14 40V24l-5 5M14 24l5 5",
    solid: `${dot(14, 14, 6)}${dot(50, 14, 6)}${dot(50, 50, 6)}${dot(14, 50, 6)}`,
  },
  "virtual-memory-and-paging": {
    line: `${box(8, 8, 16, 48)}M8 20h16M8 32h16M8 44h16${box(42, 14, 16, 36)}M42 26h16M42 38h16M24 14l18 30M24 38l18-18`,
    solid: `${box(8, 8, 16, 12)}${box(8, 32, 16, 12)}${box(42, 14, 16, 12)}${box(42, 38, 16, 12)}`,
  },
  "file-system": {
    line: `M16 26v28h18M16 40h18${box(34, 34, 20, 11)}${box(34, 49, 20, 9)}`,
    solid: "M8 8h12l4 5h18v15H8Z",
  },
  "system-call-and-interrupt": {
    line: "M6 32h6M52 32h6M29 32h6M20 10v42l-7-7M20 52l7-7M44 54V12l-7 7M44 12l7 7",
    solid: "",
  },
  // 네트워크
  "url-journey": {
    line: `${box(6, 10, 52, 44)}M6 22h52M24 16h28M16 44c6-20 14 8 30-12`,
    solid: `${dot(13, 16, 2.5)}${dot(16, 44, 4)}${dot(47, 32, 4)}`,
  },
  "osi-and-tcp-ip": {
    line: "M8 30l24 12 24-12M8 41l24 12 24-12",
    solid: "M32 8 56 20 32 32 8 20Z",
  },
  "tcp-connection-and-congestion": {
    line: "M8 8v48h48M14 48c8 0 11-10 13-32v17l12-13v15l15-16",
    solid: `${dot(27, 16, 3.5)}${dot(39, 20, 3.5)}`,
  },
  "dns-and-caching": {
    line: `M32 18v10M12 40v-8h40v8M32 28v12${dot(12, 47, 7)}${dot(52, 47, 7)}`,
    solid: `${dot(32, 12, 7)}${dot(32, 47, 7)}`,
  },
  "http-and-https": {
    line: `M20 28v-7a12 12 0 0 1 24 0v7${box(12, 28, 40, 28)}M32 42v6`,
    solid: dot(32, 40, 4.5),
  },
  "ip-addressing-and-routing": {
    line: "M6 32h18M38 26l16-14h-9M54 12v9M41 32h17l-6-6M58 32l-6 6M38 38l16 14h-9M54 52v-9",
    solid: dot(32, 32, 9),
  },
  // 데이터베이스
  "db-index": {
    line: `M28 19 13 40M32 19v21M36 19l15 21${box(6, 40, 14, 12)}${box(44, 40, 14, 12)}`,
    solid: `${box(20, 8, 24, 11)}${box(25, 40, 14, 12)}`,
  },
  "transaction-and-acid": {
    line: `M16 17c9-10 24-10 32 0v-8M48 17h-8M48 47c-9 10-24 10-32 0v8M16 47h8${box(38, 23, 20, 18)}`,
    solid: box(6, 23, 20, 18),
  },
  "isolation-and-locking": {
    line: `${box(6, 10, 34, 42)}M6 24h34M6 38h34M43 38v-5a6 6 0 0 1 12 0v5`,
    solid: `${box(6, 24, 28, 14)}${box(38, 38, 22, 17)}`,
  },
  normalization: {
    line: `${box(6, 14, 20, 36)}M6 38h20M30 26l8-7M30 38l8 7${box(42, 8, 16, 20)}${box(42, 36, 16, 20)}`,
    solid: `${box(6, 14, 20, 12)}${box(42, 8, 16, 8)}${box(42, 36, 16, 8)}`,
  },
  "sql-join": {
    line: `${dot(23, 32, 17)}${dot(41, 32, 17)}`,
    solid: "M32 17.600a17 17 0 0 1 0 28.800a17 17 0 0 1 0-28.800Z",
  },
  "query-plan-and-tuning": {
    line: `${box(6, 8, 18, 14)}${box(6, 42, 18, 14)}M24 15h8v14h6M24 49h8V35h6`,
    solid: box(38, 24, 20, 16),
  },
  // 자료구조
  "hash-table": {
    line: `${box(36, 6, 20, 52)}M36 19h20M36 32h20M36 45h20M8 16h10l12 22h6M8 50h10l12-37h6`,
    solid: `${box(36, 32, 20, 13)}${box(36, 6, 20, 13)}`,
  },
  "array-and-linked-list": {
    line: `${box(6, 10, 52, 15)}M19 10v15M32 10v15M45 10v15M18 46h8M38 46h8`,
    solid: `${box(6, 10, 13, 15)}${dot(12, 46, 6.5)}${dot(32, 46, 6.5)}${dot(52, 46, 6.5)}`,
  },
  "stack-and-queue": {
    line: "M8 10v44h20V10M36 24h22M36 40h22",
    solid: `${box(13, 42, 10, 7)}${box(13, 32, 10, 7)}${box(13, 22, 10, 7)}${dot(41, 32, 4)}${dot(53, 32, 4)}`,
  },
  "binary-search-tree": {
    line: `M29 17 19 28M35 17l10 11M16 37l-5 9M22 37l5 9${dot(48, 32, 6)}${dot(9, 51, 6)}`,
    solid: `${dot(32, 12, 6.5)}${dot(19, 32, 6.5)}${dot(29, 51, 6.5)}`,
  },
  "heap-and-priority-queue": {
    line: "M32 6 58 56H6ZM23.700 22h16.600M15.300 38h33.400",
    solid: "M32 6l8.300 16H23.700Z",
  },
  "graph-traversal": {
    line: `M12 18 34 12M12 18l10 28M34 12l18 18M22 46l30-16M22 46l26 8M52 30l-4 24${dot(34, 12, 5.5)}${dot(48, 54, 5.5)}`,
    solid: `${dot(12, 18, 6)}${dot(22, 46, 6)}${dot(52, 30, 6)}`,
  },
};

/** 새로 생긴 실험은 실험 플라스크로 보인다. */
const FALLBACK: ExperimentPictureShape = {
  line: "M24 8h16M27 8v16L12 50a4 4 0 0 0 3.500 6h33a4 4 0 0 0 3.500-6L37 24V8",
  solid: "M20 40h24l7 12H13Z",
};

export function experimentPicture(slug: string): ExperimentPictureShape {
  return PICTURES[slug] ?? FALLBACK;
}

export function hasExperimentPicture(slug: string): boolean {
  return slug in PICTURES;
}
