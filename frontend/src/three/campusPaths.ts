import type { Point } from "./campusTraffic";

/**
 * 캠퍼스 안에서 사람이 다니고 쉬는 자리 [x, z]. 모델(`campus.py`)의 화단·건물·벤치와 같은 좌표계다.
 * 모델을 고치면 함께 고친다.
 */

/** 대강당 분수를 도는 둘레길 */
const HALL = { x: 0, z: 43.9, walk: 24.3 };

const arcAroundHall = (radius: number, from: number, to: number, steps = 16): Point[] =>
  Array.from({ length: steps + 1 }, (_, i) => {
    const angle = ((from + ((to - from) * i) / steps) * Math.PI) / 180;
    return [HALL.x + radius * Math.sin(angle), HALL.z - radius * Math.cos(angle)] as const;
  });

/** 연못 공원의 둘레. 정자가 있는 오른쪽 아래만 끊긴다. */
const pondWalk: Point[] = Array.from({ length: 25 }, (_, i) => {
  const t = ((18 + (272 * i) / 24) * Math.PI) / 180;
  return [
    -119 + 12.5 * (1 + 0.1 * Math.sin(3 * t)) * Math.cos(t),
    54 - 10.1 * (1 + 0.1 * Math.sin(2 * t)) * Math.sin(t),
  ] as const;
});

const mirror = (points: readonly Point[]): Point[] => points.map(([x, z]) => [-x, z] as const);

const PLAZA_WEST: Point[] = [
  [0, 5.5],
  [-4.3, 1.5],
  [-12.8, -7.3],
  [-21.5, -16.2],
  [-28, -22],
];
const NORTH_WEST: Point[] = [
  [-3.75, -105],
  [-3.75, -77],
  [-7.5, -72],
  [-8.5, -64],
];
const HALL_WEST: Point[] = [
  [-20.5, 57],
  [-26.8, 61],
  [-26.1, 76],
];

/** 산책로. 끝점은 가장 가까운 인도나 먼저 나온 산책로에 이어 붙인다. */
export const CAMPUS_WALKS: ReadonlyArray<readonly Point[]> = [
  arcAroundHall(HALL.walk, 0, 180),
  arcAroundHall(HALL.walk, 0, -180),
  PLAZA_WEST,
  mirror(PLAZA_WEST),
  [
    [0, 5.5],
    [0, 19.6],
  ],
  [
    [0, 68.2],
    [0, 76],
  ],
  HALL_WEST,
  mirror(HALL_WEST),
  // 도서관과 내 연구실 사이, 라운지와 학회장 사이
  [
    [-45.6, -20],
    [-45.6, 27.7],
  ],
  [
    [44.6, -20],
    [43.9, -12],
    [43.9, 6],
    [43, 16.5],
    [42.8, 27.7],
  ],
  [
    [-45.6, 1],
    [-28, -14.5],
    [-21.5, -16.2],
  ],
  [
    [43.9, 2.5],
    [27.5, -13],
    [21.5, -16.2],
  ],
  // 남쪽 마당을 가로지르는 길
  [
    [-89.5, 27.7],
    [-45.6, 27.7],
  ],
  [
    [-45.6, 27.7],
    [-19.4, 27.7],
  ],
  [
    [72.5, 27.7],
    [42.8, 27.7],
  ],
  [
    [42.8, 27.7],
    [19.4, 27.7],
  ],
  // 관제실 뒤 둥근 화단 쪽
  NORTH_WEST,
  mirror(NORTH_WEST),
  [
    [-3.75, -77],
    [3.75, -77],
  ],
  // 연못 공원
  pondWalk,
  [
    [-107, 50],
    [-100.6, 45.5],
  ],
  [
    [-131, 58],
    [-149.4, 64.3],
  ],
  [
    [-117, 43.5],
    [-113.8, 33.1],
  ],
  [
    [-114, 64],
    [-109.8, 76],
  ],
];

