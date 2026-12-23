<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { detectDeviceQuality } from "@/three/quality";
import { readSavedViewMode } from "@/views/S12-lab/labHelpers";

import type { TcpStageHandle } from "./createTcpStage";
import {
  countLost,
  countRtts,
  MAX_WINDOW,
  pendingPackets,
  RENO_START,
  renoNext,
  runReno,
  sendRound,
  type TcpPhase,
  type TcpRound,
  type TcpTrouble,
  type TcpWindow,
  TOTAL_PACKETS,
} from "./engine";

/**
 * TCP 연결과 혼잡 제어 실험. RTT마다 몇 개를 보낼지 직접 정해 라우터 칸 수를 알아내고,
 * 같은 길을 TCP Reno에 맡긴 결과와 견준다.
 */
const props = defineProps<{
  /** 다른 단계에 다녀왔을 때 하던 곳에서 잇는다. 화면을 여는 동안만 기억하고 저장하지 않는다. */
  initialState?: TcpLabState | null;
}>();
const emit = defineEmits<{ activity: [] }>();

type Player = "ME" | "RENO";
const PLAYERS: readonly { key: Player; label: string; rule: string }[] = [
  { key: "ME", label: "내가 조절하기", rule: "한 번에 몇 개를 보낼지 직접 정해요" },
  { key: "RENO", label: "TCP Reno", rule: "ACK를 보고 보낼 개수를 스스로 정해요" },
];
const DOORS = [
  { slots: 8, label: "좁은 문" },
  { slots: 12, label: "넓은 문" },
] as const;
const BUFFERS = [
  { rwnd: 16, label: "넉넉한 선반" },
  { rwnd: 4, label: "작은 선반" },
] as const;
const TROUBLES: readonly { key: TcpTrouble; label: string }[] = [
  { key: "drop", label: "패킷 하나 떨어뜨리기" },
  { key: "block", label: "길 막기" },
];
const PHASE_NAMES: Record<TcpPhase, string> = {
  "slow-start": "느린 시작",
  avoidance: "혼잡 회피",
  recovery: "빠른 회복",
};

/** 한 장면의 이름과 길이(ms). 앞의 셋은 연결, 뒤의 넷은 묶음 하나를 보내는 동안이다. */
const BEATS = {
  syn: 650,
  "syn-ack": 650,
  ack: 650,
  send: 950,
  arrive: 1150,
  reply: 1000,
  wait: 1300,
} as const;
export type TcpBeat = keyof typeof BEATS;
const HANDSHAKE = ["syn", "syn-ack", "ack"] as const;

interface TcpRecord {
  key: string;
  player: Player;
  troubled: boolean;
  slots: number;
  rwnd: number;
  rtts: number;
  lost: number;
}
export interface TcpLabState {
  player: Player;
  slots: number;
  rwnd: number;
  fast: boolean;
  shaken: number;
  rounds: TcpRound[];
  armed: TcpTrouble | null;
  known: number[];
  records: TcpRecord[];
}

const player = ref<Player>(props.initialState?.player ?? "ME");
const slots = ref<number>(props.initialState?.slots ?? 8);
const rwnd = ref<number>(props.initialState?.rwnd ?? 16);
const fast = ref(props.initialState?.fast ?? false);
/** 주고받은 연결 인사 수. 셋이면 길이 열린다. */
const shaken = ref(props.initialState?.shaken ?? 0);
/** ACK까지 모두 돌아온 묶음 */
const rounds = ref<TcpRound[]>(props.initialState?.rounds ?? []);
/** 다음 묶음에 일으킬 사고 */
const armed = ref<TcpTrouble | null>(props.initialState?.armed ?? null);
/** 넘쳐 봐서 칸 수를 알아낸 라우터 */
const known = ref<number[]>(props.initialState?.known ?? []);
const records = ref<TcpRecord[]>(props.initialState?.records ?? []);

/** 길 위에 있는 묶음 */
const live = ref<TcpRound | null>(null);
const beat = ref<TcpBeat | null>(null);
const playing = ref(false);
const waitingForMe = ref(false);

const route = computed(() => ({ slots: slots.value, rwnd: rwnd.value }));
const pending = computed(() => pendingPackets(rounds.value));
const finished = computed(() => pending.value.length === 0);
const started = computed(() => shaken.value > 0 || beat.value !== null);
const asking = computed(() => waitingForMe.value && playing.value);
const doorKnown = computed(() => known.value.includes(slots.value));
/** 끝난 묶음과, 이미 결과가 드러난 만큼의 지금 묶음 */
const spillShown = computed(() => beat.value !== "send" && live.value !== null);
const signalShown = computed(() => beat.value === "reply" || beat.value === "wait");

