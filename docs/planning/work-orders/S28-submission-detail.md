# 작업 지시서 — S28 학회 제출물 상세·실행

- 담당: B 최기영 · 화면 ID: **S28** (`/conference/:id`) · 기능 ID: F-CONF · 요구사항: **F1303**
- 브랜치: `feat/S28-submission-detail`
  - **선행 조건**: S23(`feat/S23-conference-gallery`)과 S13(`SimulatorHost`), 시뮬레이터 화면 4종(F-SIM UI)이 `main`에 머지된 뒤 분기한다. 일부 시뮬레이터 화면이 아직이면 그 타입은 S13처럼 "준비 중"으로 표시하고 시작해도 된다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` S28 행, `docs/planning/work-orders/F-CONF-api.md` §4·§5, `docs/planning/work-orders/S13-experiment-screen.md` §7·§8·§11(`SimulatorHost`·질문하기 전달·`MarkdownView`)

## 1. 목표
제출된 실험 설정의 설명을 읽고 **그 설정으로 시뮬레이터를 바로 실행**한다. 좋아요, 연결된 라운지 토론으로 이동.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/S28-submission-detail/` | 화면 |
| `frontend/src/api/conference.ts` | 상세 조회 함수 추가만 |
| `frontend/src/router/routes.ts` | **S28 항목의 `component`만** 교체 |
| 테스트 `*.test.ts` | |
- 범위 밖: `SimulatorHost`·시뮬레이터 UI(사용만), S13 뷰, F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 화면 (`GET /submissions/{id}`)
- 404 → "없거나 비공개인 제출물" + 갤러리로. 에러 재시도.
- 머리: 제목, 타입 배지, 작성자(→ S30), 제출일, 좋아요(S23과 같은 동작).
- 상태 배지: 작성자·admin이 미채택 제출물을 볼 때 "검토 중"/"반려됨" + `review_note`(작성자에게만 오는 값). 작성자이고 `reviewing`·`rejected`면 "수정하기"(→ `/conference/submit?edit={id}`)와 "삭제"(확인 대화상자 → `DELETE` 204 → `/my-lab?tab=submissions`; 409면 "채택된 제출물은 지울 수 없어요").
- 초록: `MarkdownView`.
- **실행**: `SimulatorHost`에 `type_key`·`config`를 그대로 넣어 실행(저장·진행 기록 없음 — 이 화면은 `ExperimentProgress`를 쓰지 않는다). "설정 다시 불러오기" 버튼으로 원래 `config`로 되돌림.
- "이 설정 질문하기": S13과 같은 전달 저장소로 `simulator_state`를 넘기고 `/lounge/write?submission={id}`로.
- 토론: `post_id`가 있으면 "라운지 토론 보기"(→ `/lounge/posts/:post_id`), 없으면 숨김.

## 4. 테스트
1. 404·에러. 2. 채택 제출물: 실행 영역에 `type_key`·`config` 전달. 3. 미채택 + 작성자: 상태·사유·수정·삭제 버튼, 409 안내. 4. 좋아요. 5. 토론 링크 유무. 6. 질문하기 전달 저장소·이동 경로. 7. 진행 기록 API 미호출.

## 5. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 실패한 검사는 그대로 보고한다. 커밋: `feat(S28): 학회 제출물 상세 — 설정 바로 실행·좋아요·토론 연결`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(실행 시 기록 없음, `?submission=` 질문하기), 변경 요청((A) S27이 `?submission=`도 받도록).
