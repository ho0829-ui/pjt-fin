---
slug: graph-traversal
building: ds
title: 그래프 탐색 BFS와 DFS
type: panel
flagship: false
difficulty: 2
concepts: [graph-abstract-data-type, breadth-first-search, depth-first-search]
status: published
sort_order: 6
config:
  steps:
    - title: "1단계: 점과 선으로 나타내기"
      body: "연구실 6곳 A~F가 복도로 이어져 있다. 복도는 `A-B, A-C, B-D, B-E, C-F, E-F` 6개다. 점을 **정점**, 선을 **간선**이라고 한다. 이웃 목록으로 쓰면 A: B, C / B: A, D, E / C: A, F / D: B / E: B, F / F: C, E다."
    - title: "2단계: 두 가지 저장 방법"
      body: "**인접 행렬**은 정점 × 정점 크기의 표에 연결 여부를 적는다. 두 정점의 연결을 O(1)에 확인하지만 공간이 V²만큼 든다. **인접 리스트**는 이웃만 적어 V + E에 비례하는 공간을 쓴다. 간선이 적은 그래프에는 인접 리스트가 알맞다."
    - title: "3단계: 가까운 곳부터, BFS"
      body: "**너비 우선 탐색**은 **큐**를 쓴다. A를 넣고, 꺼낼 때마다 처음 보는 이웃을 넣는다. 방문 순서는 `A → B → C → D → E → F`(이웃은 알파벳 순). A에서 1칸 거리인 B, C를 모두 본 다음에 2칸 거리인 D, E, F를 본다."
    - title: "4단계: 갈 수 있는 데까지, DFS"
      body: "**깊이 우선 탐색**은 **스택**이나 재귀를 쓴다. 한 길로 끝까지 가고 막히면 되돌아온다. 같은 그래프의 방문 순서는 `A → B → D → E → F → C`다. D에서 막혀 B로 돌아온 뒤 E로 가고, F를 거쳐 C에 도착한다."
    - title: "5단계: 최단 경로는 누가 찾나"
      body: "A에서 F까지 BFS가 찾은 경로는 `A-C-F`로 간선 **2개**다. DFS가 처음 도착한 경로는 `A-B-E-F`로 **3개**다. BFS는 거리 순서로 방문하므로 간선의 길이가 모두 같을 때 **최단 경로**를 보장한다. 길이가 다르면 데이크스트라 같은 알고리즘이 필요하다."
sources:
  - { title: "Breadth-first search - Wikipedia", url: "https://en.wikipedia.org/wiki/Breadth-first_search", license: "CC BY-SA 4.0" }
  - { title: "Depth-first search - Wikipedia", url: "https://en.wikipedia.org/wiki/Depth-first_search", license: "CC BY-SA 4.0" }
  - { title: "Graph (abstract data type) - Wikipedia", url: "https://en.wikipedia.org/wiki/Graph_(abstract_data_type)", license: "CC BY-SA 4.0" }
misconceptions:
  - id: dfs-finds-shortest-path
    text: "DFS로 목적지에 처음 도착했을 때의 경로가 최단 경로다"
    config:
      steps:
        - title: "먼저 도착해도 멀 수 있다"
          body: "예시 그래프에서 DFS는 `A-B-E-F`로 F에 도착한다. 간선이 3개다. 하지만 `A-C-F`라는 2개짜리 길이 있다."
        - title: "순서가 거리를 보장하지 않는다"
          body: "DFS는 깊이 들어가는 순서로 방문하므로 먼저 도착했다는 사실이 가깝다는 뜻이 아니다. 간선 길이가 같으면 **BFS**로 찾는다."
  - id: bfs-shortest-with-any-weights
    text: "간선마다 거리가 달라도 BFS로 최단 거리를 구할 수 있다"
    config:
      steps:
        - title: "칸 수와 거리는 다르다"
          body: "A–F 직통 도로가 100km이고 A–C가 10km, C–F가 10km라고 하자. BFS는 간선이 1개인 **직통 100km**를 먼저 찾는다. 실제 최단은 20km다."
        - title: "알맞은 도구"
          body: "간선 길이가 0 이상이면 **데이크스트라**, 음수 간선이 있으면 **벨먼-포드** 알고리즘을 쓴다."
