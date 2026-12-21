---
slug: tcp-connection-and-congestion
building: network
title: TCP 연결 제어와 혼잡 제어
type: panel
flagship: false
difficulty: 3
concepts: [tcp-handshake, tcp-flow-control, tcp-congestion-window]
status: published
sort_order: 3
config:
  steps:
    - title: "1단계: 3-way 핸드셰이크와 4-way 종료"
      body: "TCP는 양방향 통신을 시작하기 전에 **SYN → SYN-ACK → ACK** 3단계로 서로의 초기 순서 번호(ISN)를 동기화한다. 연결을 끊을 때는 한쪽이 전송을 마쳐도 반대쪽이 아직 보낼 데이터가 남아 있을 수 있어 **FIN → ACK → FIN → ACK** 4단계로 닫으며, 마지막 ACK를 보낸 쪽은 지연 패킷 충돌을 막기 위해 **TIME_WAIT**(2 MSL) 상태를 유지한다."
    - title: "2단계: 흐름 제어(Flow Control) — 수신 버퍼 보호"
      body: "송신자가 수신자의 처리 속도보다 빠르게 데이터를 쏟아부으면 수신 버퍼가 넘쳐 패킷이 버려진다. 이를 막기 위해 수신자는 매 ACK 헤더에 자신의 남은 수신 버퍼 크기인 **수신 윈도우(rwnd)**를 실어 보내고, 송신자는 확인 응답 없이 보낼 수 있는 양을 `rwnd` 이하로 제한한다."
    - title: "3단계: 혼잡 제어(Congestion Control) — 네트워크 보호"
      body: "수신자 버퍼가 넉넉해도 중간 라우터 큐가 포화되면 패킷 손실이 일어난다. 송신자는 네트워크 여유 용량을 스스로 추정하기 위해 **혼잡 윈도우(cwnd)**를 유지하고, 실제 전송 상한을 `min(cwnd, rwnd)`로 결정한다."
    - title: "4단계: 느린 시작(Slow Start)과 혼잡 회피"
      body: "연결 직후 송신자는 작은 `cwnd`에서 출발해 ACK 하나마다 1 MSS씩 늘려 결과적으로 RTT마다 2배씩 지수적으로 늘린다(**느린 시작**). `cwnd`가 임계치(`ssthresh`)에 도달하면 라우터 과부하를 피하기 위해 RTT당 1 MSS씩 **선형적**으로만 늘리는 **혼잡 회피(Congestion Avoidance)** 단계로 전환한다."
    - title: "5단계: 손실 감지 — 3 중복 ACK vs 타임아웃"
      body: "같은 번호의 ACK가 추가로 3번 들어오는 **3 중복 ACK(3 Duplicate ACK)**는 뒤따르는 패킷들이 도착하고 있다는 뜻이므로 경미한 혼잡으로 보고, TCP Reno 계열은 `cwnd`를 절반으로 줄이는 **빠른 회복(Fast Recovery)**을 수행한다. 반면 **타임아웃(RTO 만료)**은 심각한 정체로 판단해 `ssthresh`를 절반으로 내리고 `cwnd`를 1 MSS로 초기화해 느린 시작부터 다시 출발한다."
sources:
  - { title: "Transmission Control Protocol - Wikipedia", url: "https://en.wikipedia.org/wiki/Transmission_Control_Protocol", license: "CC BY-SA 4.0" }
  - { title: "TCP congestion control - Wikipedia", url: "https://en.wikipedia.org/wiki/TCP_congestion_control", license: "CC BY-SA 4.0" }
