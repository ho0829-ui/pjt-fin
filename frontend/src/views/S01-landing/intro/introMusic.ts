import { BEAT, INTRO } from "./timeline";

/**
 * 인트로 음악. 파일 없이 WebAudio로 그 자리에서 연주한다.
 * 분당 160박이라 한 마디가 1.5초이고, 블록이 호수에 닿는 순간이 첫 마디의 첫 박이다.
 * 그래서 연구동의 블록이 떠오르는 9.0초, 로고로 모이는 10.5초, 다 모인 12.0초도 마디의 첫 박에 온다.
 */
const BAR = BEAT * 4;
const bar = (n: number, beat = 0) => INTRO.impact + n * BAR + beat * BEAT;

type Voice =
  "marimba" | "bell" | "bass" | "pad" | "kick" | "clap" | "hat" | "boom" | "swell" | "whistle";

export interface Note {
  voice: Voice;
  /** 인트로 시각(초) */
  at: number;
  /** 미디 음 번호. 북소리에는 없다. */
  pitch: number;
  gain: number;
  seconds: number;
  /** 미끄러져 도착할 음 */
  to?: number;
}

/** 마디마다 쓰는 화음(낮은 음부터)과 베이스 */
const CHORDS = [
  { bass: 36, tones: [60, 64, 67, 72] },
  { bass: 35, tones: [59, 62, 67, 71] },
  { bass: 33, tones: [57, 60, 64, 69] },
  { bass: 41, tones: [57, 60, 65, 69] },
  { bass: 40, tones: [60, 64, 67, 72] },
  { bass: 41, tones: [60, 65, 69, 72] },
  { bass: 43, tones: [59, 62, 67, 71] },
] as const;
const ARPEGGIO = [0, 2, 1, 2, 3, 2, 1, 2] as const;
/** 셋째 마디부터 얹는 가락. [마디, 박, 음] */
const MELODY = [
  [2, 0, 76],
  [2, 1, 72],
  [2, 1.5, 74],
  [2, 2, 76],
  [2, 3, 81],
  [3, 0, 79],
  [3, 0.5, 77],
  [3, 1.5, 72],
  [3, 2, 77],
  [3, 3, 81],
  [4, 0, 84],
  [4, 1, 79],
  [4, 1.5, 81],
  [4, 2, 79],
  [4, 3, 76],
  [4, 3.5, 79],
] as const;
/** 어느 화음 위에서도 부딪히지 않는 다섯 음(도레미솔라)을 두 옥타브 넘게 늘어놓은 것 */
const SPARKLES = [72, 74, 76, 79, 81, 84, 86, 88, 91, 93, 96, 98, 100, 103, 105, 108, 110] as const;

