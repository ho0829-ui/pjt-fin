---
slug: http-and-https
building: network
title: HTTP와 HTTPS의 동작 원리
type: panel
flagship: false
difficulty: 2
concepts: [http-semantics, http-keep-alive, tls-handshake, digital-certificate]
status: published
sort_order: 5
config:
  steps:
    - title: "1단계: 무상태(Stateless) 프로토콜과 HTTP 메시지"
      body: "**HTTP**는 요청(Request)과 응답(Response)으로 이루어진 응용 계층 프로토콜이며, 기본적으로 서버가 이전 요청의 맥락을 기억하지 않는 **무상태(Stateless)**다. 이 덕분에 어떤 서버 인스턴스로 요청이 가도 동일하게 처리할 수 있어 수평 확장에 유리하며, 로그인 상태 유지가 필요할 때는 쿠키나 JWT 같은 토큰을 매 요청 헤더에 실어 보낸다."
    - title: "2단계: HTTP 메서드와 멱등성(Idempotency)"
      body: "`GET`은 조회, `POST`는 새 리소스 생성, `PUT`은 전체 교체, `PATCH`는 부분 수정, `DELETE`는 삭제를 표현한다. 같은 요청을 여러 번 반복해도 서버의 최종 상태가 한 번 실행했을 때와 같으면 **멱등(Idempotent)**하다. `GET`, `PUT`, `DELETE`는 멱등하지만, 매번 새 주문을 만들어 내는 `POST`는 멱등하지 않다."
    - title: "3단계: 상태 코드와 401 vs 403"
      body: "상태 코드는 `2xx(성공)`, `3xx(리다이렉션)`, `4xx(클라이언트 오류)`, `5xx(서버 오류)`로 나뉜다. 실무에서 자주 혼동하는 **401 Unauthorized**는 '아직 누구인지 인증되지 않음(로그인 필요)'을 뜻하고, **403 Forbidden**은 '신원은 확인됐지만 해당 자원에 접근할 권한이 없음'을 뜻한다."
    - title: "4단계: HTTPS의 하이브리드 암호화"
      body: "**HTTPS**는 HTTP와 TCP 사이에 **TLS** 계층을 끼워 기밀성·무결성·서버 인증을 보장한다. 이때 모든 데이터를 느린 공개키(비대칭키)로 암호화하지 않는다. **TLS 핸드셰이크** 단계에서만 공개키 암호·디피-헬만 키 교환으로 안전하게 **세션 대칭키**를 합의하고, 이후 실제 HTTP 요청·응답 본문은 빠른 **대칭키 암호화(AES-GCM 등)**로 전송한다."
    - title: "5단계: 인증서(CA) 검증과 HTTP 진화"
      body: "클라이언트가 접속한 서버가 진짜인지 확인하기 위해 서버는 신뢰된 **인증 기관(CA)**이 전자서명한 **디지털 인증서**를 제시한다. 브라우저는 OS·브라우저에 내장된 루트 CA 공개키로 서명 체인과 도메인 일치·만료일을 검증한다. 또한 HTTP 자체도 하나의 TCP 연결을 여러 요청에 순차적으로 재사용하는 **HTTP/1.1 지속 연결(Keep-Alive)**에서 멀티플렉싱을 도입한 **HTTP/2**, QUIC(UDP) 위에서 Head-of-Line 블로킹을 해소한 **HTTP/3**으로 발전했다."
sources:
  - { title: "HTTP - Wikipedia", url: "https://en.wikipedia.org/wiki/HTTP", license: "CC BY-SA 4.0" }
  - { title: "HTTPS - Wikipedia", url: "https://en.wikipedia.org/wiki/HTTPS", license: "CC BY-SA 4.0" }
misconceptions:
  - id: https-uses-only-asymmetric-encryption
    text: "HTTPS는 핸드셰이크 이후의 모든 HTTP 본문 데이터도 공개키(비대칭키) 암호화로만 주고받는다"
    config:
      steps:
        - title: "비대칭키 암호화의 연산 비용"
          body: "RSA나 타원곡선 같은 비대칭키 암호는 키를 안전하게 교환하고 서명을 검증하는 데 필수적이지만, 대용량 웹 페이지와 영상을 실시간으로 암호화하기에는 계산 비용이 매우 크다."
        - title: "하이브리드 방식: 핸드셰이크는 비대칭, 본문은 대칭"
          body: "따라서 HTTPS(TLS)는 핸드셰이크 과정에서 서버 인증과 **대칭 세션키** 합의에만 공개키·키 교환 알고리즘을 쓰고, 실제 HTTP 데이터 전송에는 고속 **대칭키 암호(예: AES-GCM, ChaCha20-Poly1305)**를 사용한다."
  - id: status-401-and-403-interchangeable
    text: "HTTP 401과 403은 모두 권한 오류이므로 아무거나 구분 없이 써도 된다"
    config:
      steps:
        - title: "401(인증 실패) vs 403(인가 실패)"
          body: "**401**은 토큰이 없거나 만료되어 클라이언트가 누구인지 확인(Authentication)할 수 없을 때 반환하며, 클라이언트는 로그인 화면 이동이나 토큰 재발급을 시도할 수 있다."
        - title: "403은 재로그인으로 해결되지 않는다"
          body: "**403**은 로그인된 사용자임은 확인했지만 해당 리소스에 대한 권한(Authorization)이 없을 때 반환한다. 두 코드를 정확히 나눠야 클라이언트와 API 소비자가 올바르게 대응할 수 있다."