const choices = computed(() => {
  const now = rounds.value.at(-1)?.cwnd ?? 1;
  return [
    { key: "half", label: "절반", cwnd: Math.max(1, Math.floor(now / 2)), off: now === 1 },
    { key: "same", label: "그대로", cwnd: now, off: false },
    { key: "more", label: "하나 더", cwnd: now + 1, off: now >= MAX_WINDOW },
    { key: "double", label: "두 배", cwnd: Math.min(MAX_WINDOW, now * 2), off: now >= MAX_WINDOW },
  ];
});

const result = computed(() => ({
  rtts: countRtts(rounds.value),
  lost: countLost(rounds.value),
  troubled: rounds.value.some(({ lost }) => lost.some(({ why }) => why !== "router")),
}));

function sendMessage(round: TcpRound): string {
  const count = round.sent.length;
  if (count < round.cwnd && count === rwnd.value) {
    return `${round.cwnd}개를 보내고 싶지만, 받는 쪽 선반이 ${rwnd.value}칸이라 ${count}개만 보내요`;
  }
  const again = rounds.value.at(-1)?.lost[0];
  if (again && count < Math.min(round.cwnd, pending.value.length)) {
    return `잃은 ${again.seq}번부터 다시! 선반 자리가 모자라 ${count}개만 보내요`;
  }
  if (again) return `잃은 ${again.seq}번부터 다시, ${count}개를 보내요`;
  return count === 1 ? "먼저 1개만 보내 봐요" : `${count}개를 한꺼번에 보내요`;
}

function arriveMessage({ sent, lost }: TcpRound): string {
  const why = lost[0]?.why;
  if (!why) return `${sent.length}개 모두 도착했어요`;
  if (why === "block") return `길이 막혀서 ${lost.length}개가 모두 떨어졌어요`;
  const spilled = lost.filter((loss) => loss.why === "router").length;
  if (spilled > 0) return `라우터가 꽉 찼어요! ${spilled}개가 넘쳐서 떨어졌어요`;
  return `${lost[0]!.seq}번이 가다가 떨어졌어요`;
}

function replyMessage(round: TcpRound): string {
  const reno = player.value === "RENO";
  if (round.signal === "timeout") return "뒤따라 도착한 것이 적어 3 중복 ACK가 되지 않아요";
  if (round.signal === "dup-ack") {
    const wanted = Math.min(...round.lost.map(({ seq }) => seq));
    return `"${wanted}번 주세요" ACK가 또 와요. 3 중복 ACK! ${reno ? "절반으로 줄여요" : "살짝 막혔나 봐요"}`;
  }
  if (pending.value.length === round.sent.length) return "마지막 ACK까지 돌아왔어요";
  const back = `ACK ${round.acks.length}개가 돌아왔어요`;
  if (!reno) return back;
  const next = renoNext(round).cwnd;
  const change =
    next === round.cwnd * 2 ? "두 배로!" : next === round.cwnd + 1 ? "하나만 더!" : `${next}개로!`;
  return `${back}. 다음엔 ${change}`;
}

const finishMessage = computed(() => {
  const { rtts, lost, troubled } = result.value;
  const mine = `${rtts} RTT 만에 다 보냈어요. ${lost}개 잃음`;
  if (player.value === "RENO" || troubled) return mine;
  const reno = countRtts(runReno(route.value));
  if (rtts < reno) return `${mine}. Reno(${reno} RTT)보다 빨라요!`;
  return rtts === reno ? `${mine}. Reno와 같아요!` : `${mine}. Reno는 ${reno} RTT예요. 다시 도전!`;
});

const message = computed(() => {
  if (asking.value) return "다음엔 몇 개를 보낼까요?";
  if (beat.value === "syn") return "SYN · 저랑 연결할래요?";
  if (beat.value === "syn-ack") return "SYN-ACK · 좋아요, 제 말도 들리나요?";
  if (beat.value === "ack") return "ACK · 잘 들려요. 길이 열렸어요!";
  if (live.value && beat.value === "send") return sendMessage(live.value);
  if (live.value && beat.value === "arrive") return arriveMessage(live.value);
  if (live.value && beat.value === "reply") return replyMessage(live.value);
  if (beat.value === "wait") {
    return `ACK가 안 와요… 타임아웃!${player.value === "RENO" ? " cwnd를 1로 되돌려요" : ""}`;
  }
  if (finished.value) return finishMessage.value;
  if (started.value) return "멈춰 있어요. 이어서 하기를 눌러요";
  return PLAYERS.find(({ key }) => key === player.value)!.rule;
});

// --- 진행. 장면이 끝날 때마다 다음 장면을 정한다. ---
let timer: ReturnType<typeof setTimeout> | undefined;
let endsAt = 0;
/** 멈췄을 때 남아 있던 시간 */
let left = 0;
const pace = computed(() => (fast.value ? 0.5 : 1));

function arm(ms: number): void {
  clearTimeout(timer);
  endsAt = Date.now() + ms;
  timer = setTimeout(endBeat, ms);
}

function show(next: TcpBeat): void {
  beat.value = next;
  arm(BEATS[next] * pace.value);
}

