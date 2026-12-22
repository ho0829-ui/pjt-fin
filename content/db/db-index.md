---
slug: db-index
building: db
title: 인덱스 실험실
type: db_index
flagship: true
difficulty: 2
concepts: [full-table-scan, database-index, b-plus-tree, selectivity]
status: draft
sort_order: 1
config:
  rows: 100000
  index: none
  query: point
  selectivity: 0.01
  fanout: 100
  rows_per_page: 100
sources:
  - { title: "Database index - Wikipedia", url: "https://en.wikipedia.org/wiki/Database_index", license: "CC BY-SA 4.0" }
  - { title: "B+ tree - Wikipedia", url: "https://en.wikipedia.org/wiki/B%2B_tree", license: "CC BY-SA 4.0" }
misconceptions:
  - id: index-always-faster
    text: "인덱스가 있으면 어떤 조회든 전체 스캔보다 빠르다"
    config:
      index: btree
      query: range
      selectivity: 0.01
  - id: index-cost-grows-linearly
    text: "행이 10배로 늘면 인덱스로 한 건을 찾는 데 읽는 페이지도 10배로 늘어난다"
    config:
      index: btree
      query: point
      rows: 1000000
  - id: fanout-does-not-matter
    text: "B+트리 노드 하나에 키를 몇 개 담는지는 조회 속도와 관계가 없다"
    config:
      index: btree
      query: point
      fanout: 4
quizzes:
  - id: q1
    kind: predict
    body: "행 100,000개(페이지당 100행, 노드당 키 100개)에서 조건에 맞는 행이 1%인 범위 조회를 한다. 인덱스 없음과 B+트리 인덱스 중 상대 소요 시간이 더 짧은 것은? (무작위 읽기 1번 = 순차 읽기 4번)"
    choices: ["인덱스 없음", "B+트리", "같다"]
    answer: "인덱스 없음"
    hints:
      - "1%면 몇 행일까요? 인덱스로 찾은 행마다 데이터 페이지를 따로 읽으러 간다면 몇 번을 가야 할까요?"
      - "인덱스를 거친 읽기는 여기저기 흩어진 무작위 읽기라 한 번에 4의 비용이 듭니다. 전체 스캔은 1,000페이지를 순서대로 읽어 한 번에 1의 비용이 듭니다."
      - "정답은 인덱스 없음입니다. 전체 스캔은 1,000페이지 × 1 = 1,000이고, B+트리는 1,012페이지 × 4 = 4,048입니다."
    explanation: "결과가 1%면 1,000행이다. 이 실험의 보조 인덱스는 결과 행마다 데이터 페이지를 한 번씩 무작위로 읽으므로 트리 3페이지 + 이어지는 리프 9페이지 + 데이터 1,000페이지 = 1,012페이지를 읽고, 비용은 1,012 × 4 = 4,048이 된다. 전체 스캔은 데이터 1,000페이지를 순차로 읽어 비용이 1,000이다. 읽은 페이지 수는 비슷해도 읽는 방식이 달라 약 4배 차이가 난다."
    misconception: index-always-faster
    concepts: [database-index, selectivity]
    verify:
      metric: relative_time
      pick: min
      variants:
        "인덱스 없음": { index: none, query: range, selectivity: 0.01 }
        "B+트리": { index: btree, query: range, selectivity: 0.01 }
      tie: "같다"
    golden_bell_ok: false
  - id: q2
    kind: predict
    body: "B+트리 인덱스로 id 하나를 찾는다. 행 100,000개인 테이블과 1,000,000개인 테이블(페이지당 100행, 노드당 키 100개) 중 읽는 페이지 수가 더 적은 것은?"
    choices: ["100,000개", "1,000,000개", "같다"]
    answer: "같다"
    hints:
      - "한 건 조회에서 읽는 페이지 수는 행 수와 트리 높이 중 무엇을 따라갈까요?"
      - "노드 하나가 100갈래로 갈라지면 높이 3인 트리는 최대 100 × 100 × 100개의 키를 담을 수 있습니다."
      - "정답은 같다입니다. 두 테이블 모두 트리 높이가 3이라 트리 3페이지 + 데이터 1페이지 = 4페이지를 읽습니다."
    explanation: "노드당 키가 100개인 B+트리는 높이 3으로 100³ = 1,000,000개까지 담는다. 그래서 100,000행(레벨별 노드 1·10·1,000개)과 1,000,000행(1·100·10,000개) 모두 높이가 3이고, 데이터 1페이지를 더해 4페이지만 읽는다. 같은 변화에서 전체 스캔은 1,000페이지에서 10,000페이지로 10배 늘어난다."
    misconception: index-cost-grows-linearly
    concepts: [b-plus-tree]
    verify:
      metric: pages_read
      pick: min
      variants:
        "100,000개": { index: btree, query: point, rows: 100000 }
        "1,000,000개": { index: btree, query: point, rows: 1000000 }
      tie: "같다"
    golden_bell_ok: false
  - id: q3
    kind: predict
    body: "행 100,000개에서 B+트리로 id 하나를 찾을 때, 노드당 키 수(fanout)가 10인 트리와 100인 트리 중 읽는 페이지 수가 더 적은 것은?"
    choices: ["fanout 10", "fanout 100", "같다"]
    answer: "fanout 100"
    hints:
      - "노드 하나가 더 많은 갈래로 갈라지면 루트에서 리프까지 몇 층이 필요할까요?"
      - "fanout이 10이면 한 층을 내려갈 때마다 후보가 10분의 1로, 100이면 100분의 1로 줄어듭니다."
      - "정답은 fanout 100입니다. fanout 10은 높이 5라 6페이지, fanout 100은 높이 3이라 4페이지를 읽습니다."
    explanation: "fanout 10이면 10⁵ = 100,000이라 높이 5, fanout 100이면 높이 3이 필요하다. 여기에 데이터 1페이지를 더해 각각 6페이지와 4페이지를 읽는다. 실제 데이터베이스가 노드 하나를 디스크 페이지 하나 크기로 만들어 키를 최대한 많이 담는 이유가 이것이다."
    misconception: fanout-does-not-matter
    concepts: [b-plus-tree]
    verify:
      metric: pages_read
      pick: min
      variants:
        "fanout 10": { index: btree, query: point, fanout: 10 }
        "fanout 100": { index: btree, query: point, fanout: 100 }
      tie: "같다"
    golden_bell_ok: false
