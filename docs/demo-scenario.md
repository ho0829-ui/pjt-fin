# 발표 시연 시나리오 (12/24 발표 · 12/23 리허설·백업 영상)

> 7분 안팎의 시연 대본이다. **시연은 live AI로 하고, 문제가 생기면 mock으로 바꾼다**(3.1절).
> 아래 명령은 2026-12-22에 실제로 실행해 확인했다. 데이터 준비는 작업 슬롯 1(mock), live 임베딩·조교·전환은 작업 슬롯 2에서 확인했다. 확인하지 못한 것에는 `<!-- 미확인 -->`을 달았다.
> 관련 문서: [`README.md`](../README.md) · [`docs/handoff-checklist.md`](handoff-checklist.md) · [`docs/spec/05-screens.md`](spec/05-screens.md) · [`docs/spec/06-ai.md`](spec/06-ai.md)

## 1. 시연 흐름 (약 7분)

| # | 시간 | 화면 | 누를 것 | 보여 줄 요점 | 평가 항목 |
|---|---|---|---|---|---|
| 1 | 0:00–0:30 | S01 랜딩 `/` | 첫 화면 → "캠퍼스로 가기"(로그인하지 않아도 캠퍼스가 열린다) | 서비스 한 줄 소개. 2.6절로 회차를 만들어 뒀다면 골든벨 예정 배너(실시간 기능 예고)도 가리킨다 | NF1304 |
| 2 | 0:30–0:50 | S02 로그인 `/login` | 주소창에 `/campus/terminal/onboarding` → **"로그인"** → 시연 계정으로 로그인. 로그인하면 3번 문답이 바로 열린다 | 이메일·비밀번호 + Google 버튼, JWT + refresh 쿠키 회전(새로고침해도 유지) | F1306, NF1307 |
| 3 | 0:50–1:10 | T7 관심사 문답 `/campus/terminal/onboarding` | 관심 연구동 "운영체제" → 목표 → 수준 선택 → "저장하고 시작하기". **저장하면 지도로 나온다.** 오른쪽 아래 **"연구원 단말기"**를 눌러 홈을 연다 | 3문항 답이 추천 초기 가중치(`InterestProfile`)가 된다. 단말기 홈의 **"오늘의 추천"**에 운영체제 실험이 먼저 나오는 것을 보여 준다(한 장씩 보인다. 마우스를 올리면 나오는 ‹ › 버튼이나 아래 점으로 넘긴다) | F1301 |
| 4 | 1:10–1:40 | S10 캠퍼스 지도 `/campus` | 운영체제 연구동 핀 또는 건물 클릭(카메라가 다가간 뒤 약 1초 만에 들어간다) | 차와 사람이 움직이는 3D 캠퍼스, 낮밤 전환(웹 전체가 바뀜), 연구동/시설 핀·공사 부지, 지도 아래 건물 목록 | F1307 |
| 5 | 1:40–2:10 | S12 3D 연구실 `/labs/os` | **가운데 원형 책상**(또는 오른쪽 목록의 대표 카드) 클릭 → "실험 시작" | 연구동마다 다른 3D 방, 품질 단계 표시, "2D 목록으로 보기" 대체 | F1308, NF1311 |
| 6 | 2:10–3:40 | S13 실험 `/experiments/cpu-scheduling` | ① 설명을 한 장 보여 주고 실험대 위 **"예측 퀴즈 풀기 →"** → ② 예측 퀴즈 q1에서 **"SJF"를 골라 일부러 틀림**, q2 "퀀텀 4", q3 "X"(세 문제를 다 골라야 ③이 열린다) → ③ 시뮬레이터에서 FCFS·SJF 비교 → **RR → "끝까지"** | 설명→예측→조작→결과 4단계, **푸는 만큼 채워지는 연구실**(②에서 4/8까지. ③에서는 시뮬레이터에 가린다), 진행 자동 저장. 예측한 답은 ④에서 채점된다 | F1309, F1310 |
| 7 | 3:40–4:40 | S13 ③ 조작 단계의 조교 패널 | RR 결과가 보이는 상태에서 **오른쪽 위 "조교에게 묻기"로 조교를 열고** **"SJF가 더 짧을 줄 알았는데, 왜 RR의 평균 대기 시간이 더 짧게 나왔어요?"**를 1단계(되묻기) → 2단계(개념 힌트) → 3단계("정답 보기" 확인 버튼)로 보낸다 | 글자가 보통 2~4초 안에 흘러나옴(SSE), 지금 화면의 간트 차트를 읽고 답함, 출처 실험 절, 남은 질문 수. 자세한 것은 1.1절 | F1311, NF1308 |
| 8 | 4:40–5:20 | S13 ④ 결과 → S14 `/experiments/cpu-scheduling/result` | **조교를 닫고** "④ 결과 확인하기" → **다 채워진 연구실(8/8)을 한 번 더 가리킨다** → 오른쪽 칸을 맨 아래로 내려 "다음 실험 추천 보기" → S14를 아래로 내려 추천 카드의 이유 문구를 **가리키기만 한다**(누르면 S14를 떠난다) | 채점·해설, 지도교수 안내, **다음 실험 추천 + 이유 문구**(첫 카드 "프로세스와 스레드 – 프로세스를 끝냈으니 다음은 PCB와 프로세스 상태 전이"), 관련 강의 영상. 이 채점에서 오답이 지도교수 분석으로 넘어간다 | F1301, F1302 |
| 9 | 5:20–5:50 | T3 과제함 `/campus/terminal/assignments` | S14 추천 카드 바로 위의 **"단말기 과제함 보기 →"**(또는 지도의 "연구원 단말기" → "과제") → 방금 생긴 오개념 과제 → "과제 시작" | 오답 → Celery 지도교수 → 오개념 재현 설정으로 S13(`?assignment=`) 열기, 오늘 복습(SM-2) | F1312, F1314 |
| 10 | 5:50–6:30 | S27 글쓰기 → S26 글 상세 | S13 "이 실험 질문하기" → 시뮬레이터 상태가 첨부된 글쓰기 → **아래로 내려 첨부를 보여 준 뒤** "올리기" → 상세에서 댓글·관련 실험 추천 | 커뮤니티 + 추천(`context=post`), DOMPurify 정화 | F1303, F1301, NF1307 |
| 11 | 6:30–6:50 | S23 학회장 `/conference` → S30 프로필 `/researchers/:nickname` | 좋아요 순 정렬 → 샘플 연구원(예: `커널탐험가`) 프로필 → 팔로우 | 실험 설정 공유·좋아요, 팔로우가 추천 신호(0.15)가 됨 | F1303 |
| 12 | 6:50–7:10 | S20 내 연구실 `/my-lab` | 위쪽 닉네임 클릭 → 진행도·풀이 기록 확인 | 오늘 한 실험·퀴즈가 기록으로 남음 | F1315 |

