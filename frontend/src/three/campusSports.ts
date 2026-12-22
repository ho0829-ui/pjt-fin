import { CAMPUS_GAMES } from "./campusPaths";

/**
 * 농구와 풋살 경기. three.js 없이 좌표만 계산한다.
 * 공을 가진 사람이 몰고 가다 패스하거나 슛하고, 상대는 한 명씩 맡아 막는다.
 */
export type SportKind = "basketball" | "futsal";

export interface PlayerPose {
  x: number;
  z: number;
  /** 바라보는 방향 */
  dx: number;
  dz: number;
  speed: number;
  stride: number;
  sport: SportKind;
  team: 0 | 1;
  action: "run" | "dribble" | "throw" | "kick" | "defend" | "cheer";
  /** throw·kick 동작의 진행도 0~1 */
  progress: number;
  /** 뛰어오른 높이(m) */
  jump: number;
  ground: number;
}

export interface BallPose {
  x: number;
  y: number;
  z: number;
  sport: SportKind;
}

interface Player {
  pose: PlayerPose;
  /** 우리 편 안에서의 번호. 상대편 같은 번호를 맡는다. */
  slot: number;
  keeper: boolean;
  vx: number;
  vz: number;
  acting: number;
}

interface Flight {
  from: readonly [number, number, number];
  to: readonly [number, number, number];
  time: number;
  duration: number;
  arc: number;
  /** 받을 사람. 없으면 슛이다. */
  receiver: Player | null;
  scores: boolean;
}

const ACT_SECONDS = 0.55;
/** 발이나 손으로 끌어올 때 공의 최고 속도(m/s) */
const BALL_SPEED = 9;
const CHEER_SECONDS = 2.2;
/** 공을 튕기는 속도(rad/s) */
export const DRIBBLE_RATE = 9;

const RULES = {
  basketball: { run: 3.3, pass: 9.5, range: 7.5, hit: 0.5, arc: 2.6, hold: [1, 2.4], ball: 0.2 },
  futsal: { run: 3.9, pass: 11, range: 11, hit: 0.3, arc: 0.25, hold: [0.7, 1.9], ball: 0.2 },
} as const;

/** 공격할 때 서는 자리. [옆, 골대까지 남은 거리]를 코트 절반 크기에 대한 비율로 적는다. */
const SPOTS: Record<SportKind, ReadonlyArray<readonly [number, number]>> = {
  basketball: [
    [0, 0.72],
    [-0.75, 0.42],
    [0.75, 0.36],
    [0.32, 0.14],
  ],
  futsal: [
    [0, 0.95],
    [-0.7, 0.62],
    [0.7, 0.56],
    [0.1, 0.24],
  ],
};

const clamp = (value: number, limit: number) => Math.min(limit, Math.max(-limit, value));