quizzes:
  - id: q1
    kind: choice
    body: "간선이 A-B, A-C, B-D, B-E, C-F, E-F인 그래프를 A에서 BFS로 탐색한다. 이웃을 알파벳 순서로 방문할 때 방문 순서는?"
    choices: ["A, B, C, D, E, F", "A, B, D, E, F, C", "A, C, F, E, B, D", "A, B, E, F, C, D"]
    answer: "A, B, C, D, E, F"
    hints:
      - "A에서 간선 1개로 갈 수 있는 정점은 무엇인가요? 그 정점들을 언제 방문할까요?"
      - "큐에 B, C를 넣고 B를 꺼내면 D, E가 뒤에 섭니다. 아직 C가 앞에 있습니다."
      - "정답은 A, B, C, D, E, F입니다. 거리 1인 B, C를 모두 본 뒤 거리 2인 D, E, F를 봅니다."
    explanation: "큐의 상태는 [A] → [B, C] → [C, D, E] → [D, E, F] 순서로 바뀐다. 먼저 넣은 것을 먼저 꺼내므로 가까운 정점부터 방문한다. A, B, D, E, F, C는 같은 그래프의 DFS 순서다."
    concepts: [breadth-first-search]
    golden_bell_ok: false
  - id: q2
    kind: ox
    body: "가중치가 없는 그래프에서 DFS로 목적지에 처음 도착한 경로는 항상 간선 수가 가장 적은 경로다."
    answer: false
    hints:
      - "한 길로 끝까지 들어가다가 우연히 목적지를 만났다면, 그 길이 가장 짧다고 말할 수 있을까요?"
      - "가까운 정점부터 차례로 방문하는 탐색은 DFS가 아니라 BFS입니다."
      - "정답은 거짓(X)입니다. DFS는 돌아가는 길로 먼저 도착할 수 있습니다."
    explanation: "DFS는 깊이 들어가는 순서로 방문하므로 먼저 찾은 경로가 더 길 수 있다. 가중치가 없는 그래프에서 최단 경로를 보장하는 것은 거리 순서로 방문하는 BFS다."
    misconception: dfs-finds-shortest-path
    concepts: [depth-first-search]
    golden_bell_ok: true
  - id: q3
    kind: choice
    body: "정점이 10,000개이고 간선이 20,000개인 그래프를 저장할 때, 메모리를 훨씬 적게 쓰는 방법과 그 이유는?"
    choices:
      - "인접 행렬, 정점 수에만 비례하기 때문"
      - "인접 행렬, 간선이 적을수록 작아지기 때문"
      - "인접 리스트, 정점 수의 제곱에 비례하기 때문"
      - "인접 리스트, 정점 수와 간선 수의 합에 비례하기 때문"
    answer: "인접 리스트, 정점 수와 간선 수의 합에 비례하기 때문"
    hints:
      - "인접 행렬은 연결되지 않은 정점 쌍의 칸도 필요할까요?"
      - "인접 행렬은 10,000 × 10,000 = 1억 칸이 필요합니다. 실제 간선은 20,000개뿐입니다."
      - "정답은 인접 리스트, 정점 수와 간선 수의 합에 비례하기 때문입니다."
    explanation: "인접 행렬은 간선 수와 관계없이 V² = 1억 칸을 쓴다. 인접 리스트는 정점마다 목록 하나와 간선 항목(무방향이면 간선당 2개, 40,000개)만 저장한다. 간선이 정점 쌍의 수에 가까울 만큼 많거나 연결 여부를 매우 자주 확인한다면 인접 행렬이 나을 수 있다."
    concepts: [graph-abstract-data-type]
    golden_bell_ok: false
---

## 개념 소개

그래프는 대상과 대상 사이의 관계를 점과 선으로 나타내는 자료구조다. 지도의 교차로와 도로, 사람과 친구 관계, 웹 페이지와 링크, 과목과 선수 과목이 모두 그래프다. 간선에 방향이 있으면 방향 그래프, 거리나 비용 같은 값이 붙으면 가중치 그래프라고 한다. 트리는 순환이 없고 모두 연결된 특별한 그래프다. 그래프 탐색은 한 정점에서 출발해 갈 수 있는 모든 정점을 빠짐없이, 그리고 한 번씩만 방문하는 방법이다.

## 방문 표시가 필요한 이유

트리와 달리 그래프에는 순환이 있을 수 있다. 예시에서 A, B, E, F, C는 한 바퀴를 이루므로 방문한 곳을 기억하지 않으면 끝없이 돈다. 그래서 정점마다 방문 여부를 표시한다. BFS에서는 큐에서 꺼낼 때가 아니라 **넣을 때** 표시하는 것이 좋다. 꺼낼 때 표시하면 F처럼 여러 이웃을 가진 정점이 큐에 여러 번 들어갈 수 있다. 결과는 맞더라도 메모리를 낭비하고, 거리나 이전 정점을 기록하는 코드에서는 잘못 덮어쓰는 실수로 이어지기 쉽다.

## 두 탐색의 비용

인접 리스트를 쓰면 BFS와 DFS는 모두 정점마다 한 번, 간선마다 많아야 두 번 확인하므로 O(V + E)다. 시간은 같지만 메모리를 쓰는 모양이 다르다. BFS는 같은 거리에 있는 정점을 모두 큐에 담으므로 넓게 퍼진 그래프에서 큐가 커진다. DFS는 지금까지 들어온 길을 기억하므로 깊은 그래프에서 스택이 커지고, 재귀로 구현하면 호출 깊이 제한에 걸릴 수 있다.

## 어떤 탐색을 쓸까

가까운 순서가 중요하면 BFS를 쓴다. 최소 이동 횟수, 친구의 친구 찾기, 미로의 최단 거리가 여기에 속한다. 구조를 끝까지 파고들어야 하면 DFS를 쓴다. 순환이 있는지 확인하기, 선수 과목의 순서를 정하는 위상 정렬, 가능한 조합을 모두 시도하는 백트래킹이 대표적이다. 단순히 갈 수 있는지만 확인하거나 연결된 덩어리의 수를 셀 때는 어느 쪽을 써도 된다.

## 자주 하는 오해

- **"DFS로 먼저 찾은 길이 가장 짧다"** → DFS는 돌아가는 길로 먼저 도착할 수 있다. 간선의 길이가 모두 같을 때 최단 경로를 보장하는 것은 BFS다.
- **"BFS는 어떤 그래프에서도 최단 거리를 준다"** → BFS가 세는 것은 간선의 개수다. 간선마다 길이가 다르면 데이크스트라 같은 알고리즘을 써야 한다.