misconceptions:
  - id: flow-and-congestion-control-same
    text: "흐름 제어(Flow Control)와 혼잡 제어(Congestion Control)는 모두 수신자 버퍼가 넘치지 않게 막는 같은 기능이다"
    config:
      steps:
        - title: "보호 대상이 다르다"
          body: "**흐름 제어(`rwnd`)**는 끝단의 **수신자 버퍼**가 넘치지 않도록 수신자가 직접 알려 주는 값이다. 반면 **혼잡 제어(`cwnd`)**는 중간 **네트워크(라우터 큐)**가 막히지 않도록 송신자가 패킷 손실·지연을 보고 스스로 조절하는 값이다."
        - title: "최종 전송량 결정식"
          body: "송신자는 두 제한을 모두 지켜야 하므로 확인 응답 없이 네트워크에 띄울 수 있는 최대 데이터양을 항상 `min(cwnd, rwnd)`로 제한한다."
  - id: slow-start-grows-linearly
    text: "TCP 느린 시작(Slow Start)은 이름처럼 cwnd를 매 RTT마다 1 MSS씩 아주 천천히 선형 증가시킨다"
    config:
      steps:
        - title: "이름의 유래와 실제 증가 곡선"
          body: "느린 시작이라는 이름은 연결 직후 최대 속도로 쏘지 않고 작은 `cwnd`에서 출발한다는 뜻이다. 일단 출발하면 ACK가 올 때마다 증가해 **매 RTT마다 2배씩 지수적으로** 커진다."
        - title: "선형 증가는 혼잡 회피 단계"
          body: "RTT당 1 MSS씩 선형적으로 천천히 늘리는 구간은 느린 시작이 아니라 `cwnd >= ssthresh` 이후 진입하는 **혼잡 회피(Congestion Avoidance)** 단계다."
