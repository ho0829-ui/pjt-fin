---
slug: url-journey
building: network
title: URL을 치면 일어나는 일
type: url_journey
flagship: true
difficulty: 2
concepts: [dns-resolution, tcp-handshake, tls-handshake, http-keep-alive]
status: published
sort_order: 1
config:
  url: "https://campus.example/lab"
  dns_cached: false
  https: true
  tls_version: "1.3"
  rtt_ms: 50
  packet_loss: 0
  keep_alive: false
  seed: 1
sources:
  - { title: "Transport Layer Security - Wikipedia", url: "https://en.wikipedia.org/wiki/Transport_Layer_Security", license: "CC BY-SA 4.0" }
  - { title: "HTTP persistent connection - Wikipedia", url: "https://en.wikipedia.org/wiki/HTTP_persistent_connection", license: "CC BY-SA 4.0" }
misconceptions:
  - id: dns-cache-beats-keep-alive
    text: "DNS 캐시만 켜면 Keep-Alive를 켜는 것보다 두 번의 요청 전체 시간이 더 많이 줄어든다"
    config:
      dns_cached: true
      keep_alive: false
  - id: tls-version-no-latency-diff
    text: "TLS 1.2와 TLS 1.3은 암호화 방식만 다를 뿐 연결 지연 시간(RTT) 차이는 없다"
    config:
      tls_version: "1.2"
      keep_alive: false
  - id: packet-loss-linear-delay
    text: "패킷이 한 번 손실되어도 왕복 시간(1 RTT)만큼만 조금 지연될 뿐이다"
    config:
      packet_loss: 0.2
      seed: 1
  - id: keep-alive-redoes-handshake
    text: "HTTP Keep-Alive를 켜도 두 번째 요청에서 TCP·TLS 핸드셰이크를 처음부터 다시 수행한다"
    config:
      keep_alive: true
