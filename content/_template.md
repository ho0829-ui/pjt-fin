---
slug: cpu-scheduling
building: os
title: CPU 스케줄링 실험실
type: cpu_scheduler        # experiment_types.key (panel = 일반 실험). 설정 형식: docs/spec/11-experiment-types.md
flagship: true
difficulty: 2              # 1~3
concepts: [process, cpu-scheduling, round-robin, context-switch]   # content/<building>/_concepts.yaml 의 slug
status: draft              # draft → 검수 후 published
sort_order: 1              # (선택) 연구동 안 정렬 순서. 없으면 flagship = 1, 나머지 = 100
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
misconceptions:            # 지도교수가 쓰는 오개념. config = 오개념이 드러나는 설정 (위 config에 덮어쓰기)
  - id: sjf-always-optimal
    text: "SJF는 도착 시간과 상관없이 항상 평균 대기 시간이 가장 짧다"
    config:
      algorithm: SJF
  - id: rr-always-fast
    text: "RR은 항상 빠르다"
    config:                # 길이가 같은 작업 + 짧은 퀀텀 → 평균 대기 SJF 6.0, RR(q=1) 10.5
      algorithm: RR
      quantum: 1
      processes:
        - { id: P1, arrival: 0, burst: 4 }
        - { id: P2, arrival: 0, burst: 4 }
        - { id: P3, arrival: 0, burst: 4 }
        - { id: P4, arrival: 0, burst: 4 }
quizzes:
  - id: q1                 # 실험 안에서 고유. 한 번 정하면 바꾸지 않는다 (풀이 기록 연결 키)
    kind: predict
    body: "이 프로세스 조합에서 RR(퀀텀 2)과 SJF(비선점) 중 평균 대기 시간이 더 짧은 것은?"
    choices: ["RR", "SJF", "같다"]
    answer: "RR"           # predict·choice = 선택지 문자열, ox = true/false
    hints:
      - "P1이 혼자 먼저 도착했을 때, 비선점 SJF는 P1을 언제 멈출 수 있을까요?"
      - "비선점 스케줄러는 실행 중인 작업을 빼앗지 않아요. 긴 작업이 먼저 CPU를 잡으면 짧은 작업들이 줄줄이 기다리죠(호위 효과). RR은 퀀텀마다 CPU를 돌려줘요."
      - "정답은 RR. 평균 대기 시간은 SJF(비선점) 9.75, RR(퀀텀 2) 4.0이에요. 'SJF가 최소'라는 말은 모든 작업이 동시에 도착하거나 선점형(SRTF, 1.75)일 때의 이야기예요."
    explanation: "P1(실행 14)이 t=0에 혼자 도착하므로 비선점 SJF는 P1을 끝까지 실행하고, 그동안 P2·P3·P4가 기다린다. RR은 2틱마다 CPU를 넘겨 짧은 작업이 먼저 끝난다. 평균 대기 시간: FCFS 10.75, SJF 9.75, RR(퀀텀 2) 4.0, SRTF 1.75."
    misconception: sjf-always-optimal   # 틀리면 지도교수가 이 오개념으로 과제를 낸다
    concepts: [cpu-scheduling]          # (선택) 이 퀴즈의 개념 = 실험 concepts의 부분집합. 없으면 실험 concepts 전부
    verify:                # CI가 시뮬레이터 엔진으로 정답을 확인 (11-experiment-types.md)
      metric: avg_wait
      pick: min
      variants:
        RR: { algorithm: RR, quantum: 2 }
        SJF: { algorithm: SJF }
      tie: "같다"
    golden_bell_ok: false  # 실험 화면의 설정을 봐야 풀 수 있는 문제는 골든벨에 부적합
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
(머리말 `misconceptions`를 사람이 읽기 좋게 풀어 쓴다. 지도교수 에이전트가 참고)
- "SJF는 항상 평균 대기 시간이 최소다" → 도착 시간이 다르면 비선점 SJF도 긴 작업 뒤에서 기다린다 (호위 효과)
- "RR은 항상 빠르다" → 길이가 비슷한 작업에 짧은 퀀텀을 주면 모두가 늦게 끝난다 (SJF 6.0 vs RR(퀀텀 1) 10.5)
