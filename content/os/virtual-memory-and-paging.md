---
slug: virtual-memory-and-paging
building: os
title: 가상 메모리와 페이지 교체
type: panel
flagship: false
difficulty: 2
concepts: [process, virtual-memory-paging, page-replacement, tlb-and-thrashing]
status: draft
sort_order: 4
config:
  steps:
    - title: "1단계: 가상 주소와 페이징(Paging)"
      body: "가상 메모리는 각 프로세스에 물리 RAM 크기보다 큰 연속 주소 공간을 제공하는 추상화다. 운영체제는 가상 주소를 일정 크기(보통 4KB)의 **페이지(Page)**로, 물리 메모리를 같은 크기의 **프레임(Frame)**으로 나누고, **페이지 테이블**을 통해 페이지 번호를 물리 프레임 번호로 변환한다."
    - title: "2단계: TLB로 주소 변환 가속하기"
      body: "페이지 테이블은 메인 메모리에 있으므로 매 메모리 접근마다 페이지 테이블까지 읽으면 접근 시간이 두 배로 늘어난다. 이를 막기 위해 CPU 안의 MMU는 최근 변환 결과를 고속 캐시인 **TLB(Translation Lookaside Buffer)**에 보관해 두고, TLB 적중(Hit) 시 메모리 조회 없이 곧장 물리 주소를 얻는다."
    - title: "3단계: 요구 페이징과 페이지 폴트"
      body: "프로세스를 시작할 때 전체 코드를 RAM에 올리지 않고, 실제로 접근하는 페이지만 필요할 때 적재하는 방식을 **요구 페이징(Demand Paging)**이라 한다. 요청한 페이지가 RAM에 없으면 **페이지 폴트(Page Fault)** 예외가 발생해 커널이 디스크(스왑 영역 또는 실행 파일)에서 해당 페이지를 읽어 프레임에 올린다."
    - title: "4단계: 페이지 교체와 벨라디의 역설"
      body: "빈 프레임이 없을 때는 기존 페이지 중 하나를 내보내야 한다. **FIFO**(가장 먼저 들어온 페이지 교체)는 구현이 단순하지만 프레임을 늘렸는데 오히려 폴트가 늘어나는 **벨라디의 역설(Belady's Anomaly)**이 발생할 수 있다. **LRU**(가장 오랫동안 쓰이지 않은 페이지 교체)는 시간 지역성을 활용해 이 역설이 생기지 않는다."
    - title: "5단계: 스레싱(Thrashing)과 워킹 셋"
      body: "동시에 실행되는 프로세스가 너무 많아 각 프로세스가 자주 쓰는 페이지 집합(**워킹 셋**)조차 RAM에 유지하지 못하면, CPU가 실제 연산보다 디스크 페이지 교체에 대부분의 시간을 쓰는 **스레싱(Thrashing)**이 발생한다. 이때는 다중 프로그래밍 정도를 줄여 프로세스당 충분한 프레임을 확보해야 한다."
sources:
  - { title: "Virtual memory - Wikipedia", url: "https://en.wikipedia.org/wiki/Virtual_memory", license: "CC BY-SA 4.0" }
  - { title: "Page replacement algorithm - Wikipedia", url: "https://en.wikipedia.org/wiki/Page_replacement_algorithm", license: "CC BY-SA 4.0" }
misconceptions:
  - id: more-frames-always-fewer-faults
    text: "모든 페이지 교체 알고리즘에서 물리 메모리 프레임을 늘리면 페이지 폴트 횟수가 항상 줄어든다"
    config:
      steps:
        - title: "FIFO의 반례: 참조열 1,2,3,4,1,2,5,1,2,3,4,5"
          body: "FIFO 알고리즘으로 위 12개 참조열을 처리하면 **3프레임일 때는 9회**의 페이지 폴트가 발생하지만, **4프레임으로 늘리면 오히려 10회**로 증가한다."
        - title: "왜 LRU는 역설이 없는가"
          body: "LRU와 최적(Optimal) 알고리즘은 프레임 k개일 때 메모리에 있는 페이지 집합이 항상 k+1개일 때의 부분집합이 되는 **스택 속성(Stack Property)**을 만족해 벨라디의 역설이 일어나지 않는다."
  - id: thrashing-fixed-by-more-processes
    text: "CPU 사용률이 떨어지는 스레싱 상황에서는 더 많은 프로세스를 투입하면 CPU 활용도가 올라간다"
    config:
      steps:
        - title: "스레싱의 악순환"
          body: "스레싱 상태에서 CPU 사용률이 낮은 이유는 할 일이 없어서가 아니라, 대부분의 프로세스가 디스크 페이지 폴트 I/O를 기다리며 대기 큐에 묶여 있기 때문이다."
        - title: "올바른 해결책"
          body: "여기에 프로세스를 더 투입하면 프로세스당 프레임이 더 줄어 페이지 폴트가 폭증한다. 반대로 일부 프로세스를 중단(swap out)해 워킹 셋을 RAM에 올려야 CPU 사용률이 회복된다."
