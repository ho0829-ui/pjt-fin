---
slug: cpu-scheduling
building: os
title: CPU 스케줄링 실험실
type: cpu_scheduler        # experiment_types.key (panel = 일반 실험)
flagship: true
difficulty: 2              # 1~3
concepts: [process, cpu-scheduling, round-robin, context-switch]
prerequisites: [process]
status: draft              # draft → 검수 후 published
config:
  algorithm: FCFS
  quantum: 2
  processes:
    - { id: P1, arrival: 0, burst: 14 }
    - { id: P2, arrival: 1, burst: 3 }
    - { id: P3, arrival: 2, burst: 1 }
    - { id: P4, arrival: 3, burst: 1 }
sources:
  - { title: "Scheduling (computing) - Wikipedia", url: "https://en.wikipedia.org/wiki/Scheduling_(computing)", license: "CC BY-SA 4.0" }
quizzes:
  - kind: predict
    body: "같은 프로세스 조합에서 RR(퀀텀 2)과 SJF 중 평균 대기 시간이 더 짧은 것은?"
    choices: ["RR", "SJF", "같다"]
    answer: "SJF"
    hints:
      - "짧은 작업이 먼저 끝나면 다른 작업들의 대기에는 어떤 영향이 있을까요?"
      - "SJF는 평균 대기 시간을 최소화하는 방식으로 알려져 있어요. RR은 공평함을 위해 무엇을 희생할까요?"
      - "정답은 SJF. RR은 응답성을 위해 작업을 잘게 나누고, 그때마다 문맥 교환 비용과 대기가 생겨요."
    explanation: "..."
    golden_bell_ok: true
---

## 개념 소개
(무엇인가, 왜 필요한가)

## 실험 방법
(시뮬레이터에서 무엇을 조작하는지)

## 관찰 포인트
(무엇을 보면 되는지)

## 결과 해석
(왜 그런 결과가 나오는지)

## 자주 하는 오해
(지도교수 에이전트가 참고하는 오개념 목록)
- "RR은 항상 빠르다"
