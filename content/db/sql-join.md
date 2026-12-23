---
slug: sql-join
building: db
title: 조인과 조인 알고리즘
type: panel
flagship: false
difficulty: 2
concepts: [foreign-key, sql-join, join-algorithm]
status: published
sort_order: 5
config:
  steps:
    - title: "1단계: 나뉜 표를 잇는 외래 키"
      body: "회원 표에 4명 `1, 2, 3, 4`가 있고, 대출 표에 4건이 있다. 대출의 `member_id`는 `1, 1, 2, NULL`이다(마지막 한 건은 비회원 대출). `member_id`는 회원의 `id`를 가리키는 **외래 키**라서, 회원 표에 없는 번호는 넣을 수 없다."
    - title: "2단계: INNER JOIN"
      body: "`회원 INNER JOIN 대출 ON 회원.id = 대출.member_id`는 **양쪽에 짝이 있는** 조합만 남긴다. 회원 1은 대출이 2건이라 두 번 나오고, 회원 2는 한 번 나온다. 결과는 **3행**이다."
    - title: "3단계: LEFT JOIN"
      body: "`회원 LEFT JOIN 대출`은 왼쪽인 회원을 모두 남긴다. 짝이 없는 회원 3, 4도 대출 열을 `NULL`로 채워 한 번씩 나온다. 결과는 3 + 2 = **5행**이다. 비회원 대출은 오른쪽 표의 행이므로 나오지 않는다."
    - title: "4단계: 데이터베이스가 짝을 찾는 법"
      body: "회원 1,000명, 대출 100,000건이라고 하자.\n\n- **중첩 루프**: 회원마다 대출 전체를 확인하면 1,000 × 100,000 = **1억 번** 비교한다. 대출의 `member_id`에 인덱스가 있으면 크게 줄어든다\n- **해시 조인**: 작은 쪽으로 해시 테이블을 만들고 큰 쪽을 한 번 훑는다. 약 **101,000행**만 읽는다\n- **병합 조인**: 양쪽을 정렬해 두고 나란히 읽어 내려간다"
    - title: "5단계: 조건은 ON과 WHERE 중 어디에"
      body: "`LEFT JOIN` 뒤에 `WHERE 대출.status = '연체'`를 붙이면, 대출이 없는 회원은 `NULL = '연체'`가 참이 아니라서 **걸러진다**. 모든 회원을 남기고 연체 대출만 붙이려면 조건을 `ON` 절에 써야 한다."
sources:
  - { title: "Join (SQL) - Wikipedia", url: "https://en.wikipedia.org/wiki/Join_(SQL)", license: "CC BY-SA 4.0" }
  - { title: "Foreign key - Wikipedia", url: "https://en.wikipedia.org/wiki/Foreign_key", license: "CC BY-SA 4.0" }
  - { title: "Hash join - Wikipedia", url: "https://en.wikipedia.org/wiki/Hash_join", license: "CC BY-SA 4.0" }
misconceptions:
  - id: left-join-keeps-left-row-count
    text: "LEFT JOIN의 결과 행 수는 항상 왼쪽 표의 행 수와 같다"
    config:
      steps:
        - title: "짝이 여러 개면 늘어난다"
          body: "회원은 4명인데 `회원 LEFT JOIN 대출`의 결과는 5행이다. 회원 1의 대출이 2건이라 **두 번** 나오기 때문이다."
        - title: "합계가 부풀 수 있다"
          body: "이 상태에서 회원의 포인트를 `SUM`하면 회원 1의 포인트가 두 번 더해진다. 먼저 대출을 회원별로 집계한 뒤 조인하면 회원당 한 행이 유지된다."
  - id: where-on-right-table-keeps-left-rows
    text: "LEFT JOIN을 쓰면 WHERE에서 오른쪽 표의 조건을 걸어도 왼쪽 행은 모두 남는다"
    config:
      steps:
        - title: "WHERE는 조인 뒤에 걸러 낸다"
          body: "`WHERE 대출.status = '연체'`는 조인 결과를 거른다. 짝이 없어 `NULL`이 된 행은 비교 결과가 참이 아니므로 사라진다."
        - title: "ON으로 옮기기"
          body: "`LEFT JOIN 대출 ON 회원.id = 대출.member_id AND 대출.status = '연체'`로 쓰면 연체 대출이 없는 회원도 `NULL`과 함께 남는다."
