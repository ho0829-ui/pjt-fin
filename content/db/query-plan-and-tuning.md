---
slug: query-plan-and-tuning
building: db
title: 실행 계획과 쿼리 튜닝
type: panel
flagship: false
difficulty: 3
concepts: [query-plan, composite-index, n-plus-one-query]
status: published
sort_order: 6
config:
  steps:
    - title: "1단계: SQL은 방법을 말하지 않는다"
      body: "`SELECT * FROM orders WHERE user_id = 7`은 **무엇을** 원하는지만 말한다. 전체를 훑을지 인덱스를 탈지는 **옵티마이저**가 통계(행 수, 값의 분포)로 비용을 추정해 고른다. 고른 결과가 **실행 계획**이다."
    - title: "2단계: EXPLAIN으로 들여다보기"
      body: "쿼리 앞에 `EXPLAIN`을 붙이면 계획을 보여 준다. 먼저 볼 것은 세 가지다.\n\n- 큰 표를 **전체 스캔**하는 단계가 있는가\n- 추정한 행 수와 **실제 행 수**가 크게 다른가(실제 행 수는 `EXPLAIN ANALYZE`에서만 보인다)\n- 많이 읽고 **대부분 버리는** 단계가 있는가\n\nPostgreSQL의 `EXPLAIN ANALYZE`는 쿼리를 **실제로 실행**해 실제 행 수와 시간을 함께 보여 준다."
    - title: "3단계: 복합 인덱스는 전화번호부"
      body: "`(성, 이름)` 순서로 정렬한 전화번호부에서 성이 '김'인 사람은 금방 찾지만, 이름이 '하늘'인 사람은 처음부터 끝까지 봐야 한다. 인덱스 `(user_id, created_at)`도 같다. `user_id` 조건에는 잘 쓰이지만 `created_at`만으로는 효율적으로 찾을 수 없다. 이것이 **왼쪽 접두사 규칙**이다."
    - title: "4단계: 인덱스를 못 쓰게 만드는 조건"
      body: "- `WHERE DATE(created_at) = '2026-03-01'`: 열을 함수로 감싸면 정렬된 원래 값으로 찾을 수 없다 → 날짜 **범위 조건**으로 바꾼다\n- `WHERE title LIKE '%인덱스'`: 앞부분을 모르면 시작 위치를 정할 수 없다\n- 결과가 표의 대부분인 조건: 전체 스캔이 더 싸다"
    - title: "5단계: N+1 쿼리"
      body: "게시글 20개를 조회한 뒤 글마다 작성자를 따로 조회하면 1 + 20 = **21번**의 쿼리가 나간다. 쿼리 하나하나는 빨라도 왕복 횟수가 쌓인다. 조인으로 **1번**에 가져오거나, 작성자 id를 모아 `IN`으로 조회해 **2번**으로 줄인다."
sources:
  - { title: "Query plan - Wikipedia", url: "https://en.wikipedia.org/wiki/Query_plan", license: "CC BY-SA 4.0" }
  - { title: "Query optimization - Wikipedia", url: "https://en.wikipedia.org/wiki/Query_optimization", license: "CC BY-SA 4.0" }
misconceptions:
  - id: composite-index-order-does-not-matter
    text: "복합 인덱스 (a, b)는 b만으로 찾을 때도 a로 찾을 때와 똑같이 효율적이다"
    config:
      steps:
        - title: "정렬 순서를 떠올리기"
          body: "인덱스 `(a, b)`는 a로 먼저 정렬하고, a가 같은 것끼리 b로 정렬한다. b만 보면 값이 **여기저기 흩어져** 있다."
        - title: "무엇이 잘 쓰이나"
          body: "`a = 1`, `a = 1 AND b = 2`, `a = 1 ORDER BY b`에는 잘 맞는다. `b = 2`만으로는 시작 위치를 정할 수 없어 b로 시작하는 인덱스가 따로 필요할 수 있다."
  - id: function-on-column-uses-index
    text: "열에 인덱스가 있으면 WHERE에서 그 열을 함수로 감싸도 인덱스로 바로 찾는다"
    config:
      steps:
        - title: "인덱스에 있는 값은 원래 값"
          body: "인덱스는 `created_at`의 값을 정렬해 둔 것이다. `DATE(created_at)`의 값은 인덱스에 없으므로 행마다 함수를 계산해 봐야 한다."
        - title: "범위로 바꿔 쓰기"
          body: "`created_at >= '2026-03-01' AND created_at < '2026-03-02'`로 쓰면 시작과 끝 위치를 바로 찾는다. 꼭 함수가 필요하면 함수 결과를 저장하는 **함수 기반 인덱스**를 만든다."
