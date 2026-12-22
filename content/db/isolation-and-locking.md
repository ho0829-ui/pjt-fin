---
slug: isolation-and-locking
building: db
title: 격리 수준과 동시성 제어
type: panel
flagship: false
difficulty: 3
concepts: [isolation-level, two-phase-locking, multiversion-concurrency-control]
status: published
sort_order: 3
config:
  steps:
    - title: "1단계: 사라진 수정(갱신 손실)"
      body: "재고가 10개다. T1과 T2가 동시에 재고를 읽어 둘 다 10을 얻는다. T1은 1개를 팔아 9를 쓰고, T2도 1개를 팔아 9를 쓴다. 두 개를 팔았는데 재고는 **8이 아니라 9**다. 이것이 **갱신 손실**(Lost Update)이다."
    - title: "2단계: 세 가지 읽기 이상 현상"
      body: "- **더티 리드**: 아직 커밋하지 않은 값을 읽는다\n- **반복 불가능한 읽기**: 같은 행을 두 번 읽었는데 그 사이 다른 트랜잭션이 커밋해 값이 달라진다\n- **팬텀 리드**: 같은 조건으로 두 번 조회했는데 새로운 행이 나타나거나 있던 행이 사라진다"
    - title: "3단계: 네 가지 격리 수준"
      body: "SQL 표준은 허용하는 이상 현상에 따라 수준을 나눈다.\n\n- `READ UNCOMMITTED`: 세 현상 모두 가능\n- `READ COMMITTED`: 더티 리드 차단\n- `REPEATABLE READ`: 반복 불가능한 읽기까지 차단\n- `SERIALIZABLE`: 팬텀까지 차단하고, 한 줄로 차례차례 실행한 것과 같은 결과를 보장"
    - title: "4단계: 잠금으로 막기 (2단계 로킹)"
      body: "읽을 때는 **공유 잠금(S)**, 쓸 때는 **배타 잠금**(X)을 건다. 공유 잠금끼리는 함께 걸 수 있지만 배타 잠금은 혼자만 걸 수 있다. **2단계 로킹**(2PL)은 잠금을 얻기만 하는 단계와 풀기만 하는 단계를 나눠, 한 번이라도 풀면 새로 얻지 못하게 한다. 실제 제품은 보통 쓰기 잠금을 **커밋할 때까지** 쥐어 더티 리드도 막는다."
    - title: "5단계: 버전으로 피하기 (MVCC)"
      body: "**MVCC**는 행을 고칠 때 예전 버전을 남겨 둔다. 읽는 쪽은 자기 시점에 맞는 버전(스냅샷)을 보므로 **읽기와 쓰기가 서로를 기다리지 않는다**. 하지만 두 트랜잭션이 같은 행을 쓰려고 하면 여전히 한쪽이 기다리거나 실패한다."
sources:
  - { title: "Isolation (database systems) - Wikipedia", url: "https://en.wikipedia.org/wiki/Isolation_(database_systems)", license: "CC BY-SA 4.0" }
  - { title: "Two-phase locking - Wikipedia", url: "https://en.wikipedia.org/wiki/Two-phase_locking", license: "CC BY-SA 4.0" }
  - { title: "Multiversion concurrency control - Wikipedia", url: "https://en.wikipedia.org/wiki/Multiversion_concurrency_control", license: "CC BY-SA 4.0" }
misconceptions:
  - id: read-committed-is-repeatable
    text: "READ COMMITTED면 한 트랜잭션 안에서 같은 행을 몇 번 읽어도 값이 같다"
    config:
      steps:
        - title: "커밋된 값만 읽는다는 약속"
          body: "`READ COMMITTED`가 막는 것은 커밋되지 않은 값을 읽는 일이다. T1이 재고 10을 읽은 뒤 T2가 8로 바꿔 **커밋**하면, T1이 다시 읽을 때 8이 보인다."
        - title: "값이 고정되려면"
          body: "같은 트랜잭션 안에서 같은 값을 봐야 한다면 `REPEATABLE READ` 이상을 쓰거나, 읽을 때 `SELECT ... FOR UPDATE`로 행을 잠근다."
  - id: mvcc-never-blocks
    text: "MVCC를 쓰면 트랜잭션끼리 서로 기다리는 일이 전혀 없다"
    config:
      steps:
        - title: "기다리지 않는 조합"
          body: "읽기–읽기, 읽기–쓰기는 서로 다른 버전을 보므로 기다리지 않는다. 이것이 MVCC의 큰 장점이다."
        - title: "그래도 기다리는 조합"
          body: "같은 행을 동시에 고치는 **쓰기–쓰기**는 충돌한다. 먼저 고친 쪽이 끝날 때까지 기다리거나, 격리 수준에 따라 한쪽이 오류로 취소된다."