---

## 개념 소개

데이터베이스는 행을 낱개로 읽지 않고 페이지라는 고정 크기 묶음으로 읽는다. 조건에 맞는 행이 어디 있는지 모르면 테이블의 모든 페이지를 처음부터 끝까지 읽어야 하는데, 이것이 전체 테이블 스캔이다. 인덱스는 책 뒤의 찾아보기처럼 키 값과 행의 위치를 정렬해 둔 별도의 자료구조로, 필요한 페이지만 골라 읽게 해 준다. 관계형 데이터베이스가 가장 널리 쓰는 인덱스는 B+트리다. 모든 키를 맨 아래 리프 노드에 정렬해 두고, 위쪽 노드에는 어느 갈래로 내려갈지 알려 주는 안내 값만 담는다. 리프끼리는 옆으로 연결되어 있어서 시작 위치만 찾으면 범위를 이어서 읽을 수 있다.

## 실험 방법

행 수, 인덱스(없음 / B+트리), 조회 방식(한 건 / 범위), 노드당 키 수(fanout), 페이지당 행 수를 바꾸며 조회 한 번이 읽는 페이지를 관찰한다. 범위 조회에서는 선택도, 곧 조건에 맞는 행의 비율도 조절할 수 있다. 먼저 기본 설정 그대로 실행해 사서가 책장 1,000칸을 모두 훑는 모습을 본다. 그다음 인덱스를 B+트리로 바꾸면 안내판 3개를 따라 내려가 곧장 한 칸에 도착한다. 마지막으로 조회를 범위로 바꾸고 선택도를 0.0001부터 조금씩 올려 두 방식의 소요 시간이 뒤집히는 지점을 찾아본다.

## 관찰 포인트

읽은 페이지 수와 상대 소요 시간을 따로 본다. 이 실험은 순차 읽기 1번을 1, 무작위 읽기 1번을 4로 계산한다. 그래서 읽은 페이지 수가 비슷해도 소요 시간은 4배 벌어질 수 있다. 트리의 높이도 확인한다. 기본 설정에서 레벨별 노드 수는 1, 10, 1,000개이고 높이는 3이다. 행 수를 1,000,000개로 늘려도 높이는 그대로 3이지만, fanout을 4로 줄이면 높이가 9로 늘어난다. 범위 조회에서는 리프를 옆으로 이어 읽는 단계와 행마다 데이터 페이지를 읽는 단계 중 어느 쪽이 비용의 대부분을 차지하는지 살펴본다.

## 결과 해석

한 건 조회에서는 인덱스가 압도적이다. 전체 스캔은 1,000페이지, B+트리는 4페이지를 읽어 상대 시간이 1,000 대 16이다. 그러나 1% 범위 조회에서는 1,000 대 4,048로 전체 스캔이 이긴다. 인덱스로 찾은 1,000행의 데이터 페이지를 매번 따로 읽기 때문이다. 기본 설정에서 두 방식의 비용은 선택도 약 0.24%(240행, 비용 984)와 0.25%(250행, 비용 1,024) 사이에서 뒤집힌다. 이 경계는 고정된 법칙이 아니라 모델의 가정에 따라 달라진다. 실제 데이터베이스는 이미 읽은 페이지를 메모리에 보관하고, 여러 행 위치를 모아 페이지 순서로 읽기도 하며, 필요한 열이 모두 인덱스에 있으면 데이터 페이지를 아예 읽지 않는다. 그래서 실제 경계는 이 실험보다 높은 경우가 많다.

## 자주 하는 오해

- **"인덱스가 있으면 무조건 빠르다"** → 결과 행이 많으면 무작위 읽기가 쌓여 전체 스캔보다 느려진다. 데이터베이스의 옵티마이저가 인덱스를 두고도 전체 스캔을 고르는 것은 고장이 아니라 비용 계산의 결과다.
- **"행이 10배면 인덱스 조회도 10배 느려진다"** → 인덱스 조회 비용은 트리 높이를 따라가고, 높이는 행 수의 로그에 비례한다. 100,000행과 1,000,000행이 똑같이 4페이지다.
- **"인덱스는 많을수록 좋다"** → 행을 추가·수정·삭제할 때마다 관련 인덱스도 함께 고쳐야 하고 저장 공간도 더 든다. 자주 쓰는 조회 조건에 맞춰 필요한 만큼만 만든다.
