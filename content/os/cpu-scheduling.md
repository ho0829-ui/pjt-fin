---
slug: cpu-scheduling
building: os
title: CPU 스케줄링 실험실
type: cpu_scheduler
flagship: true
difficulty: 2
concepts: [process, cpu-scheduling, round-robin, context-switch]
status: published
sort_order: 1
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
  - { title: "Round-robin scheduling - Wikipedia", url: "https://en.wikipedia.org/wiki/Round-robin_scheduling", license: "CC BY-SA 4.0" }
misconceptions:
  - id: sjf-always-optimal
    text: "SJF는 도착 시간과 상관없이 항상 평균 대기 시간이 가장 짧다"
    config:
      algorithm: SJF
  - id: rr-always-fast
    text: "라운드 로빈(RR)은 어떤 작업 조합에서도 평균 대기 시간이 짧다"
    config:
      algorithm: RR
      quantum: 1
      processes:
        - { id: P1, arrival: 0, burst: 4 }
        - { id: P2, arrival: 0, burst: 4 }
        - { id: P3, arrival: 0, burst: 4 }
        - { id: P4, arrival: 0, burst: 4 }
  - id: small-quantum-always-better
    text: "라운드 로빈에서 타임 퀀텀을 1로 줄이면 문맥 교환 비용이 있어도 항상 평균 대기 시간이 더 짧아진다"
    config:
      algorithm: RR
      quantum: 1
      context_switch: 1
quizzes:
  - id: q1
    kind: predict
    body: "기본 프로세스 조합(P1: 도착 0·실행 14, P2: 도착 1·실행 3, P3: 도착 2·실행 1, P4: 도착 3·실행 1, 문맥 교환 0)에서 RR(퀀텀 2)과 비선점 SJF 중 평균 대기 시간이 더 짧은 것은?"
    choices: ["RR", "SJF", "같다"]
    answer: "RR"
    hints:
      - "t=0에 P1이 혼자 먼저 도착했을 때, 비선점 SJF는 뒤에 도착하는 짧은 프로세스를 위해 P1을 중간에 멈출 수 있을까요?"
      - "비선점 스케줄러는 실행 중인 프로세스의 CPU를 빼앗지 못합니다. 긴 작업 P1이 끝날 때까지 P2·P3·P4가 대기하는 호위 효과가 생기지만, RR은 퀀텀마다 CPU를 넘겨 줍니다."
      - "정답은 RR입니다. 비선점 SJF는 P1이 14틱을 모두 마친 뒤에야 P3·P4·P2를 실행해 평균 대기 시간이 9.75이지만, RR(퀀텀 2)은 짧은 작업이 먼저 완료되어 평균 대기 시간이 4.0입니다."
    explanation: "t=0에 P1(실행 14)이 혼자 도착하므로 비선점 SJF는 P1을 t=14까지 끝까지 실행한다. 이후 P3(대기 12)·P4(대기 12)·P2(대기 15)가 차례로 실행되어 평균 대기 시간은 (0+15+12+12)/4 = 9.75가 된다. 반면 RR(퀀텀 2)은 2틱마다 CPU를 전환해 P3·P4·P2를 빠르게 끝내므로 평균 대기 시간이 (5+5+2+4)/4 = 4.0으로 크게 줄어든다(참고: FCFS 10.75, 선점형 SRTF 1.75)."
    misconception: sjf-always-optimal
    concepts: [cpu-scheduling, round-robin]
    verify:
      metric: avg_wait
      pick: min
      variants:
        RR: { algorithm: RR, quantum: 2 }
        SJF: { algorithm: SJF }
      tie: "같다"
    golden_bell_ok: false
  - id: q2
    kind: predict
    body: "기본 프로세스 조합에서 문맥 교환 비용을 1틱(context_switch=1)으로 두었을 때, RR 퀀텀 1과 RR 퀀텀 4 중 평균 대기 시간이 더 짧은 것은?"
    choices: ["퀀텀 1", "퀀텀 4", "같다"]
    answer: "퀀텀 4"
    hints:
      - "문맥 교환 비용이 1틱일 때, 퀀텀이 1이면 프로세스가 바뀔 때마다 CPU가 실제 계산 대신 얼마나 많은 틱을 소비할까요?"
      - "퀀텀이 너무 작으면 문맥 교환 횟수가 급격히 늘어나고, 교환에 쓰이는 시간만큼 준비 큐의 프로세스들이 추가로 기다리게 됩니다."
      - "정답은 퀀텀 4입니다. context_switch=1일 때 퀀텀 1은 문맥 교환 8회로 평균 대기 시간이 8.25이지만, 퀀텀 4는 문맥 교환 4회로 평균 대기 시간이 7.0으로 더 짧습니다."
    explanation: "문맥 교환 비용이 0일 때는 RR(퀀텀 1)의 평균 대기 시간이 3.0으로 RR(퀀텀 4)의 4.5보다 짧다. 그러나 문맥 교환에 1틱이 들면 퀀텀 1은 문맥 교환이 8회 발생해 전체 완료 시각이 27틱, 평균 대기 시간이 8.25로 늘어난다. 퀀텀 4는 문맥 교환이 4회뿐이라 완료 시각 23틱, 평균 대기 시간 7.0으로 더 효율적이다."
    misconception: small-quantum-always-better
    concepts: [round-robin, context-switch]
    verify:
      metric: avg_wait
      pick: min
      variants:
        "퀀텀 1": { algorithm: RR, quantum: 1, context_switch: 1 }
        "퀀텀 4": { algorithm: RR, quantum: 4, context_switch: 1 }
      tie: "같다"
    golden_bell_ok: false
  - id: q3
    kind: ox
    body: "실행 시간이 모두 같은 프로세스 4개가 동시에 도착했을 때, 라운드 로빈(퀀텀 1)은 비선점 SJF보다 평균 대기 시간이 더 짧다."
    answer: false
    hints:
      - "길이가 똑같은 작업 4개를 1틱씩 번갈아 처리하면 첫 번째 작업이 끝나는 시점이 빨라질까요, 늦어질까요?"
      - "길이가 같은 작업들을 잘게 쪼개 번갈아 실행하면 모든 작업이 마지막 바퀴까지 완료되지 못해 서로의 대기 시간을 끌어올립니다."
      - "정답은 거짓(X)입니다. 예를 들어 실행 시간 4인 작업 4개가 t=0에 도착하면 비선점 SJF의 평균 대기 시간은 6.0이지만, RR(퀀텀 1)은 문맥 교환 비용이 0이어도 10.5로 더 깁니다."
    explanation: "실행 시간이 4인 프로세스 4개가 t=0에 함께 도착하면 비선점 SJF(또는 FCFS)는 4·8·12·16틱에 하나씩 완료되어 대기 시간이 0·4·8·12, 평균 6.0이 된다. 반면 RR(퀀텀 1, 문맥 교환 0)은 13·14·15·16틱에 몰아서 완료되므로 대기 시간이 9·10·11·12, 평균 10.5로 훨씬 길어진다."
    misconception: rr-always-fast
    concepts: [cpu-scheduling, round-robin]
    golden_bell_ok: true
