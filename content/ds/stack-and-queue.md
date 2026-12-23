---
slug: stack-and-queue
building: ds
title: 스택·큐와 덱
type: panel
flagship: false
difficulty: 1
concepts: [stack-abstract-data-type, queue-abstract-data-type, double-ended-queue]
status: published
sort_order: 3
config:
  steps:
    - title: "1단계: 나중에 넣은 것이 먼저, 스택"
      body: "스택은 접시 쌓기와 같다. 맨 위에 넣고(**push**) 맨 위에서 꺼낸다(**pop**). A, B, C를 넣고 하나 꺼내면 C가 나온다. 이어서 D를 넣고 두 번 꺼내면 D, B가 나온다. 이 규칙을 **LIFO**(Last In, First Out)라고 한다."
    - title: "2단계: 먼저 온 것이 먼저, 큐"
      body: "큐는 매표소의 줄과 같다. 뒤에 서고(**enqueue**) 앞에서 나간다(**dequeue**). A, B, C를 넣고 하나 꺼내면 A가 나온다. 이 규칙을 **FIFO**(First In, First Out)라고 한다. 프린터 대기열이 이런 모양이고, CPU의 준비 큐도 FCFS나 라운드 로빈으로 스케줄링할 때는 이렇게 움직인다."
    - title: "3단계: 스택으로 괄호 검사하기"
      body: "`{[()]}`를 왼쪽부터 읽는다. 여는 괄호는 push하고, 닫는 괄호가 나오면 pop해서 **짝이 맞는지** 본다. 끝까지 읽었을 때 스택이 비어 있으면 올바르다. `([)]`는 `)`를 만났을 때 맨 위가 `[`라서 틀렸음을 알 수 있다."
    - title: "4단계: 배열로 큐를 만드는 요령, 원형 큐"
      body: "배열 앞에서 하나 꺼낼 때마다 모두 당기면 O(n)이다. 대신 앞 위치 `front`와 다음에 넣을 위치 `rear`만 옮기고, 끝에 닿으면 `(i + 1) % 크기`로 처음으로 돌아간다. 칸이 5개이고 `front = 3`, `rear = 1`이면 원소는 `(1 - 3 + 5) % 5 = 3`개(3, 4, 0번 칸)다."
    - title: "5단계: 양쪽이 열린 덱"
      body: "**덱**(deque)은 앞과 뒤 모두에서 넣고 뺄 수 있다. 한쪽만 쓰면 스택, 넣는 쪽과 빼는 쪽을 다르게 쓰면 큐가 된다. 파이썬에서 큐가 필요하면 맨 앞을 뺄 때 O(n)이 드는 `list.pop(0)` 대신 `collections.deque`의 `popleft()`를 쓴다."
sources:
  - { title: "Stack (abstract data type) - Wikipedia", url: "https://en.wikipedia.org/wiki/Stack_(abstract_data_type)", license: "CC BY-SA 4.0" }
  - { title: "Queue (abstract data type) - Wikipedia", url: "https://en.wikipedia.org/wiki/Queue_(abstract_data_type)", license: "CC BY-SA 4.0" }
  - { title: "Double-ended queue - Wikipedia", url: "https://en.wikipedia.org/wiki/Double-ended_queue", license: "CC BY-SA 4.0" }
misconceptions:
  - id: list-pop-front-is-constant
    text: "배열로 만든 목록에서 맨 앞을 꺼내는 것은 맨 뒤를 꺼내는 것과 똑같이 빠르다"
    config:
      steps:
        - title: "앞이 비면 모두 당긴다"
          body: "원소 10개의 맨 앞을 꺼내면 나머지 **9개를 한 칸씩** 당겨야 순서가 유지된다. 맨 뒤를 꺼낼 때는 아무것도 옮기지 않는다."
        - title: "원소가 많아지면"
          body: "10만 개를 앞에서부터 모두 꺼내면 이동 횟수가 약 50억 번에 이른다. 원형 큐나 덱은 한 번에 O(1)이다."
  - id: circular-queue-empty-and-full-look-different
    text: "원형 큐는 front와 rear가 같은지만 보면 비었는지 가득 찼는지 항상 구분할 수 있다"
    config:
      steps:
        - title: "두 상태가 겹친다"
          body: "원소를 모두 꺼내도 `front == rear`, 모든 칸을 채워 한 바퀴를 돌아도 `front == rear`다. 두 위치만으로는 구분할 수 없다."
        - title: "흔한 두 가지 해결"
          body: "**한 칸을 항상 비워** `(rear + 1) % 크기 == front`를 가득 찬 상태로 정하거나, **원소 수를 따로** 센다."
