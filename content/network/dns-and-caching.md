---
slug: dns-and-caching
building: network
title: DNS 질의와 캐싱
type: panel
flagship: false
difficulty: 1
concepts: [dns-resolution, dns-hierarchy, dns-ttl-cache]
status: published
sort_order: 4
config:
  steps:
    - title: "1단계: 로컬 캐시부터 확인하기"
      body: "브라우저가 `www.example.com`의 IP 주소를 찾을 때 곧장 인터넷으로 질의를 보내지 않는다. 먼저 **브라우저 캐시와 OS 리졸버(hosts 파일·OS DNS 캐시, 확인 순서는 OS마다 다름)**를 확인하고, 여기에 유효한 기록이 없을 때만 설정된 **재귀 리졸버(ISP DNS 또는 8.8.8.8 등)**에 질의를 보낸다."
    - title: "2단계: 재귀 질의와 반복 질의의 분업"
      body: "내 PC는 재귀 리졸버에게 최종 IP를 구해 달라고 **재귀 질의(Recursive Query)** 한 번만 보낸다. 리졸버의 캐시에도 답이 없으면, 리졸버가 **루트(.) → TLD(.com) → 권한 있는 네임서버(example.com)**를 차례로 찾아가 다음 서버 주소를 소개받으며 끝까지 추적하는 **반복 질의(Iterative Query)**를 대신 수행한다."
    - title: "3단계: 주요 DNS 레코드 타입"
      body: "DNS 응답에는 용도에 맞는 레코드가 담긴다. **A** 레코드는 도메인을 IPv4 주소로, **AAAA** 레코드는 IPv6 주소로 연결한다. **CNAME**은 한 도메인을 다른 도메인 이름(별칭)으로 가리키고, **NS**는 해당 도메인의 권한 있는 네임서버를, **MX**는 이메일을 받을 메일 서버를 지정한다."
    - title: "4단계: TTL과 캐시 전파 지연"
      body: "모든 DNS 응답에는 **TTL(Time To Live, 초 단위)**이 함께 내려온다. 리졸버와 OS는 TTL이 남아 있는 동안 권한 서버에 다시 묻지 않고 캐시된 IP를 돌려준다. 그래서 서버 IP를 바꿨더라도 기존 TTL이 만료되기 전까지는 일부 사용자가 예전 IP로 접속하는 전파 지연이 생긴다."
    - title: "5단계: UDP 53번과 TCP 폴백"
      body: "DNS 질의·응답은 대부분 크기가 작고 1회 왕복으로 끝나므로 연결 설정 오버헤드가 없는 **UDP 53번 포트**를 기본으로 사용한다. 다만 응답 크기가 UDP 제한을 넘거나(예: DNSSEC 서명 포함 시 TC 비트 설정), 네임서버 간 영역 전송(AXFR)을 할 때는 신뢰성 있는 **TCP 53번 포트**로 전환한다."
sources:
  - { title: "Domain Name System - Wikipedia", url: "https://en.wikipedia.org/wiki/Domain_Name_System", license: "CC BY-SA 4.0" }
misconceptions:
  - id: dns-always-queries-root
    text: "웹 사이트에 접속할 때마다 내 컴퓨터가 직접 루트(.) 네임서버부터 권한 서버까지 매번 조회한다"
    config:
      steps:
        - title: "다단계 캐싱과 리졸버 위임"
          body: "브라우저·OS 캐시에 IP가 남아 있으면 외부 DNS 질의 자체가 발생하지 않는다. 캐시가 비어 있어도 내 PC는 보통 재귀 리졸버 한 곳에만 질의하며, 리졸버가 이미 TLD 서버 주소와 인기 도메인 결과를 캐시해 둔 경우가 대부분이다."
        - title: "루트 서버 부하가 감당 가능한 이유"
          body: "전 세계 모든 접속이 루트 서버를 매번 거쳤다면 인터넷은 즉시 마비되었을 것이다. 계층별 TTL 캐싱과 애니캐스트(Anycast) 분산 덕분에 루트 서버는 실제 캐시 미스 질의만 처리한다."
  - id: dns-uses-only-udp
    text: "DNS는 빠른 응답을 위해 어떤 상황에서도 오직 UDP 프로토콜만 사용한다"
    config:
      steps:
        - title: "일반 질의는 UDP가 기본"
          body: "평소 A·AAAA 레코드 조회처럼 크기가 작은 1회성 질의는 TCP 3-way 핸드셰이크 비용을 아끼기 위해 UDP 53번 포트를 사용한다."
        - title: "TCP 53번이 필요한 상황"
          body: "응답이 너무 커서 잘림 플래그(TC=1)가 켜지거나(전통적 512바이트 또는 EDNS0 크기 초과), 마스터·슬레이브 네임서버 간 영역 전송(AXFR/IXFR)을 수행할 때는 TCP 53번으로 재질의한다. 최근에는 암호화를 위한 DoT(TCP/TLS)·DoH(HTTPS)도 널리 쓰인다."
