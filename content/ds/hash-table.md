---
slug: hash-table
building: ds
title: 해시 테이블 실험실
type: hash_table
flagship: true
difficulty: 2
concepts: [hash-table, hash-function, hash-collision, load-factor]
status: published
sort_order: 1
config:
  capacity: 8
  hash: mod
  collision: chaining
  max_load_factor: 0.75
  keys: [12, 7, 33, 21, 5]
sources:
  - { title: "Hash table - Wikipedia", url: "https://en.wikipedia.org/wiki/Hash_table", license: "CC BY-SA 4.0" }
  - { title: "Hash function - Wikipedia", url: "https://en.wikipedia.org/wiki/Hash_function", license: "CC BY-SA 4.0" }
misconceptions:
  - id: hash-always-constant-time
    text: "해시 테이블은 해시 함수가 무엇이든 항상 한 번에 값을 찾는다"
    config:
      hash: bad
  - id: no-collision-with-free-slots
    text: "빈칸이 충분히 남아 있으면 충돌은 일어나지 않는다"
    config:
      hash: mod
      keys: [8, 16, 24, 32]
  - id: collision-policy-does-not-matter
    text: "충돌을 어떻게 처리하든 확인하는 칸 수는 똑같다"
    config:
      hash: multiplicative
      collision: linear_probing
      keys: [8, 16, 24, 32, 40, 48]
quizzes:
  - id: q1
    kind: predict
    body: "칸이 8개인 테이블(체이닝)에 8의 배수 8, 16, 24, 32, 40, 48을 넣는다. 나머지 해시(mod)와 곱셈 해시(multiplicative) 중 충돌이 더 적은 것은?"
    choices: ["mod", "multiplicative", "같다"]
    answer: "multiplicative"
    hints:
      - "8의 배수를 칸 수 8로 나눈 나머지는 각각 얼마일까요?"
      - "나머지 해시는 키의 규칙이 칸 수와 겹치면 모두 같은 칸으로 몰립니다. 곱셈 해시는 키에 무리수를 곱해 소수 부분으로 칸을 정합니다."
      - "정답은 multiplicative입니다. mod는 여섯 키가 모두 0번 칸이라 충돌 5회, 곱셈 해시는 5·6·7번 칸에 둘씩 나뉘어 충돌 3회입니다."
    explanation: "mod는 8의 배수를 모두 0번 칸으로 보내 두 번째 키부터 전부 충돌한다(5회, 평균 탐색 길이 3.5). 곱셈 해시는 같은 키를 7·7·6·6·5·5번 칸으로 보내 충돌이 3회(평균 탐색 길이 1.5)로 줄어든다. 키에 규칙이 있을 때 칸 수의 배수와 겹치지 않도록 해시 함수나 칸 수를 고르는 일이 중요하다."
    misconception: no-collision-with-free-slots
    concepts: [hash-function, hash-collision]
    verify:
      metric: collisions
      pick: min
      variants:
        mod: { hash: mod, keys: [8, 16, 24, 32, 40, 48] }
        multiplicative: { hash: multiplicative, keys: [8, 16, 24, 32, 40, 48] }
      tie: "같다"
    golden_bell_ok: false
  - id: q2
    kind: predict
    body: "칸 8개, 곱셈 해시에서 키 8, 16, 24, 32, 40, 48을 차례로 넣는다. 체이닝과 선형 탐사 중 평균 탐색 길이가 더 짧은 것은?"
    choices: ["체이닝", "선형 탐사", "같다"]
    answer: "체이닝"
    hints:
      - "자리가 차 있을 때 옆 칸으로 밀려난 키는, 원래 그 칸으로 오려던 다른 키에게 어떤 영향을 줄까요?"
      - "선형 탐사는 찬 칸들이 이어 붙은 덩어리(군집)를 만들고, 그 덩어리에 걸린 키는 끝까지 건너가야 합니다. 체이닝은 다른 칸을 침범하지 않습니다."
      - "정답은 체이닝입니다. 충돌 횟수는 둘 다 3회지만 평균 탐색 길이는 체이닝 1.5, 선형 탐사 2.5입니다."
    explanation: "두 방식 모두 충돌은 3회다. 그러나 선형 탐사에서는 밀려난 키가 이웃 칸을 채워 32는 4칸, 48은 6칸을 확인해야 빈칸을 찾는다(평균 2.5). 체이닝은 같은 칸의 목록만 확인하므로 가장 긴 경우도 2칸이다(평균 1.5). 다만 선형 탐사는 이어진 메모리를 읽어 캐시에 유리하므로, 적재율이 낮으면 실제 속도는 더 빠를 수도 있다."
    misconception: collision-policy-does-not-matter
    concepts: [hash-collision]
    verify:
      metric: avg_probe
      pick: min
      variants:
        "체이닝": { hash: multiplicative, collision: chaining, keys: [8, 16, 24, 32, 40, 48] }
        "선형 탐사": { hash: multiplicative, collision: linear_probing, keys: [8, 16, 24, 32, 40, 48] }
      tie: "같다"
    golden_bell_ok: false
  - id: q3
    kind: ox
    body: "해시 테이블의 탐색은 어떤 키와 해시 함수를 쓰더라도 최악의 경우까지 O(1)이 보장된다."
    answer: false
    hints:
      - "모든 키가 같은 칸으로 몰리면 원하는 키를 찾기 위해 몇 개를 확인해야 할까요?"
      - "O(1)은 키가 고르게 퍼지고 적재율이 일정하게 유지될 때의 평균 이야기입니다."
      - "정답은 거짓(X)입니다. 모든 키가 한 칸에 몰리면 그 칸의 키를 차례로 확인해야 하므로 O(n)이 됩니다."
    explanation: "해시 테이블의 O(1)은 해시 함수가 키를 고르게 흩어 놓고 리해시로 적재율을 제한할 때의 평균 시간이다. 실험에서 해시 함수를 bad(항상 0번 칸)로 바꾸면 키 5개의 평균 탐색 길이가 1.2에서 3.0으로 늘고, 키가 많아질수록 계속 길어진다."
    misconception: hash-always-constant-time
    concepts: [hash-table]
    golden_bell_ok: true
