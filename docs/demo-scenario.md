# 발표 시연 시나리오 (12/24 발표 · 12/23 리허설·백업 영상)

> 7분 안팎의 시연 대본이다. **시연은 live AI로 하고, 문제가 생기면 mock으로 바꾼다**(3.1절).
> 아래 명령은 2026-12-22에 실제로 실행해 확인했다. 데이터 준비는 작업 슬롯 1(mock), live 임베딩·조교·전환은 작업 슬롯 2에서 확인했다. 확인하지 못한 것에는 `<!-- 미확인 -->`을 달았다.
> 아직 병합되지 않은 화면에 기대는 단계는 **(PR #N 병합 후)**로 표시했다. 병합 전에 시연하면 그 화면은 "이 화면은 준비 중이에요"로 보인다.
> 관련 문서: [`README.md`](../README.md) · [`docs/handoff-checklist.md`](handoff-checklist.md) · [`docs/spec/05-screens.md`](spec/05-screens.md) · [`docs/spec/06-ai.md`](spec/06-ai.md)

## 1. 시연 흐름 (약 7분)

| # | 시간 | 화면 | 누를 것 | 보여 줄 요점 | 평가 항목 |
|---|---|---|---|---|---|
| 1 | 0:00–0:30 | S01 랜딩 `/` | 첫 화면 → "캠퍼스로 가기" | 서비스 한 줄 소개, 골든벨 예정 배너(실시간 기능 예고) | NF1304 |
| 2 | 0:30–0:50 | S02 로그인 `/login` | 시연 계정으로 로그인 | 이메일·비밀번호 + Google 버튼, JWT + refresh 쿠키 회전(새로고침해도 유지) | F1306, NF1307 |
| 3 | 0:50–1:10 | T7 관심사 문답 `/campus/terminal/onboarding` **(PR #66 병합 후)** | 관심 연구동 "운영체제", 목표, 수준 선택 → 저장 | 3문항 답이 추천 초기 가중치(`InterestProfile`)가 된다 | F1301 |
| 4 | 1:10–1:40 | S10 캠퍼스 지도 `/campus` | 운영체제 연구동 핀 클릭 | 조감도·연구동/시설 핀·공사 부지·골든벨 배너, 모바일은 건물 목록 | F1307 |
| 5 | 1:40–2:10 | S12 3D 연구실 `/labs/os` | "CPU 스케줄링 실험실"(대표) 실험대 선택 | 연구동 스킨, 품질 단계 표시, "2D 목록으로 보기" 대체 | F1308, NF1311 |
| 6 | 2:10–3:40 | S13 실험 `/experiments/cpu-scheduling` | ① 설명 → ② 예측 퀴즈 q1에서 **"SJF"를 골라 일부러 틀림**, q2 "퀀텀 4", q3 "X"(세 문제를 다 골라야 ③이 열린다) → ③ 시뮬레이터에서 FCFS·SJF 비교 → **RR → "끝까지"** | 설명→예측→조작→결과 4단계, 진행 자동 저장. 예측한 답은 ④에서 채점된다 | F1309, F1310 |
| 7 | 3:40–4:40 | S13 ③ 조작 단계의 조교 패널 | RR 결과가 보이는 상태에서 **"SJF가 더 짧을 줄 알았는데, 왜 RR의 평균 대기 시간이 더 짧게 나왔어요?"**를 1단계(되묻기) → 2단계(개념 힌트) → 3단계("정답 보기" 확인 버튼)로 보낸다 | 글자가 1~2초 안에 흘러나옴(SSE), 지금 화면의 간트 차트를 읽고 답함, 출처 실험 절, 남은 질문 수. 자세한 것은 1.1절 | F1311, NF1308 |
| 8 | 4:40–5:20 | S13 ④ 결과 → S14 `/experiments/cpu-scheduling/result` | "④ 결과 확인하기" → "다음 실험 추천 보기" → 추천 카드의 이유 문구를 짚고 카드 1개 클릭 | 채점·해설, 지도교수 안내, **다음 실험 추천 + 이유 문구**("프로세스를 끝냈으니 다음은 스레드와 메모리 공유 모델"), 관련 강의 영상. 이 채점에서 오답이 지도교수 분석으로 넘어간다 | F1301, F1302 |
| 9 | 5:20–5:50 | T3 과제함 `/campus/terminal/assignments` | 방금 생긴 오개념 과제 → "과제 시작" | 오답 → Celery 지도교수 → 오개념 재현 설정으로 S13(`?assignment=`) 열기, 오늘 복습(SM-2) | F1312, F1314 |
| 10 | 5:50–6:30 | S27 글쓰기 → S26 글 상세 | S13 "이 실험 질문하기" → 시뮬레이터 상태가 첨부된 글쓰기 → "올리기" → 상세에서 댓글·관련 실험 추천 | 커뮤니티 + 추천(`context=post`), DOMPurify 정화 | F1303, F1301, NF1307 |
| 11 | 6:30–6:50 | S23 학회장 `/conference` → S30 프로필 `/researchers/:nickname` **(S30은 PR #64 병합 후)** | 좋아요 순 정렬 → 샘플 연구원(예: `커널탐험가`) 프로필 → 팔로우 | 실험 설정 공유·좋아요, 팔로우가 추천 신호(0.15)가 됨 | F1303 |
| 12 | 6:50–7:10 | S20 내 연구실 `/my-lab` | 진행도·풀이 기록 확인 | 오늘 한 실험·퀴즈가 기록으로 남음 | F1315 |

- 지도 핀·단말기 메뉴 중 아직 없는 화면(관제실·도서관·대강당 등)은 누르지 않는다. PR #76이 병합되면 이런 곳은 "준비 중" 안내로 막힌다. **(PR #76 병합 후)**
- 추천 카드에 **"URL을 치면 일어나는 일"(`url_journey`)이 자주 나온다. 이 실험의 시뮬레이터 화면은 아직 "준비 중"이므로 누르지 않는다(PR #82가 병합되면 풀린다).** 누를 카드는 `panel`형 실험(예: "프로세스와 스레드")으로 고른다.
- 추천 이유 문구는 풀이 기록에 따라 달라진다. `cpu-scheduling`을 끝낸 계정에서는 "프로세스를 끝냈으니 다음은 ○○"가 먼저 나온다. "지난 퀴즈에서 틀린 ○○을 다시 다뤄요"는 오답 신호가 가장 클 때만 나온다(슬롯 1에서 확인). 카드 몇 장은 "프로세스를 끝냈으니 다음은 프로세스"로 나오므로, 문구를 읽을 때는 "동기화와 교착 상태" 카드를 짚는다.
- 8번 채점의 오답은 지도교수 과제를 새로 만든다. 워커가 떠 있으면 1초 안에 생긴다(슬롯 2 확인: 0.5초). 워커가 늦으면 미리 만들어 둔 과제(2.5절)로 9번을 진행한다.
- S13을 다시 열면 ① 설명부터 시작한다. 10번의 "이 실험 질문하기"는 ③·④에만 있으므로, 9번 뒤에 S13으로 돌아가면 예측 퀴즈 3문제를 다시 골라야 한다. 시간이 빠듯하면 라운지 `/lounge`에서 샘플 글을 열어 보여 준다.

### 1.1 조교 질문 (live, 7번)

질문 문장은 메모장에 미리 적어 두고 붙여 넣는다. 보내면 입력칸이 비워지므로 **단계마다 같은 질문을 다시 붙여 넣는다.** 자료 검색은 그때 보낸 문장으로만 하므로 "정답 알려 줘"처럼 짧게 쓰지 않는다.

| 단계 | 기대하는 답 | 발표자가 할 말 |
|---|---|---|
| 1 되묻기 | P1이 먼저 CPU를 잡은 상황을 짚고, P2·P3·P4가 처음 CPU를 받은 시각을 비교해 보라고 되묻는다 | "볼 곳을 짚어 주고 되물어요" |
| 2 개념 힌트 | 비선점 SJF와 **호위 효과**, RR의 퀀텀 | "개념과 관찰할 지점을 알려 줘요" |
| 3 정답 보기 | RR(퀀텀 2) **4.0**, 비선점 SJF **9.75**. "SJF가 항상 최소"는 모두 동시에 도착할 때만 맞다는 설명 | "6번에서 틀린 오개념을 바로잡아요" |

- live 측정(2026-12-22, 슬롯 2, 질문 10개, 모두 성공)
  - 첫 글자까지 1.0~2.1초, 답이 끝날 때까지 2.0~3.9초
  - 질문 1개에 약 2,200~2,900토큰, 1·2·3단계를 한 번 돌면 약 7,500~7,700토큰
  - 세 단계 모두 수치가 실험 자료와 맞았다. 출처 5개 중 4~5개가 `cpu-scheduling`의 절이었다(나머지 1개는 "가상 메모리"). PR #80이 병합되면 지금 실험의 자료가 먼저 온다.
- **live 1단계는 되묻기 전에 이유까지 말하는 때가 많다**(4번 중 3번). 그래서 "정답을 절대 안 알려 준다"고 소개하지 않는다.
- 답은 매번 문장이 다르다. 예비 질문은 "RR이 왜 SJF보다 빠를 수 있나요?"다. 이 질문에는 "빠르다"의 기준(평균 대기 시간인지 완료 시각인지)을 먼저 되묻기도 한다.
- **질문은 ③에서 RR을 "끝까지" 돌린 뒤에 한다.** ①·②처럼 시뮬레이터를 만지기 전에 하는 첫 질문은 의미 캐시 대상이다. 리허설에서 같은 질문을 했다면 저장된 답이 흘러나오지 않고 한 번에 나온다.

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
  - `sync_content`: `status=ok … experiments=+0/~12 … questions=+0/~36 … errors=0`
  - `loaddata`: `Installed 2437 object(s) from 4 fixture(s)`. 개념 600 + 출처 600, 선후 관계 970, 영상 86, 커뮤니티 181개다.
- **순서를 지킨다.** `concept_links.json`(3개)과 `videos.json`(33개)은 `sync_content`가 만드는 실험 연계 개념을 참조한다. `community.json`의 학회 제출물은 `sync_content`가 만드는 실험 타입을 참조한다.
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
- live `embed_content` 확인 결과: `model=text-embedding-3-large dim=1536 … created=655 deleted=55 batches=11 tokens=268653`, **약 30초**. 실험 청크 55 + 개념 요약 600이다. 이 토큰도 일일 예산에 넣지 않는다.
- 한 번 만든 뒤에는 바뀐 청크만 다시 만든다. 시연 당일에는 `--dry-run`이 `created=0 deleted=0`인지만 본다.
- `embed_content`는 `collected` 개념 요약 청크도 함께 임베딩한다. 그래서 `loaddata`보다 뒤에 둔다.
- 어떤 모델로 임베딩할지는 명령의 `LLM_MODE`가 아니라 **떠 있는 ai-proxy의 모드**가 정한다. `embed_content`는 지금 모델과 다른 청크를 지우고 다시 만든다.
- **ai-proxy가 mock일 때 `embed_content`를 돌리지 않는다. 관리자 콘텐츠 동기화(`POST /api/v1/admin/content/sync`)도 하지 않는다.** live 청크가 지워져, live로 돌아올 때 약 30초·27만 토큰을 다시 써야 한다.

### 2.3 서버 실행 (각각 새 터미널)

```bash
cd backend && LLM_MODE=live uv run python -m config.daphne_server -b 127.0.0.1 -p 8000 config.asgi:application
cd backend && LLM_MODE=live uv run celery -A config worker -l info    # 지도교수·메일
cd backend && LLM_MODE=live uv run celery -A config beat -l info        # 조회수 반영·추천 유사도 재계산 (없어도 시연 가능)
cd frontend && pnpm install --frozen-lockfile && pnpm dev               # 또는 2.7절 preview
```

- Celery beat 확인 결과(슬롯 2): 조회수 반영(30초마다)과 골든벨 재정산(60초마다) 작업이 워커에서 오류 없이 돌았다. 매시 정각 추천 유사도 재계산과 자정 정리는 기다려 보지 않았다. <!-- 미확인 -->
- `LLM_MODE`는 환경 변수가 `.env`보다 우선한다(`load_dotenv(override=False)`). `.env`를 고치지 않고 위처럼 앞에 붙여 모드를 정한다.
- **ai-proxy와 백엔드의 `LLM_MODE`는 항상 같게 둔다.** 어긋나면 조교 답이 깨진다(3.1절).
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
- 화면에 **로그아웃 버튼이 아직 없다**(T6 설정 화면 보류). 계정을 바꾸려면 시연 전용 브라우저 프로필을 따로 쓰거나, 개발자 도구 콘솔에서 `fetch("/api/v1/auth/logout", {method: "POST", credentials: "include"})`를 실행한다.

### 2.5 지도교수 과제·오늘 복습 미리 만들기

시연 중 6번 오답과 별개로, 과제함(9번)이 비어 보이지 않게 과제 하나를 미리 만든다.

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
- 연결된 오개념이 없는 문항은 live에서만 LLM 지도교수가 처리하고, mock에서는 건너뛴다. LLM 경로는 이번에 확인하지 않았다. <!-- 미확인 -->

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
- 확인 결과: S10·S01에 "골든벨 08:41 시작 예정 · CS 캠퍼스 데모 골든벨" 배너가 보인다. 배너를 눌러 들어가는 골든벨 화면(G1~G7)은 아직 없으므로 누르지 않는다.

### 2.7 리허설 점검 (시연 30분 전)

- [ ] `curl -s http://127.0.0.1:8000/api/v1/campus/map` → 200
- [ ] `curl -s http://127.0.0.1:8001/health` → `"llm_mode":"live"`
- [ ] `embed_content --dry-run`(2.2절) → `model=text-embedding-3-large`, `created=0 deleted=0`
- [ ] 아래 명령으로 오늘 쓴 예산과 시연 계정의 질문 수를 본다. 조교 패널에는 "오늘 남은 질문 N / 30"이 보이고 "목업 모드" 배지가 **없어야** 한다.
- [ ] 시연 계정으로 로그인 → 새로고침 2번 → 로그인 유지
- [ ] S12 `/labs/os`를 한 번 미리 연다. 첫 3D 로드가 느리다(자동화 브라우저에서 15초 넘게 걸린 적이 있다).
- [ ] T3에 과제 1개 이상, S14에 추천 카드가 보인다.
- [ ] Celery 워커 로그에 오류가 없다.
- [ ] 조교 질문(1.1절)을 한 번 보내 첫 글자가 2초 안팎에 나오는지 본다. 그다음 "새 대화"를 누른다.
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

- 하루 예산(`AI_DAILY_BUDGET_TOKENS`)이 비어 있거나 0이면 제한이 없다. 값이 있으면 시연 1회(약 7,700토큰)와 리허설 횟수를 합친 것보다 넉넉한지 본다. mock으로 물어본 토큰도 같은 예산에 더해진다.
- 질문 한도는 계정마다 하루 30번(`AI_USER_DAILY_LIMIT`), 1분에 10번(`AI_USER_RPM`)이다. 캐시로 나온 답과 mock 답도 1번으로 센다. 하루 예산과 하루 질문 수는 KST 자정에 0부터 다시 센다. 당일 리허설을 많이 하면 다른 계정으로 한다.

## 3. live·mock 전환과 비상 대책

### 3.1 live → mock 전환

**바꾸는 때**: 첫 글자가 5초 넘게 안 나오거나 "지금 조교에 연결할 수 없어요"가 두 번 이어질 때. 답을 기다리는 중이면 "멈추기"를 누른다. ai-proxy는 첫 글자를 최대 25초까지 기다리므로 끝까지 기다리지 않는다.

1. ai-proxy 터미널에서 `Ctrl+C` → `LLM_MODE=mock`으로 다시 실행
2. 백엔드 터미널에서 `Ctrl+C` → `LLM_MODE=mock`으로 다시 실행
3. `/health`가 `"llm_mode":"mock"`인지 확인
4. 브라우저는 **새로고침하지 않고** 질문을 다시 보낸다.

```bash
cd ai-proxy && LLM_MODE=mock uv run uvicorn app.main:app --host 127.0.0.1 --port 8001
cd backend && LLM_MODE=mock uv run python -m config.daphne_server -b 127.0.0.1 -p 8000 config.asgi:application
```

- **걸리는 시간**: 두 서버를 함께 내리고 다시 응답할 때까지 약 2초(슬롯 2, 3번 측정에 1.5~1.9초). 명령을 손으로 입력하는 시간까지 1분 안으로 잡는다.
- **`embed_content`는 다시 돌리지 않는다.** live 청크 655개를 그대로 두고 mock으로 물어도 1·2·3단계 답과 출처가 모두 나왔다. mock은 키워드 검색만 쓰기 때문이다.
- **ai-proxy만 바꾸면 안 된다.** 백엔드가 live로 남으면 답변 자리에 `[목업 응답 #…] '<<자료-…>>`처럼 내부 프롬프트 일부가 화면에 나온다(확인함).
- 화면은 이어진다: 로그인과 대화가 그대로이고, 연결 실패로 못 보낸 질문은 입력칸에 남는다. 전환 뒤 첫 답부터 "목업 모드" 배지가 보인다.
- mock 답은 미리 적어 둔 힌트라 어떤 질문을 해도 q1(RR과 SJF) 이야기가 나온다. **1.1절 질문만 한다.**
- Celery 워커는 다시 띄우지 않아도 된다. 대본의 과제는 LLM을 쓰지 않는다(2.5절).
- live로 돌아갈 때도 두 서버를 `LLM_MODE=live`로 다시 띄우면 된다. 그사이 mock으로 `embed_content`를 돌리지 않았다면 재임베딩은 필요 없다.

### 3.2 상황별 대처

| 상황 | 대처 |
|---|---|
| 기본 | **live로 시연한다.** 준비는 2.2~2.3절 |
| GMS가 느리거나 실패 | 3.1절대로 mock으로 바꾼다. 스트림을 시작하기 전에 실패하면 안내와 "다시 시도"가, 답하는 도중에 실패하면 오류와 기본 힌트(`fallback_hint`)가 나온다 |
| 예산 초과 화면을 보여 주려면 | ai-proxy를 `LLM_MODE=mock LLM_MOCK_SCENARIO=budget_exceeded`로, 백엔드를 `LLM_MODE=mock`으로 다시 띄운다. 확인 결과: SSE `error` 이벤트 1개(`AI_BUDGET_EXCEEDED` + `fallback_hint`)가 오고, 사용 횟수는 환불된다(남은 횟수 그대로). 보여 준 뒤 둘 다 `LLM_MODE=live`로, `LLM_MOCK_SCENARIO` 없이 다시 띄운다 |
| 네트워크가 끊김 | **live 조교가 멈추므로 바로 3.1절대로 mock으로 바꾼다.** 앱·DB·Redis·mock AI는 모두 로컬이라 그대로 동작한다. 함께 끊기는 것: Google 로그인, YouTube 영상·썸네일(S14 강의 영상). 이메일 로그인으로 진행하고, 영상 부분은 말로 넘긴다 |
| 시연 중 로그아웃됨 | **브라우저 하나에는 작업 슬롯 하나만 연다.** 쿠키는 포트를 구분하지 않아서, 다른 슬롯이 같은 `localhost`에서 로그인하면 refresh 쿠키가 덮어써져 새로고침 때 로그아웃됐다(#74에서 슬롯 1 이상은 쿠키 이름을 나눔). 시연은 메인 체크아웃(슬롯 0) 하나만 띄운 전용 프로필로 한다. 로그아웃되면 다시 로그인하고 같은 단계부터 잇는다 |
| 3D가 안 뜸 | S12의 "2D 목록으로 보기"로 바꿔 진행한다 |
| 화면이 "준비 중" | 병합 전 화면이다. 1절 표에서 (PR #N 병합 후) 단계를 건너뛰고 README 2절의 구현 정도 표로 설명한다 |

## 4. 백업 영상 녹화 체크리스트 (12/23)

- [ ] 해상도 1920×1080, 브라우저 창 최대화, 확대율 100%(글자가 작으면 110%로 고정하고 녹화 내내 유지)
- [ ] OS·메신저 알림 끄기(방해 금지), 북마크 바·다른 탭·확장 프로그램 아이콘 숨기기
- [ ] 개발자 도구 닫기. 주소창에 `localhost` 포트가 보이는 것은 괜찮다
- [ ] 시연 전용 브라우저 프로필 사용. 자동 완성에 개인 이메일·비밀번호가 뜨지 않게 한다. 비밀번호는 녹화 중 입력하지 않는다(미리 로그인)
- [ ] **빌드 판단: `pnpm build` + `pnpm preview --port <WEB_PORT> --strictPort`를 권장한다.** 확인 결과: preview도 `/api` 프록시와 SPA 경로(`/campus` 새로고침)가 동작한다. 개발 서버와 달리 HMR 재연결·개발용 콘솔 경고가 없다. 화면에 "DEV" 표시가 따로 나오지는 않으므로 dev 서버로 녹화해도 결과는 같다. preview는 프런트를 고치면 다시 빌드해야 한다
- [ ] **live로 녹화한다.** 조교 패널에 "목업 모드" 배지가 없는지 보고 시작한다. 조교 답이 마음에 들지 않으면 "새 대화"로 7번만 다시 찍는다
- [ ] 데이터: 2절 순서로 만든 DB, 골든벨 회차 시작 시각을 녹화 시각 기준으로 다시 옮김(2.6)
- [ ] 1절 순서대로 한 번에 찍고, 실패 구간만 다시 찍는다. 7분 안팎
