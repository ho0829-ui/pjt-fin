/** 그래프 탐색. 지도와 고른 방법만으로 매 걸음의 상태를 미리 계산한다. 이웃은 알파벳 순서로 본다. */
export type Finder = "BFS" | "DFS";

export interface GraphRoom {
  name: string;
  /** 위에서 내려다본 자리. x는 오른쪽, z는 앞쪽이다. */
  x: number;
  z: number;
}

export interface GraphMap {
  key: string;
  label: string;
  rooms: readonly GraphRoom[];
  edges: readonly (readonly [string, string])[];
  start: string;
  goal: string;
}

export interface SearchStep {
  /** ready: 출발하기 전, visit: 새 방에 들어감, back: 막혀서 되돌아옴 */
  kind: "ready" | "visit" | "back";
  /** 로봇이 있는 방 */
  at: string;
  /** 바로 앞 걸음에 있던 방 */
  from: string | null;
  /** BFS는 줄(앞이 먼저 나감), DFS는 지금까지 들어온 길(끝이 맨 위), 직접 할 때는 갈 수 있는 방 */
  waiting: readonly string[];
  /** 방문한 순서 */
  order: readonly string[];
  /** 어느 방에서 처음 보았는지. 여기 있으면 방문 표시를 한 방이다. */
  parent: Readonly<Record<string, string | null>>;
  /** 이 걸음에서 새로 기다리게 된 방 */
  added: readonly string[];
}

export const GRAPH_MAPS: readonly GraphMap[] = [
  {
    key: "rooms",
    label: "연구실 6곳",
    rooms: [
      { name: "A", x: -6.4, z: 0 },
      { name: "B", x: -2.8, z: -1.5 },
      { name: "C", x: -1.9, z: 2 },
      { name: "D", x: 0.6, z: -4.3 },
      { name: "E", x: 3.2, z: -0.8 },
      { name: "F", x: 6.2, z: 2 },
    ],
    edges: [
      ["A", "B"],
      ["A", "C"],
      ["B", "D"],
      ["B", "E"],
      ["C", "F"],
      ["E", "F"],
    ],
    start: "A",
    goal: "F",
  },
  {
    key: "tree",
    label: "갈래 많은 나무",
    rooms: [
      { name: "A", x: -6.6, z: -0.5 },
      { name: "B", x: -3.3, z: -3.5 },
      { name: "C", x: -2.9, z: -0.5 },
      { name: "D", x: -3.1, z: 2.3 },
      { name: "E", x: 1.2, z: -3.5 },
      { name: "F", x: 5.9, z: -3.3 },
      { name: "G", x: 1.5, z: -0.6 },
      { name: "H", x: 5.9, z: -0.1 },
      { name: "I", x: 1.2, z: 2.3 },
    ],
    edges: [
      ["A", "B"],
      ["A", "C"],
      ["A", "D"],
      ["B", "E"],
      ["C", "G"],
      ["D", "I"],
      ["E", "F"],
      ["G", "H"],
    ],
    start: "A",
    goal: "F",
  },
  {
    key: "ring",
    label: "한쪽이 긴 고리",
    rooms: [
      { name: "A", x: -6, z: 0.8 },
      { name: "B", x: -4.8, z: -2 },
      { name: "C", x: -1.7, z: -3.2 },
      { name: "D", x: 1.7, z: -3.2 },
      { name: "E", x: 4.8, z: -2 },
      { name: "F", x: 6, z: 0.8 },
      { name: "G", x: 0, z: 1.9 },
    ],
    edges: [
      ["A", "B"],
      ["B", "C"],
      ["C", "D"],
      ["D", "E"],
      ["E", "F"],
      ["A", "G"],
      ["F", "G"],
    ],
    start: "A",
    goal: "F",
  },
];

/** 인접 리스트. 방마다 이웃을 알파벳 순서로 적는다. */
export function neighborsOf(map: GraphMap): Record<string, string[]> {
  return Object.fromEntries(
    map.rooms.map(({ name }) => [
      name,
      map.edges
        .filter((edge) => edge.includes(name))
        .map(([a, b]) => (a === name ? b : a))
        .sort(),
    ]),
  );
}

