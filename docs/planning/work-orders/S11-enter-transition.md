# 작업 지시서 — S11 연구동 진입 전환

- 담당: B 최기영 · 화면 ID: **S11** (`/campus/enter/:slug`) · 기능 ID: F-MAP · 요구사항: F1308(진입 전환 영상)
- 브랜치: `feat/S11-enter-transition`
  - **선행 조건**: S10(`feat/S10-campus-map`)과 S12(`feat/S12-lab-3d`)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` S11 행, `docs/spec/07-design-guide.md` §1·§4(영상 규칙), `docs/spec/00-overview.md` D03

## 1. 목표
지도에서 연구동 핀을 누르면 짧은 전환(영상 또는 CSS 연출) 뒤 3D 연구실(S12)로 들어간다. 언제든 건너뛸 수 있다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/S11-enter/` | 전환 화면 |
| `frontend/src/router/routes.ts` | **S11 항목의 `component`만** 교체 |
| `frontend/.env.example` | `VITE_ASSET_BASE_URL=`(빈 값) 한 줄 추가만 |
| 테스트 `*.test.ts` | |
- 범위 밖: 영상 파일(저장소에 넣지 않음 — 07 §4·handoff-checklist), S10·S12 파일, F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 동작
1. `GET /buildings/{slug}`(공개·캐시)로 이름·`theme`·`kind`·`status` 확인. 시설이면 `/campus`, 공사·예정이면 `/campus/sites/:slug`, 404면 지도로 + 안내 토스트(`router.replace`).
2. 동시에 S12 화면 청크를 미리 불러온다(라우트 컴포넌트 `import()` 호출 — `three` 청크 포함).
3. 전환 연출:
   - `VITE_ASSET_BASE_URL`이 있으면 `<video muted playsinline autoplay preload="auto">`로 `{BASE}/videos/enter-{slug}.webm`(+ `.mp4` source) 재생. 끝나면 이동. 2초 안에 재생이 시작되지 않거나 `error` 이벤트면 CSS 연출로 바꾼다.
   - 없으면 CSS 연출: 연구동 색(`--color-building-<slug>` 토큰) 빛이 퍼지며 연구동 이름이 떠오르는 1.5초 애니메이션 → 이동.
   - `prefers-reduced-motion`이면 연출 없이 연구동 이름만 0.3초 보이고 이동.
4. "건너뛰기" 버튼(처음부터 보임, 포커스 가능)과 Esc·Enter·화면 탭 → 즉시 이동.
5. 이동은 `router.replace(`/labs/${slug}`)` — 뒤로 가기 시 전환 화면이 다시 나오지 않게.
6. 같은 세션에서 같은 연구동을 두 번째로 들어가면 연출을 0.5초로 줄인다(`sessionStorage`).

## 4. 접근성·스타일
- 영상에는 소리가 없고 글자 정보가 없다(이름은 HTML로 위에 표시). `aria-live="polite"`로 "운영체제 연구동으로 들어가는 중".
- `.vue`에 HEX·`rgb()` 금지.

## 5. 테스트 (Vitest, API·타이머 모킹)
1. 연구동 → 1.5초 뒤 `/labs/:slug`로 `replace`, 시설·공사·404 → 각 이동.
2. 건너뛰기·Esc·Enter·탭 → 즉시 이동, 타이머 정리.
3. `VITE_ASSET_BASE_URL` 있음 → video 요소와 두 source 경로, `ended` → 이동, `error`·2초 무재생 → CSS 연출.
4. reduced-motion → 0.3초, 두 번째 방문 → 0.5초.
5. S12 청크 미리 불러오기 호출.

## 6. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 가능하면 `pnpm dev`로 지도 → 핀 → 전환 → S12를 확인하고 스크린샷(연출 중 1장)을 첨부한다. 실패한 검사는 그대로 보고한다.
- 커밋: `feat(S11): 연구동 진입 전환 — 영상·CSS 연출·건너뛰기`. `git add -A` 금지, AI 도구 서명 금지, 영상 파일 커밋 금지.
- 완료 보고(AGENTS.md §8): D 후보(영상 경로 규칙 `videos/enter-{slug}`, 2초 대기 후 대체, 재방문 단축), 변경 요청((A) 배포 시 `VITE_ASSET_BASE_URL`·CDN 경로, (사람) 전환 영상 4종 제작 — Higgsfield, WebM/MP4, 각 2MB 이하 권장).