function createGame(game: (typeof CAMPUS_GAMES)[number], random: () => number) {
  const { sport, x: cx, z: cz, halfWidth, halfLength, goal, players: perTeam, ground } = game;
  const rule = RULES[sport];
  const players: Player[] = [];
  /** 코트 가운데를 원점으로 한 좌표로 계산하고 마지막에 옮긴다. */
  const ball = { x: 0, y: 1, z: 0 };
  const ballPose: BallPose = { x: cx, y: ground + 1, z: cz, sport };

  for (const team of [0, 1] as const) {
    const total = perTeam + (sport === "futsal" ? 1 : 0);
    for (let slot = 0; slot < total; slot += 1) {
      const side = team === 0 ? -1 : 1;
      const keeper = slot === perTeam;
      const spot = SPOTS[sport][slot % SPOTS[sport].length]!;
      players.push({
        slot,
        keeper,
        vx: 0,
        vz: 0,
        acting: 0,
        pose: {
          x: keeper ? 0 : spot[0] * halfWidth * 0.8,
          z: keeper ? side * (goal - 0.8) : side * (2 + spot[1] * halfLength * 0.6),
          dx: 0,
          dz: -side,
          speed: 0,
          stride: random() * 5,
          sport,
          team,
          action: "run",
          progress: 0,
          jump: 0,
          ground,
        },
      });
    }
  }
  const fielders = players.filter(({ keeper }) => !keeper);
  const between = ([low, high]: readonly [number, number]) => low + (high - low) * random();

  let holder: Player = fielders[0]!;
  let hold = between(rule.hold);
  let flight: Flight | null = null;
  let cheer = 0;
  /** 골이 들어가 공이 골대에 있는 동안 */
  let restarting = false;
  let clock = random() * 10;
  /** 0번 편은 z가 커지는 쪽, 1번 편은 작아지는 쪽 골대를 노린다. */
  const attack = (team: number) => (team === 0 ? 1 : -1);

  function give(player: Player): void {
    holder = player;
    hold = between(rule.hold);
    flight = null;
  }

  function launch(to: Flight["to"], arc: number, receiver: Player | null, scores: boolean): void {
    const from = [ball.x, ball.y, ball.z] as const;
    const distance = Math.hypot(to[0] - from[0], to[2] - from[2]);
    const speed = receiver || sport === "futsal" ? rule.pass : rule.pass * 0.75;
    flight = {
      from,
      to,
      time: 0,
      duration: Math.max(0.25, distance / speed),
      arc,
      receiver,
      scores,
    };
    holder.acting = ACT_SECONDS;
    holder.pose.action = sport === "futsal" ? "kick" : "throw";
  }

  /** 상대가 얼마나 비켜나 있는지. 클수록 패스하기 좋다. */
  function openness(player: Player): number {
    return Math.min(
      ...fielders
        .filter(({ pose }) => pose.team !== player.pose.team)
        .map(({ pose }) => Math.hypot(pose.x - player.pose.x, pose.z - player.pose.z)),
    );
  }

  function decide(): void {
    const { team, x, z } = holder.pose;
    const way = attack(team);
    const toGoal = Math.hypot(x, goal * way - z);
    if (!holder.keeper && toGoal < rule.range && random() < 0.55) {
      const scores = random() < rule.hit;
      if (sport === "basketball") {
        launch([scores ? 0 : (random() - 0.5) * 1.2, 3.05, goal * way], rule.arc, null, scores);
      } else {
        // 빗나간 슛은 골키퍼 품으로 간다.
        const keeper = players.find((p) => p.keeper && p.pose.team !== team)!;
        const aim = (random() < 0.5 ? -1 : 1) * (0.5 + random() * 0.7);
        const to = scores
          ? ([aim, 0.4 + random(), (goal + 0.5) * way] as const)
          : ([keeper.pose.x, 0.7, keeper.pose.z] as const);
        launch(to, rule.arc, scores ? null : keeper, scores);
      }
      return;
    }
    const mates = fielders.filter((p) => p !== holder && p.pose.team === team);
    const best = mates
      .map((mate) => ({ mate, value: openness(mate) + random() * 4 + mate.pose.z * way * 0.12 }))
      .sort((a, b) => b.value - a.value)[0]!.mate;
    // 가끔은 맡고 있던 상대가 가로챈다.
    const thief = fielders.find((p) => p.pose.team !== team && p.slot === best.slot);
    const receiver = thief && random() < 0.14 ? thief : best;
    launch([receiver.pose.x, 1, receiver.pose.z], sport === "futsal" ? 0.1 : 0.5, receiver, false);
  }

  function closestToBall(from: readonly Player[]): Player[] {
    const away = ({ pose }: Player) => Math.hypot(pose.x - ball.x, pose.z - ball.z);
    return [...from].sort((a, b) => away(a) - away(b));
  }

  function land(done: Flight): void {
    if (done.receiver) {
      give(done.receiver);
      return;
    }
    const { team } = holder.pose;
    if (done.scores) {
      cheer = CHEER_SECONDS;
      // 공은 골대에 잠시 머물고, 골을 먹은 편에서 가장 가까운 사람이 가져간다.
      holder = closestToBall(players.filter((p) => p.pose.team !== team))[0]!;
      restarting = true;
      flight = null;
      return;
    }
    const nearest = closestToBall(fielders);
    const rebound = nearest[random() < 0.7 ? 0 : 1]!;
    launch([rebound.pose.x, 1, rebound.pose.z], 0.8, rebound, false);
    holder.acting = 0;
  }

  function targetOf(player: Player): readonly [number, number] {
    const { pose, slot, keeper } = player;
    const way = attack(pose.team);
    if (keeper) return [clamp(ball.x * 0.3, 1.4), -way * (goal - 0.8)];
    const mine = holder.pose.team === pose.team;
    if (mine) {
      const [side, left] = SPOTS[sport][slot % SPOTS[sport].length]!;
      const sway = Math.sin(clock * 0.7 + slot * 2.1) * 1.3;
      // 공이 우리 진영에 있으면 함께 조금 물러난다.
      const lag = Math.max(0, goal - ball.z * way - halfLength) * 0.55;
      if (player === holder && !flight) {
        const lane = side * halfWidth * 0.6 + sway;
        return [lane, way * (goal - left * halfLength * 0.55 - 2.2)];
      }
      return [side * halfWidth * 0.85 + sway, way * (goal - 1.2 - left * halfLength - lag)];
    }
    // 맡은 상대와 우리 골대 사이에 선다.
    const mark = fielders.find((p) => p.pose.team !== pose.team && p.slot === slot)!;
    const ownGoal = -way * goal;
    const gx = -mark.pose.x;
    const gz = ownGoal - mark.pose.z;
    const length = Math.hypot(gx, gz) || 1;
    const gap = Math.min(length * 0.6, mark === holder ? 1.5 : 2.2);
    return [mark.pose.x + (gx / length) * gap, mark.pose.z + (gz / length) * gap];
  }

  function move(dt: number): void {
    for (const player of players) {
      const { pose } = player;
      const receiving = flight?.receiver === player;
      let [tx, tz] = targetOf(player);
      if (receiving) [tx, tz] = [flight!.to[0], flight!.to[2]];
      let ax = tx - pose.x;
      let az = tz - pose.z;
      const far = Math.hypot(ax, az);
      const top = rule.run * (player === holder ? 0.85 : 1) * (cheer > 0 ? 0.45 : 1);
      const wanted = Math.min(top, far * 1.6);
      ax = far > 0.05 ? (ax / far) * wanted : 0;
      az = far > 0.05 ? (az / far) * wanted : 0;
      // 가까운 사람과는 서로 밀어낸다.
      for (const other of players) {
        if (other === player) continue;
        const ox = pose.x - other.pose.x;
        const oz = pose.z - other.pose.z;
        const near = Math.hypot(ox, oz);
        if (near > 1.7 || near < 1e-6) continue;
        const push = (1.7 - near) * 5;
        ax += (ox / near) * push;
        az += (oz / near) * push;
      }
      const ease = Math.min(1, dt * 5);
      player.vx += (ax - player.vx) * ease;
      player.vz += (az - player.vz) * ease;
      const speed = Math.hypot(player.vx, player.vz);
      if (speed > top) {
        player.vx *= top / speed;
        player.vz *= top / speed;
      }
      pose.x = clamp(pose.x + player.vx * dt, halfWidth);
      pose.z = clamp(pose.z + player.vz * dt, player.keeper ? goal - 0.5 : halfLength);
      pose.speed = Math.min(speed, top);
      pose.stride += pose.speed * dt;

      // 빨리 뛸 때는 앞을, 아니면 공을 본다. 골을 노리는 사람은 골대를 본다.
      let lookX = ball.x - pose.x;
      let lookZ = ball.z - pose.z;
      if (player === holder) {
        const aim = flight ? flight.to : ([0, 0, goal * attack(pose.team)] as const);
        [lookX, lookZ] = [aim[0] - pose.x, aim[2] - pose.z];
      }
      if (pose.speed > 1.8 && player.acting <= 0) [lookX, lookZ] = [player.vx, player.vz];
      const look = Math.hypot(lookX, lookZ);
      if (look > 0.3) {
        const turn = Math.min(1, dt * 8);
        const nx = pose.dx + (lookX / look - pose.dx) * turn;
        const nz = pose.dz + (lookZ / look - pose.dz) * turn;
        const size = Math.hypot(nx, nz);
        // 정반대로 돌 때 방향이 0이 되지 않게 옆으로 튼다.
        [pose.dx, pose.dz] = size > 0.05 ? [nx / size, nz / size] : [-pose.dz, pose.dx];
      }

      if (player.acting > 0) {
        player.acting = Math.max(0, player.acting - dt);
        pose.progress = 1 - player.acting / ACT_SECONDS;
        pose.jump =
          pose.action === "throw" && !flight?.receiver
            ? Math.sin(pose.progress * Math.PI) * 0.45
            : 0;
      } else {
        pose.progress = 0;
        pose.jump = 0;
        const defending = holder.pose.team !== pose.team;
        const closeToBall = Math.hypot(ball.x - pose.x, ball.z - pose.z) < 3.2;
        if (cheer > 0 && defending && !player.keeper) pose.action = "cheer";
        else if (player === holder && !flight && !restarting) pose.action = "dribble";
        else if (defending && closeToBall && sport === "basketball") pose.action = "defend";
        else if (player.keeper) pose.action = "defend";
        else pose.action = "run";
      }
    }
  }

  function moveBall(dt: number): void {
    if (flight) {
      flight.time += dt;
      const t = Math.min(1, flight.time / flight.duration);
      const { from, to, arc } = flight;
      ball.x = from[0] + (to[0] - from[0]) * t;
      ball.z = from[2] + (to[2] - from[2]) * t;
      ball.y = from[1] + (to[1] - from[1]) * t + arc * 4 * t * (1 - t);
      if (sport === "futsal" && flight.receiver) ball.y = rule.ball + arc * 4 * t * (1 - t);
      if (t >= 1) land(flight);
      return;
    }
    if (restarting) {
      ball.y += (rule.ball - ball.y) * Math.min(1, dt * 4);
      return;
    }
    const { pose } = holder;
    const forward = sport === "futsal" ? 0.75 + Math.sin(pose.stride * 2.2) * 0.2 : 0.55;
    const side = sport === "futsal" ? 0 : 0.5;
    // 손이나 발 쪽으로 부드럽게 끌어와 공이 순간이동하지 않게 한다.
    const pull = Math.min(1, dt * 12);
    const wayX = pose.x + pose.dx * forward + pose.dz * side - ball.x;
    const wayZ = pose.z + pose.dz * forward - pose.dx * side - ball.z;
    const reach = Math.min(pull, (BALL_SPEED * dt) / Math.max(Math.hypot(wayX, wayZ), 1e-6));
    ball.x += wayX * reach;
    ball.z += wayZ * reach;
    const height =
      sport === "futsal"
        ? rule.ball
        : rule.ball + Math.abs(Math.cos(clock * DRIBBLE_RATE * 0.5)) * 1.1;
    ball.y += (height - ball.y) * (sport === "futsal" ? pull : Math.min(1, dt * 30));
  }

  const outside = players.map(({ pose }) => ({ ...pose }));
  function publish(): void {
    players.forEach(({ pose }, i) => {
      Object.assign(outside[i]!, pose);
      outside[i]!.x += cx;
      outside[i]!.z += cz;
    });
    ballPose.x = cx + ball.x;
    ballPose.y = ground + ball.y;
    ballPose.z = cz + ball.z;
  }

  return {
    players: outside as readonly PlayerPose[],
    ball: ballPose as Readonly<BallPose>,
    /** 공을 튕기는 박자. 손동작을 맞추는 데 쓴다. */
    beat: () => clock * DRIBBLE_RATE * 0.5,
    step(dt: number): void {
      clock += dt;
      cheer = Math.max(0, cheer - dt);
      if (restarting && cheer <= 0) {
        restarting = false;
        launch([holder.pose.x, 1, holder.pose.z], 0.3, holder, false);
        holder.acting = 0;
      } else if (!flight && cheer <= 0) {
        hold -= dt;
        if (hold <= 0) decide();
      }
      move(dt);
      moveBall(dt);
      publish();
    },
  };
}

export interface CampusSports {
  readonly players: readonly PlayerPose[];
  readonly balls: ReadonlyArray<Readonly<BallPose>>;
  /** i번째 선수가 뛰는 경기의 드리블 박자 */
  beatOf(player: number): number;
  step(seconds: number): void;
}

export function createCampusSports(random: () => number = Math.random): CampusSports {
  const games = CAMPUS_GAMES.map((game) => createGame(game, random));
  const owners = games.flatMap((game) => game.players.map(() => game));
  for (const game of games) game.step(0.01);
  return {
    players: games.flatMap(({ players }) => players),
    balls: games.map(({ ball }) => ball),
    beatOf: (player) => owners[player]!.beat(),
    step(seconds) {
      const dt = Math.min(Math.max(seconds, 0), 0.1);
      if (dt > 0) for (const game of games) game.step(dt);
    },
  };
}