quizzes:
  - id: q1
    kind: choice
    body: "회원 id는 1, 2, 3, 4이고 대출의 member_id는 1, 1, 2, NULL이다. 회원 LEFT JOIN 대출 ON 회원.id = 대출.member_id의 결과 행 수는?"
    choices: ["3행", "4행", "6행", "5행"]
    answer: "5행"
    hints:
      - "회원 1은 결과에 몇 번 나올까요? 대출이 없는 회원은 어떻게 될까요?"
      - "짝이 있는 조합의 수에 짝이 없는 왼쪽 행의 수를 더해 보세요."
      - "정답은 5행입니다. 회원 1이 2행, 회원 2가 1행, 짝이 없는 회원 3과 4가 NULL과 함께 1행씩입니다."
    explanation: "짝이 있는 조합은 3개(회원 1이 2개, 회원 2가 1개)다. LEFT JOIN은 짝이 없는 회원 3과 4도 남기므로 3 + 2 = 5행이다. member_id가 NULL인 대출은 어떤 회원과도 짝이 되지 않고 오른쪽 표에 있으므로 결과에 나오지 않는다."
    misconception: left-join-keeps-left-row-count
    concepts: [sql-join]
    golden_bell_ok: true
  - id: q2
    kind: ox
    body: "LEFT JOIN 뒤 WHERE에서 오른쪽 표의 열을 = 로 비교하면, 짝이 없던 왼쪽 행도 결과에 그대로 남는다."
    answer: false
    hints:
      - "짝이 없는 행에서 오른쪽 표의 열은 어떤 값으로 채워질까요?"
      - "SQL에서 NULL = '연체'의 결과는 참이 아니라 '알 수 없음'이고, WHERE는 참인 행만 남깁니다."
      - "정답은 거짓(X)입니다. NULL과의 비교는 참이 아니므로 짝이 없던 행은 걸러집니다."
    explanation: "WHERE는 조인이 끝난 결과에 적용된다. 짝이 없는 행의 오른쪽 열은 NULL이고, NULL과의 = 비교는 참이 되지 않아 제거된다. 결국 INNER JOIN과 같은 결과가 되므로, 왼쪽 행을 모두 남기려면 조건을 ON 절에 둔다."
    misconception: where-on-right-table-keeps-left-rows
    concepts: [sql-join]
    golden_bell_ok: true
  - id: q3
    kind: choice
    body: "인덱스가 없는 1,000행 표와 100,000행 표를 같은 값(=) 조건으로 조인한다. 비교·읽기 횟수가 가장 적은 방법은?"
    choices:
      - "작은 표로 해시 테이블을 만들고 큰 표를 한 번 훑는다"
      - "작은 표의 행마다 큰 표 전체를 훑는다"
      - "큰 표의 행마다 작은 표 전체를 훑는다"
      - "두 표의 모든 조합을 만든 뒤 조건으로 거른다"
    answer: "작은 표로 해시 테이블을 만들고 큰 표를 한 번 훑는다"
    hints:
      - "각 방법이 두 표를 몇 번씩 읽는지 곱셈과 덧셈으로 나타내 보세요."
      - "나머지 세 방법은 모두 1,000 × 100,000에 비례합니다. 1,000 + 100,000에 비례하는 방법은 무엇일까요?"
      - "정답은 작은 표로 해시 테이블을 만들고 큰 표를 한 번 훑는 해시 조인입니다."
    explanation: "중첩 루프는 어느 쪽을 바깥에 두어도 1억 번 비교하고, 모든 조합을 만드는 방법도 마찬가지다. 해시 조인은 작은 표 1,000행으로 해시 테이블을 만들고 큰 표 100,000행을 한 번씩 조회하므로 약 101,000행만 읽는다. 다만 같은 값 조건에만 쓸 수 있고, 해시 테이블을 둘 메모리가 필요하다."
    concepts: [join-algorithm]
    golden_bell_ok: false