quizzes:
  - id: q1
    kind: choice
    body: "T1이 잔액 100을 읽고, T2가 50으로 바꿔 커밋한 뒤, T1이 같은 행을 다시 읽어 50을 얻었다. 이 현상의 이름은?"
    choices: ["더티 리드", "팬텀 리드", "갱신 손실", "반복 불가능한 읽기"]
    answer: "반복 불가능한 읽기"
    hints:
      - "T1이 두 번째로 읽은 50은 커밋된 값인가요, 커밋되지 않은 값인가요?"
      - "커밋된 값이므로 더티 리드는 아닙니다. 행이 늘거나 준 것이 아니라 '같은 행의 값'이 달라졌습니다."
      - "정답은 반복 불가능한 읽기입니다. 한 트랜잭션 안에서 같은 행을 다시 읽었는데 값이 달라졌습니다."
    explanation: "다른 트랜잭션이 커밋한 수정 때문에 같은 행을 두 번 읽은 결과가 달라지는 현상을 반복 불가능한 읽기라고 한다. 더티 리드는 커밋되지 않은 값을 읽는 것이고, 팬텀 리드는 조건에 맞는 행의 집합이 달라지는 것이다."
    misconception: read-committed-is-repeatable
    concepts: [isolation-level]
    golden_bell_ok: true
  - id: q2
    kind: ox
    body: "MVCC를 쓰는 데이터베이스에서도 두 트랜잭션이 같은 행을 동시에 수정하면 한쪽이 기다리거나 실패할 수 있다."
    answer: true
    hints:
      - "읽는 쪽은 예전 버전을 보면 됩니다. 두 쪽 모두 새 버전을 만들려고 하면 어떻게 될까요?"
      - "MVCC가 없애 주는 대기는 읽기와 쓰기 사이의 대기입니다."
      - "정답은 참(O)입니다. 쓰기와 쓰기의 충돌은 MVCC에서도 잠금이나 충돌 검사로 처리합니다."
    explanation: "MVCC는 여러 버전을 보관해 읽기와 쓰기가 서로를 막지 않게 한다. 그러나 같은 행을 두 트랜잭션이 고치면 한쪽의 수정이 사라질 수 있으므로, 먼저 고친 쪽을 기다리게 하거나 나중 쪽을 오류로 취소시킨다."
    misconception: mvcc-never-blocks
    concepts: [multiversion-concurrency-control]
    golden_bell_ok: true
  - id: q3
    kind: choice
    body: "T1은 행 A를 잠근 채 행 B를 기다리고, T2는 행 B를 잠근 채 행 A를 기다린다. 이 상황에 대한 설명으로 옳은 것은?"
    choices:
      - "2단계 로킹을 지키면 이런 상황은 절대 생기지 않는다"
      - "데이터베이스가 한쪽을 취소하거나 시간 초과로 풀어야 한다"
      - "둘 다 조금 더 기다리면 저절로 풀린다"
      - "공유 잠금이 두 개 걸려 있는 정상 상태다"
    answer: "데이터베이스가 한쪽을 취소하거나 시간 초과로 풀어야 한다"
    hints:
      - "두 트랜잭션은 각각 누가 먼저 잠금을 풀어 주기를 기다리고 있나요?"
      - "서로가 서로를 기다리는 순환이 생겼습니다. 운영체제의 교착상태와 같은 모양입니다."
      - "정답은 데이터베이스가 한쪽을 취소하거나 시간 초과로 풀어야 한다는 것입니다."
    explanation: "서로 상대의 잠금을 기다리는 교착상태다. 2단계 로킹은 직렬 가능한 순서를 보장할 뿐 교착상태를 막지는 않는다. 데이터베이스는 대기 관계의 순환을 찾아 한쪽을 롤백하거나 대기 시간 제한을 둔다. 모든 코드가 같은 순서로 행을 잠그게 하면 발생을 크게 줄일 수 있다."
    concepts: [two-phase-locking]
    golden_bell_ok: false
