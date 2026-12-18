---
slug: synchronization-and-deadlock
building: os
title: 동기화와 교착 상태
type: panel
flagship: false
difficulty: 2
concepts: [thread-model, mutex-and-semaphore, deadlock-conditions]
status: draft
sort_order: 3
config:
  steps:
    - title: "1단계: 경쟁 상태와 임계 구역"
      body: "두 스레드가 동시에 `count = count + 1`을 실행하면 CPU 내부에서는 **읽기 → 더하기 → 쓰기** 세 명령어로 나뉜다. 중간에 문맥 교환이 끼어들면 두 스레드가 같은 옛날 값을 읽어 각각 1을 더한 뒤 덮어써 버려 최종 값이 1만 오르는 **경쟁 상태(Race Condition)**가 발생한다. 이처럼 동시에 둘 이상이 들어가면 안 되는 코드 구간을 **임계 구역(Critical Section)**이라 한다."
    - title: "2단계: 뮤텍스(Mutex)와 소유권"
      body: "**뮤텍스**는 한 번에 단 하나의 스레드만 임계 구역에 들어가도록 잠그는 상호 배제 도구다. 핵심 특징은 **소유권(Ownership)**이다. 락을 획득한 스레드만 그 락을 해제할 수 있으며, 다른 스레드가 이미 잠긴 뮤텍스를 요청하면 대기(Blocked) 상태로 잠들었다가 해제 시 깨어난다."
    - title: "3단계: 세마포어(Semaphore)와 신호 전달"
      body: "**세마포어**는 정수 카운터로 동시에 접근할 수 있는 스레드 수(예: DB 커넥션 풀 5개)를 제어한다. `wait(P)`는 카운터를 1 줄이고 0 미만이면 대기하며, `signal(V)`는 카운터를 1 늘려 대기 중인 스레드를 깨운다. 뮤텍스와 달리 소유권 개념이 없어 **한 스레드가 대기하고 다른 스레드가 신호를 보내는 순서 동기화**에도 쓰인다."
    - title: "4단계: 교착 상태(Deadlock)의 4가지 필요조건"
      body: "두 스레드 T1·T2가 각각 락 A·B를 하나씩 쥔 채 상대방의 락을 무한히 기다리면 프로그램이 멈춘다. 교착 상태는 **① 상호 배제, ② 점유와 대기, ③ 비선점, ④ 순환 대기** 네 가지 조건이 **모두 동시에** 성립할 때만 발생한다."
    - title: "5단계: 교착 상태 예방과 회피"
      body: "네 조건 중 **하나만 깨뜨려도** 교착 상태는 절대 생기지 않는다. 실무에서 가장 널리 쓰는 방법은 모든 락에 전역 번호를 매기고 항상 오름차순(예: A 다음 B)으로만 획득하게 강제해 **순환 대기(Circular Wait)**를 원천 차단하는 것이다."
sources:
  - { title: "Deadlock (computer science) - Wikipedia", url: "https://en.wikipedia.org/wiki/Deadlock_(computer_science)", license: "CC BY-SA 4.0" }
  - { title: "Semaphore (programming) - Wikipedia", url: "https://en.wikipedia.org/wiki/Semaphore_(programming)", license: "CC BY-SA 4.0" }
misconceptions:
  - id: mutex-same-as-binary-semaphore
    text: "뮤텍스와 이진 세마포어(초기값 1)는 동작과 제약이 완전히 같다"
    config:
      steps:
        - title: "소유권 유무의 차이"
          body: "이진 세마포어는 카운터가 0과 1뿐이지만 **소유권이 없어** 락을 잡지 않은 다른 스레드도 `signal(V)`로 값을 1로 올려 잠금을 풀 수 있다."
        - title: "뮤텍스의 보호 규칙"
          body: "반면 뮤텍스는 **락을 잠근 스레드만 해제**할 수 있어 실수로 다른 스레드가 임계 구역을 열어 버리는 버그를 막아 주며, 우선순위 역전을 완화하는 우선순위 상속(Priority Inheritance)도 소유자 추적이 가능한 뮤텍스에서만 구현할 수 있다."
  - id: deadlock-needs-all-conditions-false
    text: "교착 상태를 예방하려면 4가지 필요조건을 모두 제거해야 한다"
    config:
      steps:
        - title: "AND 조건의 의미"
          body: "상호 배제·점유와 대기·비선점·순환 대기는 교착 상태가 일어나기 위한 **동시 필요조건(AND)**이다. 예를 들어 상호 배제는 데이터 정합성 때문에 포기하기 어렵다."
        - title: "하나만 끊어도 예방 완료"
          body: "네 조건 가운데 단 하나라도 성립하지 않으면 교착 상태는 발생할 수 없다. 실무에서는 락 획득 순서를 고정해 **순환 대기** 한 가지만 제거하는 전략이 가장 실용적이다."