/** 쉬고 있을 때 다음에 할 일 */
function proceed(): void {
  if (shaken.value < HANDSHAKE.length) show(HANDSHAKE[shaken.value]!);
  else if (finished.value) finish();
  else if (player.value === "RENO") {
    const last = rounds.value.at(-1);
    launch(last ? renoNext(last) : RENO_START);
  } else if (rounds.value.length === 0) launch({ cwnd: 1, ssthresh: null, phase: null });
  else waitingForMe.value = true;
}

function launch(window: TcpWindow): void {
  waitingForMe.value = false;
  live.value = sendRound(rounds.value, route.value, window, armed.value);
  armed.value = null;
  emit("activity");
  show("send");
}

function endBeat(): void {
  const round = live.value;
  if (!round) {
    shaken.value += 1;
    beat.value = null;
  } else if (beat.value === "send") {
    if (round.lost.some(({ why }) => why === "router") && !doorKnown.value) {
      known.value = [...known.value, slots.value];
    }
    return show("arrive");
  } else if (beat.value === "arrive" && round.acks.length > 0) return show("reply");
  else if (beat.value !== "wait" && round.signal === "timeout") return show("wait");
  else {
    rounds.value = [...rounds.value, round];
    live.value = null;
    beat.value = null;
  }
  proceed();
}

function finish(): void {
  playing.value = false;
  const { rtts, lost, troubled } = result.value;
  const key = [player.value, troubled, slots.value, rwnd.value].join(":");
  records.value = [
    ...records.value.filter((record) => record.key !== key),
    { key, player: player.value, troubled, ...route.value, rtts, lost },
  ];
}

function rewind(): void {
  clearTimeout(timer);
  playing.value = false;
  waitingForMe.value = false;
  live.value = null;
  beat.value = null;
  armed.value = null;
  shaken.value = 0;
  rounds.value = [];
}

function toggle(): void {
  if (playing.value) {
    playing.value = false;
    left = Math.max(0, endsAt - Date.now());
    clearTimeout(timer);
    return;
  }
  if (finished.value) rewind();
  playing.value = true;
  emit("activity");
  if (beat.value) arm(left);
  else if (!waitingForMe.value) proceed();
}

function choose(cwnd: number): void {
  if (asking.value) launch({ cwnd, ssthresh: null, phase: null });
}

function choosePlayer(next: Player): void {
  // 미리 골라 둔 방해는 누가 보내든 다음 묶음에 일어난다.
  const trouble = armed.value;
  rewind();
  armed.value = trouble;
  player.value = next;
  toggle();
}

function chooseRoute(next: Partial<{ slots: number; rwnd: number }>): void {
  rewind();
  slots.value = next.slots ?? slots.value;
  rwnd.value = next.rwnd ?? rwnd.value;
  emit("activity");
}

function toggleTrouble(trouble: TcpTrouble): void {
  armed.value = armed.value === trouble ? null : trouble;
  emit("activity");
}

/** 길 위에 있던 묶음은 다시 보낸다. 돌아왔을 때는 멈춘 채로 보여 준다. */
function getLabState(): TcpLabState {
  return {
    player: player.value,
    slots: slots.value,
    rwnd: rwnd.value,
    fast: fast.value,
    shaken: shaken.value,
    rounds: rounds.value,
    armed: armed.value,
    known: known.value,
    records: records.value,
  };
}

defineExpose({ getLabState });

// --- RTT별 cwnd 그래프 ---
interface Column {
  round: TcpRound;
  /** 타임아웃을 기다리느라 그냥 보낸 RTT */
  idle: boolean;
  lost: number;
  signal: string | null;
  /** 구간이 바뀐 자리에만 이름을 단다. */
  phase: string | null;
}
const MIN_COLUMNS = 12;
const columns = computed<Column[]>(() => {
  const all = live.value ? [...rounds.value, live.value] : rounds.value;
  return all.flatMap((round, index) => {
    const now = round === live.value;
    const signal = now && !signalShown.value ? "ok" : round.signal;
    const changed = round.phase !== null && round.phase !== all[index - 1]?.phase;
    const column: Column = {
      round,
      idle: false,
      lost: now && !spillShown.value ? 0 : round.lost.length,
      signal: signal === "dup-ack" ? "3 중복 ACK" : signal === "timeout" ? "타임아웃" : null,
      phase: changed ? PHASE_NAMES[round.phase!] : null,
    };
    const waited = round.signal === "timeout" && (!now || beat.value === "wait");
    return waited
      ? [column, { ...column, idle: true, lost: 0, signal: null, phase: null }]
      : column;
  });
});
/** 막대 위에 숫자가 들어갈 자리를 남긴다. */
const ceiling = computed(() => 1.25 * Math.max(9, ...columns.value.map(({ round }) => round.cwnd)));
const heightOf = (count: number) => `${(count / ceiling.value) * 100}%`;
/** 칸이 많아 옆으로 넘치면 지금 칸이 보이게 민다. */
const plotRef = ref<HTMLElement | null>(null);
watch(
  () => columns.value.length,
  async (count) => {
    await nextTick();
    const plot = plotRef.value;
    const now = plot?.children[count - 1] as HTMLElement | undefined;
    if (plot) plot.scrollLeft = now ? now.offsetLeft + now.offsetWidth - plot.clientWidth : 0;
  },
);
const describe = ({ round, idle, lost, signal }: Column, index: number) =>
  idle
    ? `${index + 1}번째 RTT, 타임아웃을 기다림`
    : [
        `${index + 1}번째 RTT, cwnd ${round.cwnd}, ${round.sent.length}개 보냄`,
        lost > 0 && `${lost}개 잃음`,
        round.phase && PHASE_NAMES[round.phase],
        signal,
      ]
        .filter(Boolean)
        .join(", ");

