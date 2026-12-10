# apps/web — 프론트 규칙

먼저 읽기: 루트 `CLAUDE.md`, `docs/ownership.md`, `docs/spec/05-screens.md`, `docs/spec/07-design-guide.md`

## 소유
- 앱 셸·공용(`routes.tsx`, `components/`, `three/`, `simulators/`, 공용 `stores/`, 테마, 설정) = **B 최기영**
- 화면 폴더는 화면 ID별 담당자 (`docs/ownership.md`). A의 화면도 B의 공용 컴포넌트를 쓴다
- 공용 컴포넌트가 더 필요하면 B에게 요청. 급하면 자기 화면 폴더 안에 먼저 만들고 나중에 B가 옮긴다

## 스택
TypeScript(strict), React, Vite, React Three Fiber + drei, TanStack Query, Zustand, Tailwind, pnpm

## 구조
```
src/
├── routes.tsx                 # 모든 화면 ID를 미리 등록 (B)
├── screens/<화면ID>-<이름>/   # 예: S13-experiment/, G3-question/
├── components/                # 공용 UI (패널, 버튼, 단말기 프레임)
├── three/                     # 3D 공용 (연구실 템플릿, 테마 스킨, 품질 단계)
├── simulators/<type_key>/     # engine.ts(순수 함수) + 화면 컴포넌트
├── api/                       # 생성된 타입 + 클라이언트 (직접 수정 금지)
└── stores/
```

## 규칙
- API 타입은 `pnpm gen:api`로 생성. 손으로 만들지 않는다. 없는 필드를 쓰지 않는다
- 서버 데이터는 TanStack Query, 화면 상태만 Zustand
- 모든 화면: 로딩 / 비어 있음 / 에러 상태. AI 화면은 예산 초과(`AI_BUDGET_EXCEEDED`) 상태
- 색·패널·글꼴은 디자인 가이드의 값을 Tailwind 테마로만 사용 (임의 색 금지)
- 시뮬레이터는 `type_key`별 컴포넌트 + `config`(JSON)만으로 동작해야 한다 (하드코딩 금지 → 데이터만 바꿔 재사용). 설정 형식은 `docs/spec/11-experiment-types.md`
- 시뮬레이터 상태는 조교 요청의 `simulator_state`로 보낼 수 있게 직렬화 가능하게 유지

## 3D·성능
- glTF(Draco, KTX2), 인스턴싱, 에셋 용량 예산 준수
- 품질 단계(`detect-gpu`): high / medium / low / 2D 대체
- 목표: 데스크톱 60fps, 모바일 30fps. 지도 첫 화면 2.5초
- 무거운 에셋은 지연 로딩, 전환 영상 재생 중 다음 장면 프리로드

## 개발
- 포트·모드는 `.env` (worktree마다 다름, `scripts/setup-worktree.sh`)
- Vite 프록시로 운영과 같은 출처를 만든다: `/api` → `API_MODE=mock`이면 Prism(`MOCK_PORT`), `real`이면 Core(`CORE_PORT`) / `/ai` → AI(`AI_PORT`) / `/rt` → Realtime(`RT_PORT`, ws)
- 실시간: WebSocket 재연결 + `state` 메시지로 재동기화