- **시간**: 리허설에서 화면을 기다린 시간은 모두 30~40초였다. 말하고 읽는 시간까지 더하면 7분 40초~8분 20초로 어림한다(사람이 말하며 재지는 않았다). 줄이려면 10번의 제목과 본문을 메모장에 적어 두고 붙여 넣는다. 그래도 모자라면 11번의 프로필·팔로우를 뺀다.
- **Google 로그인은 시연하지 않는다**(2026-12-23 결정). 버튼은 가리키기만 한다. `.env`에 키가 없으면 "Google 로그인을 지금 쓸 수 없어요."가 나온다.
- 대강당(골든벨)은 아직 없는 화면이다. 핀은 다른 시설과 똑같이 보이지만 누르면 안내만 뜨므로 누르지 않는다. 관제실은 열려 있다(1.3절).
- (선택) 11번에서 학회장 카드를 누르면 제출한 설정 그대로 시뮬레이터가 열린다(S28). 샘플 5개가 모두 0.3초 안에 열리고 로그인하지 않아도 실행된다. "RR 퀀텀 1 vs 4: 문맥 교환 비용이 …"가 S13에서 본 CPU 스케줄링과 이어서 설명하기 좋다(평균 반환 시간이 퀀텀 1은 57.75, 퀀텀 4는 27.25).
- (선택) 도서관 `/library`에서 "교착 상태"를 검색하면 실험 문서와 위키백과 개념이 함께 나온다. 조교와 같은 검색 모듈을 쓴다.
- 내 연구실은 지도 핀이나 위쪽 닉네임으로 연다. 단말기 홈의 "내 연구실" 앱은 요약 화면이고, 한 번 더 눌러야 S20이 열린다.
- **단말기 "설정"은 시연 중에 열지 않는다.** 계정 이메일이 보인다. 시간이 남으면 "지식 노선도"를 보여 준다.
- S12·S13·S14에서 지도로 돌아갈 때는 "홈" → 확인 창의 **"홈으로 돌아가기"**까지 두 번 누른다.
- 5번의 연구실은 가구가 다 있고 6번은 빈 방에서 시작한다. "학습할수록 연구실이 채워져요"라고 한마디 붙인다. 6번 ①의 주황 "다음 →"은 설명 다음 장으로 가는 버튼이다(모두 5장).
- **`cpu-scheduling`을 끝낸 적이 있는 계정은 연구실이 처음부터 다 채워져 있다.** 채워지는 모습을 보여 주려면 이 실험을 끝내지 않은 계정으로 시연한다(2.5절).
- 5번은 15초 안에 넘어간다. 컴퓨터가 바쁘면 20초쯤 뒤 품질이 "낮음"으로 내려가고 "화면이 다소 느리게 동작하고 있어요" 띠가 뜬다. 뜨면 **"유지"**를 누른다. 띠가 있는 동안 방이 조금 아래로 밀리므로 책상 한가운데를 누른다. 연구실 안에서는 낮밤을 바꾸지 않는다(3D를 다시 불러온다).
- 캠퍼스 위쪽 안내 띠의 "첫 실험 시작"은 누르지 않는다. S12를 건너뛰고 S13으로 바로 간다.
- 5번에서 "2D 목록으로 보기"를 눌러 보여 줬다면 **"3D로 보기"로 되돌려 둔다.** 고른 값이 브라우저에 저장되어 다음에도 2D로 열린다.
- 네 연구동 모두 실험이 6개씩 열려 있다(모두 24개). 대표 실험은 데이터베이스가 "인덱스 실험실", 자료구조가 "해시 테이블 실험실"이고, 가운데 기물을 누르면 카드가 열린다.
- 추천 이유는 "OO을 끝냈으니 다음은 (아직 끝내지 않은 첫 개념)"으로 나온다. 대본대로 `cpu-scheduling`을 끝내면 "프로세스와 스레드"(PCB와 프로세스 상태 전이), "시스템 콜과 커널 모드"(커널 모드와 사용자 모드), "동기화와 교착 상태"(스레드와 메모리 공유 모델), "가상 메모리와 페이지 교체"(가상 메모리와 페이징) 순서로 보인다. 다섯째와 여섯째는 "인덱스 실험실"과 "해시 테이블 실험실"이고 "다음 단계로 도전해 보기 좋은 실험이에요"가 붙는다.
- (선택) 시간이 남으면 **지도 → 네트워크 연구동 → 대표 실험** "URL을 치면 일어나는 일"(`/experiments/url-journey`)을 열어 두 번째 시뮬레이터를 보여 준다. S14 추천 카드에는 나오지 않는다. 시연 계정으로는 이 실험을 미리 끝내지 않는다.
- 8번 채점의 오답은 지도교수 과제를 새로 만든다. 워커가 떠 있으면 1초 안에 생긴다(슬롯 2 확인: 0.5초). 카드에는 "퀴즈에서 'SJF' 선택지를 골랐어요. 과제 실험은 알고리즘 SJF 설정으로 열려요."가 보인다. 워커가 늦으면 미리 만들어 둔 과제(2.5절)로 9번을 진행한다.
- S13을 다시 열면 ① 설명부터 시작한다. 10번의 "이 실험 질문하기"는 ③·④에만 있으므로, 9번에서 "과제 시작"으로 연 S13에서 이어 간다. 과제로 열면 예측 퀴즈가 1문제뿐이다. 하나 고르고 ③에서 "끝까지"를 누른 뒤 "이 실험 질문하기"를 누른다. 시간이 빠듯하면 라운지 `/lounge`에서 샘플 글을 열어 보여 준다.

### 1.1 조교 질문 (live, 7번)

질문 문장은 메모장에 미리 적어 두고 붙여 넣는다. 보내면 입력칸이 비워지므로 **단계마다 같은 질문을 다시 붙여 넣는다.** 자료 검색은 그때 보낸 문장으로만 하므로 "정답 알려 줘"처럼 짧게 쓰지 않는다.