quizzes:
  - id: q1
    kind: choice
    body: "도메인 이름에 대응하는 IPv4 주소가 아니라, 다른 도메인 이름(별칭)으로 연결해 주는 DNS 레코드 타입은?"
    choices: ["A", "AAAA", "MX", "CNAME"]
    answer: "CNAME"
    hints:
      - "`www.example.com`을 `example.cdn.net` 같은 다른 도메인 이름으로 가리키고 싶을 때 어떤 레코드를 쓸까요?"
      - "A는 IPv4, AAAA는 IPv6, MX는 메일 서버를 뜻합니다. 정규 이름(Canonical Name)을 가리키는 별칭 레코드를 고르세요."
      - "정답은 CNAME입니다. CNAME 레코드는 한 도메인 이름을 다른 도메인 이름으로 매핑하며, 리졸버는 최종 A/AAAA 레코드를 얻을 때까지 대상을 따라가 조회합니다."
    explanation: "DNS에서 A는 IPv4 주소, AAAA는 IPv6 주소, MX는 메일 교환 서버를 지정한다. CNAME(Canonical Name)은 하나의 도메인 이름을 다른 도메인 이름의 별칭으로 지정하는 레코드로, CDN이나 로드밸런서 도메인 연결에 널리 쓰인다."
    concepts: [dns-ttl-cache]
    golden_bell_ok: true
  - id: q2
    kind: ox
    body: "DNS는 일반 질의에 UDP 53번 포트를 기본으로 사용하지만, 응답이 커서 잘림(TC) 비트가 설정되거나 영역 전송(AXFR)을 할 때는 TCP 53번 포트를 사용한다."
    answer: true
    hints:
      - "일반적인 짧은 DNS 질의는 UDP 53번을 쓰지만, 응답 크기가 UDP 한도를 넘거나 네임서버 간 전체 존(Zone) 데이터를 복사할 때는 어떤 전송 프로토콜을 쓸까요?"
      - "응답에 잘림(TC) 비트가 켜지면 클라이언트는 TCP 53번으로 다시 요청하며, 영역 전송(AXFR)도 신뢰성이 필요한 TCP를 사용합니다."
      - "정답은 참(O)입니다. DNS는 일반 질의에 UDP를 기본으로 쓰되, 큰 응답(TC 플래그)이나 영역 전송(AXFR) 등에서는 TCP 53번 포트를 사용합니다."
    explanation: "DNS는 1회성 소형 질의의 지연을 줄이기 위해 UDP 53번 포트를 기본으로 사용한다. 그러나 응답이 최대 UDP 페이로드를 초과해 TC(Truncated) 비트가 설정되거나 네임서버 간 영역 전송(AXFR)을 할 때는 TCP 53번으로 전환해 신뢰성 있게 전송한다."
    misconception: dns-uses-only-udp
    concepts: [dns-resolution]
    golden_bell_ok: true
  - id: q3
    kind: choice
    body: "권한 있는 네임서버에서 도메인의 A 레코드 IP를 새 서버로 변경했을 때, 변경 직후 일부 사용자가 여전히 기존 IP로 접속하게 되는 주된 원인은?"
    choices:
      - "TCP 핸드셰이크가 기존 IP 연결을 영구히 고정하기 때문"
      - "리졸버와 OS가 이전 TTL 동안 구 IP를 캐시하기 때문"
      - "브라우저가 인증서에 적힌 기존 IP로만 접속을 허용하기 때문"
      - "루트 네임서버가 하루 한 번만 레코드 변경을 반영하기 때문"
    answer: "리졸버와 OS가 이전 TTL 동안 구 IP를 캐시하기 때문"
    hints:
      - "권한 서버의 기록이 바뀌었다는 사실을, 이미 예전 답을 받아 둔 리졸버와 OS는 언제 알게 될까요?"
      - "권한 서버가 기록을 바꿔도, 이미 캐시된 리졸버는 TTL이 0이 될 때까지 새 값을 다시 가져가지 않습니다."
      - "정답은 리졸버와 OS가 이전 TTL 동안 구 IP를 캐시하기 때문입니다."
    explanation: "DNS는 조회 지연과 권한 서버 부하를 줄이기 위해 응답마다 TTL(초 단위 유효 시간)을 부여하고, 리졸버와 OS는 TTL이 끝날 때까지 권한 서버에 다시 묻지 않고 캐시된 구 IP를 돌려준다. 따라서 서버 이전 전에는 미리 TTL을 짧게(예: 60초) 낮춰 둔 뒤 IP를 교체해야 구 IP로 유입되는 트래픽을 빠르게 줄일 수 있다."
    misconception: dns-always-queries-root
    concepts: [dns-ttl-cache]
    golden_bell_ok: false
---

## 개념 소개