/** 너비 우선: 줄 맨 앞을 꺼내 방문하고, 처음 보는 이웃을 맨 뒤에 세운다. 세울 때 방문 표시를 한다. */
export function runBfs(map: GraphMap): SearchStep[] {
  const neighbors = neighborsOf(map);
  const steps: SearchStep[] = [
    {
      kind: "ready",
      at: map.start,
      from: null,
      waiting: [map.start],
      order: [],
      parent: { [map.start]: null },
      added: [map.start],
    },
  ];
  for (;;) {
    const last = steps[steps.length - 1]!;
    const [at, ...rest] = last.waiting;
    if (at === undefined) return steps;
    const added = neighbors[at]!.filter((name) => !(name in last.parent));
    steps.push({
      kind: "visit",
      at,
      from: last.at,
      waiting: [...rest, ...added],
      order: [...last.order, at],
      parent: { ...last.parent, ...Object.fromEntries(added.map((name) => [name, at])) },
      added,
    });
  }
}

/** 깊이 우선(재귀): 처음 보는 이웃이 있으면 들어가고, 없으면 들어온 길로 한 칸 돌아온다. */
export function runDfs(map: GraphMap): SearchStep[] {
  const neighbors = neighborsOf(map);
  const steps: SearchStep[] = [
    {
      kind: "ready",
      at: map.start,
      from: null,
      waiting: [],
      order: [],
      parent: {},
      added: [],
    },
  ];
  const enter = (name: string, from: string | null) => {
    const last = steps[steps.length - 1]!;
    steps.push({
      kind: "visit",
      at: name,
      from: last.at,
      waiting: [...last.waiting, name],
      order: [...last.order, name],
      parent: { ...last.parent, [name]: from },
      added: [name],
    });
  };
  enter(map.start, null);
  for (;;) {
    const last = steps[steps.length - 1]!;
    // 모든 방을 보았으면 남은 되돌아오기는 새로 알려 주는 것이 없어 여기서 마친다.
    if (last.order.length === map.rooms.length) return steps;
    const unseen = neighbors[last.at]!.find((name) => !(name in last.parent));
    if (unseen !== undefined) {
      enter(unseen, last.at);
      continue;
    }
    const waiting = last.waiting.slice(0, -1);
    const back = waiting[waiting.length - 1];
    if (back === undefined) return steps;
    steps.push({ ...last, kind: "back", at: back, from: last.at, waiting, added: [] });
  }
}

export const runSearch = (map: GraphMap, finder: Finder): SearchStep[] =>
  finder === "BFS" ? runBfs(map) : runDfs(map);

/** 직접 찾기의 한 걸음. 지금까지 본 방과 이어지지 않은 방이면 null */
export function walkTo(map: GraphMap, last: SearchStep, room: string): SearchStep | null {
  if (last.order.includes(room)) return null;
  const neighbors = neighborsOf(map);
  // 지금 있는 방에서 이어지면 그 길로, 아니면 가장 최근에 본 방에서 이어진 길로 간다.
  const from = [last.at, ...[...last.order].reverse()].find((name) =>
    neighbors[name]?.includes(room),
  );
  if (from === undefined || !last.order.includes(from)) return null;
  const order = [...last.order, room];
  const added = neighbors[room]!.filter(
    (name) => !order.includes(name) && !last.waiting.includes(name),
  );
  return {
    kind: "visit",
    at: room,
    from: last.at,
    waiting: [...last.waiting.filter((name) => name !== room), ...added],
    order,
    parent: { ...last.parent, [room]: from },
    added,
  };
}

/** 누른 방들을 차례로 따라간다. 갈 수 없는 방은 건너뛴다. */
export function runWalk(map: GraphMap, picks: readonly string[]): SearchStep[] {
  const next = neighborsOf(map)[map.start]!;
  const steps: SearchStep[] = [
    {
      kind: "ready",
      at: map.start,
      from: null,
      waiting: next,
      order: [map.start],
      parent: { [map.start]: null },
      added: next,
    },
  ];
  for (const room of picks) {
    const step = walkTo(map, steps[steps.length - 1]!, room);
    if (step) steps.push(step);
  }
  return steps;
}

/** 출발한 방부터 그 방까지 온 길. 아직 보지 못한 방이면 빈 목록 */
export function pathTo(parent: SearchStep["parent"], room: string): string[] {
  const path: string[] = [];
  for (let at: string | null | undefined = room; at != null; at = parent[at]) {
    if (!(at in parent)) return [];
    path.unshift(at);
  }
  return path;
}

/** 길의 칸 수(지나간 복도 수) */
export const pathLength = (path: readonly string[]) => Math.max(0, path.length - 1);

/** 보물 방을 처음 방문한 걸음. 아직이면 -1 */
export const foundIndex = (map: GraphMap, steps: readonly SearchStep[]) =>
  steps.findIndex(({ order }) => order.includes(map.goal));