quizzes:
  - id: q1
    kind: choice
    body: "TCP 송신자가 확인 응답(ACK)을 받기 전에 네트워크로 보낼 수 있는 최대 데이터양을 결정할 때, 수신자 버퍼 여유(`rwnd`)와 네트워크 혼잡 윈도우(`cwnd`)를 어떻게 조합하는가?"
    choices: ["min(cwnd, rwnd)", "max(cwnd, rwnd)", "cwnd + rwnd", "rwnd만 단독으로 사용"]
    answer: "min(cwnd, rwnd)"
    hints:
      - "수신자 버퍼와 중간 라우터 중 어느 한쪽이라도 감당하지 못하면 패킷이 버려집니다. 두 상한 중 어떤 값을 따라야 안전할까요?"
      - "흐름 제어 상한(`rwnd`)과 혼잡 제어 상한(`cwnd`)을 동시에 넘지 않으려면 더 작은 쪽에 맞춰야 합니다."
      - "정답은 `min(cwnd, rwnd)`입니다. 수신자와 네트워크 양쪽 모두 무리 없이 감당할 수 있는 더 보수적인 크기를 전송 윈도우로 삼습니다."
    explanation: "TCP는 수신자 버퍼 초과를 막는 흐름 제어(`rwnd`)와 중간 네트워크 정체를 막는 혼잡 제어(`cwnd`)를 동시에 적용한다. 따라서 송신 윈도우 크기는 항상 `min(cwnd, rwnd)`로 제한된다."
    misconception: flow-and-congestion-control-same
    concepts: [tcp-flow-control, tcp-congestion-window]
    golden_bell_ok: false
  - id: q2
    kind: ox
    body: "고전 TCP Reno 기준으로, TCP 혼잡 제어의 느린 시작(Slow Start) 단계에서는 혼잡 윈도우(cwnd)가 임계치(ssthresh)에 도달할 때까지 매 RTT마다 약 2배씩 지수적으로 증가한다."
    answer: true
    hints:
      - "느린 시작(Slow Start)은 `cwnd`가 임계치(`ssthresh`)에 닿기 전 구간입니다. ACK가 들어올 때마다 `cwnd`가 얼마나 늘어나나요?"
      - "이름과 달리 느린 시작은 ACK 하나마다 1 MSS씩 늘려 결과적으로 매 RTT마다 2배씩 지수적으로 커집니다. 선형 증가는 혼잡 회피 단계입니다."
      - "정답은 참(O)입니다. 느린 시작은 작은 `cwnd`에서 출발해 매 RTT마다 2배(지수 증가)로 커지며, `ssthresh`에 도달한 뒤 혼잡 회피 단계에서 매 RTT마다 1 MSS씩 선형 증가합니다."
    explanation: "느린 시작은 처음부터 큰 윈도우로 폭주하지 않고 작은 `cwnd`에서 출발한다는 의미일 뿐, 성장 속도는 ACK 수신마다 1 MSS 증가해 매 RTT마다 2배로 커지는 지수 증가다. 선형 증가(+1 MSS/RTT)는 `cwnd >= ssthresh` 이후의 혼잡 회피 단계에서 일어난다."
    misconception: slow-start-grows-linearly
    concepts: [tcp-congestion-window]
    golden_bell_ok: true
  - id: q3
    kind: choice
    body: "TCP 연결 종료(4-way 핸드셰이크)에서 마지막 ACK를 전송한 호스트가 소켓을 즉시 닫지 않고 `TIME_WAIT` 상태를 유지하는 주된 목적은?"
    choices:
      - "읽지 못한 HTTP 응답 본문을 마저 내려받기 위해"
      - "상대방의 DNS 캐시 TTL 만료를 기다리기 위해"
      - "마지막 ACK 유실 대응과 지연 패킷 혼선을 막기 위해"
      - "다음 연결의 TCP 3-way 핸드셰이크를 생략하기 위해"
    answer: "마지막 ACK 유실 대응과 지연 패킷 혼선을 막기 위해"
    hints:
      - "내가 마지막 ACK를 보낸 직후 그 패킷이 중간에서 유실되면, 상대방은 어떤 상태에 머물며 무엇을 다시 보낼까요?"
      - "상대방의 재전송 FIN에 다시 ACK를 보내 주고, 이전 연결의 늦은 패킷이 같은 포트 조합의 새 연결로 들어오는 것을 방지해야 합니다."
      - "정답은 마지막 ACK 유실 대응과 지연 패킷 혼선을 막기 위해입니다."
    explanation: "능동 종료(Active Close) 측이 마지막 ACK를 보낸 뒤 곧바로 소켓을 닫아 버리면, 그 ACK가 유실되어 상대방이 FIN을 재전송했을 때 RST가 나가 정상 종료에 실패한다. 또한 2 MSL 동안 `TIME_WAIT`를 유지함으로써 네트워크에 떠돌던 이전 연결의 지연 세그먼트가 동일한 4-튜플(IP·포트)의 새 연결을 오염시키는 일을 막는다."
    concepts: [tcp-handshake]
    golden_bell_ok: false
---

## 개념 소개

인터넷의 네트워크 계층(IP)은 패킷이 순서대로, 손실 없이 도착한다는 보장을 하지 않는 최선형(Best-Effort) 전달 모델이다. TCP(Transmission Control Protocol)는 이 불안정한 IP 위에서 응용 프로그램에게 신뢰성 있는 양방향 바이트 스트림을 제공하는 전송 계층 프로토콜이다. TCP는 데이터를 보내기 전 연결을 수립하고 순서 번호(Sequence Number)와 확인 응답(ACK)으로 유실·재정렬을 복구한다. 더 나아가 수신자가 처리할 수 있는 속도를 넘지 않도록 조절하는 흐름 제어(Flow Control)와, 인터넷 전체의 중간 라우터가 포화되어 붕괴하지 않도록 전송 속도를 스스로 늦추는 혼잡 제어(Congestion Control)까지 함께 수행한다.

## 연결 수립과 종료