---

## 개념 소개

정규화한 데이터베이스에서는 회원, 도서, 대출처럼 정보가 여러 표에 나뉘어 있다. 조인은 이 표들을 조건에 따라 이어 붙여 하나의 결과로 만드는 연산이다. 보통은 한쪽의 외래 키와 다른 쪽의 기본 키가 같은 행을 짝짓는다. 외래 키는 가리키는 행이 실제로 존재하도록 데이터베이스가 검사하는 제약이며, 조인 자체에 꼭 필요한 것은 아니다. 외래 키를 선언하지 않은 열끼리도 조인할 수 있지만, 존재하지 않는 회원을 가리키는 대출이 생겨도 막아 주지 않는다.

## 조인 종류 고르기

INNER JOIN은 양쪽에 짝이 있는 행만, LEFT JOIN은 왼쪽 전부를, FULL OUTER JOIN은 양쪽 전부를 남긴다. MySQL에는 FULL OUTER JOIN이 없어서 LEFT JOIN과 RIGHT JOIN의 결과를 `UNION`으로 합쳐 쓴다(완전히 같은 행은 하나로 줄어든다). 무엇을 기준으로 빠짐없이 보고 싶은지를 먼저 정하면 고르기 쉽다. 대출한 적이 없는 회원도 목록에 있어야 한다면 회원을 왼쪽에 둔 LEFT JOIN이 맞다. 짝이 없는 행만 찾고 싶다면 LEFT JOIN 뒤에 `WHERE 대출.id IS NULL`을 붙이거나 `NOT EXISTS`를 쓴다. 조인 조건을 빠뜨리면 모든 조합이 만들어지므로 회원 1,000명과 대출 100,000건만으로도 1억 행이 생긴다.

## 세 가지 조인 알고리즘

SQL은 무엇을 원하는지만 말하고, 짝을 찾는 방법은 옵티마이저가 고른다. 중첩 루프는 바깥쪽 행이 적고 안쪽에 인덱스가 있을 때 가장 좋다. 회원 한 명의 대출 목록을 찾는 조회가 대표적이다. 해시 조인은 많은 행을 같은 값 조건으로 이을 때 강하지만, 해시 테이블이 메모리에 들어가지 않으면 디스크를 쓰면서 느려진다. 병합 조인은 양쪽이 조인 열로 이미 정렬되어 있을 때 유리하고, 결과도 정렬된 채로 나온다. 어느 하나가 항상 이기는 것이 아니라 행 수, 인덱스, 정렬 상태, 메모리에 따라 달라진다.

## 외래 키와 인덱스

기본 키에는 인덱스가 자동으로 만들어지지만 외래 키는 제품마다 다르다. MySQL InnoDB는 외래 키 열에 인덱스를 자동으로 만들고, PostgreSQL은 만들지 않는다. 회원별 대출 목록을 자주 조회하거나 회원을 삭제할 때 대출을 확인해야 한다면 `member_id`에 인덱스가 있어야 매번 대출 표 전체를 훑지 않는다.

## 자주 하는 오해

- **"LEFT JOIN 결과는 왼쪽 표와 행 수가 같다"** → 오른쪽에 짝이 여러 개면 그만큼 늘어난다. 집계 전에 조인하면 합계가 부풀 수 있다.
- **"LEFT JOIN이면 왼쪽 행은 무조건 남는다"** → WHERE에서 오른쪽 열을 비교하면 짝이 없던 행이 걸러진다. 조건을 ON 절에 두어야 남는다.
- **"조인은 원래 느리다"** → 알맞은 인덱스와 알고리즘이면 큰 표끼리도 빠르다. 느린 조인은 대개 인덱스가 없거나 필요 이상으로 많은 행을 잇고 있다.
