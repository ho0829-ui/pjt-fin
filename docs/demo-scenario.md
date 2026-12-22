# 발표 시연 시나리오 (12/24 발표 · 12/23 리허설·백업 영상)

> 7분 안팎의 시연 대본이다. 아래 명령은 2026-12-22에 작업 슬롯 1(`LLM_MODE=mock`)에서 실제로 실행해 확인했다. 확인하지 못한 명령에는 `<!-- 미확인 -->`을 달았다.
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
| 6 | 2:10–3:40 | S13 실험 `/experiments/cpu-scheduling` | ① 설명 → ② 예측 퀴즈 q1에서 **"SJF"를 골라 일부러 틀림** → ③ 시뮬레이터에서 FCFS·SJF·RR 비교 → ④ 결과 | 설명→예측→조작→결과 4단계, 진행 자동 저장. 오답이 지도교수 분석으로 넘어간다 | F1309, F1310 |
| 7 | 3:40–4:40 | S13 조교 패널 **(PR #70 병합 후)** | "RR이 왜 SJF보다 빠를 수 있나요?" → 힌트 1단계(되묻기) → 2단계(개념 힌트) → "정답 보기" 3단계 | SSE로 글자가 흘러나옴, 출처 실험 표시, 남은 횟수·목업 배지(mock일 때) | F1311, NF1308 |
| 8 | 4:40–5:20 | S14 결과 `/experiments/cpu-scheduling/result` | 결과 확인 → 추천 카드 1개 클릭 | 채점·해설, 지도교수 안내, **다음 실험 추천 + 이유 문구**("지난 퀴즈에서 틀린 ○○를 다시 다뤄요"), 관련 강의 영상 | F1301, F1302 |
| 9 | 5:20–5:50 | T3 과제함 `/campus/terminal/assignments` | 방금 생긴 오개념 과제 → "과제 시작" | 오답 → Celery 지도교수 → 오개념 재현 설정으로 S13(`?assignment=`) 열기, 오늘 복습(SM-2) | F1312, F1314 |
| 10 | 5:50–6:30 | S27 글쓰기 → S26 글 상세 **(PR #71 병합 후)** | S13 "이 실험 질문하기" → 시뮬레이터 상태 첨부 → 등록 → 상세에서 댓글·관련 실험 추천 | 커뮤니티 + 추천(`context=post`), DOMPurify 정화 | F1303, F1301, NF1307 |
| 11 | 6:30–6:50 | S23 학회장 `/conference` → S30 프로필 `/researchers/:nickname` **(S30은 PR #64 병합 후)** | 좋아요 순 정렬 → 샘플 연구원(예: `커널탐험가`) 프로필 → 팔로우 | 실험 설정 공유·좋아요, 팔로우가 추천 신호(0.15)가 됨 | F1303 |
| 12 | 6:50–7:10 | S20 내 연구실 `/my-lab` **(PR #75 병합 후)** | 진행도·풀이 기록 확인 | 오늘 한 실험·퀴즈가 기록으로 남음 | F1315 |

- 지도 핀·단말기 메뉴 중 아직 없는 화면(관제실·도서관·대강당 등)은 누르지 않는다. PR #76이 병합되면 이런 곳은 "준비 중" 안내로 막힌다. **(PR #76 병합 후)**
- 추천 카드에 **"URL을 치면 일어나는 일"(`url_journey`)이 자주 나온다. 이 실험의 시뮬레이터 화면은 아직 "준비 중"이므로 누르지 않는다.** 누를 카드는 `panel`형 실험(예: "프로세스와 스레드")으로 고른다.
- 6번 오답은 지도교수 과제를 새로 만든다. 과제는 Celery 워커가 몇 초 안에 만든다. 워커가 늦으면 미리 만들어 둔 과제(2.4절)로 9번을 진행한다.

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
# 3) ai-proxy (새 터미널, ai-proxy/) — 시연 기본은 mock
cd ai-proxy && uv sync --locked
LLM_MODE=mock uv run uvicorn app.main:app --host 127.0.0.1 --port 8001
curl -s http://127.0.0.1:8001/health      # {"status":"ok","llm_mode":"mock",...}

# 4) RAG 임베딩 (backend/) — loaddata 뒤에 실행
cd backend && LLM_MODE=mock uv run python manage.py embed_content
```

- 확인 결과: `[EMBED] model=mock dim=1536 experiments=12 concepts=600 … created=655`. 실험 청크 55 + 개념 요약 600이다.
- `embed_content`는 `collected` 개념 요약 청크도 함께 임베딩한다. 그래서 `loaddata`보다 뒤에 둔다.
- `embed_content`는 지금 모델(`mock` 또는 live 모델)과 다른 청크를 지우고 다시 만든다. live로 시연하려면 live 설정으로 `embed_content`를 다시 돌린다. 2.6절을 본다.

### 2.3 서버 실행 (각각 새 터미널)

```bash
cd backend && LLM_MODE=mock uv run python -m config.daphne_server -b 127.0.0.1 -p 8000 config.asgi:application
cd backend && LLM_MODE=mock uv run celery -A config worker -l info    # 지도교수·메일
cd backend && uv run celery -A config beat -l info                      # 추천 유사도 매시 재계산 (이번에 실행 안 함)
cd frontend && pnpm install --frozen-lockfile && pnpm dev               # 또는 2.7절 preview
```

- Celery beat는 이번 확인에서 띄우지 않았다. <!-- 미확인 --> 시연에는 없어도 된다(유사도 재계산·조회수 반영용).
- `LLM_MODE`는 환경 변수가 `.env`보다 우선한다(`load_dotenv(override=False)`). `.env`가 `live`여도 위처럼 쓰면 mock으로 뜬다.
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
cd backend && LLM_MODE=mock uv run python manage.py shell -c "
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

- mock 모드의 지도교수는 **규칙 경로만** 쓴다. 문항에 연결된 오개념이 있어야 과제가 생긴다. `cpu-scheduling`의 q1·q2·q3에는 모두 오개념이 연결돼 있다.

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
- [ ] `curl -s http://127.0.0.1:8001/health` → `llm_mode`가 의도한 값
- [ ] 시연 계정으로 로그인 → 새로고침 2번 → 로그인 유지
- [ ] S12 `/labs/os`를 한 번 미리 연다. 첫 3D 로드가 느리다(자동화 브라우저에서 15초 넘게 걸린 적이 있다).
- [ ] T3에 과제 1개 이상, S14에 추천 카드가 보인다.
- [ ] Celery 워커 로그에 오류가 없다.

## 3. live·mock 전환과 비상 대책

| 상황 | 대처 |
|---|---|
| 기본 | **mock으로 시연한다.** 조교 답은 정적 힌트·검색 청크로 조립돼 흘러나오고, T2·패널에 "목업 응답" 배지가 붙는다 **(PR #70 병합 후)**. 흐름·가드·저장은 live와 같다 |
| live로 시연하려면 | `.env`의 GMS 설정을 쓰고 `LLM_MODE=live`로 ai-proxy·백엔드·워커를 다시 띄운다 → `cd ai-proxy && uv run python -m app.check`로 연결 점검 → `embed_content`를 다시 실행해 live 임베딩을 만든다 <!-- 미확인: 이번 확인은 mock만 --> |
| GMS가 느리거나 실패 | ai-proxy·백엔드·워커를 `LLM_MODE=mock`으로 다시 띄운다(1분 안). live 임베딩이 남아 있어도 mock은 키워드 검색만 쓰므로 바로 동작한다. 스트림 도중 실패하면 화면에 오류와 정적 힌트(`fallback_hint`)가 나온다 |
| 예산 초과 화면을 보여 주려면 | ai-proxy를 `LLM_MODE=mock LLM_MOCK_SCENARIO=budget_exceeded`로 다시 띄운다. 확인 결과: SSE `error` 이벤트 1개(`AI_BUDGET_EXCEEDED` + `fallback_hint`)가 오고, 사용 횟수는 환불된다(남은 횟수 그대로). 보여 준 뒤 `LLM_MOCK_SCENARIO` 없이 다시 띄운다 |
| 네트워크가 끊김 | 앱·DB·Redis·mock AI는 모두 로컬이라 그대로 동작한다. 끊기는 것: Google 로그인, YouTube 영상·썸네일(S14 강의 영상), live GMS. 이메일 로그인과 mock으로 진행하고, 영상 부분은 말로 넘긴다 |
| 시연 중 로그아웃됨 | **브라우저 하나에는 작업 슬롯 하나만 연다.** 쿠키는 포트를 구분하지 않아서, 다른 슬롯이 같은 `localhost`에서 로그인하면 refresh 쿠키가 덮어써져 새로고침 때 로그아웃됐다(#74에서 슬롯 1 이상은 쿠키 이름을 나눔). 시연은 메인 체크아웃(슬롯 0) 하나만 띄운 전용 프로필로 한다. 로그아웃되면 다시 로그인하고 같은 단계부터 잇는다 |
| 3D가 안 뜸 | S12의 "2D 목록으로 보기"로 바꿔 진행한다 |
| 화면이 "준비 중" | 병합 전 화면이다. 1절 표에서 (PR #N 병합 후) 단계를 건너뛰고 README 2절의 구현 정도 표로 설명한다 |

## 4. 백업 영상 녹화 체크리스트 (12/23)

- [ ] 해상도 1920×1080, 브라우저 창 최대화, 확대율 100%(글자가 작으면 110%로 고정하고 녹화 내내 유지)
- [ ] OS·메신저 알림 끄기(방해 금지), 북마크 바·다른 탭·확장 프로그램 아이콘 숨기기
- [ ] 개발자 도구 닫기. 주소창에 `localhost` 포트가 보이는 것은 괜찮다
- [ ] 시연 전용 브라우저 프로필 사용. 자동 완성에 개인 이메일·비밀번호가 뜨지 않게 한다. 비밀번호는 녹화 중 입력하지 않는다(미리 로그인)
- [ ] **빌드 판단: `pnpm build` + `pnpm preview --port <WEB_PORT> --strictPort`를 권장한다.** 확인 결과: preview도 `/api` 프록시와 SPA 경로(`/campus` 새로고침)가 동작한다. 개발 서버와 달리 HMR 재연결·개발용 콘솔 경고가 없다. 화면에 "DEV" 표시가 따로 나오지는 않으므로 dev 서버로 녹화해도 결과는 같다. preview는 프런트를 고치면 다시 빌드해야 한다
- [ ] mock으로 녹화하면 "목업 응답" 배지가 보인다. 영상에서는 "키 없이도 같은 흐름을 확인하는 목업 모드"라고 설명하거나, live로 녹화한다
- [ ] 데이터: 2절 순서로 만든 DB, 골든벨 회차 시작 시각을 녹화 시각 기준으로 다시 옮김(2.6)
- [ ] 1절 순서대로 한 번에 찍고, 실패 구간만 다시 찍는다. 7분 안팎