quizzes:
  - id: q1
    kind: predict
    body: "기본 설정(RTT 50ms, HTTPS TLS 1.3, DNS 캐시 꺼짐, Keep-Alive 꺼짐, 손실 0)에서 HTML과 후속 리소스 2회 요청의 총 소요 시간(total_ms)을 더 많이 줄이는 설정은?"
    choices: ["DNS 캐시 켜기", "Keep-Alive 켜기", "같다"]
    answer: "Keep-Alive 켜기"
    hints:
      - "DNS 조회와 TCP·TLS 핸드셰이크 중 두 번째 요청에서도 반복되는 단계는 어느 쪽일까요?"
      - "DNS 결과는 첫 번째 요청 이후 캐시되므로 DNS 캐시 옵션은 첫 요청의 1 RTT(50ms)만 생략합니다. 반면 Keep-Alive는 두 번째 요청의 TCP(1 RTT)와 TLS 1.3(1 RTT)을 모두 건너뜁니다."
      - "정답은 Keep-Alive 켜기입니다. 기본 350ms에서 DNS 캐시 켜기는 300ms(50ms 절약), Keep-Alive 켜기는 250ms(100ms 절약)로 Keep-Alive가 더 빠릅니다."
    explanation: "기본 설정에서는 1차 요청 4 RTT(DNS+TCP+TLS 1.3+HTTP = 200ms)와 2차 요청 3 RTT(TCP+TLS 1.3+HTTP = 150ms)를 합쳐 350ms가 걸린다. DNS 캐시를 켜면 1차 요청의 DNS 1 RTT(50ms)만 생략되어 300ms가 되지만, Keep-Alive를 켜면 2차 요청에서 기존 TCP·TLS 연결을 재사용해 2 RTT(100ms)를 생략하므로 250ms로 더 짧아진다."
    misconception: dns-cache-beats-keep-alive
    concepts: [dns-resolution, http-keep-alive]
    verify:
      metric: total_ms
      pick: min
      variants:
        "Keep-Alive 켜기": { keep_alive: true }
        "DNS 캐시 켜기": { dns_cached: true }
      tie: "같다"
    golden_bell_ok: false
  - id: q2
    kind: predict
    body: "기본 설정(RTT 50ms, HTTPS 켜짐, Keep-Alive 꺼짐, 손실 0)에서 TLS 1.3과 TLS 1.2 중 2회 요청의 총 소요 시간(total_ms)이 더 짧은 것은?"
    choices: ["TLS 1.3", "TLS 1.2", "같다"]
    answer: "TLS 1.3"
    hints:
      - "TLS 1.2와 TLS 1.3은 암호화 키를 합의하는 핸드셰이크에서 몇 번의 왕복(RTT)이 필요할까요?"
      - "TLS 1.2는 핸드셰이크에 2 RTT가 들지만 TLS 1.3은 키 교환 정보를 ClientHello에 함께 실어 1 RTT로 단축했습니다. Keep-Alive가 꺼져 있으면 두 요청 모두 핸드셰이크를 수행합니다."
      - "정답은 TLS 1.3입니다. RTT 50ms 기준 TLS 1.3은 총 350ms(요청당 TLS 50ms), TLS 1.2는 총 450ms(요청당 TLS 100ms)로 100ms 차이가 납니다."
    explanation: "TLS 1.3 핸드셰이크는 1 RTT(50ms), TLS 1.2 핸드셰이크는 2 RTT(100ms)가 필요하다. Keep-Alive가 꺼진 상태에서는 1차·2차 요청이 모두 새 TLS 연결을 맺으므로 TLS 1.3은 200ms+150ms = 350ms, TLS 1.2는 250ms+200ms = 450ms가 걸린다."
    misconception: tls-version-no-latency-diff
    concepts: [tls-handshake]
    verify:
      metric: total_ms
      pick: min
      variants:
        "TLS 1.3": { tls_version: "1.3" }
        "TLS 1.2": { tls_version: "1.2" }
      tie: "같다"
    golden_bell_ok: false
  - id: q3
    kind: ox
    body: "HTTP Keep-Alive가 활성화되어 있으면 같은 서버로 보내는 두 번째 요청에서도 TCP 3-way 핸드셰이크를 처음부터 다시 수행한다."
    answer: false
    hints:
      - "Keep-Alive는 직역하면 '연결을 살려 둔다'는 뜻입니다. 무엇을 유지하는 기능일까요?"
      - "TCP 연결과 그 위의 TLS 세션을 닫지 않고 유지하면 다음 HTTP 요청을 바로 실어 보낼 수 있습니다."
      - "정답은 거짓(X)입니다. Keep-Alive는 이미 수립된 TCP(및 HTTPS라면 TLS) 연결을 재사용하므로 두 번째 요청은 핸드셰이크 없이 HTTP 요청·응답 1 RTT만으로 완료됩니다."
    explanation: "HTTP/1.1부터 기본 동작이 된 지속 연결(Keep-Alive)은 첫 요청에서 맺은 TCP 소켓과 TLS 세션을 즉시 닫지 않고 유지한다. 따라서 같은 호스트로 보내는 후속 요청은 TCP·TLS 핸드셰이크를 생략하고 곧바로 HTTP 요청을 전송해 지연을 크게 줄인다."
    misconception: keep-alive-redoes-handshake
    concepts: [tcp-handshake, http-keep-alive]
    golden_bell_ok: true
---

## 개념 소개

브라우저 주소창에 URL을 입력하고 엔터를 누르면 화면에 페이지가 뜨기까지 여러 네트워크 계층의 약속이 차례로 실행된다. 먼저 브라우저는 사람이 읽는 도메인 이름을 실제 서버의 IP 주소로 바꾸는 DNS(Domain Name System) 조회를 수행한다. IP를 얻으면 신뢰성 있는 바이트 스트림을 보장하기 위해 TCP 3-way 핸드셰이크로 연결을 수립하고, HTTPS 주소라면 그 위에서 TLS 핸드셰이크를 거쳐 암호화 키를 합의하고 서버 인증서를 검증한다. 이 모든 준비가 끝난 뒤에야 비로소 HTTP GET 요청을 보내 HTML 문서와 후속 리소스를 내려받는다. 각 단계는 클라이언트와 서버 사이를 최소 한 번 이상 왕복(RTT)해야 하므로, 연결 설정 비용을 줄이는 것이 웹 체감 속도의 핵심이다.

## 실험 방법