// --- 기록과 발견 ---
const shownRecords = computed(() =>
  records.value.filter((r) => r.slots === slots.value && r.rwnd === rwnd.value),
);
const longest = computed(() => Math.max(1, ...shownRecords.value.map(({ rtts }) => rtts)));
const recordName = (record: TcpRecord) =>
  `${record.player === "ME" ? "나" : "Reno"}${record.troubled ? " · 방해" : ""}`;
const discovery = computed<"flow" | "congestion" | null>(() => {
  if (!finished.value) return null;
  if (rounds.value.some(({ lost }) => lost.some(({ why }) => why === "router")))
    return "congestion";
  return rounds.value.some(({ sent, cwnd }) => sent.length === rwnd.value && cwnd > rwnd.value)
    ? "flow"
    : null;
});

const arrived = computed(() => {
  const done = TOTAL_PACKETS - pending.value.length;
  return signalShown.value && live.value ? done + live.value.acks.length : done;
});
const lostNow = computed(() =>
  spillShown.value ? (live.value?.lost.map(({ seq }) => seq) ?? []) : [],
);
const arrivedNow = computed(() =>
  spillShown.value ? (live.value?.sent.filter((seq) => !lostNow.value.includes(seq)) ?? []) : [],
);

// --- 3D 무대. 못 열면 아래 글자 표시만으로 같은 실험을 한다. ---
const canvasRef = ref<HTMLCanvasElement | null>(null);
const stageOn = ref(false);
let stage: TcpStageHandle | null = null;
let unmounted = false;

function push(): void {
  stage?.update({
    ...route.value,
    doorKnown: doorKnown.value,
    shaken: shaken.value,
    beat: beat.value,
    beatSeconds: beat.value ? (BEATS[beat.value] * pace.value) / 1000 : 1,
    playing: playing.value,
    round: live.value,
    cwnd: live.value?.cwnd ?? rounds.value.at(-1)?.cwnd ?? null,
    pending: pending.value,
    arrived: arrived.value,
    total: TOTAL_PACKETS,
  });
}

function dropStage(): void {
  stage?.dispose();
  stage = null;
  stageOn.value = false;
}

onMounted(async () => {
  if (
    typeof ResizeObserver === "undefined" ||
    typeof window.matchMedia !== "function" ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
    !window.matchMedia("(min-width: 768px)").matches
  ) {
    return;
  }
  try {
    const { quality } = await detectDeviceQuality({
      isMobile: false,
      userPref: readSavedViewMode(),
    });
    if (unmounted || quality === "2d") return;
    const { createTcpStage } = await import("./createTcpStage");
    const canvas = canvasRef.value;
    if (unmounted || !canvas) return;
    stage = createTcpStage(canvas, { quality, onLost: dropStage });
    stageOn.value = true;
    push();
  } catch {
    dropStage();
  }
});

watch([rounds, live, beat, playing, shaken, slots, rwnd, known, fast], push);

onBeforeUnmount(() => {
  unmounted = true;
  clearTimeout(timer);
  dropStage();
});
</script>