| 단계 | 기대하는 답 | 발표자가 할 말 |
|---|---|---|
| 1 되묻기 | **되묻는 질문 1~2개만.** "P2·P3·P4가 언제 처음 CPU를 잡는지 SJF와 RR을 비교해 볼까요?"처럼 간트 차트에서 볼 곳을 묻는다. 이유·정답·수치는 말하지 않는다 | "답 대신 볼 곳을 되물어요" |
| 2 개념 힌트 | 비선점 SJF와 **호위 효과**, RR의 퀀텀 | "개념과 관찰할 지점을 알려 줘요" |
| 3 정답 보기 | RR(퀀텀 2) **4.0**, 비선점 SJF **9.75**. "SJF가 항상 최소"는 모두 동시에 도착할 때만 맞다는 설명 | "6번에서 틀린 오개념을 바로잡아요" |

- live 측정(2026-12-22, 슬롯 2, PR #80을 포함한 main, 질문 11개, 모두 성공)

| 단계 | 첫 글자 | 답이 끝날 때까지 | 토큰(입력 + 출력) |
|---|---|---|---|
| 1 되묻기 | 1.9~2.4초 | 2.4~3.0초 | 약 2,300 |
| 2 개념 힌트 | 1.2~1.3초 | 2.7~3.2초 | 약 2,500 |
| 3 정답 보기 | 1.3~1.4초 | 3.7~4.5초 | 약 2,900 |
| ai-proxy를 띄운 직후 첫 질문 | 2.0~4.9초 | 2.8~5.6초 | – |

- 같은 날 밤 리허설에서는 더 느렸다. 첫 글자까지 1.7~4.2초, 서버를 띄운 직후 첫 질문은 6.3초였다. 질문 임베딩 응답이 0.4~2.5초로 들쭉날쭉했다. 12/23 메인 폴더 리허설에서는 첫 글자가 3.1초·2.0초·2.9초, 답이 끝날 때까지 3.7초·3.5초·4.5초였다. 발표에서는 "2~4초"라고 말한다.

- 같은 대화에서 1 → 2 → 3단계로 올리는 순서를 두 번 확인했다(화면 1번, API 1번). 두 번 모두 1단계는 질문만 했고, 2·3단계는 이전 대화가 있어도 정상으로 답했다. 한 번 도는 데 약 7,800토큰이다.
- 1단계 답 5개가 모두 질문뿐이었다. 3단계 수치(4.0, 9.75)와 간트 시각은 실험 자료와 맞았다.
- **3단계는 "정답 보기" 확인을 먼저 누르고 질문을 보낸다.** 확인 전에 보내면 앞 단계로 답이 오고 남은 질문 수가 1 줄어든다.
- 출처 5개 중 4개는 `cpu-scheduling`, 1개는 "가상 메모리와 페이지 교체"의 "자주 하는 오해" 절이다. 답 내용에는 섞이지 않았다.
- 자료에 없는 계산을 표로 풀어 달라고 하지 않는다. 결론이 맞아도 표 안의 표시가 틀린 때가 있었다(FIFO 4프레임 질문).
- 답은 매번 문장이 다르다. 예비 질문은 "RR이 왜 SJF보다 빠를 수 있나요?"다.
- **다른 연구동의 내용은 묻지 않는다.** 조교는 지금 있는 연구동의 자료에서만 찾는다. 운영체제 실험에서 TCP를 물으면 근거를 찾지 못한다.
- 같은 연구동의 다른 실험 내용을 물으면 관련 자료로 답한다. `cpu-scheduling` 화면에서 "교착 상태에서 순환 대기가 뭐예요?"는 출처 5개 중 4개, "스레싱은 왜 생기고 어떻게 줄여요?"는 5개 중 2개가 해당 실험이었고, 답도 맞았다.
- **질문은 ③에서 RR을 "끝까지" 돌린 뒤에 한다.** ①·②처럼 시뮬레이터를 만지기 전에 하는 첫 질문은 의미 캐시 대상이다. 리허설에서 같은 질문(띄어쓰기·대소문자·끝 부호만 다른 것 포함)을 했다면 저장된 답이 흘러나오지 않고 한 번에 나온다. 낱말이나 숫자가 다르면 새로 답한다.
- **"인덱스 실험실"에서 물을 때는 숫자를 넣는다.** 범위 조회를 "끝까지" 돌린 뒤 **"1% 범위 조회에서 상대 소요 시간이 전체 스캔은 1,000인데 인덱스는 왜 4,048이에요?"**라고 묻는다. 숫자 없이 "왜 더 느려요?"라고 물으면 3단계 답이 "단정하긴 어려워요"로 흐려진다(조교는 이 화면의 상대 소요 시간을 받지 못한다).

### 1.2 (선택) AI 지도교수 에이전트

본 대본 9번의 과제는 **규칙으로** 만든 것이다. LLM을 쓰지 않으므로 "AI가 판단했다"고 말하지 않는다. AI가 도구를 골라 쓰는 모습은 아래 문항으로 따로 보여 준다. 1분쯤 더 걸리므로 질의응답용으로 준비해 둔다.

1. 네트워크 연구동 → "TCP 연결 제어와 혼잡 제어" → 예측 퀴즈 1번 `min(cwnd, rwnd)`, 2번 `O`, 3번은 **"다음 연결의 TCP 3-way 핸드셰이크를 생략하기 위해"**(오답)를 고른다.
2. ④ 결과 → S14에서 **"단말기 과제함 보기 →"**를 누른다. "지도교수가 과제를 준비하고 있어요"가 보이다가 새로고침 없이 카드가 들어온다. 과제는 3.7~8.8초에 생겼다. 새로고침하거나 주소로 들어가면 저절로 갱신되지 않는다.
3. 카드의 오개념과 안내 문구를 읽는다. 시간이 되면 "과제 시작"으로 ③의 새 설명 카드까지 보여 준다(① 설명을 지나고 ② 퀴즈 세 문제를 모두 다시 골라야 한다). 15초를 넘기면 예비 계정으로 넘어간다.
4. 에이전트가 한 일은 터미널에서 아래 명령으로 보여 준다. 단계별 시간·토큰이 표로 나온다. **"오답을 읽고, 설명 카드를 만들어 검증한 뒤, 과제를 배정한다"**고 설명한다. 학습 기록을 찾아보는 도구도 있지만 거의 쓰지 않으므로 그렇게 말하지 않는다.

```bash
cd backend && LLM_MODE=live uv run python manage.py shell <<'PY'
from apps.advisor.models import AgentRun

r = AgentRun.objects.filter(status="completed", tokens__gt=0).order_by("-id").first()
print(f"\n지도교수 에이전트 실행 #{r.id} · {r.status} · {r.tokens:,} 토큰")
for s in r.steps:
    print(f'{s["step"]:>2}  {"AI  " if s["tokens"] else "서버"}  {s["tool"]:<24}{s["ms"]:>6} ms {s["tokens"]:>6} tok  {s["output"]}')
PY
```

- 미리 할 일: 시연 계정의 TCP 과제를 T3에서 "완료로 표시"해 둔다. 같은 과제가 진행 중이면 새 과제가 생기지 않는다. 예비 계정에는 같은 과제를 만들어 둔다.
- 평가(2026-12-23, live, AI가 판정): 14개 문항의 오답 28개에서 오개념이 28번 모두 고른 답과 맞았다(고치기 전 16번). 이 문항은 7번 모두 맞았다.
- **청중이 고른 오답으로 할 때는 T3 카드까지만 보여 준다.** 설명 카드는 미리 읽어 본 문항에서만 연다. 평가한 문항은 아래 14개이고, 한 실험에서 한 번만 된다(다시 하려면 먼저 "완료로 표시").
  - 1번: 트랜잭션과 ACID, 그래프 탐색 BFS와 DFS, DNS 질의와 캐싱, OSI 7계층과 TCP/IP 모델, 동기화와 교착 상태
  - 2번: 프로세스와 스레드, 시스템 콜과 커널 모드, 가상 메모리와 페이지 교체
  - 3번: 트랜잭션과 ACID, 그래프 탐색 BFS와 DFS, HTTP와 HTTPS의 동작 원리, TCP 연결 제어와 혼잡 제어, 파일 시스템과 아이노드
  - 나중에 공개한 9개 실험(#117)에도 AI를 쓰는 문항이 10개 있다. **3개만 live로 해 봤고 2개는 고른 답과 맞았으나 1개("배열과 연결 리스트" 1번)는 오개념 문장이 어긋났다.** 시연에서는 쓰지 않는다.
- Django 관리자 화면으로는 보여 주지 않는다. 계정 이메일이 보인다.

### 1.3 (선택) 관제실에서 캐시 효과 보여 주기

관리자 계정과 `.env`의 `CONTROL_ROOM_DEMO=1`이 있어야 "캐시 끄기"가 보인다. 없으면 지표만 보여 준다.

1. **1분 전에** 지도 → 관제실(`/control-room`)로 들어가 "요청 보내 보기"를 10초마다 한 번씩 누르고, 화면을 맨 아래로 내려 둔다. 들어간 직후에는 "웹 (ASGI)"이 0대로 보일 수 있다. 10초쯤 뒤 1대로 바뀐다.
2. "요청 보내 보기" → "캐시가 켜져 있을 때 30번의 중앙값이에요."
3. 60초로 "캐시 끄기" → 바로 "요청 보내 보기" → 두 숫자를 나란히 비교한다. 잴 때마다 1.6~3.9배로 다르므로 **화면에 나온 배수를 읽는다**(2026-12-23, 로컬).
4. 몇 번 더 누르며 **적중률 그래프**를 가리킨다. 30초쯤이면 뚜렷하게 떨어진다. **p95는 가리키지 않는다.** 1분을 채워도 캐시를 끈 직후 약 25초는 오히려 더 낮게 보일 수 있다.

- 관제실을 나가면 잰 값과 그래프가 사라진다. 캐시는 끈 채로 나가도 시간이 되면 저절로 켜진다.

### 1.4 (선택) 관리자 화면

관리자로 로그인하면 위쪽에 "관리자" 링크가 보인다. "학회 검수"에서 제출물을 "학회 검수"에서 제출물을 채택하면 학회장과 라운지에 바로 뜬다. 확인 창의 "채택하기"까지 두 번 누른다. "토론 글 보기"를 누르면 라운지 글로 바로 간다. 채택은 되돌릴 수 없다.. 채택은 되돌릴 수 없다.

- **"콘텐츠 동기화"의 "지금 동기화"는 발표 전과 발표 중에 누르지 않는다.** ai-proxy만 mock이면 경고 없이 시작되고, live로 만든 검색 자료가 지워진다.
- "골든벨 회차"에는 시작 버튼이 없다. 만든 회차는 취소할 수 없고 24시간 전부터 배너에 뜨므로 시험 삼아 만들지 않는다.
- "AI 연결 상태"의 점검은 누를 때마다 GMS를 최대 5번 부른다.

## 2. 시연 전 준비 (새 DB 기준, 순서대로)

명령은 저장소 루트에서 시작한다. 포트는 메인 체크아웃 기본값(백엔드 8000, ai-proxy 8001, 웹 5173)이다. 작업 슬롯에서는 `.env`의 `BACKEND_PORT`·`AI_PROXY_PORT`·`WEB_PORT`를 따른다.

### 2.1 인프라·데이터

```bash
# 1) Postgres(pgvector)·Redis·Mailpit — 메인 체크아웃에서 머신당 1벌
docker compose up -d

# 2) DB·콘텐츠·데이터 (backend/)
cd backend && uv sync --locked
uv run python manage.py migrate
uv run python manage.py sync_content
uv run python manage.py loaddata fixtures/concepts.json fixtures/concept_links.json \
  fixtures/videos.json fixtures/community.json
```

- 확인 결과(슬롯 1)
  - `sync_content`: `status=ok … experiments=+24 … questions=+72 … errors=0`
  - `loaddata`: `Installed 2618 object(s) from 4 fixture(s)`. 개념 579 + 출처 579, 선후 관계 925, 영상 354, 커뮤니티 181개다(임시 DB에서 확인).
  - 이미 데이터를 넣은 DB는 `sync_content` 뒤에 `concepts.json`·`concept_links.json`·`videos.json` 3개만 다시 넣는다. 이때는 `Installed 2437 object(s) from 3 fixture(s)`가 나온다. 그다음 2.8절의 영상 정리 명령을 한 번 돌린다. `community.json`은 다시 넣지 않는다.
- **순서를 지킨다.** `concept_links.json`(58개)과 `videos.json`(71개)은 `sync_content`가 만드는 실험 연계 개념을 참조한다. `community.json`의 학회 제출물은 `sync_content`가 만드는 실험 타입을 참조한다.
- **`community.json`은 새 DB에 한 번만 적재한다.** 다시 적재하면 샘플 글의 좋아요·댓글 수가 fixture 값으로 되돌아간다. 그러면 리허설 중 눌린 실제 좋아요 행과 어긋난다(슬롯 1에서 확인: 다시 적재한 뒤 `like_count` 1, 실제 좋아요 2).
- `FIXTURE_DIRS` 설정이 없으므로 `loaddata`에는 `fixtures/…` 경로를 그대로 쓴다.

### 2.2 AI 프록시와 임베딩

```bash
# 3) GMS 연결 점검 (ai-proxy/) — .env의 GMS 설정을 쓴다
cd ai-proxy && uv sync --locked
LLM_MODE=live uv run python -m app.check                              # 5항목 PASS

# 4) ai-proxy (새 터미널, ai-proxy/) — 시연 기본은 live
LLM_MODE=live uv run uvicorn app.main:app --host 127.0.0.1 --port 8001
curl -s http://127.0.0.1:8001/health      # {"status":"ok","llm_mode":"live",...}

# 5) RAG 임베딩 (backend/) — loaddata 뒤, ai-proxy가 live로 떠 있을 때 실행
cd backend && LLM_MODE=live uv run python manage.py embed_content --dry-run   # 만들 청크 수만 확인
cd backend && LLM_MODE=live uv run python manage.py embed_content
```

- `app.check` 확인 결과: 5항목 모두 PASS, 약 5초. GMS를 최대 5번 부르며 일일 예산에는 넣지 않는다.
- live `embed_content` 확인 결과: 공개 실험 24개면 실험 청크 115 + 개념 요약 579 = **694개**다. 실험 15개일 때 처음부터 만드니 649개에 261,352토큰, 약 14초였고(2026-12-22, 슬롯 1), 실험 9개를 더한 뒤에는 새 청크 45개만 만들어 11,497토큰, 3초였다(2026-12-23, 메인 DB). 이 토큰은 일일 예산에 넣지 않는다.
- **실험을 새로 공개하면 live로 한 번 더 돌린다.** 하지 않으면 새 실험에서 조교가 찾을 자료가 없다. `.env`의 `INTERNAL_API_TOKEN`이 비어 있으면 403으로 실패하고 "AI 서비스에 일시적으로 연결할 수 없어요"라고만 나온다.
- 한 번 만든 뒤에는 바뀐 청크만 다시 만든다. 시연 당일에는 `--dry-run`이 `created=0 deleted=0`인지만 본다.
- `embed_content`는 `collected` 개념 요약 청크도 함께 임베딩한다. 그래서 `loaddata`보다 뒤에 둔다.
- 어떤 모델로 임베딩할지는 명령의 `LLM_MODE`가 아니라 **떠 있는 ai-proxy의 모드**가 정한다. `embed_content`는 지금 모델과 다른 청크를 지우고 다시 만든다.
- **ai-proxy가 mock일 때 `embed_content`를 돌리지 않는다. 관리자 콘텐츠 동기화(`POST /api/v1/admin/content/sync`)도 하지 않는다.** live 청크가 지워져, live로 돌아올 때 약 15~30초·26만 토큰을 다시 써야 한다.

### 2.3 서버 실행 (각각 새 터미널)

```bash
cd backend && LLM_MODE=live uv run python -m config.daphne_server -b 127.0.0.1 -p 8000 config.asgi:application
cd backend && LLM_MODE=live uv run celery -A config worker -l info    # 지도교수·메일
cd backend && LLM_MODE=live uv run celery -A config beat -l info        # 조회수 반영·추천 유사도 재계산 (없어도 시연 가능)
cd frontend && pnpm install --frozen-lockfile && pnpm dev               # 또는 2.7절 preview
```

- Celery beat 확인 결과(슬롯 2): 조회수 반영(30초마다)과 골든벨 재정산(60초마다) 작업이 워커에서 오류 없이 돌았다. 매시 정각 추천 유사도 재계산과 자정 정리는 기다려 보지 않았다. <!-- 미확인 -->
- `LLM_MODE`는 환경 변수가 `.env`보다 우선한다(`load_dotenv(override=False)`). `.env`를 고치지 않고 위처럼 앞에 붙여 모드를 정한다.
- **ai-proxy와 백엔드의 `LLM_MODE`는 항상 같게 둔다.** 어긋나면 조교가 제대로 답하지 못한다(3.1절).
- **Celery 워커가 없으면 지도교수 과제가 생기지 않는다.** 오답은 큐에 쌓였다가 워커가 뜨면 처리된다.

### 2.4 시연용 계정

비밀번호는 문서·화면·녹화에 남기지 않는다. 아래 스니펫은 비밀번호를 입력받기만 한다.

```bash
cd backend && uv run python manage.py shell -c "
import getpass
from django.utils import timezone
from apps.accounts.models import User
u = User.objects.create_user(email='demo@example.com', password=getpass.getpass('비밀번호: '), nickname='시연연구원')
u.email_verified_at = timezone.now()
u.save()
print(u.id, u.nickname, u.email_verified_at is not None)"
```

- 이메일 인증 완료 상태로 만든다. AI 조교·지도교수는 인증된 계정만 쓸 수 있다.
- 화면으로 가입(S03)해도 된다. 그때는 Celery 워커가 떠 있어야 인증 메일이 Mailpit(`http://localhost:8025`)에 도착한다.
- 계정을 바꾸려면 S10 `/campus` 위쪽 닉네임 옆 **로그아웃**을 누른다. 끝나면 첫 화면(`/`)으로 간다. 단말기 설정에서도 로그아웃할 수 있고, 이때는 설정 화면에 남는다. "로그아웃하지 못했어요" 알림이 뜨면 아직 로그인된 상태이니 다시 누른다.

### 2.5 지도교수 과제·오늘 복습 미리 만들기

시연 중 6번 오답과 별개로, 과제함(9번)이 비어 보이지 않게 과제 하나를 미리 만든다.

> 아래처럼 미리 만들면 `cpu-scheduling`이 진행되거나 완료된 계정이 되어 6번의 연구실이 빈 방에서 시작하지 않는다. **채워지는 모습을 보여 줄 거면 이 절은 건너뛰고** 9번에서 새로 생기는 과제만 쓴다. 이때 예비로 과제가 있는 계정을 하나 더 만들어 둔다.

1. 시연 계정으로 S13 `cpu-scheduling`의 예측 퀴즈 **q2에서 "퀀텀 1"**을 고른다(오답, 오개념 `small-quantum-always-better`).
2. Celery 워커가 떠 있으면 몇 초 안에 과제가 생긴다(확인: `advisor.run_for_attempt … succeeded`).
3. 워커 없이 바로 만들려면 아래를 실행한다.

```bash
cd backend && LLM_MODE=live uv run python manage.py shell -c "
from apps.quizzes.models import QuizAttempt
from apps.advisor.services import run_for_attempt
a = QuizAttempt.objects.filter(user__email='demo@example.com', is_correct=False).order_by('-id').first()
print(run_for_attempt(a.id))"
# → AttemptRunResult(status=COMPLETED, …, assignment_id=…)
```

4. (선택) T3 "오늘 복습할 개념"을 채우려면 복습 일정을 오늘로 당긴다. SM-2 첫 간격이 1일이라 그대로 두면 0개로 보인다.

```bash
cd backend && uv run python manage.py shell -c "
from django.utils import timezone
from apps.advisor.models import ReviewSchedule
print(ReviewSchedule.objects.filter(user__email='demo@example.com').update(next_review_at=timezone.now()))"
```

- 문항에 연결된 오개념이 있으면 **live에서도 LLM을 부르지 않고 규칙으로** 과제를 만든다(슬롯 2 확인: `tokens` 0). `cpu-scheduling`의 q1·q2·q3에는 모두 오개념이 연결돼 있어, GMS가 멈춰도 9번은 그대로 된다.
- 연결된 오개념이 없는 문항은 live에서만 LLM 지도교수가 처리하고, mock에서는 건너뛴다. 공개 문항 72개 중 24개가 여기에 든다. 그중 먼저 공개한 14개를 live로 40번 돌려 모두 과제가 생겼고 중앙값 5.3초였다(2026-12-23). 보여 주려면 1.2절을 따른다.

### 2.6 골든벨 예정 배너

```bash
cd backend && uv run python manage.py gb_create_demo        # 회차 id 출력, 시작 시각 = 지금
# 배너는 진행 중 회차, 시작 시각이 지난 지 2시간 이내인 예정 회차, 24시간 안에 시작할 예정 회차만 보인다.
# 발표 시각에 맞춰 시작 시각을 옮긴다(아래는 지금부터 1시간 뒤).
uv run python manage.py shell -c "
from datetime import timedelta
from django.utils import timezone
from apps.goldenbell.models import GbEvent
ev = GbEvent.objects.filter(status='scheduled').order_by('-id').first()
ev.scheduled_at = timezone.now() + timedelta(hours=1)
ev.save(update_fields=['scheduled_at', 'updated_at'])
print(ev.id, ev.scheduled_at)"
```

- `gb_create_demo`는 `DEBUG=1`이거나 `--force`일 때만 동작한다.
- 확인 결과: S10·S01에 "골든벨 08:41 시작 예정 · CS 캠퍼스 데모 골든벨" 배너가 보인다. 골든벨 화면(G1~G7)은 아직 없어서 예정 회차 배너에는 이동 버튼이 없다. 보여 주기만 한다.

### 2.7 리허설 점검 (시연 30분 전)

- [ ] `curl -s http://127.0.0.1:8000/api/v1/campus/map` → 200
- [ ] `curl -s http://127.0.0.1:8001/health` → `"llm_mode":"live"`
- [ ] `embed_content --dry-run`(2.2절) → `model=text-embedding-3-large`, `created=0 deleted=0`
- [ ] 아래 명령으로 오늘 쓴 예산과 시연 계정의 질문 수를 본다. "조교에게 묻기"로 연 조교 패널에는 "오늘 남은 질문 N / 30"이 보이고 "목업 모드" 배지가 **없어야** 한다.
- [ ] 시연 계정으로 로그인 → 새로고침 2번 → 로그인 유지
- [ ] 시연할 브라우저로 `/campus`와 `/labs/os`를 한 번씩 미리 연다. 3D는 맨 처음 한 번만 3~4초 걸리고, 그 뒤에는 1~2초다(M2, 빌드 기준).
- [ ] **컴퓨터가 잠자기로 들어가지 않게 둔다.** 잠자기에 들어가면 OrbStack도 멈춰 DB와 Redis가 응답하지 않는다. 포트는 열려 있어서 켜진 것처럼 보인다. 완전히 깨우면 저절로 돌아온다(2026-12-23 확인). 깨운 뒤에는 `docker ps`가 바로 나오는지, 첫 항목의 `/campus/map`이 200인지 다시 본다.
- [ ] **다른 프로그램을 모두 끄고 `/labs/os`를 30초 켜 둔다.** 품질이 "높음"으로 남는지 본다. 화면 녹화를 할 거면 녹화를 켠 채로 본다. "낮음"으로 내려가면 연구실 장면을 짧게 하거나 "2D 목록으로 보기"도 준비해 둔다.
- [ ] 전원을 연결하고, 창은 1440×900 이상, 확대율은 100%로 둔다. 골든벨 배너 때문에 캠퍼스 아래쪽 핀이 잘리면 배너를 닫는다.
- [ ] **낮과 밤 중 하나를 정해 오른쪽 위 해·달 버튼으로 골라 둔다.** 고른 적이 없으면 06~18시에는 낮, 그 밖에는 밤으로 웹 전체가 열린다. 고른 값은 브라우저와 포트마다 계속 남는다.
- [ ] **발표 노트북을 프로젝터(없으면 외부 모니터)에 연결하고 `/campus`를 7분 켜 둔다.** 차가 계속 움직이는지 본다. 출력은 60Hz로 둔다.
- [ ] **시연용 과제를 새로 만든다.** 문구는 과제를 만들 때 저장되므로, PR #80 전에 만든 과제에는 옛 문구가 남아 있다. 같은 오개념의 과제가 "진행 중"이면 새 과제가 생기지 않는다(확인함).
  - T3에서 예전 과제와 리허설에서 생긴 q1(SJF) 과제를 "완료로 표시"한다. 그래야 9번에서 "방금 생긴 과제"가 나온다.
  - 그다음 2.5절대로 q2 과제를 하나 만든다. 카드에 "선택지를 골랐어요 … 설정으로 열려요"가 보이면 새 문구다.
- [ ] S14에 추천 카드가 보인다.
- [ ] Celery 워커 로그에 오류가 없다.
- [ ] **ai-proxy를 띄운 뒤 준비용 질문을 하나 보낸다.** 직후 첫 질문은 첫 글자까지 4~6초 걸릴 때가 있다. 단말기 조교(`/campus/terminal/ta`)에서 대본과 다른 질문(예: "교착 상태에서 순환 대기가 뭐예요?")을 보낸다. 서버를 다시 띄웠다면 다시 한 번 보낸다.
- [ ] **1단계 의미 캐시를 확인한다**(아래 명령, 읽기만 한다). 최신 코드로 띄운 뒤 시연에 쓸 DB에서 돌린다. `0 행`이면 된다.
- [ ] mock 전환 명령(3.1절)을 메모장에 적어 둔다.

```bash
cd backend && LLM_MODE=live uv run python manage.py shell -c "
from django.conf import settings
from apps.accounts.models import User
from apps.assistant import guards
from apps.common.redis import get_redis
u = User.objects.get(email='demo@example.com')
print('예산', get_redis().get(guards.ai_budget_key()) or 0, '/', settings.AI_DAILY_BUDGET_TOKENS or '제한 없음')
print('질문', guards.used_today(u.id), '/', settings.AI_USER_DAILY_LIMIT, '· 분당', settings.AI_USER_RPM or '제한 없음')"
# → 예산 66167 / 제한 없음
#   질문 17 / 30 · 분당 10
```

```bash
cd backend && LLM_MODE=live uv run python manage.py shell -c "
from django.db import connection
with connection.cursor() as c:
    c.execute('''SELECT s.id, e.slug, s.embed_model, s.hit_count, s.created_at, s.question, s.answer
      FROM assistant_semanticcache s JOIN labs_experiment e ON e.id = s.experiment_id
      WHERE s.hint_level = 1 AND s.embed_model <> 'mock'
        AND s.expires_at > now() AND s.created_at >= e.updated_at
      ORDER BY e.slug, s.created_at''')
    rows = c.fetchall()
print(len(rows), '행')
for row in rows: print(row)"
# → 0 행
```

- **예전 코드로 조교를 쓴 적이 있는 DB는 최신 main을 받은 뒤 캐시를 한 번 만료시킨다**(아래 명령). 그러지 않으면 예전 프롬프트로 만든 3단계 답이 최대 7일 동안 나올 수 있다. 행은 지우지 않고 만료 시각만 지금으로 바꾼다.

```bash
cd backend && uv run python manage.py shell -c "
from django.utils import timezone
from apps.assistant.models import SemanticCache
now = timezone.now()
print(SemanticCache.objects.filter(expires_at__gt=now).update(expires_at=now), '행 만료')"
```

- 행이 나오면 `answer`를 읽는다. 설명이나 정답이 들어 있으면 예전 프롬프트로 만든 답이고, 만든 지 7일까지 다시 나올 수 있다. 지울지는 팀에서 정한다. 지우지 않더라도 1.1절대로 RR을 "끝까지" 돌린 뒤 물으면 캐시를 쓰지 않는다.

- 하루 예산(`AI_DAILY_BUDGET_TOKENS`)이 비어 있거나 0이면 제한이 없다. 값이 있으면 시연 1회(약 7,800토큰)와 리허설 횟수를 합친 것보다 넉넉한지 본다. mock으로 물어본 토큰도 같은 예산에 더해진다.
- 질문 한도는 계정마다 하루 30번(`AI_USER_DAILY_LIMIT`), 1분에 10번(`AI_USER_RPM`)이다. 캐시로 나온 답과 mock 답도 1번으로 센다. 하루 예산과 하루 질문 수는 KST 자정에 0부터 다시 센다. 당일 리허설을 많이 하면 다른 계정으로 한다.

### 2.8 이미 쓰던 DB를 시연용으로 올리기

예전에 데이터를 넣은 DB는 지우지 않고 이 순서로 올린다. 서버와 Celery 워커는 먼저 모두 끈다.

> 2026-12-23에 보니 메인 체크아웃의 `campus_v2`는 계정도 콘텐츠도 없는 빈 DB였다. **비어 있으면 이 절 대신 2.1절을 그대로 한다**(`community.json`까지 4개, 2618개). 아래 명령에서 `sync_content`가 `experiments=+24`로 나오면 빈 DB였다는 뜻이다.

```bash
# 0) 되돌릴 수 있게 백업 (저장소 밖에 둔다. 계정 이메일이 들어 있으니 공유하지 않는다)
docker exec campus-postgres pg_dump -U app -Fc campus_v2 > ~/campus_v2-before-demo.dump

# 1) 코드 (저장소 루트)
git switch main && git pull --ff-only

# 2) DB와 콘텐츠 (backend/) — community.json은 다시 넣지 않는다
cd backend && uv sync --locked
uv run python manage.py migrate
uv run python manage.py sync_content                       # errors=0
uv run python manage.py loaddata fixtures/concepts.json fixtures/concept_links.json fixtures/videos.json
                                                           # Installed 2437 object(s) from 3 fixture(s)
# 3) ai-proxy를 live로 띄우고(2.2절) /health가 "llm_mode":"live"인지 본 뒤에 임베딩
LLM_MODE=live uv run python manage.py embed_content        # 끝나면 --dry-run이 created=0 deleted=0

# 4) 화면 (frontend/)
cd ../frontend && pnpm install --frozen-lockfile && pnpm build
```

5. `loaddata`는 옛 행을 지우지 않는다. 바꾼 강의 영상의 옛 행을 정리한다. **먼저 수만 센다.** 12/22에 넣은 DB라면 13이 나온다. 다른 수면 따로 넣은 영상이 있다는 뜻이니 멈추고 확인한다.

```bash
cd backend && uv run python manage.py shell -c "
import json
from apps.labs.models import Video
keep = {(x['fields']['concept'][0], x['fields']['youtube_id']) for x in json.load(open('fixtures/videos.json'))}
old = [v for v in Video.objects.select_related('concept') if (v.concept.slug, v.youtube_id) not in keep]
print(len(old), [v.title[:30] for v in old])
# 수가 맞으면 아래 줄의 주석을 풀고 한 번 더 실행한다
# print(Video.objects.filter(pk__in=[v.pk for v in old]).delete())"
```

6. 2.7절의 캐시 만료 명령을 한 번 실행한다.
7. 2.3절대로 서버를 띄우고, 새 계정으로 1절의 5~9번을 한 번 해 본다.

## 3. live·mock 전환과 비상 대책

### 3.1 live → mock 전환

**바꾸는 때**: 첫 글자가 **8초** 넘게 안 나오거나 "지금 조교에 연결할 수 없어요" 또는 "예상하지 못한 응답을 받았어요"가 두 번 이어질 때. 답을 기다리는 중이면 "멈추기"를 누른다. ai-proxy는 첫 글자를 최대 25초까지 기다리므로 끝까지 기다리지 않는다.

1. ai-proxy 터미널에서 `Ctrl+C` → `LLM_MODE=mock`으로 다시 실행
2. 백엔드 터미널에서 `Ctrl+C` → `LLM_MODE=mock`으로 다시 실행
3. `/health`가 `"llm_mode":"mock"`인지 확인
4. 브라우저는 **새로고침하지 않고** 질문을 다시 보낸다.

```bash
cd ai-proxy && LLM_MODE=mock uv run uvicorn app.main:app --host 127.0.0.1 --port 8001
cd backend && LLM_MODE=mock uv run python -m config.daphne_server -b 127.0.0.1 -p 8000 config.asgi:application
```

- **걸리는 시간**: 두 서버를 함께 내리고 다시 응답할 때까지 보통 2~3초다(슬롯 2에서 1.5~2.7초, 한 번은 약 10초). 명령을 손으로 입력하는 시간까지 1분 안으로 잡는다.
- **`embed_content`는 다시 돌리지 않는다.** live 청크를 그대로 두고 mock으로 물어도 1·2·3단계 답과 출처가 모두 나왔다. mock은 키워드 검색만 쓰기 때문이다.
- **ai-proxy만 바꾸면 안 된다.** 백엔드가 live로 남으면 어떤 질문에도 "[목업 응답] 지금은 목업 모드라 실제 AI 답변 대신 안내 문장을 보여 드려요…"만 나온다(확인함).
- 화면은 이어진다: 로그인과 대화가 그대로이고, 연결 실패로 못 보낸 질문은 입력칸에 남는다. 전환 뒤 첫 답부터 "목업 모드" 배지가 보인다.
- mock 답은 미리 적어 둔 힌트라 어떤 질문을 해도 q1(RR과 SJF) 이야기가 나온다. **1.1절 질문만 한다.**
- 본 대본만 할 때는 Celery 워커를 다시 띄우지 않아도 된다. 9번의 과제는 LLM을 쓰지 않는다(2.5절). 1.2절은 mock에서 할 수 없으므로 건너뛴다.
- live로 돌아갈 때도 두 서버를 `LLM_MODE=live`로 다시 띄우면 된다. 그사이 mock으로 `embed_content`를 돌리지 않았다면 재임베딩은 필요 없다.

### 3.2 상황별 대처

| 상황 | 대처 |
|---|---|
| 기본 | **live로 시연한다.** 준비는 2.2~2.3절 |
| GMS가 느리거나 실패 | 3.1절대로 mock으로 바꾼다. 스트림을 시작하기 전에 실패하면 안내와 "다시 시도"가, 답하는 도중에 실패하면 오류와 기본 힌트(`fallback_hint`)가 나온다 |
| 예산 초과 화면을 보여 주려면 | ai-proxy를 `LLM_MODE=mock LLM_MOCK_SCENARIO=budget_exceeded`로, 백엔드를 `LLM_MODE=mock`으로 다시 띄운다. 확인 결과: SSE `error` 이벤트 1개(`AI_BUDGET_EXCEEDED` + `fallback_hint`)가 오고, 사용 횟수는 환불된다(남은 횟수 그대로). 보여 준 뒤 둘 다 `LLM_MODE=live`로, `LLM_MOCK_SCENARIO` 없이 다시 띄운다 |
| 네트워크가 끊김 | **live 조교가 멈추므로 바로 3.1절대로 mock으로 바꾼다.** 앱·DB·Redis·mock AI는 모두 로컬이라 그대로 동작한다. 함께 끊기는 것: Google 로그인, YouTube 영상·썸네일(S14 강의 영상). 이메일 로그인으로 진행하고, 영상 부분은 말로 넘긴다 |
| 시연 중 로그아웃됨 | **브라우저 하나에는 작업 슬롯 하나만 연다.** 쿠키는 포트를 구분하지 않아서, 다른 슬롯이 같은 `localhost`에서 로그인하면 refresh 쿠키가 덮어써져 새로고침 때 로그아웃됐다(#74에서 슬롯 1 이상은 쿠키 이름을 나눔). 시연은 메인 체크아웃(슬롯 0) 하나만 띄운 전용 프로필로 한다. 로그아웃되면 다시 로그인하고 같은 단계부터 잇는다 |
| S13에서 새로고침함 | "이어서 하기"를 누른다. 고른 예측 답과 시뮬레이터 상태가 되살아나고 ④에서 채점된다. 연구실 완성도는 새로고침 전보다 줄어 보일 수 있지만(예: 4/8 → 2/8) ④까지 가면 8/8이 된다. 답을 고른 지 3초가 안 됐다면 그 답은 사라지므로 ②에서 다시 고른다. 과제로 연 S13은 답을 되살리지 않는다 |
| 3D가 안 뜸 | 캠퍼스는 정지 그림과 핀이 그대로 보이므로 핀을 눌러 진행한다. S12는 "2D 목록으로 보기"로 바꾸거나 오른쪽 목록에서 고른다 |
| 화면이 "준비 중" | 아직 만들지 않은 화면이다. 뒤로 가서 1절 순서로 잇고, 필요하면 README 2절의 구현 정도 표로 설명한다 |

## 4. 백업 영상 녹화 체크리스트 (12/23)

- [ ] 해상도 1920×1080, 브라우저 창 최대화, 확대율 100%(글자가 작으면 110%로 고정하고 녹화 내내 유지)
- [ ] OS·메신저 알림 끄기(방해 금지), 북마크 바·다른 탭·확장 프로그램 아이콘 숨기기
- [ ] 개발자 도구 닫기. 주소창에 `localhost` 포트가 보이는 것은 괜찮다
- [ ] 시연 전용 브라우저 프로필 사용. 자동 완성에 개인 이메일·비밀번호가 뜨지 않게 한다. 비밀번호는 녹화 중 입력하지 않는다(미리 로그인)
- [ ] **빌드 판단: `pnpm build` + `pnpm preview --port <WEB_PORT> --strictPort`를 권장한다.** 확인 결과: preview도 `/api` 프록시와 SPA 경로(`/campus` 새로고침)가 동작한다. 개발 서버와 달리 HMR 재연결·개발용 콘솔 경고가 없다. 화면에 "DEV" 표시가 따로 나오지는 않으므로 dev 서버로 녹화해도 결과는 같다. preview는 프런트를 고치면 다시 빌드해야 한다
- [ ] **live로 녹화한다.** "조교에게 묻기"로 패널을 열어 "목업 모드" 배지가 없는지 보고 시작한다. 조교 답이 마음에 들지 않으면 "새 대화"로 7번만 다시 찍는다
- [ ] 데이터: 2절 순서로 만든 DB, 골든벨 회차 시작 시각을 녹화 시각 기준으로 다시 옮김(2.6)
- [ ] 낮밤을 발표와 같게 맞춘다(2.7절). 저녁에 고르지 않고 열면 밤이다
- [ ] 1절 순서대로 한 번에 찍고, 실패 구간만 다시 찍는다. 7분 안팎