quizzes:
  - id: q1
    kind: choice
    body: "인덱스가 (user_id, created_at) 순서로 하나 있다. 이 인덱스로 시작 위치를 바로 찾기 어려운 조건은?"
    choices:
      - "user_id = 7"
      - "user_id = 7 AND created_at >= '2026-03-01'"
      - "created_at >= '2026-03-01'"
      - "user_id IN (7, 8)"
    answer: "created_at >= '2026-03-01'"
    hints:
      - "이 인덱스는 어떤 열을 기준으로 먼저 정렬되어 있나요?"
      - "맨 앞 열의 조건이 빠지면 원하는 값이 인덱스 전체에 흩어져 있습니다."
      - "정답은 created_at >= '2026-03-01'입니다. 앞 열 user_id의 조건이 없어 왼쪽 접두사 규칙에 맞지 않습니다."
    explanation: "복합 인덱스는 첫 번째 열로 먼저 정렬된다. created_at만으로는 user_id마다 흩어진 구간을 모두 확인해야 한다. 일부 데이터베이스는 앞 열의 값마다 건너뛰며 찾는 방식(skip scan)을 쓰기도 하지만, 앞 열의 값 종류가 많으면 이점이 작다."
    misconception: composite-index-order-does-not-matter
    concepts: [composite-index]
    golden_bell_ok: false
  - id: q2
    kind: choice
    body: "게시글 20개를 한 번에 조회한 뒤, 글마다 작성자를 한 번씩 따로 조회했다. 실행된 쿼리는 모두 몇 번인가?"
    choices: ["21번", "20번", "2번", "40번"]
    answer: "21번"
    hints:
      - "게시글 목록을 가져오는 쿼리도 세었나요?"
      - "목록 1번에 글마다 1번씩을 더하면 됩니다. 문제의 이름이 'N+1'인 이유입니다."
      - "정답은 21번입니다. 목록 조회 1번 + 작성자 조회 20번입니다."
    explanation: "목록을 가져오는 쿼리 1번과 행마다 추가로 실행되는 쿼리 N번이 합쳐져 N+1 문제라고 부른다. ORM에서 연관 객체를 반복문 안에서 꺼내 쓸 때 자주 생긴다. Django라면 `select_related`(조인)나 `prefetch_related`(IN 조회)로 해결한다."
    concepts: [n-plus-one-query]
    golden_bell_ok: true
  - id: q3
    kind: ox
    body: "created_at 열에 일반 인덱스가 있으면 WHERE DATE(created_at) = '2026-03-01'도 그 인덱스로 시작 위치를 바로 찾는다."
    answer: false
    hints:
      - "인덱스에 정렬되어 있는 것은 created_at의 값일까요, DATE(created_at)의 값일까요?"
      - "열을 함수로 감싸면 데이터베이스는 보통 행마다 함수를 계산해 비교해야 합니다."
      - "정답은 거짓(X)입니다. 날짜의 시작과 끝을 비교하는 범위 조건으로 바꾸면 인덱스를 쓸 수 있습니다."
    explanation: "일반 인덱스에는 원래 열의 값이 정렬되어 있어 함수 결과로는 찾을 수 없다. created_at >= '2026-03-01' AND created_at < '2026-03-02'처럼 열을 그대로 둔 범위 조건으로 바꾸거나, 함수 기반 인덱스를 만들어야 한다."
    misconception: function-on-column-uses-index
    concepts: [query-plan]
    golden_bell_ok: true
