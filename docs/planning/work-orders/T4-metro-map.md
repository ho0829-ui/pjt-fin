# 작업 지시서 — T4 학습 노선도

- 담당: B 최기영 · 화면 ID: **T4** (`/campus/terminal/metro`) · 기능 ID: F-TERM · 요구사항: F1310(학습 노선도)
- 브랜치: `feat/T4-metro-map`
  - **선행 조건**: F-DATA(개념 500+ fixture), F-LAB 백엔드(`/concepts`), F-MYLAB 백엔드(`/me/progress`의 `concept_slugs`)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` T4 행, `docs/spec/04-api.md` `/concepts`·`/concepts/{slug}`·`/me/progress`, `docs/spec/07-design-guide.md` §1(연구동 색 — 노선도에 같은 색 반복), `docs/design/mockups/Metro.dc.html`(지하철 노선도 시안 — 분위기만 참고)

## 1. 목표
500개 넘는 CS 개념을 **지하철 노선도**처럼: 연구동 = 노선(색), 개념 = 역, 선후 관계 = 선로. 내가 익힌 역은 불이 켜진다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/T4-metro/` | 화면, 역 상세 시트, 검색 |
| `frontend/src/views/T4-metro/layout.ts` | 노선도 배치 순수 함수 |
| `frontend/src/api/concepts.ts` | 그래프·상세 함수 추가만 (S14 함수 수정 금지) |
| `frontend/src/router/routes.ts` | **T4 항목의 `component`만** 교체 |
| 테스트 `*.test.ts` | |
- 범위 밖: F-SHELL 공용 파일, `backend/`, `docs/`. 그래프 라이브러리 추가 금지(SVG 직접).

## 3. 데이터
- `GET /concepts`(공개·캐시, 500+ 한 번에) → `{slug, name, building_slug, origin, prerequisite_slugs}`.
- 로그인: `GET /me/progress` → `completed` 실험의 `concept_slugs` = 익힌 개념, `in_progress` = 진행 중 개념.
- 역 상세: `GET /concepts/{slug}`(요약·출처·선행/후속·관련 실험) — 시트를 열 때만.

## 4. 배치 (`layout.ts`, 순수 함수 — 테스트 대상)
- 노선 = `building_slug`(os·network·db·ds) + 일반 노선(`null` → 회색, `--color-ink-subtle`). 노선마다 가로 띠.
- 역의 가로 위치 = 선행 관계 깊이(가장 긴 선행 경로 길이, 순환이 있으면 그 간선 무시 + 경고). 같은 깊이의 역이 많으면 띠 안에서 세로로 나눔.
- 다른 노선의 선행 개념으로 이어지면 환승 선로(곡선)로 그린다.
- 결과: `{stations: [{slug, x, y, line}], tracks: [{from, to, transfer}]}`. 500개 기준 계산 50ms 이하(테스트에서 시간 상한).

## 5. 화면
- SVG 노선도 + 팬(드래그)·줌(버튼·휠·핀치, 0.5~3배). 첫 화면은 내 진행 노선(없으면 전체)에 맞춤.
- 역 표시: 익힘 = 채운 원 + 연구동 색, 진행 중 = 반쯤 채움, 미학습 = 빈 원. 실험 연계 개념(`origin=content`)은 큰 역. 줌이 작을 때는 큰 역 이름만, 확대하면 모든 이름.
- 역 클릭 → 아래 시트: 이름·요약·출처(위키백과면 "출처: 위키백과, CC BY-SA 4.0" + 문서 링크)·선행/후속 개념(누르면 그 역으로 이동)·관련 실험(→ S13)·강의 영상(S14의 `VideoList` 재사용).
- 상단: 개념 검색(이름 부분 일치, 결과 선택 → 그 역으로 이동·강조), 노선 필터(연구동 칩).
- `?focus={slug}` 쿼리면 그 역으로 이동·강조(S20 약점 개념 링크).
- 성능: 역 500+개를 한 SVG에 그리되 화면 밖 역의 이름 `<text>`는 그리지 않는다. 팬·줌은 `transform`만 바꾼다.

## 6. 접근성·스타일
- 노선도 옆(모바일은 탭 전환)에 **목록 보기**: 노선별 역 목록(익힘 상태 글자 포함) — 캔버스형 SVG를 키보드로 다 쓰기 어렵기 때문. 검색·필터·시트는 키보드로 모두 가능.
- 색만으로 상태 구분 금지(원 채움 모양), `.vue`·`layout.ts`에 HEX 금지(토큰).

## 7. 테스트
1. `layout.ts`: 깊이 계산, 순환 간선 무시, 같은 깊이 분산, 환승 선로 표시, 500개 성능 상한.
2. 진행 상태 매핑(completed·in_progress의 `concept_slugs`), 비로그인은 전부 미학습.
3. 검색·노선 필터·`?focus=` 이동.
4. 역 시트: 상세 호출은 열 때만, 출처 표기, 선행 개념 클릭 이동, 관련 실험 링크.
5. 목록 보기에 모든 역·상태 글자.
6. 로딩·에러(재시도)·개념 0개 빈 상태.

## 8. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 가능하면 F-DATA fixture를 적재한 백엔드로 띄워(메인 DB 초기화·삭제 금지 — `loaddata`만) 스크린샷(전체·확대·시트)과 첫 렌더 시간을 첨부한다. 실패한 검사는 그대로 보고한다.
- 커밋: `feat(T4): 학습 노선도 배치 함수`, `feat(T4): 노선도 화면 — 팬·줌·역 상세·검색·목록 보기`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(깊이 기반 배치, 익힘 판정 = completed 실험 개념, 일반 노선 회색), 변경 요청((A) 미결 3 CC BY-SA 표기 방식 확인).