quizzes:
  - id: q1
    kind: choice
    body: "물리 메모리 프레임 수를 늘렸는데도 오히려 페이지 폴트 횟수가 증가하는 '벨라디의 역설(Belady's Anomaly)'이 발생할 수 있는 페이지 교체 알고리즘은?"
    choices: ["FIFO", "LRU", "Optimal(최적 교체)", "어떤 알고리즘에서도 발생하지 않는다"]
    answer: "FIFO"
    hints:
      - "가장 오래전에 메모리에 들어왔다는 이유만으로, 방금 자주 쓰인 페이지까지 쫓아내는 알고리즘은 무엇인가요?"
      - "스택 속성(포함 속성)을 만족하는 LRU와 Optimal은 프레임을 늘릴수록 폴트 수가 단조 감소합니다. 그렇지 않은 알고리즘을 고르세요."
      - "정답은 FIFO입니다. FIFO는 참조열 `1,2,3,4,1,2,5,1,2,3,4,5`에서 3프레임 9회 → 4프레임 10회처럼 프레임이 늘어도 폴트가 증가할 수 있습니다."
    explanation: "FIFO(선입선출)는 페이지의 최근 사용 빈도를 고려하지 않으며 스택 속성을 만족하지 않아 벨라디의 역설이 발생한다. 반면 LRU와 Optimal 알고리즘은 프레임 k개일 때 상주 페이지가 k+1개일 때의 부분집합이 되므로 프레임을 늘려도 페이지 폴트가 늘어나지 않는다."
    misconception: more-frames-always-fewer-faults
    concepts: [page-replacement]
    golden_bell_ok: true
  - id: q2
    kind: choice
    body: "가상 주소를 물리 주소로 변환할 때 메인 메모리의 페이지 테이블을 매번 읽는 비용을 줄이기 위해 CPU(MMU) 안에 두는 전용 캐시는?"
    choices: ["TLB(Translation Lookaside Buffer)", "PCB(Process Control Block)", "DMA 컨트롤러", "스왑 영역(Swap Space)"]
    answer: "TLB(Translation Lookaside Buffer)"
    hints:
      - "페이지 테이블 항목(PTE)의 '최근 변환 결과'만 따로 모아 빠르게 조회하는 하드웨어 캐시의 약자를 떠올려 보세요."
      - "주소 변환(Translation)을 곁눈질(Lookaside)하듯 빠르게 찾아보는 버퍼라는 뜻의 이름입니다."
      - "정답은 TLB(Translation Lookaside Buffer)입니다. TLB에 변환 정보가 있으면 페이지 테이블을 위해 메모리에 추가 접근하지 않고 바로 물리 주소를 계산합니다."
    explanation: "페이지 테이블이 메인 메모리에 있으면 한 번의 데이터 접근을 위해 최소 두 번(페이지 테이블 조회 + 실제 데이터 접근)의 메모리 읽기가 필요하다. MMU 내부의 TLB는 최근 참조된 페이지 번호 → 프레임 번호 매핑을 캐싱해 주소 변환 속도를 크게 높인다."
    concepts: [virtual-memory-paging, tlb-and-thrashing]
    golden_bell_ok: true
  - id: q3
    kind: ox
    body: "스레싱(Thrashing)이 발생해 CPU 사용률이 급감했을 때는, 동시에 실행하는 프로세스 수를 더 늘려 CPU에 일을 많이 주어야 해결된다."
    answer: false
    hints:
      - "스레싱이 일어날 때 각 프로세스는 필요한 물리 프레임을 충분히 확보하고 있을까요?"
      - "프로세스를 더 늘리면 기존 프로세스들이 쓰던 프레임마저 빼앗겨 페이지 폴트가 더 잦아집니다."
      - "정답은 거짓(X)입니다. 스레싱 때는 오히려 실행 중인 프로세스 수(다중 프로그래밍 정도)를 줄여 각 프로세스의 워킹 셋이 RAM에 상주하도록 해야 합니다."
    explanation: "스레싱은 각 프로세스가 워킹 셋(자주 참조하는 페이지 집합)을 유지할 만큼의 프레임을 받지 못해 디스크 페이징 I/O만 반복하는 현상이다. 이때 프로세스를 더 늘리면 프레임 부족이 심화되어 상황이 악화되며, 일부 프로세스를 스왑 아웃해 다중 프로그래밍 정도를 낮추거나 물리 메모리를 증설해야 해결된다."
    misconception: thrashing-fixed-by-more-processes
    concepts: [tlb-and-thrashing]
    golden_bell_ok: true