/** 건물 문 앞. 마지막 점이 문이고, 사람이 들어가고 나온다. */
export const CAMPUS_DOORS: ReadonlyArray<readonly Point[]> = [
  [
    [-64.6, 27.7],
    [-64.6, 17],
  ], // 도서관
  [
    [56, 27.7],
    [56, 17.4],
  ], // 학회장
  [
    [-24, -44.9],
    [-27, -47],
  ], // 운영체제 연구동
  [
    [-10.5, 22],
    [-16, 19],
    [-19.4, 16],
  ], // 내 연구실
  [
    [-55, 76],
    [-55, 71.6],
  ], // 데이터베이스 연구동
  [
    [49.3, 76],
    [49.3, 69.6],
  ], // 자료구조 연구동
];

/** 벤치 [x, z, 바라보는 각도(위에서 볼 때 동쪽 0°, 북쪽 90°)] */
export const CAMPUS_BENCHES: ReadonlyArray<readonly [number, number, number]> = [
  [-4.3, -69.4, 200],
  [0, -66.4, 270],
  [4.3, -69.4, 340],
  [-78, 21.8, 270],
  [-72, 21.8, 270],
  [52, 18.6, 270],
  [60, 18.6, 270],
  [-27.4, 35, 0],
  [-27.4, 42, 0],
  [28, 35, 180],
  [28, 42, 180],
  [-6.6, 71.8, 0],
  [6.6, 71.8, 180],
  [-110.3, 43.7, 230],
  [-124.2, 42.2, 293],
  [-130.6, 45.9, 325],
  [-129.7, 62.9, 40],
  [-120.3, 66.6, 84],
  [20.3, 104.6, 270],
  [-0.4, 105.8, 270],
  [-23.1, 105.3, 270],
  [-41.8, 104.9, 270],
];

/** 돗자리 [x, z, 돌린 각도] */
export const CAMPUS_MATS: ReadonlyArray<readonly [number, number, number]> = [
  [-138.5, 52, 20],
  [-107.5, 68, -15],
  [-60, 98, 10],
  [-32, 97, -20],
  [30, 99, 25],
  [52, 98, 0],
];

/** 서서 이야기하는 무리 [x, z, 인원] */
export const CAMPUS_CHATS: ReadonlyArray<readonly [number, number, number]> = [
  [-56, 21.8, 3],
  [-49.5, 21.4, 2],
  [66, 21.5, 2],
  [-4.6, 10, 2],
  [4.8, 10, 3],
  [-12.5, -73.5, 3],
  [9.6, -76.5, 2],
  [-33, -8.5, 2],
  [33.5, -7.6, 3],
  [-3.4, 73.2, 2],
  // 보드장 구경
  [-114, 0.5, 2],
];

/** 운동장 트랙. 양 끝이 반원이고 가운데가 곧은 모양이다. */
export const CAMPUS_TRACK = { x: -124, z: -68, half: 15, lanes: [16.15, 17.55, 18.85] } as const;

/** 농구 코트 두 면과 트랙 안쪽 풋살장. goal은 가운데에서 골대(농구는 림)까지의 거리다. */
export const CAMPUS_GAMES = [
  {
    sport: "basketball",
    x: 95,
    z: 54.5,
    halfWidth: 7,
    halfLength: 12.2,
    goal: 12.4,
    players: 4,
    ground: 0.52,
  },
  {
    sport: "basketball",
    x: 114,
    z: 54.5,
    halfWidth: 7,
    halfLength: 12.2,
    goal: 12.4,
    players: 3,
    ground: 0.52,
  },
  {
    sport: "futsal",
    x: -124,
    z: -68,
    halfWidth: 9.4,
    halfLength: 19,
    goal: 20,
    players: 4,
    ground: 0.63,
  },
] as const;

/** 보드장. 남북으로 길고, 크기는 모델(campus.py skatepark)과 같은 값이다. */
export const SKATE_PARK = {
  north: -11,
  south: 12,
  /** 양 끝 곡면(쿼터파이프)의 길이와 높이 */
  ramp: 4.6,
  height: 2.2,
  /** 서쪽 길 가운데의 받침대: 중심, 윗면 절반 길이, 경사 길이, 높이 */
  box: { x: -118.5, z: 0.5, flat: 2, slope: 3, height: 0.9 },
  /** 동쪽 길의 둥근 언덕 */
  rollers: { x: -109.5, zs: [-5.5, 6.5], half: 2.5, height: 0.6 },
} as const;