사람은 `campus.example`처럼 의미 있는 도메인 이름을 기억하기 쉽지만, 인터넷의 라우터는 32비트 IPv4나 128비트 IPv6 숫자 주소로만 패킷을 전달한다. DNS(Domain Name System)는 도메인 이름을 IP 주소로 변환해 주는 전 세계 규모의 분산 계층 데이터베이스다. 전 세계 수억 개의 도메인 정보를 단일 중앙 서버에 몰아넣으면 장애와 트래픽 병목을 피할 수 없으므로, DNS는 점(`.`)으로 구분되는 트리 형태로 관리 권한을 위임한다. 최상위 루트(`.`) 아래에 `.com`·`.org`·`.kr` 같은 최상위 도메인(TLD)이 있고, 그 아래에 각 기관이 직접 레코드를 관리하는 권한 있는 네임서버(Authoritative Name Server)가 놓이는 구조다.

## 계층 구조와 질의 흐름

사용자가 브라우저에 도메인을 입력하면 먼저 로컬의 브라우저 캐시와 OS 리졸버(hosts 파일·OS DNS 캐시, 확인 순서는 OS마다 다름)를 확인한다. 로컬에서 찾지 못하면 클라이언트(스텁 리졸버)는 ISP나 공용 DNS(예: 1.1.1.1, 8.8.8.8)가 운영하는 재귀 리졸버(Recursive Resolver)에게 최종 답을 구해 달라는 재귀 질의를 보낸다. 재귀 리졸버 역시 자기 캐시에 답이 없을 때만 계층 트리를 따라 반복 질의(Iterative Query)를 수행한다. 먼저 루트 네임서버에 물어 `.com` TLD 서버 주소를 받고, `.com` TLD 서버에 물어 `example.com`의 권한 있는 네임서버 주소를 얻은 뒤, 마지막으로 권한 서버에서 최종 IP 주소를 받아 클라이언트에 돌려준다. 이 과정에서 리졸버는 얻은 중간 서버 주소와 최종 레코드를 캐시에 저장해 다음 사용자의 조회 시간을 크게 단축한다.

## 레코드 종류와 TTL 캐싱

DNS는 단순한 IPv4 주소 조회를 넘어 다양한 자원 레코드(Resource Record)를 제공한다. `A` 레코드는 도메인을 IPv4 주소에, `AAAA` 레코드는 IPv6 주소에 매핑하며, `CNAME`은 한 도메인을 다른 정규 도메인 이름의 별칭으로 연결한다. 또한 `NS`는 하위 도메인의 권한 네임서버를, `MX`는 메일 수신 서버를, `TXT`는 도메인 소유권 검증이나 메일 보안 정책(SPF·DKIM) 같은 텍스트 정보를 담는다. 모든 레코드에는 캐시 유효 기간을 초 단위로 뜻하는 TTL(Time To Live)이 붙는다. TTL을 길게 설정하면 DNS 조회 지연과 권한 서버 부하가 줄어드는 대신, 서버 IP를 교체할 때 새 주소가 전 세계 리졸버에 반영되기까지 시간이 오래 걸리는 트레이드오프가 존재한다.

## 전송 프로토콜(UDP와 TCP)

DNS는 짧은 질의와 응답 한 번으로 끝나는 경우가 대부분이므로, TCP 3-way 핸드셰이크에 드는 왕복 지연을 없애기 위해 UDP 53번 포트를 기본 전송 프로토콜로 사용한다. 그러나 DNSSEC 서명이 포함되거나 레코드가 많아 응답 크기가 UDP 허용 한도를 넘으면 서버는 응답 헤더에 잘림(TC, Truncated) 비트를 켜서 돌려보내고, 클라이언트는 즉시 TCP 53번 포트로 재질의해 전체 응답을 받는다. 또한 주(Primary) 네임서버와 보조(Secondary) 네임서버 사이에 존 파일 전체를 복제하는 영역 전송(AXFR/IXFR)도 데이터 무결성이 필수이므로 TCP를 사용한다. 최근에는 평문 DNS 질의의 도청을 막기 위해 TLS나 HTTPS로 암호화하는 DoT·DoH 방식도 널리 보급되고 있다.

## 자주 하는 오해

- **"웹 페이지에 들어갈 때마다 내 PC가 루트 서버부터 직접 조회한다"** → 대부분의 도메인 조회는 브라우저·OS·재귀 리졸버 캐시에서 즉시 해결되며, 캐시 미스가 발생하더라도 루트·TLD·권한 서버를 차례로 순회하는 주체는 내 PC가 아니라 재귀 리졸버다.
- **"DNS는 무조건 UDP만 사용한다"** → 일반 조회는 UDP 53번이 기본이지만, 응답이 커서 잘림(TC) 비트가 설정되거나 네임서버 간 영역 전송(AXFR)을 수행할 때는 TCP 53번으로 전환한다. 또한 DoT(TLS)나 DoH(HTTPS) 같은 암호화 DNS 역시 대개 TCP(HTTP/3 기반 DoH는 QUIC/UDP) 위에서 동작한다.