<template>
  <div class="sim tcp" data-testid="tcp-lab">
    <div class="sim-main">
      <div class="tcp__top">
        <div class="tcp__players" role="group" aria-label="누가 조절할까요">
          <button
            v-for="option in PLAYERS"
            :key="option.key"
            type="button"
            class="tcp__player"
            :class="{ 'tcp__player--on': player === option.key }"
            :aria-pressed="player === option.key"
            :data-testid="`tcp-player-${option.key}`"
            @click="choosePlayer(option.key)"
          >
            {{ option.label }}
          </button>
        </div>
        <div class="d-flex gap-2">
          <button type="button" class="btn tcp__play" data-testid="tcp-play" @click="toggle">
            {{
              playing ? "일시정지" : finished ? "다시 하기" : started ? "▶ 이어서 하기" : "▶ 시작"
            }}
          </button>
          <button
            type="button"
            class="btn btn-outline-light"
            :aria-pressed="fast"
            data-testid="tcp-fast"
            @click="fast = !fast"
          >
            {{ fast ? "2x" : "1x" }}
          </button>
          <button
            type="button"
            class="btn btn-outline-light"
            data-testid="tcp-reset"
            @click="rewind"
          >
            초기화
          </button>
        </div>
      </div>

      <div class="tcp__stage sim-scene" :class="{ 'tcp__stage--flat': !stageOn }">
        <canvas ref="canvasRef" class="tcp__canvas" aria-hidden="true" />
        <p
          class="tcp__message"
          :class="{ 'tcp__message--ask': asking }"
          aria-live="polite"
          data-testid="tcp-message"
        >
          {{ message }}
        </p>

        <div
          class="flow"
          :class="{ 'visually-hidden': stageOn }"
          role="group"
          aria-label="지금 묶음"
          data-testid="tcp-flow"
        >
          <section class="flow__spot">
            <h4>보내는 컴퓨터</h4>
            <p>남은 {{ pending.length }}개</p>
            <ul aria-label="보낸 패킷">
              <li v-for="seq in live?.sent ?? []" :key="seq" class="chip">{{ seq }}</li>
            </ul>
          </section>
          <section class="flow__spot">
            <h4>라우터</h4>
            <p>{{ doorKnown ? `${slots}칸` : "?칸" }}</p>
            <ul aria-label="잃은 패킷">
              <li v-for="seq in lostNow" :key="seq" class="chip chip--lost">{{ seq }}</li>
            </ul>
          </section>
          <section class="flow__spot">
            <h4>받는 컴퓨터</h4>
            <p>{{ arrived }} / {{ TOTAL_PACKETS }} · rwnd {{ rwnd }}</p>
            <ul aria-label="도착한 패킷">
              <li v-for="seq in arrivedNow" :key="seq" class="chip chip--arrived">{{ seq }}</li>
            </ul>
          </section>
          <p v-if="signalShown && live" class="flow__acks">
            돌아온 ACK: {{ live.acks.length > 0 ? live.acks.join(", ") : "없음" }}
          </p>
        </div>

        <div v-if="asking" class="tcp__choices" role="group" aria-label="다음에 보낼 개수">
          <button
            v-for="choice in choices"
            :key="choice.key"
            type="button"
            class="tcp__choice"
            :disabled="choice.off"
            :data-testid="`tcp-choice-${choice.key}`"
            @click="choose(choice.cwnd)"
          >
            <strong>{{ choice.cwnd }}개</strong>
            {{ choice.label }}
          </button>
        </div>
      </div>

      <figure class="chart" data-testid="tcp-chart">
        <figcaption class="chart__caption">
          <span class="chart__name">RTT마다 cwnd (진한 만큼 보냈어요)</span>
          <span v-if="player === 'RENO'" class="chart__key chart__key--ssthresh">ssthresh</span>
          <span v-if="rwnd < MAX_WINDOW" class="chart__key chart__key--rwnd">rwnd {{ rwnd }}</span>
          <span class="chart__key chart__key--lost">잃음</span>
          <span class="chart__note">RTT 한 번을 한 걸음으로 줄인 모형이에요</span>
        </figcaption>
        <ol ref="plotRef" class="chart__plot" aria-label="RTT마다 cwnd와 보낸 개수">
          <li
            v-for="(column, index) in columns"
            :key="index"
            class="chart__column"
            :aria-label="describe(column, index)"
          >
            <span v-if="column.phase" class="chart__phase" :data-phase="column.round.phase">
              {{ column.phase }}
            </span>
            <span class="chart__area">
              <span v-if="column.idle" class="chart__idle">기다림</span>
              <span
                v-else
                class="chart__bar"
                :data-phase="column.round.phase"
                :style="{ height: heightOf(column.round.cwnd) }"
              >
                <strong>{{ column.round.cwnd }}</strong>
                <i :style="{ height: `${(column.round.sent.length / column.round.cwnd) * 100}%` }">
                  <b
                    v-if="column.lost > 0"
                    :style="{ height: `${(column.lost / column.round.sent.length) * 100}%` }"
                  />
                </i>
              </span>
              <span
                v-if="column.round.ssthresh !== null"
                class="chart__line"
                :style="{ bottom: heightOf(column.round.ssthresh) }"
              />
              <span
                v-if="rwnd < MAX_WINDOW"
                class="chart__line chart__line--rwnd"
                :style="{ bottom: heightOf(rwnd) }"
              />
            </span>
            <span class="chart__rtt" :class="{ 'chart__rtt--signal': column.signal }">
              {{ column.signal ?? index + 1 }}
            </span>
          </li>
          <li
            v-for="n in Math.max(0, MIN_COLUMNS - columns.length)"
            :key="`empty-${n}`"
            class="chart__column"
            aria-hidden="true"
          >
            <span class="chart__area">
              <span
                v-if="rwnd < MAX_WINDOW"
                class="chart__line chart__line--rwnd"
                :style="{ bottom: heightOf(rwnd) }"
              />
            </span>
            <span class="chart__rtt">{{ columns.length + n }}</span>
          </li>
        </ol>
      </figure>
    </div>

    <div class="sim-side">
      <section>
        <h3 class="tcp__title">라우터</h3>
        <div class="tcp__options">
          <button
            v-for="door in DOORS"
            :key="door.slots"
            type="button"
            class="tcp__option"
            :class="{ 'tcp__option--on': slots === door.slots }"
            :aria-pressed="slots === door.slots"
            :data-testid="`tcp-slots-${door.slots}`"
            @click="chooseRoute({ slots: door.slots })"
          >
            {{ door.label }}
            <span class="tcp__fact">{{
              known.includes(door.slots) ? `${door.slots}칸` : "?칸"
            }}</span>
          </button>
        </div>
        <p v-if="!doorKnown" class="tcp__hint">몇 칸인지는 넘쳐 봐야 알 수 있어요.</p>
      </section>

      <section>
        <h3 class="tcp__title">받는 쪽 버퍼 (rwnd)</h3>
        <div class="tcp__options">
          <button
            v-for="buffer in BUFFERS"
            :key="buffer.rwnd"
            type="button"
            class="tcp__option"
            :class="{ 'tcp__option--on': rwnd === buffer.rwnd }"
            :aria-pressed="rwnd === buffer.rwnd"
            :data-testid="`tcp-rwnd-${buffer.rwnd}`"
            @click="chooseRoute({ rwnd: buffer.rwnd })"
          >
            {{ buffer.label }}
            <span class="tcp__fact">{{ buffer.rwnd }}칸</span>
          </button>
        </div>
      </section>

      <section>
        <h3 class="tcp__title">방해하기</h3>
        <div class="tcp__options">
          <button
            v-for="trouble in TROUBLES"
            :key="trouble.key"
            type="button"
            class="tcp__option tcp__option--trouble"
            :class="{ 'tcp__option--on': armed === trouble.key }"
            :aria-pressed="armed === trouble.key"
            :disabled="finished"
            :data-testid="`tcp-trouble-${trouble.key}`"
            @click="toggleTrouble(trouble.key)"
          >
            {{ trouble.label }}
          </button>
        </div>
        <p v-if="armed" class="tcp__hint" role="status">다음 묶음에서 일어나요.</p>
      </section>

      <section>
        <h3 class="tcp__title">기록 (RTT · 잃은 패킷)</h3>
        <p v-if="shownRecords.length === 0" class="text-ink-muted mb-0">
          {{ TOTAL_PACKETS }}개를 다 보내면 여기서 견줄 수 있어요.
        </p>
        <TransitionGroup v-else name="record" tag="ul" class="records" data-testid="tcp-records">
          <li v-for="record in shownRecords" :key="record.key" class="record">
            <span class="record__name">{{ recordName(record) }}</span>
            <span class="record__track">
              <span
                class="record__bar"
                :class="{ 'record__bar--mine': record.player === 'ME' }"
                :style="{ width: `${(record.rtts / longest) * 100}%` }"
              />
            </span>
            <span class="record__facts">
              <strong>{{ record.rtts }} RTT</strong> · {{ record.lost }}개 잃음
            </span>
          </li>
        </TransitionGroup>
        <p v-if="discovery" class="tcp__found" role="status" data-testid="tcp-discovery">
          <template v-if="discovery === 'flow'">
            길이 비어 있어도 {{ rwnd }}개를 넘지 못했어요. 받는 쪽을 지키는
            <strong>흐름 제어(rwnd)</strong>예요.
          </template>
          <template v-else>
            선반은 넉넉한데 라우터가 넘쳤어요. 길을 지키려면
            <strong>혼잡 제어(cwnd)</strong>가 필요해요.
          </template>
        </p>
      </section>

      <slot />
    </div>
  </div>