/** 보드장 바닥의 높이(m) */
export function skateHeight(x: number, z: number): number {
  const { north, south, ramp, height, box, rollers } = SKATE_PARK;
  const beyond = Math.min(ramp, Math.max(north - z, z - south));
  if (beyond > 0) {
    const radius = (ramp ** 2 + height ** 2) / (2 * height);
    return radius - Math.sqrt(radius ** 2 - beyond ** 2);
  }
  if (Math.abs(x - box.x) < 3.5) {
    const over = Math.abs(z - box.z) - box.flat;
    return box.height * Math.min(1, Math.max(0, 1 - over / box.slope));
  }
  const near = rollers.zs.find((at) => Math.abs(z - at) < rollers.half);
  if (near === undefined || Math.abs(x - rollers.x) > 3.5) return 0;
  return (rollers.height / 2) * (1 + Math.cos((Math.PI * (z - near)) / rollers.half));
}

/** 양 끝 곡면에서 돌아 나오는 고리 */
const skateLoop = (x: number): Point[] =>
  [1, -1].flatMap((end) =>
    Array.from({ length: 13 }, (_, i) => {
      const angle = (Math.PI * i) / 12;
      const middle = end > 0 ? SKATE_PARK.south + 1.8 : SKATE_PARK.north - 1.8;
      return [x - end * 2 * Math.cos(angle), middle + end * 2 * Math.sin(angle)] as const;
    }),
  );

/** 자전거와 보드가 도는 닫힌 길. 진행 방향으로 적는다. */
export const CAMPUS_RIDES: ReadonlyArray<{
  kind: "bike" | "board";
  count: number;
  speed: number;
  /** 바닥 높이 */
  ground: number;
  points: readonly Point[];
  /** 바닥에서 솟은 높이. 보드장의 경사면을 오르내린다. */
  rise?: (x: number, z: number) => number;
}> = [
  {
    // 남쪽 마당과 대강당 앞을 크게 한 바퀴
    kind: "bike",
    count: 10,
    speed: 4,
    ground: 0.32,
    points: [
      [-83, 25.4],
      ...arcAroundHall(29.6, -51.3, 51.3, 14),
      [67, 25.4],
      [69, 26.4],
      [69.6, 27.8],
      [69, 29.2],
      [67, 30.1],
      ...arcAroundHall(26.9, 59.1, -59.1, 14),
      [-83, 30.1],
      [-85, 29.2],
      [-85.6, 27.8],
      [-85, 26.4],
    ],
  },
  // 보드장
  {
    kind: "board",
    count: 5,
    speed: 4.4,
    ground: 0.44,
    points: skateLoop(SKATE_PARK.box.x),
    rise: skateHeight,
  },
  {
    kind: "board",
    count: 5,
    speed: 4,
    ground: 0.44,
    points: skateLoop(SKATE_PARK.rollers.x),
    rise: skateHeight,
  },
  {
    // 관제실 뒤 둥근 화단 둘레
    kind: "board",
    count: 2,
    speed: 2.5,
    ground: 0.32,
    points: Array.from({ length: 32 }, (_, i) => {
      const angle = (Math.PI * i) / 16;
      return [7.2 * Math.cos(angle), -71 + 7.2 * Math.sin(angle)] as const;
    }),
  },
  {
    // 앞쪽 공원 연못 둘레
    kind: "bike",
    count: 4,
    speed: 3.6,
    ground: 0.46,
    points: [
      [32.9, 116.9],
      [34.5, 113],
      [31.7, 109.2],
      [25.5, 107.2],
      [16.3, 107],
      [4.8, 107.8],
      [-8, 108.3],
      [-20.8, 107.8],
      [-32.3, 107],
      [-41.5, 107.2],
      [-47.7, 109.2],
      [-50.5, 113],
      [-48.9, 116.9],
      [-44.5, 119],
      [-38.6, 120.4],
      [-31.6, 122.3],
      [-24.1, 124.9],
      [-16.1, 127.6],
      [-8, 128.7],
      [0.1, 127.6],
      [8.1, 124.9],
      [15.6, 122.3],
      [22.6, 120.4],
      [28.5, 119],
    ],
  },
];