---

## 개념 소개

해시 테이블은 키를 숫자로 바꿔 저장할 칸을 바로 계산하는 자료구조다. 사물함이 여러 개 있을 때 이름표를 하나씩 확인하는 대신, 이름을 넣으면 사물함 번호가 나오는 기계를 쓰는 것과 같다. 이 기계가 해시 함수이고 사물함이 버킷(칸)이다. 번호를 계산하는 시간은 저장된 키의 수와 관계가 없으므로 평균적으로 O(1)에 넣고 찾고 지울 수 있다. 파이썬의 `dict`, 자바의 `HashMap`, 자바스크립트의 `Map`이 이 방식을 쓴다. 다만 키의 종류는 칸 수보다 훨씬 많으므로 서로 다른 키가 같은 칸으로 가는 충돌을 피할 수 없고, 충돌을 어떻게 다루느냐가 성능을 좌우한다.

## 실험 방법

칸 수, 해시 함수, 충돌 처리 방식, 최대 적재율, 넣을 키를 정하고 키를 하나씩 넣어 본다. 해시 함수는 나머지(mod), 곱셈(multiplicative), 일부러 만든 나쁜 함수(bad, 항상 0번 칸) 세 가지다. 먼저 기본 키 5개를 넣어 21과 5가 같은 5번 칸에서 만나는 장면을 본다. 그다음 해시 함수를 bad로 바꿔 모든 키가 한 줄로 쌓이는 모습을 비교한다. 키를 8개로 늘리면 7번째 키를 넣을 때 적재율이 7 ÷ 8 = 0.875로 최대 적재율 0.75를 넘는다. 그 즉시 칸이 16개로 늘고 모든 키를 다시 넣으므로, 화면에는 늘어난 뒤의 적재율 0.44(7 ÷ 16)가 보인다.

## 관찰 포인트

충돌 횟수와 평균 탐색 길이를 구분해서 본다. 충돌은 처음 계산한 칸이 이미 차 있던 삽입의 횟수이고, 탐색 길이는 자리를 찾을 때까지 확인한 칸(체이닝에서는 목록의 항목) 수다. 8의 배수 6개를 곱셈 해시로 넣으면 체이닝과 선형 탐사의 충돌은 똑같이 3회지만 평균 탐색 길이는 1.5와 2.5로 다르다. 적재율, 곧 키 수를 칸 수로 나눈 값이 올라갈수록 두 방식의 차이가 어떻게 달라지는지도 살펴본다. 리해시가 일어나면 나머지 해시에서는 키마다 원래 칸에 남거나 8칸 뒤로 옮겨 간다. 기본 키 12는 4번에서 12번으로 옮기지만, 21과 5는 16으로 나눈 나머지도 똑같이 5라 계속 같은 칸에 있다. 칸을 늘린다고 모든 충돌이 사라지지는 않는다.

## 결과 해석

체이닝은 같은 칸에 온 키를 목록으로 이어 두므로 다른 칸에 영향을 주지 않는다. 선형 탐사는 다음 빈칸을 찾아 옆으로 이동하므로, 찬 칸이 이어진 덩어리가 생기고 덩어리가 길수록 더 빨리 자란다. 이를 1차 군집이라고 한다. 리해시는 칸 수를 2배로 늘려 적재율을 낮추는 작업이다. 한 번 일어날 때는 모든 키를 다시 넣어 O(n)이 들지만, 칸 수가 2배씩 커지면 다음 리해시까지의 간격도 2배로 벌어져 삽입 한 번의 평균 비용은 여전히 O(1)이다. 이렇게 드문 큰 비용을 전체 횟수로 나누어 보는 방법을 분할 상환 분석이라고 한다.

## 자주 하는 오해

- **"해시 테이블은 항상 O(1)이다"** → 키가 고르게 퍼질 때의 평균이다. 모든 키가 한 칸에 몰리면 O(n)이 된다. 외부 입력을 키로 쓰는 서버에서는 일부러 충돌을 일으키는 공격도 있어, 많은 언어가 실행할 때마다 달라지는 값을 해시에 섞는다.
- **"빈칸이 많으면 충돌하지 않는다"** → 키 8, 16, 24, 32는 칸 8개 중 절반만 채우지만 mod로는 모두 0번 칸이라 세 번 충돌한다.
- **"해시 테이블에 넣으면 키가 정렬된다"** → 칸 번호는 키의 크기 순서와 관계가 없다. 범위 조회나 정렬된 순회가 필요하면 균형 탐색 트리처럼 순서를 지키는 구조를 쓴다.
