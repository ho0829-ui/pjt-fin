# 작업 지시서 — S10 캠퍼스 지도 (지도 API + 조감도·건물 핀·골든벨 배너)

- 담당: B 최기영 · 화면 ID: **S10** (`/campus`) · 기능 ID: F-MAP · 요구사항: F1307
- 브랜치: `feat/S10-campus-map`
  - **선행 조건**: F-SHELL(`frontend/` 뼈대·단말기 프레임)과 F-LAB 백엔드(`campus` 뷰 파일·공개 GET 응답 캐시)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 하나라도 머지 전이면 시작하지 말고 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `backend/CLAUDE.md`, `docs/spec/05-screens.md` S10·S11·S25 행, `docs/spec/07-design-guide.md`(건물 12색·핀 스타일·장면 톤), `docs/spec/04-api.md` §0·`/campus/map`·`/golden-bell/events`, `docs/design/mockups/README.md`
- 시안: `docs/design/mockups/key/CampusMap.dc.html`(S10 + 단말기). 소스를 읽어 배치·문구만 참고하고 색·글꼴은 토큰을 쓴다. README의 "시안과 확정 명세가 다른 곳"(하드웨어 연구동 없음 등)을 반영한다.
- 참고(이식 참고용, import 금지): v1 React 구현 `apps/web/src/screens/S10-campus-map/`(`mapSlots.ts` 핀 좌표, `buildingTarget.ts` 핀 → 이동 규칙, `S10.test.tsx`)

## 1. 목표
비로그인도 볼 수 있는 캠퍼스 지도. 조감도 위에 연구동·시설·공사/예정 부지 핀을 얹고, 핀을 누르면 해당 화면으로 이동한다. 골든벨 회차가 있으면 배너를 띄운다. 단말기(T1~T7)는 지도 위에 겹쳐 열린다.