---

## 개념 소개

운영체제의 CPU 스케줄링은 준비 큐(ready queue)에 모여 있는 여러 프로세스 가운데 다음에 CPU를 사용할 대상을 고르는 의사결정 과정이다. 단일 CPU 코어는 한 순간에 하나의 실행 흐름만 처리할 수 있으므로, 여러 프로그램이 동시에 반응하는 것처럼 보이게 하려면 짧은 시간 간격으로 프로세스를 교체해야 한다. 스케줄링 정책은 크게 실행 중인 프로세스의 CPU를 빼앗지 않는 비선점(non-preemptive) 방식과 타이머 인터럽트나 더 급한 작업 도착 시 CPU를 회수하는 선점(preemptive) 방식으로 나뉜다. 어떤 알고리즘을 선택하느냐에 따라 각 프로세스가 큐에서 기다리는 대기 시간(waiting time), 도착부터 완료까지 걸리는 반환 시간(turnaround time), 그리고 사용자가 체감하는 응답 시간이 크게 달라진다.

## 실험 방법

이 실험실에서는 FCFS(선입선출), SJF(비선점 최단 작업 우선), SRTF(선점형 최단 잔여 시간 우선), RR(라운드 로빈) 네 가지 CPU 스케줄링 알고리즘을 직접 비교할 수 있다. 기본 설정에는 t=0에 도착해 14틱을 실행하는 긴 프로세스 P1과, t=1·2·3에 연달아 도착하는 짧은 프로세스 P2(3틱)·P3(1틱)·P4(1틱)가 들어 있다. 먼저 알고리즘만 FCFS → SJF → SRTF → RR(퀀텀 2) 순으로 바꾸어 간트 차트와 평균 대기 시간 변화를 기록한다. 이어서 문맥 교환 비용(`context_switch`)을 0에서 1로 올리고 RR의 타임 퀀텀을 1·2·4로 조절하면서 문맥 교환 횟수와 전체 완료 시각이 어떻게 달라지는지 실험한다. 마지막으로 프로세스 4개의 도착 시각을 모두 0, 실행 시간을 모두 4로 맞추어 동일 길이 작업에서의 차이를 확인한다.