quizzes:
  - id: q1
    kind: ox
    body: "HTTPS 통신에서는 TLS 핸드셰이크가 끝난 뒤 실제 HTTP 요청과 응답 본문을 주고받을 때도 공개키(비대칭키) 암호화만 사용한다."
    answer: false
    hints:
      - "비대칭키 암호화와 대칭키 암호화 중 대용량 데이터를 훨씬 빠르게 암호화할 수 있는 쪽은 무엇인가요?"
      - "TLS는 두 방식의 장점을 섞은 하이브리드 암호화를 사용합니다. 핸드셰이크에서 무엇을 합의한 뒤 본문을 전송할까요?"
      - "정답은 거짓(X)입니다. TLS는 핸드셰이크 단계에서 인증과 세션키 합의에 공개키·키 교환 알고리즘을 쓰고, 실제 HTTP 데이터 전송에는 속도가 빠른 대칭키 암호화를 사용합니다."
    explanation: "HTTPS(TLS)는 하이브리드 암호 방식을 채택한다. 초기 핸드셰이크에서 인증서(공개키 기반 서명)로 서버를 인증하고 대칭 세션키를 안전하게 합의한 뒤, 본문 HTTP 트래픽은 AES-GCM 같은 대칭키 암호로 암복호화해 보안성과 성능을 모두 확보한다."
    misconception: https-uses-only-asymmetric-encryption
    concepts: [tls-handshake, digital-certificate]
    golden_bell_ok: true
  - id: q2
    kind: choice
    body: "사용자가 유효한 액세스 토큰으로 로그인(인증)은 완료했지만, 관리자 전용 API에 접근할 권한(인가)이 없을 때 서버가 반환해야 하는 가장 적절한 HTTP 상태 코드는?"
    choices: ["401 Unauthorized", "404 Not Found", "403 Forbidden", "405 Method Not Allowed"]
    answer: "403 Forbidden"
    hints:
      - "인증(Authentication, 누구인가)이 실패한 상황인가요, 아니면 인가(Authorization, 할 수 있는가)가 거부된 상황인가요?"
      - "401은 인증 정보 누락·만료, 403은 신원은 확인됐지만 접근 권한이 거절됨을 의미합니다."
      - "정답은 403 Forbidden입니다. 이미 로그인된 사용자가 권한 없는 리소스에 접근했으므로 인가 거부(403)가 올바릅니다."
    explanation: "HTTP 표준에서 401은 유효한 인증 자격 증명이 없음을(인증 실패), 403은 서버가 요청자를 식별했으나 권한이 없어 요청을 거부함을(인가 실패) 뜻한다."
    misconception: status-401-and-403-interchangeable
    concepts: [http-semantics]
    golden_bell_ok: false
  - id: q3
    kind: choice
    body: "HTTP 표준 메서드 중 동일한 요청을 여러 번 반복 실행해도 서버 리소스의 최종 상태가 한 번 실행했을 때와 같다는 '멱등성(Idempotency)'이 일반적으로 보장되지 않는 메서드는?"
    choices: ["GET", "PUT", "DELETE", "POST"]
    answer: "POST"
    hints:
      - "네트워크가 잠깐 끊겨 같은 요청을 한 번 더 보냈을 때, 결제가 두 번 생기거나 새 게시글이 두 개 만들어질 수 있는 메서드는 무엇인가요?"
      - "조회(GET), 전체 덮어쓰기(PUT), 삭제(DELETE)는 여러 번 호출해도 서버 상태가 동일하지만, 새 리소스를 매번 추가하는 메서드는 그렇지 않습니다."
      - "정답은 POST입니다. POST는 호출할 때마다 새 리소스를 생성하는 용도로 쓰이므로 기본적으로 멱등성이 보장되지 않습니다."
    explanation: "GET은 서버 상태를 바꾸지 않는 안전한 멱등 메서드이며, PUT(동일 데이터로 전체 교체)과 DELETE(특정 리소스 삭제)도 반복 호출 시 최종 서버 상태가 동일하다. 반면 POST는 요청마다 새로운 리소스를 생성할 수 있어 멱등하지 않으므로 중복 전송 시 별도 멱등 키 설계가 필요하다."
    concepts: [http-semantics]
    golden_bell_ok: false
---

## 개념 소개

