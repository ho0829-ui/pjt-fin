// 여러 명이 동시에 캠퍼스를 둘러보는 상황 (docs/spec/08-performance.md, NF1306)
// 한 사람 = 지도 → 연구동 → 실험 → 문제 → 라운지·도서관 목록을 차례로 읽는 사람 하나 + 접속자 WebSocket 하나.
// 읽기만 한다. 로그인·글쓰기·AI(조교, 도서관 검색의 임베딩)는 부르지 않는다.
//
// 실행: BASE_URL=http://127.0.0.1:8080 ORIGIN=http://localhost:5253 STEPS=5,10 k6 run loadtest/k6/browse.js
//   STEPS      동시 접속자 수를 올리는 순서 (기본 20,50,100,200). 한 단계는 HOLD초 동안 유지한다.
//   한 IP에서 여는 WebSocket은 서버가 200개까지만 받는다(RT_MAX_CONNECTIONS_PER_IP).
// 운영 서버에 돌릴 때는 사람이 먼저 승인해야 한다(loadtest/CLAUDE.md).

import { check, sleep } from "k6";
import http from "k6/http";
import { Counter, Trend } from "k6/metrics";
import ws from "k6/ws";

const BASE = (__ENV.BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const WS = BASE.replace(/^http/, "ws");
const ORIGIN = __ENV.ORIGIN || BASE;
const STEPS = (__ENV.STEPS || "20,50,100,200").split(",").map(Number);
const HOLD = Number(__ENV.HOLD || 30);
const RAMP = 5;

const presence = new Counter("ws_presence_messages");
const connectMs = new Trend("ws_connect_ms", true);
const byStep = Object.fromEntries(STEPS.map((n) => [n, new Trend(`req_ms_${n}vu`, true)]));

// 단계마다 시나리오를 따로 두어 동시 접속자 수별 응답 시간을 나눠 본다.
let at = 0;
const scenarios = {};
for (const n of STEPS) {
  const step = {
    executor: "ramping-vus",
    startTime: `${at}s`,
    startVUs: 0,
    stages: [
      { duration: `${RAMP}s`, target: n },
      { duration: `${HOLD}s`, target: n },
    ],
    gracefulRampDown: "3s",
    gracefulStop: "3s",
    env: { USERS: String(n) },
  };
  scenarios[`browse_${n}`] = { ...step, exec: "browse" };
  scenarios[`watch_${n}`] = { ...step, exec: "watch" };
  at += RAMP + HOLD + 5;
}

export const options = {
  scenarios,
  summaryTrendStats: ["med", "p(95)", "p(99)", "max", "count"],
  thresholds: { http_req_failed: ["rate<0.01"], checks: ["rate>0.99"] },
};

const LABS = ["os", "network", "db", "ds"];
const EXPERIMENTS = ["cpu-scheduling", "url-journey", "db-index", "hash-table"];
const pick = (list) => list[Math.floor(Math.random() * list.length)];

function read(name, path) {
  const res = http.get(`${BASE}/api/v1${path}`, { tags: { name }, headers: { Origin: ORIGIN } });
  byStep[__ENV.USERS].add(res.timings.duration, { name });
  check(res, { [`${name} 200`]: (r) => r.status === 200 });
}

const think = () => sleep(0.5 + Math.random());

export function browse() {
  const slug = pick(EXPERIMENTS);
  read("campus-map", "/campus/map");
  think();
  read("building", `/buildings/${pick(LABS)}`);
  think();
  read("experiment", `/experiments/${slug}`);
  read("questions", `/experiments/${slug}/questions`);
  think();
  read("lounge", "/posts");
  think();
  read("library", "/library/docs");
  think();
}

/** 지도에 접속해 있는 사람. 단계가 끝날 때까지 연결을 유지하며 1초마다 오는 접속자 수를 받는다. */
export function watch() {
  const opened = Date.now();
  const res = ws.connect(`${WS}/ws/campus/`, { headers: { Origin: ORIGIN } }, (socket) => {
    socket.on("open", () => connectMs.add(Date.now() - opened));
    socket.on("message", () => presence.add(1));
    socket.setInterval(() => socket.send(JSON.stringify({ type: "ping" })), 10000);
    socket.setTimeout(() => socket.close(), HOLD * 1000);
  });
  check(res, { "ws 101": (r) => r && r.status === 101 });
}