quizzes:
  - id: q1
    kind: choice
    body: "교착 상태(Deadlock)가 발생하기 위한 4가지 필요조건에 해당하지 않는 것은?"
    choices: ["선점(Preemption)", "상호 배제(Mutual Exclusion)", "점유와 대기(Hold and Wait)", "순환 대기(Circular Wait)"]
    answer: "선점(Preemption)"
    hints:
      - "다른 스레드가 쥐고 있는 자원을 강제로 빼앗을 수 있다면 무한 대기가 이어질까요?"
      - "교착 상태는 자원을 강제로 빼앗지 못할 때, 즉 '비선점(No Preemption)'일 때 성립합니다."
      - "정답은 선점(Preemption)입니다. 교착 상태의 4가지 필요조건은 상호 배제, 점유와 대기, 비선점(No Preemption), 순환 대기입니다."
    explanation: "코프만(Coffman)의 교착 상태 4가지 필요조건은 상호 배제(Mutual Exclusion), 점유와 대기(Hold and Wait), 비선점(No Preemption), 순환 대기(Circular Wait)다. 자원을 강제로 회수할 수 있는 선점(Preemption)이 허용되면 교착 상태를 해소할 수 있다."
    misconception: deadlock-needs-all-conditions-false
    concepts: [deadlock-conditions]
    golden_bell_ok: true
  - id: q2
    kind: ox
    body: "뮤텍스(Mutex)와 이진 세마포어(초기값 1)는 모두 소유권(Ownership)을 가지므로 락을 획득한 스레드만 해제할 수 있다."
    answer: false
    hints:
      - "생산자-소비자 패턴에서 한 스레드가 데이터를 넣은 뒤 대기 중인 다른 스레드에게 신호(signal)를 보낼 때 어떤 도구를 쓰나요?"
      - "세마포어는 신호 전달 목적으로도 쓰이기 때문에, `wait`를 호출하지 않은 다른 스레드도 `signal`을 호출할 수 있습니다."
      - "정답은 거짓(X)입니다. 소유권이 있어 잠근 스레드만 풀 수 있는 것은 뮤텍스이며, 이진 세마포어는 소유권이 없어 다른 스레드도 해제(signal)할 수 있습니다."
    explanation: "뮤텍스는 상호 배제를 위한 잠금 객체로서 소유권(Ownership)을 가진다. 반면 세마포어는 초기값이 1인 이진 세마포어라도 소유권이 없어 다른 스레드가 `signal(V)` 연산으로 카운터를 올릴 수 있다."
    misconception: mutex-same-as-binary-semaphore
    concepts: [mutex-and-semaphore]
    golden_bell_ok: true
  - id: q3
    kind: choice
    body: "모든 스레드가 락을 획득할 때 항상 '락 A → 락 B → 락 C' 순서로만 잠그도록 규칙을 정하면, 교착 상태의 4가지 조건 중 어떤 조건을 직접 차단하는가?"
    choices: ["순환 대기(Circular Wait)", "상호 배제(Mutual Exclusion)", "점유와 대기(Hold and Wait)", "비선점(No Preemption)"]
    answer: "순환 대기(Circular Wait)"
    hints:
      - "락에 순서를 정해도 한 번에 한 스레드만 락을 쥐고(상호 배제), 락 A를 쥔 채 락 B를 기다립니다(점유와 대기). 무엇이 불가능해질까요?"
      - "모든 스레드가 번호가 커지는 방향으로만 락을 요청하면, 대기 그래프에서 고리(사이클)가 만들어질 수 없습니다."
      - "정답은 순환 대기(Circular Wait)입니다. 전역 순서대로만 락을 획득하면 T1이 B를 기다리고 T2가 A를 기다리는 순환 고리가 원천적으로 생기지 않습니다."
    explanation: "락에 전역적인 획득 순서를 부여해도 상호 배제·점유와 대기·비선점은 그대로 남는다. 그러나 큰 번호의 락을 쥔 스레드가 작은 번호의 락을 요청하는 일이 금지되므로 대기 관계에 사이클이 형성될 수 없어 순환 대기 조건이 깨진다."
    misconception: deadlock-needs-all-conditions-false
    concepts: [deadlock-conditions]
    golden_bell_ok: true