HTTP(Hypertext Transfer Protocol)는 웹 브라우저와 서버가 문서를 비롯한 각종 자원을 주고받는 응용 계층의 핵심 프로토콜이다. 클라이언트가 요청(Request)을 보내면 서버가 상태 코드와 헤더·본문으로 응답(Response)하는 단순한 구조를 따르며, 서버가 직전 요청의 상태를 보관하지 않는 무상태(Stateless) 원칙을 기반으로 한다. 무상태성 덕분에 트래픽이 늘어도 서버를 여러 대로 늘려 어느 서버가 요청을 받아도 동일하게 처리할 수 있다. 다만 평문 HTTP는 중간 네트워크 장비나 공용 Wi-Fi에서 패킷 내용을 그대로 엿보거나 위변조할 수 있기 때문에, 현대 웹에서는 HTTP 아래에 TLS 암호화 계층을 결합한 HTTPS가 사실상 표준이 되었다.

## HTTP 메서드와 상태 코드

RESTful 웹 API는 HTTP 메서드와 상태 코드의 표준 의미를 충실히 지켜 예측 가능한 인터페이스를 만든다. 메서드는 조회(`GET`), 생성(`POST`), 전체 교체(`PUT`), 부분 수정(`PATCH`), 삭제(`DELETE`)로 구분된다. 여기서 중요한 성질이 멱등성(Idempotency)으로, 같은 요청을 여러 번 보내도 서버의 최종 상태가 한 번 보낸 것과 같다면 멱등하다고 한다. `GET`·`PUT`·`DELETE`는 멱등하지만, 매번 새 레코드를 생성하는 `POST`는 멱등하지 않아 네트워크 재시도 시 중복 생성을 주의해야 한다. 응답 상태 코드는 2xx(성공), 3xx(리다이렉션), 4xx(클라이언트 오류), 5xx(서버 오류)로 나뉘며, 특히 인증이 필요한 `401`과 인증은 됐으나 권한이 없는 `403`을 명확히 구분해야 한다.

## HTTPS와 TLS 하이브리드 암호화

HTTPS는 기밀성(도청 방지), 무결성(변조 감지), 인증(진짜 서버 확인) 세 가지 보안 목표를 TLS 프로토콜로 달성한다. 먼저 서버는 공인 인증 기관(CA)이 전자서명한 디지털 인증서를 클라이언트에게 전달한다. 브라우저는 OS나 브라우저 저장소에 미리 신뢰 등록된 루트 CA의 공개키로 인증서 서명과 도메인 이름, 유효 기간을 검증해 사칭 서버(중간자 공격)를 차단한다. 이어서 양측은 디피-헬만(ECDHE) 같은 키 교환 알고리즘으로 공유 비밀에서 **대칭 세션키**를 안전하게 유도한다. 핸드셰이크가 끝나면 실제 HTTP 헤더와 본문은 연산이 훨씬 빠른 대칭키 암호(AES-GCM 등)로 암호화되어 전송되며, 메시지 인증 태그를 통해 중간 변조 여부도 즉시 검증한다.

## HTTP 버전의 진화

HTTP는 웹 페이지가 복잡해지면서 연결 효율과 지연 시간을 개선하는 방향으로 진화해 왔다. HTTP/1.0은 기본적으로 요청마다 새 TCP 연결을 맺고 끊었으나, HTTP/1.1은 하나의 TCP 연결을 여러 요청에 순차적으로 재사용하는 지속 연결(Keep-Alive)을 기본 동작으로 도입했다. 다만 HTTP/1.1은 한 연결에서 앞선 응답이 도착해야 다음 응답을 받을 수 있는 응용 계층 HOL(Head-of-Line) 블로킹이 남았다. HTTP/2는 이진 프레이밍과 헤더 압축(HPACK)을 바탕으로 단일 TCP 연결 안에서 여러 스트림을 병렬로 섞어 보내는 멀티플렉싱을 구현했다. 이어 HTTP/3은 전송 계층을 UDP 기반 QUIC으로 교체해 단일 TCP 패킷 손실이 다른 스트림까지 멈추는 전송 계층 HOL 블로킹까지 해소했다.

## 자주 하는 오해

- **"HTTPS는 모든 데이터를 공개키(비대칭키)로만 암호화한다"** → 공개키 기반 연산은 TLS 핸드셰이크의 서버 인증과 세션키 합의에만 쓰이며, 실제 HTTP 헤더와 본문 전송은 연산 속도가 훨씬 빠른 대칭키 암호화(AES-GCM 등)를 쓰는 하이브리드 구조다.
- **"401과 403은 같은 권한 오류이므로 구분 없이 써도 된다"** → 401(Unauthorized)은 유효한 인증 정보(로그인·토큰)가 없거나 만료된 인증 실패를 뜻하고, 403(Forbidden)은 신원은 확인됐지만 해당 자원에 접근할 권한이 없는 인가 실패를 뜻한다.