function compose(): Note[] {
  const notes: Note[] = [];
  const add = (
    voice: Voice,
    at: number,
    pitch: number,
    gain: number,
    seconds: number,
    to?: number,
  ) => notes.push({ voice, at, pitch, gain, seconds, to });

  /** 건물이 지어지는 "샤라락". 빠르게 올라가는 작은 종소리다. */
  const shimmer = (at: number, from: number, count: number, gain: number) => {
    for (let i = 0; i < count; i += 1) {
      const pitch = SPARKLES[from + i]!;
      add("bell", at + i * (BEAT / 8), pitch, gain * (0.6 + (0.4 * i) / count), 0.5);
    }
  };

  // 블록이 떨어진다: 내려오는 휘파람 → 쿵
  add("whistle", 0.35, 96, 0.16, INTRO.impact - 0.4, 67);
  add("boom", bar(0), 36, 0.62, 1.3);
  add("clap", bar(0), 0, 0.25, 0.3);

  CHORDS.forEach(({ bass, tones }, n) => {
    const last = n === 6;
    ARPEGGIO.forEach((tone, i) => {
      // 첫 박은 쿵 소리에 자리를 내준다.
      if (n === 0 && i === 0) return;
      if (last && i > 3) return;
      add("marimba", bar(n, i / 2), tones[tone], 0.2 + 0.02 * n, 0.5);
    });
    tones.slice(0, 3).forEach((tone) => add("pad", bar(n), tone, 0.022 + 0.004 * n, BAR));
    if (n >= 1) {
      for (const beat of last ? [0, 1] : [0, 1.5, 2, 3]) {
        add("bass", bar(n, beat), bass, 0.34, beat === 1.5 ? 0.2 : 0.32);
      }
    }
    if (n >= 1 && !last) {
      for (const beat of n === 1 ? [0, 2] : [0, 1.5, 2]) add("kick", bar(n, beat), 0, 0.5, 0.2);
    }
    if (n >= 2 && !last) {
      for (const beat of [1, 3]) add("clap", bar(n, beat), 0, 0.2, 0.16);
      for (let i = 0; i < 8; i += 1) add("hat", bar(n, i / 2), 0, i % 2 ? 0.1 : 0.05, 0.05);
    }
  });
  for (const [n, beat, pitch] of MELODY) add("bell", bar(n, beat), pitch, 0.17, 0.7);

  // 파문이 빨라질수록 샤라락도 잦아진다.
  shimmer(bar(0, 0.5), 0, 8, 0.07);
  shimmer(bar(0, 2.5), 2, 10, 0.08);
  shimmer(bar(1, 1), 1, 8, 0.08);
  shimmer(bar(1, 3), 3, 8, 0.08);
  shimmer(bar(2, 1.5), 2, 10, 0.08);
  shimmer(bar(2, 3), 4, 8, 0.08);
  shimmer(bar(3, 1), 2, 10, 0.08);
  shimmer(bar(3, 2.5), 4, 12, 0.09);
  shimmer(bar(4, 0.5), 3, 10, 0.09);
  shimmer(bar(4, 2.5), 5, 12, 0.09);

  // 연구동 네 곳에서 블록이 하나씩 떠오른다.
  [77, 81, 84, 89].forEach((pitch, i) => add("bell", bar(5, i / 2), pitch, 0.26, 0.9));
  [84, 86].forEach((pitch, i) => add("bell", bar(5, 2 + i), pitch, 0.17, 0.7));
  // 한가운데로 모인다: 점점 잦아지는 북과 올라가는 음, 그리고 잠깐 숨을 멈춘다.
  add("swell", bar(6), 0, 0.2, BEAT * 3.6);
  [67, 71, 74, 79, 83, 86, 91].forEach((pitch, i) =>
    add("bell", bar(6, i / 2), pitch, 0.13 + 0.012 * i, 0.35),
  );
  for (let i = 0; i < 14; i += 1) {
    add("clap", bar(6, i / 4), 0, 0.04 + 0.012 * i, 0.08);
  }

  // 로고 완성
  add("boom", bar(7), 36, 0.5, 1.5);
  add("clap", bar(7), 0, 0.3, 0.4);
  add("bass", bar(7), 36, 0.36, 1.2);
  for (const pitch of [60, 64, 67, 72, 76]) add("marimba", bar(7), pitch, 0.2, 1.2);
  for (const pitch of [60, 64, 67]) add("pad", bar(7), pitch, 0.05, BAR * 1.2);
  // 주황 블록이 뿅 튀어 나가고 이름이 나온다.
  add("whistle", INTRO.hop, 76, 0.13, 0.22, 91);
  [79, 84, 88, 91].forEach((pitch, i) => add("bell", INTRO.word + (i * BEAT) / 2, pitch, 0.2, 1.1));
  // 새벽이 밝아 온다.
  for (const pitch of [65, 69, 72]) add("pad", bar(8), pitch, 0.04, BEAT * 2);
  for (const pitch of [60, 67, 76]) add("pad", bar(8, 2), pitch, 0.045, BAR);
  add("bell", bar(8), 81, 0.15, 0.9);
  add("bell", bar(8, 1), 79, 0.15, 0.9);
  [72, 76, 79, 84].forEach((pitch, i) => add("bell", bar(8, 2) + i * 0.05, pitch, 0.14, 1.8));
  add("bass", bar(8), 41, 0.24, 0.6);
  add("bass", bar(8, 2), 36, 0.28, 1.4);

  return notes.sort((a, b) => a.at - b.at);
}