</template>

<style scoped>
.tcp {
  --tcp-accent: var(--exp-accent, var(--color-building-network));
}

.tcp .sim-main {
  gap: 1rem;
}

.tcp__top {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
  justify-content: space-between;
}

.tcp__players {
  display: inline-flex;
  gap: 0.25rem;
  padding: 0.25rem;
  background-color: var(--color-device);
  border-radius: 1.125rem;
}

.tcp__player {
  min-height: 2.5rem;
  padding: 0 1rem;
  font-weight: 600;
  color: var(--color-ink-muted);
  background: none;
  border: 0;
  border-radius: 0.875rem;
}

.tcp__player--on,
.tcp__play {
  font-weight: 700;
  color: var(--color-on-accent);
  background-color: var(--tcp-accent);
}

.tcp__stage {
  position: relative;
  min-height: 20rem;
  overflow: hidden;
  border-radius: 1.5rem;
}

.tcp__stage--flat {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
  align-items: center;
  justify-content: center;
  min-height: 14rem;
}

.tcp__canvas {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
}

.tcp__stage--flat .tcp__canvas {
  display: none;
}

.tcp__message {
  position: absolute;
  top: 0;
  left: 50%;
  width: max-content;
  max-width: 100%;
  padding: 0.5rem 1.25rem;
  margin: 0;
  font-weight: 700;
  color: var(--color-ink-strong);
  text-align: center;
  word-break: keep-all;
  background-color: var(--color-card);
  border-radius: 1.5rem;
  transform: translateX(-50%);
}

