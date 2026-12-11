# 작업 지시서 — S29 학회 제출 (작성·수정)

- 담당: B 최기영 · 화면 ID: **S29** (`/conference/submit`) · 기능 ID: F-CONF · 요구사항: **F1303** · 🖥 데스크톱 중심
- 브랜치: `feat/S29-submission-form`
  - **선행 조건**: F-CONF 백엔드와 S13(`SimulatorHost`)·F-SIM(`config.generated.ts`, 엔진 `validateConfig`)이 `main`에 머지된 뒤 분기한다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` S29 행, `docs/spec/11-experiment-types.md`, `docs/planning/work-orders/F-CONF-api.md` §4(검증 규칙)

## 1. 목표
실험 타입을 고르고 설정(`config`)을 편집·미리보기한 뒤 학회에 제출한다. `?edit={id}`면 내 제출물 수정.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/S29-submission-form/` | 화면, 단계 컴포넌트 |
| `frontend/src/api/conference.ts` | 제출·수정 함수 추가만 |
| `frontend/src/router/routes.ts` | **S29 항목의 `component`만** 교체 |
| 테스트 `*.test.ts` | |
- 범위 밖: 시뮬레이터 UI·엔진(사용만), F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 화면
- 비로그인: 로그인 안내(`/login?next=/conference/submit`).
- 1단계 **타입 선택**: 4종 카드(CPU 스케줄링·URL 여행·인덱스·해시 테이블).
- 2단계 **설정**: 시뮬레이터 화면의 설정 패널을 그대로 쓰는 **편집 모드**(각 시뮬레이터 UI가 설정 패널을 별도 컴포넌트로 내보내면 그것을 쓰고, 없으면 `SimulatorHost`에 `config`를 넣고 화면 안 설정 패널로 편집 → 변경 이벤트로 `config`를 받는다). 옆 "고급: JSON 보기"(읽기 전용, 복사 버튼).
  - 시작값 = 엔진 `DEFAULT_CONFIG`. 엔진 `validateConfig` 오류는 즉시 표시하고 다음 단계 비활성. JSON 4,096바이트 초과도 막는다.
  - 미리보기 = 같은 화면에서 실행.
- 3단계 **설명**: 제목(1~100자), 초록(1~2,000자, 마크다운 + 미리보기 탭 — `MarkdownView`), 글자 수 표시.
- 제출: `POST /submissions` → 201 → "검토 중이에요. 채택되면 학회장에 공개돼요" → `/my-lab?tab=submissions`. 400 → `details`(특히 `details.config`)를 해당 단계로 돌아가 표시, 429 → `Retry-After` 안내.
- **수정 모드**(`?edit={id}`): `GET /submissions/{id}`로 채우고 `PATCH`. `accepted`면 "채택된 제출물은 수정할 수 없어요" + 상세로. 남의 것·404 → 안내.
- 떠날 때 작성 중 내용이 있으면 확인(라우터 가드 + `beforeunload`).

## 4. 테스트
1. 비로그인 안내. 2. 단계 이동·필수값 검사·글자 수 경계. 3. `validateConfig` 오류 시 진행 불가, 4,097바이트 막기. 4. 제출 본문(`type_key`·`config`·`title`·`abstract`), 201 이동, 400 `details.config` → 2단계 표시, 429 안내. 5. 수정 모드 채우기·PATCH·accepted 차단. 6. 이탈 확인.

## 5. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 실패한 검사는 그대로 보고한다. 커밋: `feat(S29): 학회 제출 — 타입 선택·설정 편집·미리보기·수정 모드`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(3단계 구성, 설정 편집 방식), 변경 요청(시뮬레이터 UI에서 설정 패널을 분리해 내보내는 리팩터가 필요하면 별도 PR로).