TCP 연결은 **SYN → SYN-ACK → ACK** 세 번의 메시지 교환(3-way 핸드셰이크)으로 시작된다. 이 과정에서 양쪽은 서로의 초기 순서 번호(ISN)와 최대 세그먼트 크기(MSS), 윈도우 스케일 같은 옵션을 합의하며, 양방향 송수신이 모두 가능함을 확인한다. 연결을 닫을 때는 전이중(Full-Duplex) 특성상 한쪽이 보낼 데이터를 마쳐도 상대방은 아직 보낼 데이터가 남아 있을 수 있으므로 각 방향을 독립적으로 닫는 **FIN → ACK → FIN → ACK** 4-way 핸드셰이크를 거친다. 이때 먼저 종료를 요청해 마지막 ACK를 보낸 쪽은 2 MSL(Maximum Segment Lifetime) 동안 `TIME_WAIT` 상태에 머문다. 이 대기 시간은 마지막 ACK가 유실되어 상대방이 FIN을 재전송할 때 다시 ACK로 응답하고, 이전 연결의 지연 패킷이 같은 포트를 재사용한 새 연결에 섞이지 않게 보호하는 안전장치다.

## 흐름 제어와 혼잡 제어

송신자가 확인 응답을 기다리지 않고 연속해서 보낼 수 있는 바이트 수(송신 윈도우)는 두 가지 서로 다른 제약의 최솟값인 `min(cwnd, rwnd)`로 결정된다. 첫째, 흐름 제어의 `rwnd`(Receive Window)는 수신자가 TCP 헤더에 직접 실어 보내는 남은 수신 버퍼 공간으로, 수신자 애플리케이션이 읽는 속도보다 송신자가 지나치게 빨리 보내는 것을 막는다. 둘째, 혼잡 제어의 `cwnd`(Congestion Window)는 중간 라우터 큐의 포화를 막기 위해 송신자가 자체 유지하는 창이다. 연결 초기에는 작은 `cwnd`에서 시작해 매 RTT마다 2배씩 키우는 느린 시작(Slow Start)으로 가용 대역폭을 빠르게 탐색하고, 임계치(`ssthresh`)에 닿으면 매 RTT마다 1 MSS씩 늘리는 혼잡 회피(Congestion Avoidance)로 전환한다. 패킷 손실이 3 중복 ACK로 감지되면 TCP Reno 계열은 `cwnd`를 절반으로 줄여 빠르게 회복하고, 타임아웃(RTO)이 나면 심각한 정체로 보고 `cwnd`를 1 MSS로 되돌린다. 이 증감 규칙은 고전 TCP Reno 기준이며, 오늘날 리눅스의 기본 혼잡 제어 알고리즘은 CUBIC이고 구글처럼 BBR을 쓰는 곳도 있다.

## 자주 하는 오해

- **"흐름 제어와 혼잡 제어는 같은 기능의 다른 이름이다"** → 흐름 제어(`rwnd`)는 송신자와 수신자 두 끝단 사이의 속도 차이를 맞추기 위한 것이고, 혼잡 제어(`cwnd`)는 그 사이에 놓인 수많은 공유 라우터의 큐 넘침을 막기 위한 것이다. 수신자 버퍼가 아무리 커도 네트워크가 막히면 `cwnd`가 전송 속도를 제한한다.
- **"느린 시작(Slow Start)은 cwnd를 아주 천천히 선형 증가시킨다"** → 느린 시작은 처음 출발값이 작을 뿐 매 RTT마다 2배씩 지수적으로 빠르게 커진다. RTT당 1 MSS씩 선형 증가하는 단계는 `ssthresh` 이후의 혼잡 회피 단계다.
- **"TIME_WAIT 상태 소켓은 메모리 누수나 버그다"** → `TIME_WAIT`는 마지막 ACK 유실 복구와 지연 패킷 격리를 위해 TCP 표준(RFC 9293)이 의도적으로 요구하는 정상 상태다. 다만 초당 수만 건의 짧은 연결을 여는 서버에서는 포트 고갈을 막기 위해 Keep-Alive 연결 재사용을 먼저 적용해야 한다.
