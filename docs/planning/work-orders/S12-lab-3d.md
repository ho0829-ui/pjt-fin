# 작업 지시서 — S12 3D 연구실 (기본 도형 3D + 2D 대체)

- 담당: B 최기영 · 화면 ID: **S12** (`/labs/:slug`) · 기능 ID: F-LAB · 요구사항: **F1308**(3D 연구실 템플릿 + 테마 스킨, 저사양 2D 대체)
- 브랜치: `feat/S12-lab-3d`
  - **선행 조건**: F-SHELL(`frontend/` 뼈대)과 F-LAB 백엔드(`GET /buildings/{slug}`, `GET /me/progress`)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 하나라도 머지 전이면 시작하지 말고 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` S11·S12 행, `docs/spec/07-design-guide.md` §1(건물 색·연구동 톤)·§2(장면 톤)·§5(3D·성능), `docs/spec/08-performance.md`(3D 목표), `docs/spec/01-scope.md` 범위 축소 순서(3D → 2D 대체), `docs/spec/00-overview.md` 미결 1(TresJS)

## 1. 목표
연구동에 들어가면 **실험대가 놓인 3D 연구실**이 보이고, 실험대를 누르면 실험(S13)으로 간다. 대표 실험대는 강조하고 내 진행 상태를 표시한다. 저사양·모바일·WebGL 미지원은 **2D 실험 목록**으로 대체한다.

### 이번 결정 (B 확인 — 2026-12-12)
- 3D 모델(glb)이 아직 없으므로 **Three.js 기본 도형**(상자·원기둥·평면)과 조명으로 연구실 템플릿 1개 + 연구동별 테마 스킨 4종을 만든다.
- 나중에 Blender 모델(glTF + Draco/KTX2)로 교체할 수 있게 **불러오기 자리**(로더 함수·에셋 표)만 만든다. 이번 PR에 glb·이미지 텍스처 파일을 넣지 않는다.
- **TresJS는 쓰지 않는다**(미결 1 — 강사 확인 전). Three.js를 직접 쓴다.

## 2. [범위] — 이 파일들만 만들거나 고친다
| 경로 | 내용 |
|---|---|
| `frontend/src/views/S12-lab/` | 화면 본체, 2D 실험 목록, 실험대 정보 카드, 품질 전환 UI |
| `frontend/src/three/` | Three.js 공용 코드: 장면 생성·정리, 품질 단계, 테마 스킨, 실험대 배치, 레이캐스트, 에셋 로더 자리 (B 소유 — `ownership.md`) |
| `frontend/src/api/campus.ts` | `getBuilding(slug)` 추가만 (다른 PR이 만든 함수는 수정 금지, 파일이 없으면 새로 만듦) |
| `frontend/src/api/experiments.ts` | `getMyProgress(buildingSlug)` 추가만 (S13 파일 — 기존 함수 수정 금지) |
| `frontend/src/router/routes.ts` | **S12 항목의 `component`만** 실제 뷰로 교체 |
| `frontend/package.json`, `frontend/pnpm-lock.yaml` | `three`, `@types/three`, `detect-gpu` 추가만 (이유: 07 §5가 지정한 3D 엔진·기기 품질 판별) |
| `frontend/public/detect-gpu/` | `detect-gpu` 벤치마크 데이터 자체 호스팅(§5-2) |
| 테스트 `*.test.ts` | 위 파일들 |

- 범위 밖(변경 요청으로): F-SHELL 공용 파일(`api/client.ts`, `stores/`, `styles/`, `components/`), `backend/`, `docs/`, `content/`, S11 전환 영상.
- **하지 않는 것**: S11 진입 전환 영상, 실제 glb 모델·텍스처, 캐릭터, 3D 지도, 실험(S13) 화면 안의 3D 배경.

## 3. 데이터
| 호출 | 용도 | 실패 시 |
|---|---|---|
| `GET /buildings/{slug}` (공개) | 건물 이름·`theme`·`color`·`kind`·`status`, published 실험 목록(slug·title·type_key·is_flagship·difficulty, 정렬 순서 그대로) | 404 → "없는 연구동" + 지도로. 그 외 `ErrorState` 재시도 |
| `GET /me/progress?building_slug={slug}` (로그인만) | 실험별 `status`·`best_score` | 실패해도 진행 표시만 끄고 화면은 정상 |
- `kind ≠ lab`(시설)이면 `/campus`로, `status ≠ open`(공사·예정)이면 `/campus/sites/:slug`(S25)로 바꿔 이동(`router.replace`).
- 실험이 0개면 3D 없이 `EmptyState`("아직 열린 실험이 없어요" + 지도로).

## 4. 화면 구성
- 상단: "← 캠퍼스"(`/campus`), 연구동 이름, 진행 요약(로그인: "완료 n / 전체 m"), **"2D 목록으로 보기 / 3D로 보기" 전환 버튼**.
- 본문: 3D 캔버스(§5) 또는 2D 목록(§6).
- **3D 모드에서도 오른쪽(모바일은 아래)에 접을 수 있는 실험 목록**을 함께 둔다 — 캔버스는 키보드·화면 읽기 프로그램으로 쓸 수 없으므로 같은 항목을 HTML로 제공한다(§7).
- 실험대를 고르면(3D 클릭·탭 또는 목록 포커스) 정보 카드: 제목, 대표 실험 표시, 난이도(1~3), 내 상태(시작 전·진행 중·완료 + 점수), "실험 시작" / "이어서 하기" 버튼 → `/experiments/:slug`.

## 5. 3D 장면 (`src/three/`)
### 5-1. 구조
- `createLabScene(canvas, options) → { setBenches(), setHighlight(), setQuality(), dispose() }` 형태의 **프레임워크 무관 모듈**. Vue 컴포넌트는 이것을 만들고 `onBeforeUnmount`에서 `dispose()`한다(지오메트리·머티리얼·렌더러·이벤트·`requestAnimationFrame` 모두 해제 — 메모리 누수 테스트 §9).
- `three`는 **S12 라우트에서만 동적 import**한다(첫 화면 번들에 넣지 않음). 빌드 결과에서 `three`가 별도 청크인지 보고한다.
- 연구실 템플릿: 바닥·벽 3면·천장 조명, 실험대 슬롯 = 실험 수만큼(최대 12). 배치 함수 `layoutBenches(count, flagshipIndex) → [{x, z, rotationY, scale}]`는 **순수 함수**(테스트 대상): 대표 실험대는 정면 중앙·1.3배, 나머지는 좌우 반원 배치, 겹치지 않음.
- 실험대: 상자 받침 + 위에 실험 타입을 나타내는 작은 기본 도형(cpu_scheduler = 작은 블록 줄, url_journey = 구, db_index = 얇은 판 더미, hash_table = 격자 상자, panel = 세운 판, 그 외 = 원기둥). 대표 실험대는 연구동 색 발광 테두리.
- 진행 표시: 완료 = 실험대 위 작은 체크 표시(평면 + 발광), 진행 중 = 반쯤 켜진 표시등, 시작 전 = 꺼짐. 색에만 의존하지 않게 모양도 다르게.
- 카메라: 고정 시점 + 좌우 약간 회전(드래그·스와이프, 각도 제한), 줌 없음. `prefers-reduced-motion`이면 회전 애니메이션·관성 없음.
- 선택: 레이캐스트로 실험대 클릭·탭 → `setHighlight(slug)` + 정보 카드. 호버(데스크톱)는 커서 변경 + 약한 강조.

### 5-2. 테마 스킨 (`theme` → 스킨)
| `theme` | 연구동 | 장면 톤 (07 §2: 따뜻한 실내 조명) | 기본 도형 소품 |
|---|---|---|---|
| `engine_room` | OS | 엔진룸, 오렌지 | 벽면 원기둥 파이프, 큰 톱니 원판 |
| `harbor_post_office` | 네트워크 | 항구·우체국, 블루 | 쌓인 상자(소포), 벽 선반 |
| `archive_stacks` | DB | 도서관 서고, 에메랄드 | 긴 책장(얇은 상자 반복) |
| `locker_room` | 자료구조 | 사물함실, 바이올렛 | 사물함 격자 벽 |
- 색은 **CSS 변수에서 런타임에 읽는다**(`getComputedStyle(document.documentElement).getPropertyValue("--color-building-os")` → `THREE.Color`). 코드에 HEX를 쓰지 않는다. 알 수 없는 `theme`은 중립 스킨 + 콘솔 경고.
- 반복 소품(책장 칸·사물함·상자)은 `InstancedMesh`로 그린다(07 §5).

### 5-3. 품질 단계 (07 §5)
| 단계 | 조건 | 설정 |
|---|---|---|
| 높음 | 데스크톱, GPU tier 3 | `devicePixelRatio` 최대 2, 그림자 켬, 안티에일리어싱 |
| 중간 | GPU tier 2 또는 모바일 tier 3 | 픽셀 비율 상한 1.5, 그림자 끔 |
| 낮음 | GPU tier 1 | 픽셀 비율 1, 그림자 끔, 소품 인스턴스 수 절반, 30fps 제한 |
| 대체(2D) | tier 0, WebGL 없음, `detect-gpu` 실패, 사용자가 2D 선택 | 3D 만들지 않음 → §6 |
- 판별: `detect-gpu`의 `getGPUTier({ benchmarksURL: "/detect-gpu" })` — 벤치마크 데이터를 **외부 CDN에서 받지 않도록** 패키지에 포함된 데이터를 `public/detect-gpu/`에 복사해 자체 호스팅한다. 패키지에 데이터가 없거나 크기가 2MB를 넘으면 멈추고 보고한다(외부 호출로 바꾸지 말 것). 판별 결과는 `sessionStorage`에 저장해 재사용.
- 결정 함수 `pickQuality({tier, isMobile, webgl, userPref}) → "high"|"medium"|"low"|"2d"`는 **순수 함수**(테스트 대상).
- **실행 중 하향**: 5초 평균 fps가 목표(데스크톱 50 / 모바일 25) 미만이면 한 단계 낮춘다(최대 2번, "낮음"에서도 부족하면 2D 제안 토스트 — 자동 전환은 하지 않음).
- `webglcontextlost` → 즉시 2D로 전환 + 안내 한 줄.
- 사용자 선택(3D/2D)은 `localStorage`(`lab-view-mode`)에 저장해 다음 방문에 적용.

### 5-4. glb 교체 자리
- `three/assets.ts`: `LAB_ASSETS: Record<theme, { url?: string }>` 표 — 지금은 전부 비어 있음. `loadLabModel(theme)`은 `url`이 없으면 `null`을 돌려주고 기본 도형 스킨을 쓴다. `GLTFLoader` + `DRACOLoader`·`KTX2Loader` 연결 코드는 넣되(`three/examples/jsm`), 디코더 경로는 상수로 두고 **이번엔 호출되지 않는다**(테스트로 확인).
- 에셋 규칙 주석: 원본 `.blend`·`.glb` 원본은 저장소 밖, 웹용 압축본만 배포 경로(handoff-checklist).

## 6. 2D 실험 목록 (대체 화면)
- 실험 카드 그리드(데스크톱 3열·태블릿 2열·모바일 1열): 연구동 색 테두리, 대표 실험 먼저·"대표" 배지, 제목, 난이도, 내 상태. 카드 전체가 링크(`/experiments/:slug`).
- 모바일(< 768px)은 **기본값이 2D**이고 "3D로 보기"를 눌러야 3D를 만든다(데이터·배터리 절약 — D 후보).

## 7. 접근성·스타일
- 3D 캔버스: `role="img"` + `aria-label="운영체제 연구동 3D 연구실, 실험대 n개"`, 조작은 옆 HTML 목록으로 모두 가능. 목록 항목 포커스 시 3D에서도 해당 실험대 강조.
- 정보 카드·목록은 반투명 패널, 터치 44px 이상, `.vue`에 HEX·`rgb()` 금지.
- 페이지 `<title>` = "{연구동 이름} · 연구실".

## 8. 성능 목표 (08 — 측정해서 보고)
- 데스크톱 60fps, 모바일 30fps(가능한 범위에서 Chrome DevTools 성능 탭 또는 `renderer.info`·fps 측정값 보고).
- 드로콜 수(`renderer.info.render.calls`) 50 이하, 지오메트리·텍스처 수 보고.
- `three` 청크 크기(gzip)와 S12 첫 진입 시간 보고.

## 9. 테스트 (Vitest — jsdom에는 WebGL이 없으므로 3D 렌더 자체는 모킹)
1. `layoutBenches`: 개수 1·5·12, 대표가 중앙·1.3배, 서로 겹치지 않음(거리 하한), 13개 이상은 12개까지만 + 경고.
2. `pickQuality`: 표의 모든 조건, 사용자 2D 선택 우선, WebGL 없음 → 2d, detect-gpu 실패 → 2d.
3. fps 하향 로직: 가짜 시간으로 5초 평균 미달 시 한 단계, 최대 2번, 그 뒤 2D 제안만.
4. 화면: 로딩·404·에러, 시설 slug → `/campus`, 공사 → `/campus/sites/:slug`, 실험 0개 EmptyState.
5. 진행 표시: 로그인 시 상태 매핑(시작 전·진행 중·완료+점수), 비로그인·진행 API 실패 시 표시 없이 정상.
6. 2D 목록: 대표 먼저, 카드 링크, 모바일 기본 2D, 전환 버튼 + `localStorage` 저장·복원.
7. 3D 모듈 모킹: 마운트 시 `createLabScene` 호출, 언마운트 시 `dispose` 호출, `webglcontextlost` → 2D 전환, 목록 포커스 → `setHighlight` 호출.
8. 테마 스킨: 4종 매핑, 알 수 없는 theme → 중립 + 경고, 색을 CSS 변수에서 읽음(HEX 하드코딩 없음 — `src/three/**/*.ts`에도 F-SHELL 토큰 검사 정규식 적용).
9. 에셋 로더: `url` 없으면 `null`, 로더 미호출.

## 10. 검증 (모두 통과한 결과를 보고)
```bash
cd frontend
pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 가능하면 백엔드 + `pnpm dev`로 연구동 4개를 열어 테마별 3D 장면, 실험대 클릭 → S13 이동, 2D 전환을 확인하고 데스크톱 3D 4장(테마별)·모바일 2D 1장 스크린샷과 §8 측정값을 첨부한다. 실험 데이터가 없으면 셸로 테스트용 실험을 넣되 **메인 DB를 지우거나 초기화하지 않는다.** 띄운 프로세스는 끝나면 정리한다.
- 실패한 검사는 "통과"라고 쓰지 않는다. 출력과 원인 추정을 그대로 보고한다.

