# 작업 지시서 — T7 관심사 문답 (추천 초기 설정)

- 담당: B 최기영 · 화면 ID: **T7** (`/campus/terminal/onboarding`) · 기능 ID: **F-REC** · 요구사항: **F1301**(문답형 추천)
- 브랜치: `feat/T7-interest-onboarding`
  - **선행 조건**: F-SHELL(단말기 프레임·라우터·API 클라이언트)과 F-REC 백엔드(`PUT /me/interests`)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 하나라도 머지 전이면 시작하지 말고 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`(전부), `docs/spec/05-screens.md` T7 행·"핵심 흐름" 1, `docs/spec/01-scope.md` "실험 추천"의 문답형 추천, `docs/spec/04-api.md` `PUT /me/interests`, `docs/planning/work-orders/F-REC-api.md` §4-1(검증 규칙), `docs/spec/07-design-guide.md` §1(연구동 색)

## 1. 목표
첫 로그인 사용자가 **3문항**(관심 연구동 · 학습 목표 · 수준)에 답하면 추천 초기 가중치가 저장되고, 그 뒤 캠퍼스 지도로 이어진다. 연구원 단말기 안(데스크톱 오버레이 / 모바일 전체 화면)에서 동작한다.

## 2. [범위] — 이 파일들만 만들거나 고친다
| 경로 | 내용 |
|---|---|
| `frontend/src/views/T7-onboarding/` | 화면 본체와 문항 컴포넌트 |
| `frontend/src/api/recommendations.ts` | `putInterests()` 추가만 (S14가 만든 파일이면 기존 함수 수정 금지, 없으면 새로 만듦) |
| `frontend/src/constants/labs.ts` | 연구동 4개 목록 상수 (§4) |
| `frontend/src/router/routes.ts` | **T7 항목의 `component`만** 실제 뷰로 교체 |
| 테스트 `*.test.ts` | 위 파일들 |

- 범위 밖(변경 요청으로): F-SHELL 공용 파일(`TerminalFrame`, `api/client.ts`, `stores/auth.ts`, `styles/`), A 소유 화면(S02·S03 로그인·가입 후 이동), `backend/`, `docs/`, `content/`.

## 3. 문항 (한 화면에 하나씩, 3단계 + 완료)
| 단계 | 질문 | 선택지 → API 값 | 규칙 |
|---|---|---|---|
| 1 | 어떤 연구동이 궁금한가요? | 운영체제 `os` · 네트워크 `network` · 데이터베이스 `db` · 자료구조 `ds` | **0~4개 복수 선택**. 0개면 "아직 모르겠어요"로 표시하고 진행 가능 |
| 2 | 무엇을 위해 공부하나요? | 면접 준비 `interview` · 기초 다지기 `fundamentals` · 프로젝트 활용 `project` | 1개 필수 |
| 3 | 지금 CS 실력은 어느 정도인가요? | 처음이에요 `beginner` · 기본은 알아요 `intermediate` · 자신 있어요 `advanced` | 1개 필수 |
- 상단에 진행 표시 `1 / 3`. "이전" / "다음"(필수 문항은 선택 전 비활성). 3단계에서 "저장하고 시작하기".
- 연구동 선택지는 카드형: 연구동 색 테두리(`--color-building-<slug>`) + 이름 + 한 줄 설명. 선택 상태는 체크 아이콘 + 글자("선택됨")로도 표시(색만으로 구분 금지). 목표·수준은 라디오 그룹(`role="radiogroup"`).
- 문구는 위 표 그대로 쓰되, 다듬어야 하면 완료 보고에 적는다.

## 4. 연구동 목록 상수 `constants/labs.ts`
- `[{slug:"os", name:"운영체제 연구동", hint:"프로세스·스케줄링·메모리"}, {slug:"network", ...}, {slug:"db", ...}, {slug:"ds", ...}]` — 이름은 `content/_buildings.yaml`과 **같게**, `hint`는 짧은 설명(자유 작성).
- 테스트에서 `content/_buildings.yaml`을 읽어 `kind: lab`·`status: open` 건물의 slug·name이 상수와 정확히 같은지 검사한다(`/campus/map` API가 생기면 그걸로 바꿀 수 있게 한 곳에만 둔다).
- YAML 파싱 의존성을 추가하지 말 것: 테스트에서는 해당 줄을 정규식으로 읽는다(`{ slug: os, kind: lab, name: ..., status: open, ... }` 한 줄 형식).

## 5. 동작
- **비로그인**: 문항 대신 "로그인하면 맞춤 추천을 받을 수 있어요" + 로그인 버튼(`/login?next=/campus/terminal/onboarding`) + "둘러보기"(`/campus`). 문항·저장 호출 없음.
- **저장**: `PUT /me/interests {preferred_buildings, goal, level}` (`api/client.ts` 사용).
  - 성공 → "추천 준비가 끝났어요" 완료 화면 1초 이내 표시 후 `next` 쿼리 경로로 이동(없으면 `/campus`). `next`는 **`/`로 시작하는 앱 내부 경로만** 허용(`//`·`http` 시작은 무시하고 `/campus` — 열린 리다이렉트 방지).
  - 400 `VALIDATION_FAILED` → `details`(DRF 형식)를 해당 문항 아래 표시하고 그 단계로 이동.
  - 401 → 비로그인 화면으로 전환. 그 외 오류·네트워크 → `ErrorState`(재시도 — 답은 유지).
  - 저장 중에는 버튼 비활성 + 스피너(중복 제출 방지).