export const INTRO_NOTES: readonly Note[] = compose();

const hertz = (pitch: number) => 440 * 2 ** ((pitch - 69) / 12);

/** 북이 겹치는 순간에도 소리가 깨지지 않는 크기 */
const VOLUME = 0.6;

export interface Band {
  play(note: Note, when: number): void;
  /** 전체 크기 */
  readonly out: GainNode;
}

/** 악기들. 녹음용 오프라인 문맥에서도 똑같이 울린다. */
export function createBand(ctx: BaseAudioContext): Band {
  const mix = ctx.createGain();
  const out = ctx.createGain();
  const limiter = ctx.createDynamicsCompressor();
  limiter.threshold.value = -12;
  limiter.ratio.value = 6;
  limiter.attack.value = 0.003;
  limiter.release.value = 0.18;
  out.gain.value = VOLUME;
  mix.connect(limiter).connect(out).connect(ctx.destination);

  const noise = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
  const grain = noise.getChannelData(0);
  for (let i = 0; i < grain.length; i += 1) grain[i] = Math.random() * 2 - 1;

  // 넓은 곳에서 울리는 느낌
  const hall = ctx.createConvolver();
  const tail = ctx.createBuffer(2, ctx.sampleRate * 1.8, ctx.sampleRate);
  for (let side = 0; side < 2; side += 1) {
    const data = tail.getChannelData(side);
    for (let i = 0; i < data.length; i += 1) {
      data[i] = (Math.random() * 2 - 1) * (1 - i / data.length) ** 3;
    }
  }
  hall.buffer = tail;
  const wet = ctx.createGain();
  wet.gain.value = 0.22;
  hall.connect(wet).connect(mix);

  function envelope(when: number, gain: number, seconds: number, attack: number, echo: boolean) {
    const node = ctx.createGain();
    node.gain.setValueAtTime(0, when);
    node.gain.linearRampToValueAtTime(gain, when + attack);
    // 두드린 소리는 여운을 남기며 잦아들고, 길게 차오르는 소리는 끝까지 이어진다.
    const ring = seconds - attack;
    node.gain.setTargetAtTime(0, when + attack, Math.max(ring / 3.5, 0.008));
    node.gain.setTargetAtTime(0, when + seconds, 0.015);
    node.connect(mix);
    if (echo) node.connect(hall);
    return node;
  }
  function tone(
    type: OscillatorType,
    from: number,
    when: number,
    seconds: number,
    into: AudioNode,
    to = from,
  ): void {
    const osc = ctx.createOscillator();
    osc.type = type;
    osc.frequency.setValueAtTime(from, when);
    if (to !== from) osc.frequency.exponentialRampToValueAtTime(to, when + seconds);
    osc.connect(into);
    osc.start(when);
    osc.stop(when + seconds + 0.08);
  }
  function hiss(
    type: BiquadFilterType,
    from: number,
    when: number,
    seconds: number,
    into: AudioNode,
    to = from,
  ): void {
    const source = ctx.createBufferSource();
    source.buffer = noise;
    source.loop = true;
    const filter = ctx.createBiquadFilter();
    filter.type = type;
    filter.frequency.setValueAtTime(from, when);
    if (to !== from) filter.frequency.exponentialRampToValueAtTime(to, when + seconds);
    source.connect(filter).connect(into);
    source.start(when, Math.random());
    source.stop(when + seconds + 0.08);
  }

  function play({ voice, pitch, gain, seconds, to }: Note, when: number): void {
    const f = hertz(pitch);
    switch (voice) {
      case "marimba":
        tone("sine", f, when, seconds, envelope(when, gain, seconds, 0.004, true));
        tone("sine", f * 4, when, 0.12, envelope(when, gain * 0.35, 0.12, 0.002, false));
        break;
      case "bell":
        tone("triangle", f, when, seconds, envelope(when, gain * 0.7, seconds, 0.004, true));
        tone("sine", f * 2, when, seconds, envelope(when, gain * 0.35, seconds * 0.6, 0.003, true));
        break;
      case "bass":
        tone("triangle", f * 2, when, seconds, envelope(when, gain * 0.6, seconds, 0.006, false));
        tone("sine", f, when, seconds, envelope(when, gain, seconds, 0.008, false));
        break;
      case "pad": {
        const soft = ctx.createBiquadFilter();
        soft.type = "lowpass";
        soft.frequency.value = 1400;
        const node = envelope(when, gain, seconds * 1.3, seconds * 0.3, true);
        soft.connect(node);
        tone("sawtooth", f * 0.997, when, seconds * 1.3, soft);
        tone("sawtooth", f * 1.003, when, seconds * 1.3, soft);
        break;
      }
      case "kick":
        tone("sine", 160, when, seconds, envelope(when, gain, seconds, 0.003, false), 45);
        break;
      case "boom":
        tone("sine", 120, when, seconds, envelope(when, gain, seconds, 0.004, true), 32);
        hiss("lowpass", 900, when, 0.5, envelope(when, gain * 0.5, 0.5, 0.004, true), 120);
        break;
      case "clap":
        hiss("bandpass", 1800, when, seconds, envelope(when, gain, seconds, 0.003, true));
        break;
      case "hat":
        hiss("highpass", 8000, when, seconds, envelope(when, gain, seconds, 0.002, false));
        break;
      case "swell":
        hiss(
          "bandpass",
          500,
          when,
          seconds,
          envelope(when, gain, seconds, seconds * 0.9, true),
          6000,
        );
        break;
      case "whistle":
        tone(
          "sine",
          f,
          when,
          seconds,
          envelope(when, gain, seconds, seconds * 0.85, true),
          hertz(to ?? pitch),
        );
    }
  }

  return { play, out };
}