---

## 개념 소개

데이터베이스에는 수많은 트랜잭션이 동시에 들어온다. 하나씩 차례로 처리하면 결과는 안전하지만 느리고, 아무 규칙 없이 섞어 실행하면 서로의 중간 상태를 읽거나 남의 수정을 덮어쓴다. 동시성 제어는 섞어 실행하면서도 문제가 없게 만드는 기술이고, 격리 수준은 안전함과 동시 처리 성능 사이에서 어디까지 양보할지 정하는 설정이다. 가장 엄격한 기준은 직렬 가능성, 곧 트랜잭션을 한 줄로 세워 하나씩 실행하는 순서 가운데 적어도 하나와 결과가 같다는 것이다.

## 표준과 실제 제품의 차이

격리 수준의 이름은 같아도 제품마다 동작이 다르다. SQL 표준에서 `REPEATABLE READ`는 팬텀 리드를 허용하지만, PostgreSQL은 트랜잭션이 처음 본 스냅샷을 끝까지 사용해 이 수준에서도 팬텀이 보이지 않는다. 또 PostgreSQL에서는 `READ UNCOMMITTED`를 골라도 `READ COMMITTED`처럼 동작한다. 기본값도 다르다. PostgreSQL의 기본은 `READ COMMITTED`, MySQL InnoDB의 기본은 `REPEATABLE READ`다. 그래서 격리 수준에 기대는 코드를 쓸 때는 이름만 보지 말고 사용하는 제품의 문서를 확인해야 한다.

## 갱신 손실을 막는 방법

읽고 계산해서 다시 쓰는 코드는 갱신 손실에 노출된다. 격리 수준만 믿기도 어렵다. PostgreSQL은 `REPEATABLE READ`에서 나중에 쓰는 쪽을 오류로 취소시키지만, MySQL InnoDB는 기본값인 `REPEATABLE READ`에서도 이런 덮어쓰기를 막지 않는다. 가장 간단한 해결은 `UPDATE items SET stock = stock - 1 WHERE id = 7 AND stock > 0`처럼 계산을 한 문장으로 데이터베이스에 맡기는 것이다. 읽은 값을 애플리케이션에서 써야 한다면 `SELECT ... FOR UPDATE`로 행을 먼저 잠그는 비관적 잠금을 쓴다. 충돌이 드물다면 버전 번호 열을 두고, 수정할 때 읽었던 번호와 같은지 확인해 다르면 다시 시도하는 낙관적 잠금이 어울린다.

## 잠금과 버전의 비용

잠금 방식은 이해하기 쉽지만 읽기와 쓰기가 서로를 기다리게 하고 교착상태가 생길 수 있다. 다중 버전 동시성 제어(MVCC)는 읽기를 막지 않는 대신 예전 버전을 저장할 공간이 필요하고, 아무도 보지 않게 된 버전을 치우는 작업이 필요하다. PostgreSQL의 `VACUUM`이 이 일을 한다. 오래 열려 있는 트랜잭션은 잠금 방식에서는 다른 트랜잭션을 오래 기다리게 하고, MVCC에서는 예전 버전을 치우지 못하게 붙잡는다. 그래서 두 방식 모두에서 트랜잭션을 짧게 유지하는 것이 좋다.

## 자주 하는 오해

- **"READ COMMITTED면 같은 행은 항상 같은 값이다"** → 커밋된 값만 읽는다는 뜻이지 값이 고정된다는 뜻이 아니다. 그 사이 다른 트랜잭션이 커밋하면 새 값이 보인다.
- **"MVCC에서는 아무도 기다리지 않는다"** → 읽기와 쓰기가 서로를 기다리지 않을 뿐, 같은 행을 고치는 두 트랜잭션은 충돌한다.
- **"2단계 로킹이면 교착상태가 없다"** → 2단계 로킹은 직렬 가능한 결과를 보장하지만, 서로의 잠금을 기다리는 교착상태는 따로 찾아 풀어야 한다.