### 이번에 하지 않는 것
- **접속자 수·캐릭터**(WS `/ws/campus/`) → 팀장 F-RT PR(#37) 머지 후 별도 지시서. 이번엔 핀에 인원 자리를 만들지 않는다.
- S11 진입 전환 영상, S12 3D 연구실, S25 공사 부지 화면(이동 경로만 연결).
- 지도 3D화, 이메일 미인증 배너(공용 — 범위 밖).

## 2. [범위] — 이 파일들만 만들거나 고친다
| 경로 | 내용 |
|---|---|
| `backend/apps/campus/{views,serializers,urls}.py` | `GET /campus/map` 추가 (F-LAB의 `/buildings/{slug}`는 수정 금지) |
| `backend/apps/campus/tests/`의 **새 파일** | 테스트 (A의 `test_presence_ws.py` 수정 금지 — 깨지면 멈추고 보고) |
| `frontend/src/views/S10-campus-map/` | 지도 화면·핀·배너 컴포넌트, 핀 좌표·이동 규칙 |
| `frontend/src/assets/campus/aerial-v1.webp` | v1 조감도 이미지 복사(`apps/web/src/assets/campus/aerial-v1.webp`, 약 200KB — 웹용 경량본) |
| `frontend/src/api/campus.ts`, `frontend/src/api/goldenBell.ts` | API 함수 |
| `frontend/src/router/routes.ts` | **S10 항목의 `component`만** 실제 뷰로 교체(자식 라우트 T1~T7 구조는 그대로) |
| 테스트 `*.test.ts` | 위 파일들 |

- 범위 밖(변경 요청으로): 🔒 `backend/config/`·`apps/common/`·`pyproject.toml`·마이그레이션(이번 PR은 모델 변경 없음 — 마이그레이션이 생기면 멈추고 보고), `apps/goldenbell/`(A), F-SHELL 공용 파일(`TerminalFrame`, `api/client.ts`, `styles/`), `docs/`, `content/`.

## 3. 백엔드 `GET /api/v1/campus/map` (공개·캐시)
- 모든 `Building`을 `sort_order`, slug 순으로: `{ "buildings": [{ id, slug, kind, name, status, map_slot, theme, module_key, color, sort_order }] }` (v1 `docs/openapi/core.yaml` `CampusMapResponse`와 같은 필드).
- 인증 헤더를 보내도 쓰지 않는다(`authentication_classes = []`, `permission_classes = [AllowAny]`). `GET`만 허용(그 외 405).
- 공개 GET 응답 캐시(9개 allow-list 중 하나 — D54)는 공용 도구 `apps.common.cache`(A PR #41, `backend/CLAUDE.md`에 같은 규칙)로 적용한다. 쿼리 파라미터가 없으므로 `query_params` 없이 scope `campus`:
```python
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.common.cache import cached_public_get

class CampusMapView(APIView):
    authentication_classes = []           # 캐시하는 뷰는 인증 없음 + AllowAny (개인화 금지)
    permission_classes = [AllowAny]
    http_method_names = ["get", "head", "options"]

    @cached_public_get("campus")          # 가장 안쪽
    def get(self, request):
        return Response({"buildings": list_buildings()})

# 함수 뷰 순서: @api_view(["GET"]) → @authentication_classes([]) → @permission_classes([AllowAny]) → @cached_public_get(...)
```
- 목록에 없는 쿼리 파라미터가 붙으면 도구가 캐시를 건너뛴다. 2xx가 아닌 응답·512KB 초과 본문은 저장하지 않는다. 무효화는 건물 데이터를 바꾸는 쪽(F-DATA `sync_content`)이 커밋 뒤 전체 `invalidate()`로 한다 — 이 PR에서 무효화 코드를 만들지 않는다. 반영은 최대 TTL(60초)만큼 늦을 수 있다.
- Django 캐시·`django_redis`·`delete_by_prefix`를 직접 쓰지 않는다.
- drf-spectacular에 응답 serializer 연결(`spectacular --validate --fail-on-warn` 통과).
- 건물이 0개면 `{"buildings": []}` 200.

## 4. 프론트 화면
### 4-1. 데이터
- 진입 시 `GET /campus/map`. 로딩 = 조감도 위 스켈레톤 핀, 에러 = `ErrorState`(재시도), 건물 0개 = `EmptyState`("캠퍼스 준비 중").
- `GET /golden-bell/events`(공개)로 배너 판단(§4-4). 실패해도 지도는 그대로(배너만 숨김).

### 4-2. 조감도·핀
- 조감도 이미지를 화면 비율에 맞춰 표시(`object-fit: cover`가 아니라 **이미지 비율 유지 + 컨테이너 안 % 좌표**로 핀이 어긋나지 않게). 글자는 이미지에 없고 HTML로만.
- 핀 좌표: `map_slot` → `{x, y}`(%) 표 `mapSlots.ts` — v1 값을 그대로 쓴다. 표에 없는 `map_slot`은 핀을 그리지 않고 콘솔 경고(테스트로 확인).
- 핀 모양(07 §1): 건물 대표 색 테두리(`--color-building-<slug>` 토큰 — API의 `color` HEX를 인라인 스타일로 쓰지 말 것), 이름 라벨. `status=open`은 실선, `construction`·`planned`는 **점선 테두리 + 저채도**(시각 위계 하향) + "공사 중"/"예정" 글자.
- 핀은 `<button>`(또는 `RouterLink`), `aria-label="운영체제 연구동, 운영 중"` 형식, 터치 영역 44px 이상, 포커스 링 표시. 키보드 Tab 순서 = `sort_order`.
- 모바일(< 768px): 지도를 가로 스크롤/핀치 대신 **화면 폭에 맞춘 축소 + 아래에 건물 목록(같은 이동 규칙)**을 함께 보여 준다(작은 핀을 누르기 어려움 대비).

### 4-3. 핀 → 이동 규칙 (`buildingTarget.ts`, v1 규칙 이식)
| 건물 | 이동 |
|---|---|
| `status` ≠ `open` (공사·예정) | `/campus/sites/:slug` (S25) |
| 연구동(`kind=lab`) | `/campus/enter/:slug` (S11 → S12) |
| 시설 `control_room` / `my_lab` / `library` / `lounge` / `conference` | `/control-room` / `/my-lab` / `/library` / `/lounge` / `/conference` |
| 시설 `golden_bell`(대강당) | 진행 중(`live`) 회차가 있으면 `/golden-bell/:eventId`, 없으면 안내 토스트 "지금 열린 골든벨이 없어요" + 다음 예정 시각(있으면) |
| 그 밖의 `module_key` | 안내 토스트 "준비 중인 시설이에요" |

### 4-4. 골든벨 배너
- 회차 목록에서 `status=live`가 있으면 상단 강조 배너 "골든벨 진행 중 · {title} · 참가 {participant_count}명" + "입장하기"(`/golden-bell/:id`).
- 없고 `scheduled` 중 가장 이른 회차가 **24시간 이내**면 "골든벨 {HH:mm} 시작 예정 · {title}"(KST 표시). 그 외 배너 없음.
- 배너 색은 대강당 토큰(`--color-building-hall`). 닫기 버튼(세션 동안만 숨김).
- 이동은 앱 내부 경로(`/golden-bell/:id`)로 한다. 응답의 `join_url`(절대 URL)은 쓰지 않는다.
- 60초마다 회차 목록 재조회(탭이 숨겨지면 중지).

### 4-5. 단말기
- 오른쪽 아래 "연구원 단말기" 버튼 → `/campus/terminal/home`(T1). 단말기가 열린 동안 지도는 뒤에 그대로(F-SHELL 자식 라우트 구조 + `TerminalFrame`).
- 상단 바: 서비스 이름 자리(시안 `[서비스 이름]` — 미정이므로 `VITE_APP_NAME` 또는 "CS 실험 캠퍼스"), 비로그인 시 "로그인"(`/login?next=/campus`).

### 4-6. 스타일
- 바탕 `--color-base`, 반투명 패널(`.panel`), `.vue`에 HEX·`rgb()` 금지. 조감도 위 라벨은 대비 4.5:1 이상이 되도록 패널 배경을 깐다.
- `prefers-reduced-motion`이면 핀 호버·배너 애니메이션 없음.

## 5. 테스트
### 백엔드 (pytest-django)
1. `/campus/map`: 200, `sort_order` 순, 필드 10개 정확, 공사·예정 건물 포함, 건물 0개 빈 배열.
2. Authorization 헤더(잘못된 토큰 포함)를 보내도 200(인증 안 씀).
3. POST·PUT → 405, 두 번째 요청은 DB 쿼리 0(`django_assert_num_queries(0)`), 캐시 끄기는 `get_redis().set(cache_off_key(), "1", ex=30)`로 설정해 우회 확인. 캐시 정리 코드는 쓰지 않는다(루트 `backend/conftest.py`가 테스트마다 비운다).
### 프론트 (Vitest, API 모킹)
4. 로딩·에러(재시도)·빈 상태.
5. 핀: `map_slot` 좌표대로 위치, 표에 없는 슬롯 미표시 + 경고, 점선·"공사 중" 표시, `aria-label`.
6. 이동 규칙 표 전체(연구동·공사·예정·시설 5종·대강당 live 있음/없음·미지원 module_key).
7. 골든벨 배너: live 우선, 24시간 이내 scheduled만, 25시간 뒤는 없음, API 실패 시 배너 숨김 + 지도 정상, 닫기, 탭 숨김 시 재조회 중지(가짜 타이머).
8. 단말기 버튼 → `/campus/terminal/home`에서 지도 유지 + 단말기 표시.
9. 모바일 폭에서 건물 목록 표시.
10. `mapSlots.ts`의 슬롯 키가 `content/_buildings.yaml`의 `map_slot` 12개와 정확히 같은지(파일을 읽어 정규식 검사 — YAML 의존성 추가 금지).

## 6. 검증 (모두 통과한 결과를 보고)
```bash
cd backend
uv run ruff check . && uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py spectacular --file /dev/null --validate --fail-on-warn
uv run pytest apps/campus && uv run pytest

cd ../frontend
pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 가능하면 백엔드 + `pnpm dev`로 `/campus`를 열어 핀 12개 위치가 조감도 건물과 맞는지, 핀 이동, 단말기 열기를 확인하고 데스크톱(1440×900)·모바일(375px) 스크린샷을 첨부한다. 건물 데이터가 DB에 없으면(콘텐츠 동기화 전) 테스트용으로 `content/_buildings.yaml` 값을 셸에서 넣어 확인하되 **메인 DB를 지우거나 초기화하지 않는다.** 띄운 프로세스는 끝나면 정리한다. `docker compose down` 금지.
- 실패한 검사는 "통과"라고 쓰지 않는다. 출력과 원인 추정을 그대로 보고한다.

## 7. 커밋 (Conventional Commits, 의미 단위 — 각 커밋에서 테스트 통과)
1. `feat(S10): GET /campus/map — 건물 목록 공개 API (응답 캐시)`
2. `feat(S10): 캠퍼스 지도 — 조감도·건물 핀·이동 규칙`
3. `feat(S10): 골든벨 배너, 단말기 진입, 모바일 건물 목록`
- `git add -A` 금지. 커밋 메시지·코드·주석에 AI 도구 서명(Co-Authored-By, "Generated with …")을 넣지 않는다.

## 8. 완료 보고 (AGENTS.md §8 형식) + 이 작업의 필수 항목
1. 브랜치·커밋 SHA·push 여부
2. 구현 요약 + 스크린샷
3. 명세에 없어서 정한 것(D 후보): 대강당 핀 이동 규칙, 골든벨 배너 24시간 기준·60초 재조회, 모바일 건물 목록, 서비스 이름 자리 문구
4. 검증 결과(명령별, 테스트 개수)
5. **변경 요청**: (A) 서비스 이름 확정, (A) 이메일 미인증 배너를 공용 레이아웃에 둘 위치, (F-RT 머지 후) 접속자 수·캐릭터 지시서
6. 남은 일: 접속자 수·캐릭터(WS), S11 진입 전환, S25 공사 부지