이 시뮬레이터는 하나의 웹 페이지를 열 때 발생하는 두 번의 요청(1차 HTML 요청과 2차 후속 리소스 요청)을 단계별 타임라인으로 보여 준다. 기본 설정은 왕복 지연(`rtt_ms`) 50ms, HTTPS 켜짐, TLS 1.3, DNS 캐시 꺼짐, Keep-Alive 꺼짐, 패킷 손실률 0이다. 먼저 기본 상태에서 1차 요청과 2차 요청이 각각 어떤 단계를 거치고 총 몇 ms가 걸리는지 확인한다. 다음으로 `dns_cached`만 true로 바꾼 결과와 `keep_alive`만 true로 바꾼 결과를 비교해 어느 쪽이 지연 시간을 더 많이 줄이는지 기록한다. 이어서 `tls_version`을 `"1.3"`에서 `"1.2"`로 바꾸어 TLS 단계 막대 길이가 두 배로 늘어나는 모습을 관찰하고, 마지막으로 `packet_loss`를 `0.2`로 올려 재전송 타임아웃이 전체 시간에 미치는 영향을 실험한다.

## 관찰 포인트

타임라인에서 가장 먼저 확인할 부분은 1차 요청과 2차 요청의 단계 구성 차이다. 1차 요청은 `DNS → TCP → TLS → HTTP` 네 단계를 모두 거치지만, DNS 응답은 한 번 받으면 로컬에 캐시되므로 2차 요청에는 DNS 막대가 나타나지 않는다. 그럼에도 `keep_alive`가 꺼져 있으면 2차 요청이 `TCP → TLS → HTTP` 3 RTT(150ms)를 다시 거친다. 반대로 `keep_alive`를 켜면 2차 요청이 `HTTP` 단일 단계(50ms)로 줄어드는 것을 한눈에 볼 수 있다. 또한 `packet_loss`를 높이면 패킷이 유실될 때마다 단순 1 RTT가 아니라 재전송 타임아웃(RTO = 2×RTT = 100ms)을 기다린 뒤 다시 보내므로, 손실률이 높을수록 전체 지연 시간이 계단식으로 크게 늘어난다.

## 결과 해석

RTT 50ms·손실 0 기준에서 기본 설정의 총 소요 시간은 1차 요청 200ms(4 RTT)와 2차 요청 150ms(3 RTT)를 합한 350ms다. 여기서 `dns_cached`만 켜면 첫 요청의 DNS 1 RTT만 생략되어 300ms(50ms 단축)가 된다. 반면 `keep_alive`를 켜면 두 번째 요청에서 TCP 1 RTT와 TLS 1.3의 1 RTT를 모두 아껴 250ms(100ms 단축)로 줄어든다. 재미있는 점은 `https: false, keep_alive: false`인 일반 HTTP 요청의 총 시간(150ms+100ms = 250ms)이 `https: true, tls_version: "1.3", keep_alive: true`의 총 시간(200ms+50ms = 250ms)과 정확히 같다는 사실이다. TLS 1.2는 핸드셰이크가 2 RTT(100ms)여서 Keep-Alive가 꺼져 있으면 총 450ms, 켜져 있어도 300ms가 걸린다. 결국 현대 웹이 HTTPS를 쓰면서도 빠른 응답을 유지하는 비결은 TLS 1.3의 1-RTT 핸드셰이크와 지속 연결 재사용의 결합에 있다.

## 자주 하는 오해

- **"DNS 캐시만 켜면 Keep-Alive보다 전체 시간이 더 많이 줄어든다"** → 이 시뮬레이터에서는 DNS 조회가 같은 도메인에 대해 첫 요청에서 1 RTT(50ms)만 발생한다. 반면 Keep-Alive는 두 번째 요청의 TCP(1 RTT)와 TLS(TLS 1.3은 1 RTT, TLS 1.2는 2 RTT)를 통째로 생략하므로, 기본 설정에서 350ms → 250ms로 DNS 캐시(300ms)보다 절감 폭이 크다.
- **"TLS 1.2와 TLS 1.3은 지연 시간 차이가 없다"** → TLS 1.2는 암호 스위트 협상과 키 교환에 2 RTT가 필요하지만, TLS 1.3은 첫 메시지(`ClientHello`)에 키 공유 값을 함께 보내 1 RTT로 줄였다. RTT 50ms 환경에서 두 번 새 연결을 맺으면 450ms 대 350ms로 100ms 차이가 난다.
- **"패킷 손실 1회는 1 RTT만 추가한다"** → 송신 측은 패킷이 사라졌는지 즉시 알 수 없어 재전송 타이머(이 시뮬레이터에서는 RTO = 2×RTT = 100ms)가 만료될 때까지 기다린다. 패킷이 손실될 때마다 RTO만큼 지연이 더해지므로, 손실률이 높을수록 전체 소요 시간이 계단식으로 크게 늘어난다.