quizzes:
  - id: q1
    kind: choice
    body: "빈 스택에 push A, push B, push C, pop, push D, pop, pop을 차례로 했다. 꺼낸 순서는?"
    choices: ["A, B, C", "C, D, B", "C, B, A", "C, D, A"]
    answer: "C, D, B"
    hints:
      - "첫 번째 pop을 할 때 맨 위에 있는 것은 무엇인가요?"
      - "C를 꺼내면 A, B가 남습니다. 여기에 D를 넣은 뒤 두 번 꺼내 보세요."
      - "정답은 C, D, B입니다. 마지막에는 A만 스택에 남습니다."
    explanation: "A, B, C를 넣은 뒤 첫 pop에서 C가 나온다. 남은 A, B 위에 D를 올리고 두 번 꺼내면 맨 위의 D, 그다음 B가 나온다. 스택은 언제나 남아 있는 것 중 가장 나중에 넣은 것을 꺼낸다."
    concepts: [stack-abstract-data-type]
    golden_bell_ok: true
  - id: q2
    kind: choice
    body: "원소가 n개인 일반 배열 목록에서 순서를 유지하며 맨 앞 원소를 제거할 때의 시간 복잡도는?"
    choices: ["O(1)", "O(log n)", "O(n)", "O(n²)"]
    answer: "O(n)"
    hints:
      - "맨 앞 칸이 비면 나머지 원소들은 어떻게 해야 할까요?"
      - "남은 n - 1개의 원소를 한 칸씩 앞으로 당겨야 합니다."
      - "정답은 O(n)입니다. 이동해야 하는 원소 수가 n에 비례합니다."
    explanation: "배열 목록은 0번부터 빈틈없이 채워져 있어야 하므로 맨 앞을 지우면 나머지를 모두 당긴다. 그래서 큐를 만들 때는 앞 위치만 옮기는 원형 큐나 덱을 써서 O(1)로 처리한다."
    misconception: list-pop-front-is-constant
    concepts: [queue-abstract-data-type]
    golden_bell_ok: true
  - id: q3
    kind: ox
    body: "모든 칸을 다 쓰는 원형 큐에서는 front와 rear가 같다는 사실만으로 큐가 비었는지 가득 찼는지 알 수 없다."
    answer: true
    hints:
      - "빈 큐에 칸 수만큼 원소를 넣으면 rear는 어디에 도착할까요?"
      - "rear가 한 바퀴를 돌아 다시 front와 만납니다. 비어 있을 때의 모습과 비교해 보세요."
      - "정답은 참(O)입니다. 두 상태 모두 front == rear라서 한 칸을 비우거나 원소 수를 따로 세야 합니다."
    explanation: "비어 있을 때도, 가득 차 한 바퀴를 돌았을 때도 front와 rear는 같다. 구분하려면 한 칸을 항상 비워 두거나 원소 수를 저장한다."
    misconception: circular-queue-empty-and-full-look-different
    concepts: [queue-abstract-data-type]
    golden_bell_ok: true
---

## 개념 소개

스택과 큐는 값을 넣고 꺼내는 위치를 제한한 자료구조다. 할 수 있는 일을 줄였는데도 널리 쓰이는 이유는, 제한 덕분에 꺼내는 순서가 분명해지고 모든 작업을 O(1)에 할 수 있기 때문이다. 스택은 가장 최근의 것부터, 큐는 가장 오래된 것부터 다룬다. 둘은 무엇을 할 수 있는지를 정한 추상 자료형이므로 배열로도 연결 리스트로도 만들 수 있다.

## 스택이 쓰이는 곳

되돌아가야 하는 일에는 스택이 어울린다. 함수를 호출하면 돌아올 위치와 지역 변수가 호출 스택에 쌓이고, 함수가 끝나면 맨 위부터 사라진다. 재귀가 너무 깊어지면 이 공간이 넘쳐 스택 오버플로가 난다. 편집기의 실행 취소, 괄호 검사, 수식 계산, 깊이 우선 탐색도 가장 최근에 한 일로 돌아가는 구조라 스택을 쓴다. 재귀 함수는 스택을 직접 관리하는 반복문으로 바꿔 쓸 수 있다.

## 큐가 쓰이는 곳

도착한 순서대로 공정하게 처리해야 하거나, 만드는 쪽과 처리하는 쪽의 속도가 다를 때는 큐를 쓴다. 웹 서버가 시간이 오래 걸리는 일을 작업 큐에 넣고 바로 응답하면, 뒤에서 일꾼 프로세스가 차례로 꺼내 처리한다. 너비 우선 탐색에서 가까운 정점부터 방문하는 순서를 지켜 주는 것도 큐다. 들어오는 속도가 처리하는 속도보다 계속 빠르면 큐가 끝없이 길어지므로, 실제 시스템에서는 최대 길이를 정하고 넘칠 때 어떻게 할지도 함께 설계한다.

## 원형 큐의 구현

원형 큐는 배열의 끝과 처음이 이어져 있다고 생각한다. 꺼낼 때는 `front`를, 넣을 때는 `rear`를 한 칸 옮길 뿐 원소는 움직이지 않는다. 주의할 점은 비어 있을 때와 가득 찼을 때가 모두 `front == rear`라는 것이다. 한 칸을 비워 두면 식이 간단해지지만 칸이 5개인 배열에 4개까지만 담을 수 있다. 원소 수를 따로 세면 모든 칸을 쓰는 대신 값을 하나 더 관리한다. 키보드 입력이나 네트워크 카드의 버퍼처럼 크기가 정해진 곳에서 이 구조를 자주 볼 수 있다.

## 자주 하는 오해

- **"배열의 앞에서 꺼내나 뒤에서 꺼내나 같다"** → 앞에서 꺼내면 나머지를 모두 당겨야 해서 O(n)이다. 큐에는 원형 큐나 덱을 쓴다.
- **"front와 rear가 같으면 빈 큐다"** → 모든 칸을 쓰는 원형 큐에서는 가득 찬 상태도 똑같이 보인다. 한 칸을 비우거나 원소 수를 센다.
