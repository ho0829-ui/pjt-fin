---
slug: tcp-handshake
building: network
title: TCP 3-way 핸드셰이크
type: panel
flagship: false
difficulty: 1
concepts: [tcp, http]
status: published
sort_order: 2
config:
  steps:
    - { title: "SYN", body: "클라이언트가 연결을 요청한다." }
    - { title: "SYN-ACK", body: "서버가 요청을 받고 응답한다." }
    - { title: "ACK", body: "클라이언트가 확인하면 연결이 열린다." }
sources:
  - { title: "Transmission Control Protocol - Wikipedia", url: "https://en.wikipedia.org/wiki/Transmission_Control_Protocol", license: "CC BY-SA 4.0" }
misconceptions: []
quizzes:
  - id: q1
    kind: choice
    body: "TCP 연결을 여는 데 오가는 메시지는 몇 개인가?"
    choices: ["2", "3", "4"]
    answer: "3"
    hints:
      - "이름에 숫자가 들어 있어요."
      - "SYN, SYN-ACK, 그리고 하나 더."
      - "정답은 3. SYN → SYN-ACK → ACK."
    explanation: "3-way 핸드셰이크."
    golden_bell_ok: true
  - id: q2
    kind: ox
    body: "HTTP 요청은 TCP 연결이 열린 뒤에 보낸다."
    answer: true
    hints:
      - "HTTP는 어느 계층 위에서 동작할까요?"
      - "HTTP/1.1과 HTTP/2는 TCP 위에서 동작해요."
      - "정답은 O."
    explanation: "HTTP/1.1·HTTP/2는 TCP 연결 위에서 요청을 보낸다."
  - id: q3
    kind: choice
    body: "연결 요청 메시지의 플래그는?"
    choices: ["SYN", "FIN", "RST"]
    answer: "SYN"
    hints:
      - "동기화(synchronize)의 약자예요."
      - "연결을 끊을 때 쓰는 것은 FIN이에요."
      - "정답은 SYN."
    explanation: "SYN으로 순서 번호를 동기화한다."
    concepts: [tcp]
---

## 개념 소개
TCP는 데이터를 보내기 전에 연결을 연다.

## 관찰 포인트
세 번의 메시지가 오가야 연결이 열린다.