/** 이만큼 앞서 예약해 둔다. 화면이 잠깐 끊겨도 음악은 끊기지 않는다. */
const AHEAD_S = 0.15;
/** 그린 화면이 실제로 보이기까지 걸리는 시간 */
const DISPLAY_S = 0.02;
/** 장면과 소리가 이보다 어긋나면 바로 맞춘다. */
const DRIFT_S = 0.06;

export interface IntroMusic {
  /** 장면이 그려질 때마다 지금 시각을 알려 준다. 음악이 장면을 따라간다. */
  follow(time: number): void;
  stop(fadeSeconds: number): void;
}

/** 소리를 낼 수 없는 브라우저에서는 null. 인트로는 소리 없이도 그대로 돈다. */
export function createIntroMusic(): IntroMusic | null {
  if (typeof AudioContext === "undefined") return null;
  const ctx = new AudioContext();
  const band = createBand(ctx);
  void ctx.resume().catch(() => {});
  let next = 0;
  let offset: number | null = null;
  let stopped = false;

  return {
    follow(time) {
      if (stopped || ctx.state !== "running") return;
      // 스피커까지 가는 시간만큼 미리 친다. 블루투스나 HDMI에서는 0.1초가 넘기도 한다.
      const delay = Math.max(0, (ctx.outputLatency || ctx.baseLatency || 0) - DISPLAY_S);
      const measured = ctx.currentTime - time - delay;
      // 프레임마다 조금씩 흔들리는 시각을 고르게 편다.
      if (offset === null || Math.abs(measured - offset) > DRIFT_S) offset = measured;
      else offset += (measured - offset) * 0.05;
      for (; next < INTRO_NOTES.length; next += 1) {
        const note = INTRO_NOTES[next]!;
        if (note.at > time + AHEAD_S + delay) return;
        // 이미 지나간 음은 몰아서 치지 않는다.
        if (note.at > time - 0.1) band.play(note, Math.max(ctx.currentTime, note.at + offset));
      }
    },
    stop(fadeSeconds) {
      if (stopped) return;
      stopped = true;
      const { gain } = band.out;
      gain.setValueAtTime(gain.value, ctx.currentTime);
      gain.linearRampToValueAtTime(0, ctx.currentTime + fadeSeconds);
      setTimeout(() => void ctx.close().catch(() => {}), fadeSeconds * 1000 + 100);
    },
  };
}
