---
slug: cpu-scheduling
building: os
title: CPU 스케줄링 실험실
type: cpu_scheduler
flagship: true
difficulty: 2
concepts: [process, cpu-scheduling, round-robin, context-switch]
status: published
config:
  algorithm: FCFS
  quantum: 2
  context_switch: 0
  processes:
    - { id: P1, arrival: 0, burst: 14 }
    - { id: P2, arrival: 1, burst: 3 }
    - { id: P3, arrival: 2, burst: 1 }
    - { id: P4, arrival: 3, burst: 1 }
sources:
  - { title: "Scheduling (computing) - Wikipedia", url: "https://en.wikipedia.org/wiki/Scheduling_(computing)", license: "CC BY-SA 4.0" }
misconceptions:
  - id: sjf-always-optimal
    text: "SJF는 도착 시간과 상관없이 항상 평균 대기 시간이 가장 짧다"
    config:
      algorithm: SJF
  - id: rr-always-fast
    text: "RR은 항상 빠르다"
    config:
      algorithm: RR
      quantum: 1
      processes:
        - { id: P1, arrival: 0, burst: 4 }
        - { id: P2, arrival: 0, burst: 4 }
quizzes:
  - id: q1
    kind: predict
    body: "RR(퀀텀 2)과 SJF(비선점) 중 평균 대기 시간이 더 짧은 것은?"
    choices: ["RR", "SJF", "같다"]
    answer: "RR"
    hints:
      - "비선점 SJF는 P1을 언제 멈출 수 있을까요?"
      - "비선점 스케줄러는 실행 중인 작업을 빼앗지 않아요."
      - "정답은 RR. SJF 9.75, RR 4.0."
    explanation: "P1이 먼저 도착해 비선점 SJF는 끝까지 실행한다."
    misconception: sjf-always-optimal
    verify:
      metric: avg_wait
      pick: min
      variants:
        RR: { algorithm: RR, quantum: 2 }
        SJF: { algorithm: SJF }
      tie: "같다"
    golden_bell_ok: false
  - id: q2
    kind: ox
    body: "RR에서 퀀텀을 줄이면 평균 대기 시간이 항상 줄어든다."
    answer: false
    hints:
      - "길이가 같은 작업 네 개라면 어떨까요?"
      - "퀀텀이 짧으면 모두가 조금씩 번갈아 실행돼요."
      - "정답은 X. 같은 길이 작업에 짧은 퀀텀은 모두를 늦게 끝낸다."
    explanation: "SJF 6.0 vs RR(퀀텀 1) 10.5."
    misconception: rr-always-fast
    concepts: [round-robin]
    golden_bell_ok: true
---

## 개념 소개
CPU 스케줄링은 준비 큐의 프로세스 중 다음에 CPU를 쓸 프로세스를 고르는 일이다.

## 실험 방법
알고리즘과 퀀텀을 바꿔 간트 차트를 비교한다.