## 관찰 포인트

간트 차트를 볼 때는 각 프로세스가 처음 CPU를 잡는 시각과 완전히 끝나는 시각을 함께 추적해야 한다. FCFS와 비선점 SJF에서는 t=0에 도착한 P1이 끝나는 t=14까지 P2·P3·P4가 준비 큐에 묶여 있는 구간이 길게 나타난다. 이 현상을 호위 효과(convoy effect)라고 부른다. 반대로 SRTF에서는 t=1에 P2가 P1을 선점하고, t=2에는 더 짧은 P3가 P2를 선점하는 식으로 짧은 작업이 먼저 실행되어 t=6까지 모두 끝난다. RR을 실행할 때는 같은 시각에 새로 도착한 프로세스가 퀀텀이 끝나 되돌아오는 프로세스보다 준비 큐에 먼저 들어가는 규칙에 주목하자. 또한 문맥 교환 비용을 1틱으로 높이면 간트 차트에 작업이 실행되지 않는 교환 구간이 끼어들며, 완료 시각은 퀀텀 1·2·4에서 27→25→23틱으로 줄고, 평균 대기 시간은 퀀텀 1·2에서 8.25로 같다가 퀀텀 4에서 7.0으로 준다.

## 결과 해석

기본 프로세스 조합(`context_switch=0`)에서 평균 대기 시간은 FCFS 10.75, 비선점 SJF 9.75, RR(퀀텀 2) 4.0, SRTF 1.75 순으로 짧아진다. 비선점 SJF는 t=14 이후 짧은 P3·P4를 P2보다 먼저 처리해 FCFS보다 1.0만큼 줄였을 뿐, 먼저 실행 중이던 P1을 멈추지 못해 호위 효과를 피하지 못했다. SRTF는 매 시점 남은 시간이 가장 짧은 작업을 실행하므로(문맥 교환 비용 0, 실행 시간을 미리 안다고 가정할 때) 평균 대기 시간의 이론적 최솟값을 달성한다. 하지만 실제 운영체제는 각 프로세스의 정확한 남은 실행 시간을 미리 알 수 없기 때문에 시분할 환경에서는 RR이나 다단계 피드백 큐를 널리 사용한다. 문맥 교환 비용을 1틱으로 두면 RR(퀀텀 1)은 교환 8회·평균 대기 8.25인 반면 RR(퀀텀 4)은 교환 4회·평균 대기 7.0이 된다. 즉 타임 퀀텀은 응답성과 문맥 교환 오버헤드 사이의 균형점으로 결정해야 한다.

## 자주 하는 오해

- **"SJF는 도착 시간과 상관없이 항상 평균 대기 시간이 가장 짧다"** → 모든 프로세스가 동시에 도착하면 비선점 SJF가 평균 대기 시간을 최소로 만든다는 것이 보장되지만, 도착 시각이 다르면 이 보장이 깨진다. 긴 작업이 조금이라도 먼저 도착해 CPU를 점유하면 비선점 SJF도 호위 효과를 겪으며, 기본 설정에서 평균 대기 시간이 9.75로 RR(퀀텀 2)의 4.0이나 선점형 SRTF의 1.75보다 훨씬 길다.
- **"라운드 로빈(RR)은 어떤 작업 조합에서도 평균 대기 시간이 짧다"** → RR은 긴 작업 뒤에 숨은 짧은 작업을 빠르게 끝내는 데 강하지만, 실행 시간이 비슷한 작업이 동시에 도착하면 모두를 조금씩만 진행시켜 완료 시점을 뒤로 미룬다. 실행 시간 4인 작업 4개가 동시에 도착하면 비선점 SJF의 평균 대기 시간은 6.0인 반면 RR(퀀텀 1)은 10.5가 된다.
- **"타임 퀀텀을 1로 줄이면 항상 평균 대기 시간이 더 짧아진다"** → 문맥 교환 비용이 0인 이상적 가정과 달리 실제 커널에서는 레지스터 저장·복원과 캐시 미스 비용이 발생한다. `context_switch=1`에서는 퀀텀 1(8.25)보다 퀀텀 4(7.0)의 평균 대기 시간이 더 짧고 전체 완료 시각도 27틱에서 23틱으로 줄어든다.