.tcp__message--ask {
  color: var(--color-on-accent);
  background-color: var(--color-building-hall);
}

.tcp__choices {
  position: absolute;
  bottom: 0.5rem;
  left: 50%;
  display: flex;
  gap: 0.5rem;
  transform: translateX(-50%);
}

.tcp__stage--flat .tcp__message,
.tcp__stage--flat .tcp__choices {
  position: static;
  transform: none;
}

.tcp__stage--flat .tcp__choices {
  width: min(100%, 26rem);
}

.tcp__stage--flat .tcp__choice {
  flex: 1 1 0;
  min-width: 0;
  padding-inline: 0.25rem;
}

.tcp__choice {
  display: flex;
  flex-direction: column;
  align-items: center;
  min-width: 5.25rem;
  padding: 0.375rem 0.75rem;
  font-size: 0.875rem;
  font-weight: 600;
  line-height: 1.3;
  color: var(--color-ink-strong);
  background-color: var(--color-card);
  border: 2px solid var(--tcp-accent);
  border-radius: 1rem;
}

.tcp__choice strong {
  font-size: 1.125rem;
}

.tcp__choice:hover:not(:disabled) {
  color: var(--color-on-accent);
  background-color: var(--tcp-accent);
}

.tcp__choice:disabled {
  border-color: transparent;
  opacity: 0.5;
}

.flow {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.75rem;
  width: 100%;
}

.flow__spot {
  min-height: 8rem;
  padding: 0.875rem;
  background-color: var(--color-card);
  border-radius: 1.25rem;
}

.flow__spot h4 {
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
}

.flow__spot p {
  margin: 0 0 0.5rem;
  color: var(--color-ink-muted);
}

.flow__spot ul {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem;
  padding: 0;
  margin: 0;
  list-style: none;
}

@media (max-width: 767.98px) {
  .flow {
    grid-template-columns: minmax(0, 1fr);
    gap: 0.5rem;
  }

  .flow__spot {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 0.375rem;
    min-height: 0;
    padding: 0.625rem 0.875rem;
  }

  .flow__spot p {
    margin: 0;
  }

  /* 패킷이 없을 때도 한 줄 자리를 남겨 아래 버튼이 오르내리지 않게 한다. */
  .flow__spot ul {
    grid-column: 1 / -1;
    min-height: 2rem;
  }
}

.flow__acks {
  grid-column: 1 / -1;
  margin: 0;
  font-weight: 600;
  text-align: center;
}

.chip {
  display: grid;
  place-items: center;
  min-width: 2rem;
  height: 2rem;
  font-weight: 700;
  color: var(--color-on-accent);
  background-color: var(--tcp-accent);
  border-radius: 0.6rem;
}

.chip--lost {
  background-color: var(--color-building-lounge);
}

.chip--arrived {
  background-color: var(--color-live);
}

.chart {
  padding: 0.75rem 1rem 0.5rem;
  margin: 0;
  background-color: var(--color-card);
  border-radius: 1.25rem;
}

.chart__caption {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1rem;
  align-items: center;
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}

.chart__name {
  font-weight: 700;
  color: var(--color-ink-strong);
}

.chart__key::before {
  display: inline-block;
  width: 1rem;
  margin-right: 0.375rem;
  vertical-align: middle;
  content: "";
  border-top: 2px solid var(--color-ink-muted);
}

.chart__key--rwnd::before {
  border-top: 2px solid var(--color-building-control-room);
}

.chart__key--lost::before {
  width: 0.75rem;
  height: 0.75rem;
  background-color: var(--color-building-lounge);
  border: 0;
  border-radius: 0.2rem;
}

.chart__note {
  margin-left: auto;
}

.chart__plot {
  position: relative;
  display: flex;
  padding: 0;
  margin: 0;
  overflow-x: auto;
  list-style: none;
}

.chart__column {
  position: relative;
  display: flex;
  flex: 1 0 4.25rem;
  flex-direction: column;
  min-width: 0;
  padding-top: 1.25rem;
}

.chart__phase {
  position: absolute;
  top: 0;
  left: 0.25rem;
  font-size: 0.75rem;
  font-weight: 700;
  white-space: nowrap;
}

.chart__area {
  position: relative;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  height: 5rem;
  border-bottom: 2px solid var(--color-line);
}

[data-phase] {
  --phase: var(--color-building-network);
}

[data-phase="slow-start"] {
  --phase: var(--color-building-hall);
}

[data-phase="recovery"] {
  --phase: var(--color-building-ds);
}

