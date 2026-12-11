// k6 Golden Bell v2 WebSocket load test (08-performance.md, D51, D59)
// Usage:
//   BASE_URL=http://127.0.0.1:8030 WS_BASE_URL=ws://127.0.0.1:8030 \
//   ORIGIN=http://localhost:5203 EVENT_ID=1 k6 run --vus 50 --duration 90s loadtest/k6/golden_bell.js

import http from "k6/http";
import ws from "k6/ws";
import { check } from "k6";
import { Counter, Trend } from "k6/metrics";

const BASE_URL = (__ENV.BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const WS_BASE_URL = (__ENV.WS_BASE_URL || BASE_URL.replace(/^http/, "ws")).replace(/\/$/, "");
const ORIGIN = __ENV.ORIGIN || "http://localhost:5173";
const EVENT_ID = __ENV.EVENT_ID || "1";

const ackLatency = new Trend("gb_ack_latency_ms");
const ackCount = new Counter("gb_answers_acked");
const rejectCount = new Counter("gb_answers_rejected");

export const options = {
  thresholds: {
    gb_ack_latency_ms: ["p(95)<500"],
    checks: ["rate>0.95"],
  },
};

function randomUuid() {
  const hex = "0123456789abcdef";
  const seg = (n) => {
    let out = "";
    for (let i = 0; i < n; i += 1) {
      out += hex[Math.floor(Math.random() * 16)];
    }
    return out;
  };
  return `${seg(8)}-${seg(4)}-4${seg(3)}-8${seg(3)}-${seg(12)}`;
}

export default function () {
  const nick = `k6_${__VU}_${__ITER}`.slice(0, 12);
  const guestRes = http.post(
    `${BASE_URL}/api/v1/auth/guest`,
    JSON.stringify({ nickname: nick }),
    { headers: { "Content-Type": "application/json" } },
  );
  const guestOk = check(guestRes, { "guest 201": (r) => r.status === 201 });
  if (!guestOk) {
    return;
  }
  const guestToken = guestRes.json("data.guest_token");

  const joinRes = http.post(
    `${BASE_URL}/api/v1/golden-bell/events/${EVENT_ID}/join`,
    JSON.stringify({ mode: "player" }),
    {
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${guestToken}`,
      },
    },
  );
  const joinOk = check(joinRes, { "join 200": (r) => r.status === 200 });
  if (!joinOk) {
    return;
  }
  const wsPath = joinRes.json("data.ws_path");
  const wsUrl = `${WS_BASE_URL}${wsPath}`;

  let alive = true;
  const pendingSentAt = {};

  const wsRes = ws.connect(wsUrl, { headers: { Origin: ORIGIN } }, (socket) => {
    socket.setInterval(() => {
      socket.send(JSON.stringify({ type: "ping" }));
    }, 25000);

    socket.on("message", (raw) => {
      const msg = JSON.parse(raw);
      if (msg.type === "state" && msg.me) {
        alive = Boolean(msg.me.alive);
      } else if (msg.type === "eliminated") {
        alive = false;
      } else if (msg.type === "question" && alive) {
        const choices = msg.choices || [];
        const answer = choices.length > 0 ? Math.floor(Math.random() * choices.length) : 0;
        const answerId = randomUuid();
        pendingSentAt[answerId] = Date.now();
        socket.send(
          JSON.stringify({
            type: "answer",
            seq: msg.seq,
            answer,
            answer_id: answerId,
          }),
        );
      } else if (msg.type === "ack") {
        ackCount.add(1);
        const sentAt = pendingSentAt[msg.answer_id];
        if (sentAt !== undefined) {
          ackLatency.add(Date.now() - sentAt);
          delete pendingSentAt[msg.answer_id];
        }
      } else if (msg.type === "rejected") {
        rejectCount.add(1);
      } else if (msg.type === "ended") {
        socket.close(1000);
      }
    });
  });

  check(wsRes, { "ws 101": (r) => r && r.status === 101 });
}