---

## 개념 소개

멀티스레드 프로그램에서 여러 실행 흐름이 힙이나 전역 변수 같은 공유 메모리에 동시에 접근하면 실행 순서에 따라 결과가 달라지는 경쟁 상태(Race Condition)가 발생한다. 예를 들어 두 스레드가 같은 잔액 변수에 100원을 더하는 단순한 연산도 기계어 수준에서는 메모리 읽기, 레지스터 덧셈, 메모리 쓰기의 세 단계로 쪼개지기 때문에 중간에 문맥 교환이 일어나면 한쪽의 갱신이 덮어써져 유실된다. 이처럼 동시에 둘 이상의 스레드가 진입했을 때 데이터 일관성이 깨지는 코드 영역을 임계 구역(Critical Section)이라고 부른다. 동기화(Synchronization)는 임계 구역에 대한 접근 순서를 조율해 정확성을 보장하는 기법이며, 잘못된 잠금 설계가 부르는 대표적인 장애가 바로 교착 상태(Deadlock)다.

## 뮤텍스와 세마포어

임계 구역을 보호하는 가장 기본적인 도구는 뮤텍스(Mutex)와 세마포어(Semaphore)다. 뮤텍스는 상호 배제(Mutual Exclusion)를 위해 설계된 잠금 장치로, 한 시점에 단 하나의 스레드만 소유할 수 있다. 뮤텍스를 잠근 스레드만이 해제 권한을 가지므로 실수로 다른 스레드가 잠금을 푸는 오류를 방지하며, 대기 스레드가 CPU를 낭비하지 않도록 커널 대기 큐에서 재운다. 반면 세마포어는 음이 아닌 정수 카운터를 통해 허용 가능한 동시 접근 개수를 제어한다. 카운터가 N이면 최대 N개의 스레드가 동시에 자원을 사용할 수 있고, 카운터가 1인 이진 세마포어라도 소유권이 없어 한 스레드가 `wait`로 기다리고 다른 스레드가 `signal`로 깨우는 작업 순서 조율에 자주 활용된다.

## 교착 상태의 발생과 해결

동기화를 위해 여러 개의 락을 조합하다 보면 스레드들이 서로가 쥔 자원을 기다리며 영원히 진행하지 못하는 교착 상태(Deadlock)에 빠질 수 있다. 교착 상태는 ① 상호 배제(한 번에 하나만 사용), ② 점유와 대기(자원을 쥔 채 다른 자원을 기다림), ③ 비선점(남의 자원을 강제로 빼앗지 못함), ④ 순환 대기(대기 관계가 고리를 이룸)라는 네 가지 필요조건이 모두 동시에 충족될 때만 나타난다. 따라서 해결 전략은 예방(네 조건 중 하나를 구조적으로 차단), 회피(은행원 알고리즘처럼 안전 상태일 때만 할당), 탐지 후 복구(교착 발생 뒤 프로세스 종료나 자원 회수)로 나뉜다. 실무에서는 락 획득 순서를 전역적으로 통일해 순환 대기를 끊는 예방 기법과 타임아웃 기반 잠금 시도가 가장 널리 쓰인다.

## 자주 하는 오해

- **"뮤텍스와 이진 세마포어는 완전히 같은 도구다"** → 둘 다 동시 진입을 1개로 제한할 수 있지만 결정적 차이는 소유권이다. 뮤텍스는 잠근 스레드만 해제할 수 있어 상호 배제 보호와 우선순위 상속에 적합하고, 이진 세마포어는 소유권이 없어 스레드 간 완료 신호 전달에 쓰인다.
- **"교착 상태를 막으려면 4가지 필요조건을 전부 없애야 한다"** → 네 조건은 모두 동시에 만족해야 교착이 일어나는 AND 조건이다. 상호 배제나 비선점을 포기하기 어려운 환경에서도 락 획득 순서를 고정해 순환 대기 단 하나만 제거하면 교착 상태는 발생하지 않는다.
- **"단일 코어 CPU에서는 경쟁 상태가 생기지 않는다"** → 코어가 하나뿐이더라도 타이머 인터럽트에 의한 선점형 문맥 교환이 임계 구역 도중에 일어날 수 있다. 멀티코어 여부와 무관하게 공유 상태를 다루는 코드는 반드시 동기화가 필요하다.