---

## 개념 소개

같은 결과를 내는 SQL이라도 실행하는 방법은 여러 가지다. 어떤 표를 먼저 읽을지, 인덱스를 쓸지, 어떤 조인 알고리즘을 쓸지에 따라 걸리는 시간이 수백 배 달라진다. 옵티마이저는 가능한 방법들의 비용을 통계로 추정해 가장 싼 것을 고르고, 그 결과가 실행 계획이다. 쿼리 튜닝은 감으로 인덱스를 추가하는 일이 아니라, 계획을 읽어 어디서 시간이 드는지 찾고 하나씩 고치며 다시 재는 일이다.

## 실행 계획 읽기

실행 계획은 나무 모양이다. 안쪽 단계가 행을 만들어 바깥 단계로 넘긴다. 전체 스캔이라고 무조건 나쁜 것은 아니다. 작은 표이거나 대부분의 행이 필요하면 전체 스캔이 가장 싸다. 의심할 곳은 큰 표를 읽어 몇 행만 남기는 단계다. 추정 행 수와 실제 행 수가 크게 다르면 통계가 오래되었을 수 있으므로 통계를 갱신한다(PostgreSQL은 `ANALYZE`, MySQL은 `ANALYZE TABLE`). PostgreSQL의 `EXPLAIN ANALYZE`는 쿼리를 정말로 실행하므로 `UPDATE`나 `DELETE`에 쓸 때는 트랜잭션으로 감싸고 롤백해야 한다.

## 복합 인덱스의 열 순서

열 순서를 정하는 출발점은 등호 조건으로 쓰는 열을 앞에, 범위 조건이나 정렬에 쓰는 열을 뒤에 두는 것이다. `WHERE user_id = 7 ORDER BY created_at DESC LIMIT 20`에는 `(user_id, created_at)`이 꼭 맞는다. 회원 7의 구간을 찾은 뒤 이미 정렬된 순서대로 20개만 읽고 멈추므로 별도의 정렬도 필요 없다. 반대로 `(created_at, user_id)`라면 회원 7의 글이 시간 순서 전체에 흩어져 훨씬 많은 항목을 확인해야 한다. 필요한 열이 모두 인덱스에 들어 있으면 표를 읽지 않아도 되는데, 이런 경우를 커버링 인덱스라고 한다.

## 왕복 횟수 줄이기

데이터베이스가 쿼리 하나를 1밀리초에 처리해도 네트워크를 오가는 시간이 더해지면 21번의 쿼리는 금세 눈에 띄게 느려진다. N+1 쿼리 문제는 데이터가 적은 개발 환경에서는 잘 드러나지 않고 목록이 길어진 운영 환경에서 나타나기 쉽다. 요청 하나가 실행한 쿼리 수를 기록하거나, 테스트에서 쿼리 수의 상한을 검사하면 일찍 찾을 수 있다. 목록 조회에는 페이지네이션을 두어 한 번에 읽는 행 수 자체를 제한하는 것도 중요하다.

## 자주 하는 오해

- **"복합 인덱스는 열 순서가 상관없다"** → 앞 열부터 차례로 정렬되므로 앞 열의 조건이 없으면 효율적으로 찾기 어렵다.
- **"인덱스가 있는 열이면 어떻게 써도 인덱스를 탄다"** → 열을 함수로 감싸거나 `LIKE '%단어'`처럼 앞부분을 비우면 정렬 순서를 이용할 수 없다.
- **"쿼리가 빠르면 화면도 빠르다"** → 빠른 쿼리도 수십 번 오가면 느리다. 쿼리 한 번의 시간과 횟수를 함께 봐야 한다.
