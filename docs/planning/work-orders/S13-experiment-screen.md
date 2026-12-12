# 작업 지시서 — S13 실험 화면 (틀 + CPU 스케줄링 시뮬레이터)

- 담당: B 최기영 · 화면 ID: **S13** (`/experiments/:slug`) · 기능 ID: F-LAB, F-SIM · 요구사항: F1309, F1310, F1311(조교 연결 자리)
- 브랜치: `feat/S13-experiment-screen`
  - **선행 조건**: F-SHELL(`frontend/` 뼈대), F-SIM(엔진 이식), F-LAB(백엔드 API) 세 PR이 모두 `main`에 머지된 뒤 최신 `main`에서 분기한다. 하나라도 머지 전이면 시작하지 말고 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`(전부), `docs/spec/05-screens.md` S13 행·"핵심 흐름", `docs/spec/07-design-guide.md`(전부, 특히 §1 패널·§3 CPU 스케줄링 비유), `docs/spec/11-experiment-types.md`, `docs/spec/04-api.md` §0·"캠퍼스·실험·퀴즈"·"지도교수"·"AI 조교" 요청 예시, `docs/design/mockups/README.md`
- 시안: `docs/design/mockups/key/Experiment.dc.html` (S13 CPU 스케줄링 ③ 조작 단계 + 조교 패널). 브라우저로 바로 안 열리므로 **소스를 읽어** 배치·문구를 참고한다. 색·글꼴은 시안이 아니라 `07-design-guide.md`·`src/styles/tokens.css` 토큰을 쓴다. README의 "시안과 확정 명세가 다른 곳"을 반드시 반영한다.

## 1. 목표
실험 1개의 학습 흐름 **① 설명 → ② 예측 → ③ 조작 → ④ 결과**를 한 화면에서 진행한다. 이번 PR은
- 실험 타입과 무관한 **화면 틀**(단계, 퀴즈, 진행 저장·이어하기, 지도교수 과제, 질문하기 연결, 조교 패널 자리)
- `panel` 타입(단계 카드)
- `cpu_scheduler` 시뮬레이터 화면(대표 시뮬레이터 1종)

을 만든다. `url_journey`·`db_index`·`hash_table` 화면은 별도 지시서다(이번엔 "준비 중" 안내만).

## 2. [범위] — 이 파일들만 만들거나 고친다
| 경로 | 내용 |
|---|---|
| `frontend/src/views/S13-experiment/` | 화면 본체와 하위 컴포넌트(단계 표시, 설명, 퀴즈, 결과, 과제 배너 등) |
| `frontend/src/simulators/cpu_scheduler/ui/` | CPU 스케줄링 Vue 화면 컴포넌트 (엔진 `engine.ts`·`state.ts`는 **수정 금지**) |
| `frontend/src/simulators/panel/ui/` | 단계 카드 컴포넌트 |
| `frontend/src/simulators/SimulatorHost.vue` | `type_key`로 화면 컴포넌트를 고르는 공용 진입점 |
| `frontend/src/components/assistant/AssistantPanel.vue` | 조교 패널 **자리(placeholder)** — §7. 이 경로(`components/assistant/**`)는 **A 예외 소유**(`ownership.md`). `main`에 파일이 이미 있으면 만들지 말고 import만 한다. 없을 때만 props 계약대로 placeholder를 한 번 만들고, 이후 내용은 A가 채운다 |
| `frontend/src/components/markdown/MarkdownView.vue` | 마크다운 렌더 + 정화 |
| `frontend/src/stores/experimentHandoff.ts` | S13 → S14 결과 전달, S13 → S27 시뮬레이터 상태 첨부 (§8) |
| `frontend/src/api/experiments.ts`, `frontend/src/api/advisor.ts` | 이 화면이 부르는 API 함수 (생성 타입 사용) |
| `frontend/src/router/routes.ts` | **S13 항목의 `component`를 placeholder → 실제 뷰로 바꾸는 한 줄만** |
| `frontend/package.json`, `frontend/pnpm-lock.yaml` | `markdown-it`, `dompurify` 추가만 (이유: 실험 본문·단계 카드 마크다운 표시, 정화 — 07·09 규칙) |
| 테스트 `*.test.ts` | 위 파일들의 테스트 |

- 범위 밖(변경 요청으로): 엔진(`engine.ts`·`state.ts`·`config.generated.ts`), `src/api/client.ts`·`src/stores/auth.ts`·`src/styles/`·라우터의 다른 항목(F-SHELL 영역 — 고칠 게 있으면 보고), `backend/`, `docs/`, `content/`, A 소유 뷰(T2·T3·S27 등).
- **하지 않는 것**: S12 3D 연구실, S14 결과 화면(§8의 전달 저장소까지만), 3D 배경(Three.js), 조교 패널 내용(A), 다른 시뮬레이터 3종 화면.

## 3. 데이터 불러오기
| 시점 | 호출 | 실패 시 |
|---|---|---|
| 진입 | `GET /experiments/{slug}` | 404 → E01과 같은 "없는 실험" 안내 + 연구실로 돌아가기. 그 외 `ErrorState`(재시도) |
| 진입 | `GET /experiments/{slug}/questions` | 퀴즈 0개면 ② 단계를 "이 실험은 예측 퀴즈가 없어요"로 건너뛸 수 있게 |
| 진입(로그인만) | `GET /experiments/{slug}/progress` | 실패해도 화면은 진행(이어하기만 끔) |
| `?assignment={id}` (로그인만) | `GET /advisor/assignments/{id}` | 404·403·네트워크 오류 → 기본 설정으로 열고 "과제를 불러오지 못했어요" 안내(배너 자리) |
- 로딩·비어 있음·에러는 F-SHELL 공용 컴포넌트(`LoadingState`·`EmptyState`·`ErrorState`)를 쓴다.
- 비로그인: 상단에 "로그인하지 않으면 진행이 저장되지 않아요" 안내 + 로그인 링크(`/login?next=<현재 경로>`).
- 타입이 `cpu_scheduler`·`panel`이 아니면 ③에 "이 시뮬레이터는 준비 중이에요" 안내(① ② ④는 동작).

## 4. 단계 흐름
상단 단계 표시 ①~④ (현재 단계 강조, 지난 단계는 클릭해 돌아가기 가능, 앞 단계는 순서대로만). 화면 위쪽에 "← 연구실로"(`/labs/:buildingSlug`)와 "연구동 이름 · 실험 제목".

| 단계 | 내용 |
|---|---|
| ① 설명 | `content` 마크다운(`MarkdownView`), `sources`(제목·링크·라이선스) 목록, 관련 개념 칩 |
| ② 예측 | 퀴즈를 순서대로. `predict`·`choice`는 선택지 버튼, `ox`는 O/X. 문제마다 "힌트 보기"(1→2→3, `GET /questions/{id}/hints/{level}`, `has_next`가 false면 버튼 숨김) — 본 최대 단계를 문제별로 기억(`hint_level`). 답은 **이 단계에서는 제출하지 않고 기억만** 한다 |
| ③ 조작 | `SimulatorHost`가 타입별 화면을 띄움. 시작 설정 = 과제 `simulator_config` > 저장된 `last_state.config` > 실험 `config` 순 |
| ④ 결과 | 이때 ②의 답을 문제마다 `POST /questions/{id}/attempts`(`context`: 과제로 열었으면 `advisor`, 아니면 `experiment`, `hint_level`, `elapsed_ms` = ② 진입부터 그 문제 답 선택까지)로 제출 → 맞음/틀림·정답·해설 표시, ③ 결과 지표(cpu_scheduler: 평균 대기·반환 시간, 문맥 교환 횟수) 요약, "다음 실험 추천 보기" 버튼 → S14(`/experiments/:slug/result`) |
- 제출 실패: 문제별로 재시도 버튼. 429 `RATE_LIMITED`는 `Retry-After` 초를 안내.
- 과제(`?assignment=`)로 열었으면 ② 퀴즈는 과제의 `questions`(최대 5)를 쓴다.

## 5. 진행 저장·이어하기 (로그인만)
- ① 진입 시 `PUT /experiments/{slug}/progress {status:"in_progress", last_state}` (이미 completed면 상태 후퇴 없이 서버가 유지).
- ③에서 상태가 바뀌면 `last_state`를 **3초 디바운스**로 저장, 화면을 떠날 때(라우트 이동·`visibilitychange` hidden) 한 번 더. `last_state` = 엔진의 `toSimulatorState(...)`(panel은 `{type:"panel", config, t:0, step}`), 4096바이트 초과면 저장하지 않고 콘솔 경고만.
- ④ 결과가 나오면 `status:"completed"`.
- 진입 시 `last_state`가 있으면 "이어서 하기 / 처음부터" 선택(③ 설정과 tick 복원).
- 저장 실패는 화면을 막지 않는다(작은 "저장 실패 — 다시 시도" 표시).

## 6. 지도교수 과제 배너 (`?assignment={id}`)
- ③ 위에 패널형 배너: "지도교수 과제" 라벨 + 과제 설명 문구 = 과제 응답의 `reason`(+ 오개념 텍스트가 오면 그 아래 한 줄). 필드는 A가 serializer에 노출한다.
- 비로그인으로 `?assignment=`가 오면 배너 자리에 "로그인하면 과제를 볼 수 있어요".
- 과제 완료 처리(`PATCH`)는 T3(A)가 한다 — 여기서는 하지 않는다.
- **시안 문구 주의**: 시안 배너("RR이 SJF보다 불리해지는…")는 예시다. 문구는 하드코딩하지 말고 API 값을 쓴다.

## 7. 조교 패널 자리 (A가 내용 구현)
- 데스크톱(≥ 992px): 오른쪽 고정 폭 패널(시안 배치). 모바일: 하단 "조교에게 묻기" 버튼 → 아래에서 올라오는 시트.
- `components/assistant/AssistantPanel.vue`는 **props 계약만 고정한 placeholder**다:
  ```ts
  defineProps<{
    experimentSlug: string;
    simulatorState: SimulatorState | null; // 현재 tick 기준, toSimulatorState 결과(4KB 이내)
    currentQuestionId: number | null;      // ②에서 보고 있는 문제
  }>();
  ```
  내용: "조교 연결 준비 중" + 현재 상태 요약 한 줄(예: `RR · 퀀텀 2 · t=7` — 시안의 "지금 보고 있는 화면" 줄과 같은 형식). AI 호출 없음.
- S13은 이 컴포넌트에 최신 `simulatorState`를 계속 넘긴다(tick이 바뀔 때마다 계산하지 말고 패널이 열려 있을 때만 계산).

## 8. 화면 간 전달 (`stores/experimentHandoff.ts`)
- **S13 → S14**: ④ 제출 결과(`{experimentSlug, attempts:[{questionId, is_correct, answer, explanation, misconception}], metrics}`)를 저장. S14가 읽는다(새로고침하면 사라져도 됨 — S14 지시서에서 처리).
- **S13 → S27 "이 실험 질문하기"**: ③·④에 버튼. 누르면 현재 `simulatorState`와 `experimentSlug`를 저장하고 `/lounge/write?experiment={slug}`로 이동. 저장소는 `sessionStorage`에도 써서 새로고침 1회는 견딘다. 꺼내 쓰면(`take()`) 지운다.
- 비로그인이면 질문하기 버튼 → 로그인 안내.

## 9. CPU 스케줄링 화면 (`simulators/cpu_scheduler/ui/`)
`07-design-guide.md` §3: 프로세스 = 빛나는 블록, 컨베이어(준비 큐) → CPU 코어, 아래에 간트 차트가 실시간으로 그려짐. RR은 퀀텀마다 블록이 튕겨 나와 줄 뒤로.
- **설정**: 알고리즘(FCFS·SJF·SRTF·RR), 퀀텀(RR일 때만, 1~10), 문맥 교환 비용(0~3), 프로세스 표(1~8개, 도착 0~50·실행 1~30, 추가·삭제). 범위는 `config.generated.ts` 타입/스키마 기준. 잘못된 값은 입력 옆에 안내하고 실행 버튼 비활성(엔진 `validateConfig` 오류 메시지 사용).
- **실행 제어**: ▶ 실행(자동 재생, 속도 3단계) / 일시정지 / 한 단계 / 초기화. 엔진 `run(config)` 한 번 → `frames`를 tick마다 보여준다(재계산하지 않음).
- **장면**: 준비 큐(`ready_queue` 순서, 블록에 `남은 n`), CPU 코어(`running` 또는 문맥 교환 중 표시, RR이면 `퀀텀 k/q`), 현재 시각 `t`, 문맥 교환 누적 횟수.
- **간트 차트**: `gantt` 구간을 t까지 그림(run = 프로세스 색, switch = 빗금, idle = 빈칸), 아래 시간 눈금. 프로세스 색은 토큰 기반으로 순서대로(OS 연구동 색 계열).
- **결과**: 끝나면 프로세스별 대기·반환 시간 표 + 평균. "같은 조합을 다른 알고리즘으로 돌려보기"(선택한 알고리즘으로 `run` 결과를 나란히 평균 비교 — 시안의 "비교 대상").
- **접근성**: 모든 조작 키보드 가능, 상태 변화는 `aria-live="polite"`로 짧게("t=7, P2 실행"), `prefers-reduced-motion`이면 애니메이션 없이 즉시 전환, 색만으로 구분하지 않음(블록에 프로세스 id 글자).
- 애니메이션은 CSS transition + `requestAnimationFrame`. 3D·캔버스 라이브러리 추가 금지.

## 10. panel 화면 (`simulators/panel/ui/`)
- `config.steps[]`(1~8개)를 카드로: 제목, 본문 마크다운, 이미지(`image` 있으면, `alt`는 `caption` 또는 제목), 캡션. 이전/다음, 현재 `n / 전체`. 상태 `step` 저장·복원.

## 11. 마크다운 (`components/markdown/MarkdownView.vue`)
- `markdown-it`(`html: false`, `linkify: true`) → `DOMPurify.sanitize` → `v-html`. 외부 링크는 `target="_blank" rel="noopener noreferrer"`.
- 다른 화면(A의 라운지 등)도 쓸 수 있게 공용 컴포넌트로 둔다.

## 12. 반응형·스타일
- 데스크톱: 왼쪽 실험 영역 + 오른쪽 조교 패널. 태블릿 이하: 한 열, 조교는 하단 시트. 터치 영역 44px 이상.
- 배경: 3D 연구실 대신 연구동 색(`--color-building-<slug>`)을 쓴 어두운 그라데이션 + 반투명 패널(`.panel`). Three.js 넣지 않음.
- `.vue`에 HEX·`rgb()` 직접 쓰기 금지(F-SHELL의 토큰 검사 테스트가 잡는다).

## 13. 테스트 (Vitest + @vue/test-utils, API는 모킹)
1. 로딩 → 정상 표시, 404 → 없는 실험 안내, 500 → ErrorState 재시도.
2. 단계 이동: 앞 단계 건너뛰기 불가, 지난 단계 돌아가기 가능, 퀴즈 0개면 ② 건너뛰기.
3. 퀴즈: 힌트 1→2→3과 `has_next`, `hint_level` 기억, ④에서 문제별 제출 본문(`context`·`hint_level`·`elapsed_ms`), 과제로 열면 `context=advisor`, 제출 실패 재시도, 429 안내.
4. 진행 저장: 비로그인은 PUT 없음 + 안내 표시, 로그인 ①에서 `in_progress`, ④에서 `completed`, 디바운스(가짜 타이머), 4096바이트 초과 시 저장 안 함, 이어하기 선택 시 설정·tick 복원.
5. 과제: `simulator_config`가 기본 설정보다 우선, 과제 404면 기본 설정 + 안내.
6. 설정 우선순위: 과제 > `last_state` > 기본.
7. CPU 화면: 한 단계 버튼으로 frame 0→1 (`ready_queue`·`running`·`t` 표시), 끝까지 실행 후 평균이 엔진 결과와 같음, 잘못된 입력(도착 51)에 실행 비활성, RR일 때만 퀀텀 입력, reduced-motion.
8. panel: 이전/다음, `step` 상태.
9. MarkdownView: `<script>`·`onerror` 제거, 외부 링크 rel.
10. 전달 저장소: S14용 저장·읽기, S27용 `take()` 후 비워짐, `sessionStorage` 복원.
11. AssistantPanel: props로 받은 상태 요약 줄.
12. 지원 안 하는 타입(`db_index`)이면 ③ "준비 중".

## 14. 검증 (모두 통과한 결과를 보고)
```bash
cd frontend
pnpm install
pnpm lint
pnpm typecheck
pnpm format:check
pnpm test
pnpm build
```
- 가능하면 백엔드(`uv run python manage.py runserver`)와 `pnpm dev`를 띄우고 테스트용 실험(관리자 화면이나 셸로 `cpu_scheduler`·`panel` 실험 하나씩 만들기 — **메인 DB를 지우거나 초기화하지 말 것**)으로 ①~④를 끝까지 진행해 콘솔 에러가 없는지 확인하고, 데스크톱·모바일(375px) 스크린샷을 완료 보고에 첨부한다. 띄운 프로세스는 끝나면 정리한다.
- 실패한 검사는 "통과"라고 쓰지 않는다. 출력과 원인 추정을 그대로 보고한다.

## 15. 커밋 (Conventional Commits, 의미 단위 — 각 커밋에서 테스트 통과)
1. `feat(S13): 실험 화면 틀 — 데이터 불러오기·단계 흐름·상태 처리`
2. `feat(S13): 예측 퀴즈·힌트·결과 제출`
3. `feat(S13): 진행 저장·이어하기, 지도교수 과제 배너`
4. `feat(S13): 마크다운 표시, panel 단계 카드`
5. `feat(S13): CPU 스케줄링 시뮬레이터 화면`
6. `feat(S13): 조교 패널 자리, S14·S27 전달 저장소`
- `git add -A` 금지. 커밋 메시지·코드·주석에 AI 도구 서명(Co-Authored-By, "Generated with …")을 넣지 않는다.

## 16. 완료 보고 (AGENTS.md §8 형식) + 이 작업의 필수 항목
1. 브랜치·커밋 SHA·push 여부
2. 구현 요약 + 스크린샷(데스크톱·모바일, ③ CPU 화면 포함)
3. 명세에 없어서 정한 것(D 후보): 퀴즈 답을 ④에서 제출, 설정 우선순위, 진행 저장 디바운스, S13→S14·S27 전달 방식, `AssistantPanel` props 계약, 3D 대신 그라데이션 배경
4. 검증 결과(명령별, 테스트 개수)
5. **변경 요청**:
   - ~~(A) 조교 패널 소유 방식~~ → 해결: `components/assistant/**`는 A 예외 소유, S13은 props 계약만 지킨다(계약은 F-TA 2단계에서 확정)
   - (A) S27이 `experimentHandoff.take()`로 시뮬레이터 상태를 받아 `simulator_state`로 첨부
   - ~~(A) 과제 상세 응답의 배너 문구 필드 이름 확인~~ → 해결: `advisor_assignments.reason`(+ 오개념 텍스트)
   - (F-SHELL 영역) 고칠 필요가 생긴 공용 파일이 있으면 목록
6. 남은 일: `url_journey`·`db_index`·`hash_table` 화면, S14, S12, 3D 배경