---

## 개념 소개

가상 메모리(Virtual Memory)는 물리 RAM의 실제 용량과 배치에 구애받지 않고 각 프로세스에 독립적이고 연속적인 주소 공간을 제공하는 운영체제 메커니즘이다. 프로그램 전체를 한꺼번에 메모리에 올리지 않고 지금 당장 필요한 부분만 적재하므로 물리 메모리보다 큰 프로그램도 실행할 수 있고, 프로세스 간 주소 공간이 격리되어 보안과 안정성이 높아진다. 현대 운영체제는 대부분 가상 주소 공간을 고정 크기 블록인 페이지(Page, 흔히 4KB)로, 물리 메모리를 같은 크기의 프레임(Frame)으로 나누어 관리하는 페이징(Paging) 방식을 사용한다. 고정 크기 분할 덕분에 가변 크기 분할에서 생기는 외부 단편화가 사라지고, 페이지 테이블을 통해 임의의 빈 프레임에 유연하게 매핑할 수 있다.

## 주소 변환과 TLB

CPU가 가상 주소에 접근하면 MMU(Memory Management Unit)는 가상 주소를 상위 비트인 페이지 번호와 하위 비트인 오프셋으로 분리한다. 페이지 번호를 인덱스로 프로세스의 페이지 테이블을 조회하면 대응하는 물리 프레임 번호를 얻고, 여기에 원래 오프셋을 그대로 붙여 최종 물리 주소를 만든다. 하지만 페이지 테이블 자체가 메인 메모리에 저장되므로 다단계 페이지 테이블을 거칠 때마다 여러 번의 메모리 읽기가 추가로 발생해 성능이 크게 떨어진다. 이를 해결하기 위해 MMU는 최근 사용된 가상 페이지 → 물리 프레임 매핑을 저장하는 초고속 연관 캐시인 TLB(Translation Lookaside Buffer)를 둔다. 프로그램의 참조 지역성 덕분에 TLB 적중률은 매우 높으며, 문맥 교환으로 프로세스가 바뀔 때는 주소 공간 식별자(ASID)가 없다면 TLB를 비워야 한다.

## 페이지 폴트와 페이지 교체

요구 페이징(Demand Paging) 환경에서는 접근한 페이지의 유효 비트(valid bit)가 0일 때 페이지 폴트(Page Fault) 예외가 발생한다. 커널은 해당 페이지가 디스크의 실행 파일이나 스왑 영역 어디에 있는지 찾아 빈 물리 프레임으로 읽어 들인 뒤 페이지 테이블을 갱신하고 중단된 명령어를 재실행한다. 만약 빈 프레임이 없다면 기존 프레임 중 하나를 희생 페이지(victim)로 골라 교체해야 하며, 수정된(dirty) 페이지라면 디스크에 먼저 기록한다. 대표적인 교체 정책으로는 가장 오래된 페이지를 내보내는 FIFO, 가장 오래 참조되지 않은 페이지를 내보내는 LRU, 그리고 하드웨어 참조 비트를 활용해 LRU를 근사하는 시계(Clock/Second-Chance) 알고리즘이 있다. 실제 운영체제는 순수 LRU의 기록 오버헤드 때문에 시계 알고리즘 변형을 널리 채택한다.

## 스레싱과 자주 하는 오해

물리 메모리가 부족한 상태에서 너무 많은 프로세스를 동시에 실행하면 각 프로세스가 당장 반복 참조하는 페이지 집합인 워킹 셋(Working Set)조차 RAM에 머물지 못한다. 그러면 페이지 폴트가 연쇄적으로 일어나 CPU가 실질적인 계산 대신 디스크 페이징 I/O만 기다리는 스레싱(Thrashing)에 빠진다.

- **"프레임을 늘리면 어떤 알고리즘이든 페이지 폴트가 항상 줄어든다"** → FIFO는 참조열 `1,2,3,4,1,2,5,1,2,3,4,5`에서 3프레임(9회)보다 4프레임(10회)일 때 폴트가 늘어나는 벨라디의 역설을 보인다. LRU와 Optimal은 스택 속성을 만족하므로 이 역설이 생기지 않는다.
- **"스레싱으로 CPU 사용률이 낮을 때는 프로세스를 더 띄워야 한다"** → 스레싱 시 CPU가 노는 이유는 모든 프로세스가 페이지 폴트 I/O를 기다리기 때문이다. 프로세스를 더 늘리면 프레임이 더욱 잘게 쪼개져 악순환이 심해지므로, 오히려 다중 프로그래밍 정도를 줄여 워킹 셋을 보장해야 한다.