- **나중에 하기**: 모든 단계에 "나중에" 링크 → 저장 없이 `next`(없으면 `/campus`)로 이동.
- **이미 설정한 사용자**(T6 "관심사 수정"에서 들어옴): 기존 값을 읽는 API가 없으므로 빈 상태로 시작하고, 상단에 "새로 답하면 기존 설정을 바꿔요" 안내(`GET /me/interests`가 생기면 미리 채우기 — 변경 요청).
- 단말기 닫기(ESC·닫기 버튼)는 F-SHELL `TerminalFrame` 동작을 그대로 따른다. 답하던 내용은 버려도 된다.

## 6. 접근성·스타일
- 단계가 바뀌면 그 단계 제목(`h2`)으로 포커스 이동. 진행 표시는 `aria-label="3단계 중 1단계"` 형식.
- 키보드만으로 끝까지 진행 가능(Tab·Space·Enter·화살표로 라디오 이동).
- 터치 영역 44px 이상, `.vue`에 HEX·`rgb()` 금지, 반투명 패널은 공용 클래스.

## 7. 테스트 (Vitest + @vue/test-utils, API 모킹)
1. 비로그인: 로그인 안내·버튼 경로(`next` 포함), PUT 호출 없음.
2. 단계 이동: 2·3단계는 선택 전 "다음"/"저장" 비활성, 1단계는 0개 선택으로 진행 가능, "이전"으로 돌아가도 답 유지.
3. 저장 본문: 선택 순서와 관계없이 `preferred_buildings` 중복 없이 전송, `goal`·`level` 값.
4. 성공 → `next` 경로 이동, `next` 없으면 `/campus`, `next=//evil.example`·`next=https://...` → `/campus`.
5. 400 → 해당 문항에 메시지 + 그 단계로 이동, 401 → 비로그인 화면, 500 → ErrorState 재시도 시 같은 본문 재전송.
6. 저장 중 중복 클릭 → PUT 1회.
7. "나중에" → PUT 없이 이동.
8. `constants/labs.ts`가 `content/_buildings.yaml`의 열린 연구동과 일치.
9. 접근성: 단계 전환 시 제목 포커스, 선택 상태 글자 표시, 라디오 그룹 역할.

## 8. 검증 (모두 통과한 결과를 보고)
```bash
cd frontend
pnpm install
pnpm lint
pnpm typecheck
pnpm format:check
pnpm test
pnpm build
```
- 가능하면 백엔드 + `pnpm dev`로 로그인 → `/campus/terminal/onboarding` → 저장 → `/campus` 이동까지 확인하고, 이어서 `GET /recommendations?context=home` 결과가 선택한 연구동 쪽으로 바뀌는지 본다(실험 데이터가 없으면 "확인 불가"로 보고). 데스크톱(오버레이)·모바일(375px, 전체 화면) 스크린샷 첨부. 띄운 프로세스는 끝나면 정리한다. 메인 DB를 지우거나 초기화하지 않는다.
- 실패한 검사는 "통과"라고 쓰지 않는다. 출력과 원인 추정을 그대로 보고한다.

## 9. 커밋 (Conventional Commits, 의미 단위 — 각 커밋에서 테스트 통과)
1. `feat(T7): 관심사 문답 3단계 화면`
2. `feat(T7): 관심사 저장·오류 처리·이동`
- `git add -A` 금지. 커밋 메시지·코드·주석에 AI 도구 서명(Co-Authored-By, "Generated with …")을 넣지 않는다.

## 10. 완료 보고 (AGENTS.md §8 형식) + 이 작업의 필수 항목
1. 브랜치·커밋 SHA·push 여부
2. 구현 요약 + 스크린샷
3. 명세에 없어서 정한 것(D 후보): 문항·선택지 문구, 연구동 0개 선택 허용, "나중에 하기", `next` 허용 규칙, 연구동 목록 상수
4. 검증 결과(명령별, 테스트 개수)
5. **변경 요청**:
   - (A) 회원가입(S03)·Google 첫 로그인(S06) 성공 후 `/campus/terminal/onboarding?next=/campus`로 이동 — 핵심 흐름 1(S03 → T7 → S10)
   - (F-REC 백엔드) `GET /me/interests` 추가 시 T7 미리 채우기·T1 "관심사 설정하기" 카드 표시 판단에 사용
   - (F-MAP) `/campus/map`이 생기면 연구동 목록을 API로 교체할지
6. 남은 일: T6 설정 화면의 "관심사 수정" 링크(F-TERM), T1 추천 위젯 배치(F-TERM)