## 11. 커밋 (Conventional Commits, 의미 단위 — 각 커밋에서 테스트 통과)
1. `feat(S12): 연구실 화면 — 데이터·2D 실험 목록·정보 카드`
2. `feat(S12): Three.js 연구실 템플릿 — 실험대 배치·선택·정리`
3. `feat(S12): 테마 스킨 4종 (기본 도형·인스턴싱)`
4. `feat(S12): 품질 단계·fps 하향·2D 대체, glb 불러오기 자리`
- `git add -A` 금지. 커밋 메시지·코드·주석에 AI 도구 서명(Co-Authored-By, "Generated with …")을 넣지 않는다. glb·이미지·영상 파일을 커밋하지 않는다.

## 12. 완료 보고 (AGENTS.md §8 형식) + 이 작업의 필수 항목
1. 브랜치·커밋 SHA·push 여부
2. 구현 요약 + 스크린샷 + 성능 측정값(§8)
3. 명세에 없어서 정한 것(D 후보): 기본 도형 스킨, 모바일 기본 2D, fps 하향 기준·횟수, 실험대 최대 12개·배치, 3D 옆 HTML 목록, `detect-gpu` 자체 호스팅
4. 검증 결과(명령별, 테스트 개수, `three` 청크 크기)
5. **변경 요청**: (A) 미결 1 TresJS 확인 결과에 따라 유지/전환, (B·사람) Blender 연구실 모델 4종 제작·압축 후 `LAB_ASSETS` 채우기, (A) 배포 시 `public/detect-gpu/` 캐시 정책
6. 남은 일: S11 진입 전환 영상, glb 모델 교체, 캐릭터·소품 디테일