.chart__phase::before {
  display: inline-block;
  width: 0.5rem;
  height: 0.5rem;
  margin-right: 0.25rem;
  content: "";
  background-color: var(--phase);
  border-radius: 999px;
}

.chart__bar {
  --phase: var(--tcp-accent);

  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  width: min(62%, 2.75rem);
  background-color: color-mix(in srgb, var(--phase) 24%, transparent);
  border-radius: 0.375rem 0.375rem 0 0;
  transition: height 0.3s ease;
  animation: grow 0.35s cubic-bezier(0.2, 1.4, 0.4, 1);
  transform-origin: bottom;
}

.chart__bar[data-phase="slow-start"] {
  --phase: var(--color-building-hall);
}

.chart__bar[data-phase="recovery"] {
  --phase: var(--color-building-ds);
}

.chart__bar strong {
  position: absolute;
  bottom: calc(100% + 1px);
  left: 50%;
  z-index: 1;
  padding: 0 0.25rem;
  font-size: 0.8125rem;
  line-height: 1.15;
  background-color: var(--color-card);
  transform: translateX(-50%);
}

.chart__bar i {
  display: block;
  overflow: hidden;
  background-color: var(--phase);
  border-radius: inherit;
}

.chart__bar b {
  display: block;
  background-color: var(--color-building-lounge);
}

.chart__idle {
  align-self: center;
  font-size: 0.75rem;
  color: var(--color-ink-muted);
}

.chart__line {
  position: absolute;
  right: 0;
  left: 0;
  border-top: 2px solid var(--color-ink-muted);
}

.chart__line--rwnd {
  border-color: var(--color-building-control-room);
}

.chart__rtt {
  height: 1.25rem;
  font-size: 0.75rem;
  line-height: 1.25rem;
  color: var(--color-ink-muted);
  text-align: center;
  white-space: nowrap;
}

.chart__rtt--signal {
  font-weight: 700;
  color: color-mix(in srgb, var(--color-building-lounge) 60%, var(--color-ink-strong));
}

@keyframes grow {
  from {
    transform: scaleY(0);
  }
}

@media (prefers-reduced-motion: reduce) {
  .chart__bar {
    animation: none;
  }
}

.tcp__title {
  margin-bottom: 0.625rem;
  font-size: 1rem;
  font-weight: 700;
}

.tcp__options {
  display: grid;
  grid-auto-columns: minmax(0, 1fr);
  grid-auto-flow: column;
  gap: 0.5rem;
}

.tcp__option {
  display: flex;
  flex-direction: column;
  gap: 0.125rem;
  align-items: center;
  justify-content: center;
  min-height: 3.25rem;
  padding: 0.5rem 0.25rem;
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--color-ink-strong);
  word-break: keep-all;
  background-color: color-mix(in srgb, var(--tcp-accent) 9%, var(--color-card));
  border: 2px solid transparent;
  border-radius: 1rem;
}

.tcp__option--on {
  background-color: color-mix(in srgb, var(--tcp-accent) 24%, var(--color-card));
  border-color: var(--tcp-accent);
}

.tcp__option--trouble.tcp__option--on {
  background-color: color-mix(in srgb, var(--color-building-lounge) 18%, var(--color-card));
  border-color: var(--color-building-lounge);
}

.tcp__option:disabled {
  opacity: 0.5;
}

.tcp__fact {
  font-weight: 600;
  color: var(--color-ink-muted);
}

.tcp__hint {
  margin: 0.5rem 0 0;
  font-size: 0.875rem;
  color: var(--color-ink-muted);
}

.records {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding: 0;
  margin: 0;
  list-style: none;
}

.record {
  display: grid;
  grid-template-columns: 5rem minmax(0, 1fr) auto;
  gap: 0.5rem;
  align-items: center;
}

.record__name {
  font-weight: 700;
}

.record__facts {
  font-size: 0.875rem;
  white-space: nowrap;
}

.record__track {
  height: 0.875rem;
  overflow: hidden;
  background-color: var(--color-line);
  border-radius: 999px;
}

.record__bar {
  display: block;
  height: 100%;
  background-color: var(--color-ink-subtle);
  border-radius: inherit;
}

.record__bar--mine {
  background-color: var(--tcp-accent);
}

.record-enter-active {
  transition:
    transform 0.4s cubic-bezier(0.2, 1.5, 0.4, 1),
    opacity 0.3s ease;
}

.record-enter-from {
  opacity: 0;
  transform: translateX(1.5rem);
}

.tcp__found {
  padding: 0.75rem 1rem;
  margin: 0.75rem 0 0;
  color: var(--color-on-accent);
  background-color: var(--color-building-hall);
  border-radius: 1rem;
}

/* 노트북처럼 낮은 창에서도 무대와 그래프가 한 화면에 들어오게 한다. */
@media (min-width: 768px) and (max-height: 800px) {
  .tcp__stage:not(.tcp__stage--flat) {
    min-height: 16.5rem;
  }

  .chart__area {
    height: 4.25rem;
  }
}
</style>
