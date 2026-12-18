# 작업 지시서 — S14 퀴즈 결과 + 다음 실험 추천

- 담당: B 최기영 · 화면 ID: **S14** (`/experiments/:slug/result`) · 기능 ID: F-LAB, **F-REC**(추천 위젯) · 요구사항: F1310, **F1301**(필수), F1302(YouTube 영상)
- 브랜치: `feat/S14-experiment-result`
  - **선행 조건**: S13(`feat/S13-experiment-screen`)이 `main`에 머지된 뒤 최신 `main`에서 분기한다(전달 저장소 `stores/experimentHandoff.ts`를 쓴다). 머지 전이면 시작하지 말고 멈춘다.
  - 추천 API(F-REC 백엔드)는 **아직 없어도 된다.** 이번 PR은 명세 형식대로 만들고 테스트는 모킹한다(§5). 실제 연결 확인은 F-REC 머지 후.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`(전부), `docs/spec/05-screens.md` S14 행·"핵심 흐름" 1·2, `docs/spec/01-scope.md` "실험 추천 (F1301 / F-REC)", `docs/spec/04-api.md` §0·"실험 추천·관심사"·"캠퍼스·실험·퀴즈"(`/concepts/{slug}/videos`, `/me/attempts`), `docs/spec/07-design-guide.md` §1, `docs/spec/00-overview.md` D54·D57

## 1. 목표
실험을 마친 사용자에게 **채점 결과·해설**, **지도교수 안내**, **다음 실험 추천(F1301)**, **관련 강의 영상**을 보여 주고 다음 학습으로 이어지게 한다. 추천 목록은 T1(단말기 홈)·S26(라운지 글 상세, A)에서도 쓰므로 **공용 위젯**으로 만든다.

## 2. [범위] — 이 파일들만 만들거나 고친다
| 경로 | 내용 |
|---|---|
| `frontend/src/views/S14-experiment-result/` | 화면 본체와 하위 컴포넌트 |
| `frontend/src/components/recommendation/RecommendationList.vue` (+ 하위) | 추천 위젯 (S14·T1·S26 공용) |
| `frontend/src/components/video/VideoList.vue` (+ 하위) | 강의 영상 목록·임베드 (S14·S21 공용 가능) |
| `frontend/src/api/recommendations.ts`, `frontend/src/api/concepts.ts` | API 함수 |
| `frontend/src/api/experiments.ts` | `/me/attempts` 조회 함수 추가만 (S13 파일 — 기존 함수 수정 금지) |
| `frontend/src/router/routes.ts` | **S14 항목의 `component`만** 실제 뷰로 교체 |
| 테스트 `*.test.ts` | 위 파일들 |

- 범위 밖(변경 요청으로): `stores/experimentHandoff.ts`(S13 — 읽기만), F-SHELL 공용 파일(`api/client.ts`, `stores/auth.ts`, `styles/`), `backend/`, `docs/`, A 소유 뷰.
- **하지 않는 것**: 추천 API·알고리즘(F-REC 백엔드), T1·S26에 위젯 붙이기(각 화면 PR), 지도교수 과제 목록(T3, A).

## 3. 결과 데이터 얻기
1. `experimentHandoff`에 이 실험(`slug` 일치) 결과가 있으면 그것을 쓴다(S13 ④에서 저장: 문제별 `is_correct`·`answer`·`explanation`·`misconception`, 지표 `metrics`). 읽은 뒤에도 지우지 않는다(새로고침·뒤로 가기 대비 — S13이 다음 제출 때 덮어씀).
2. 없으면(새로고침·직접 접속):
   - 로그인: `GET /me/attempts?experiment_slug={slug}&limit=20` → 문제별 **가장 최근** 풀이로 맞음/틀림·제출 답 표시. 해설은 이 API에 없으므로 "해설은 실험을 다시 하면 볼 수 있어요" 안내.
   - 비로그인 또는 기록 없음: 결과 영역에 `EmptyState`("결과가 없어요" + "실험 하러 가기" → `/experiments/:slug`). **추천·영상 영역은 그대로 보여 준다.**
3. 실험 제목·개념 목록은 `GET /experiments/{slug}`(공개·캐시)로 얻는다. 404면 E01 수준 안내.

## 4. 화면 구성 (위에서 아래, 모바일은 한 열)
| 영역 | 내용 |
|---|---|
| 머리 | "← 실험으로"(`/experiments/:slug`), 실험 제목, 점수 요약(맞힌 수 / 전체) |
| 채점 결과 | 문제별 카드: 문제 본문, 내 답, 정답, 맞음/틀림(아이콘 + 글자 — 색만으로 구분 금지), 해설(`MarkdownView` — S13 공용) |
| 시뮬레이터 요약 | `metrics`가 있을 때만(예: cpu_scheduler 평균 대기·반환 시간, 문맥 교환 횟수) |
| 지도교수 안내 | 아래 조건일 때만 패널형 안내. **AI 호출·폴링 없음** |
| 다음 실험 추천 | `RecommendationList context="result" :experiment="slug"` |
| 관련 강의 영상 | `VideoList` (§6) |
| 하단 | "연구실로"(`/labs/:buildingSlug`), "캠퍼스 지도"(`/campus`) |

**지도교수 안내 조건**
- 틀린 문제가 1개 이상 + 로그인 + 이메일 인증(`auth.me.email_verified`): "지도교수가 이 오답을 보고 복습 과제를 준비해요. 단말기 과제함에서 확인하세요" + 링크 `/campus/terminal/assignments`(T3).
- 틀린 문제가 있지만 이메일 미인증: F-SHELL `AiAccessNotice`(`EMAIL_NOT_VERIFIED`) — 인증하면 지도교수 과제를 받을 수 있다는 안내.
- 비로그인: 표시 안 함(로그인 유도는 상단 한 줄 "로그인하면 기록과 맞춤 추천을 받을 수 있어요").
- 과제(`context=advisor`)로 푼 결과면: "과제를 마쳤어요 — 과제함에서 완료 처리하세요" + T3 링크(완료 `PATCH`는 T3·A).

## 5. 추천 위젯 `RecommendationList.vue` (F1301)
- props: `context: "result" | "home" | "post"`, `experiment?: string`, `post?: number`, `limit?: number`(기본 6, 최대 10), `title?: string`(기본 "다음 실험 추천").
- 호출: `GET /recommendations?context=&experiment=&post=&limit=` (로그인 선택 — 비로그인도 콜드 스타트 결과가 온다).
- **응답 형식(명세 기준 가정 — F-REC에서 확정)**: `data.recommendations[]` = `{ log_id, rank, reason, experiment: { slug, title, building_slug, type_key, difficulty, is_flagship } }`. 생성 타입(`schema.d.ts`)에 추천 스키마가 생기면 그것을 쓰고, 없으면 `api/recommendations.ts`에 위 형식을 임시 타입으로 정의하되 파일 맨 위에 `// TODO(F-REC): 생성 타입으로 교체` 주석.
- 카드: 연구동 색 테두리(`--color-building-<building_slug>`), 제목, 난이도(1~3), 대표 실험 표시, **추천 이유 문구**(`reason` — 필수 노출, 숨기지 않음).
- 클릭: `POST /recommendations/{log_id}/clicks`를 **보내고 기다리지 않은 채** `/experiments/:slug`로 이동(실패해도 이동 막지 않음, 중복 클릭은 서버가 200 멱등). 키보드(Enter)도 같은 동작.
- 상태: 로딩(카드 스켈레톤), 빈 목록(`EmptyState` "추천할 실험이 아직 없어요" + "캠퍼스 지도" 버튼), 에러(`ErrorState` 재시도). **404·501 등 API 미구현 응답도 에러 상태로 처리**하고 화면 전체를 깨뜨리지 않는다.
- 같은 props로 다시 그려질 때 중복 호출하지 않는다(props 변경 시에만 재요청).

## 6. 강의 영상 `VideoList.vue` (F1302, D57)
- 입력: 개념 slug 목록(실험 개념 중 앞에서 최대 3개). 각 `GET /concepts/{slug}/videos`를 병렬로, 결과 합쳐 `youtube_id` 기준 중복 제거, 최대 3개.
- 표시: 제목·채널·개념 이름. **처음에는 썸네일 이미지 + 재생 버튼만**(`https://i.ytimg.com/vi/{id}/hqdefault.jpg`, `loading="lazy"`), 누르면 그 자리에 `https://www.youtube-nocookie.com/embed/{id}?autoplay=1` iframe(`title` 속성 = 영상 제목, `allow`는 필요한 것만, `referrerpolicy="strict-origin-when-cross-origin"`). 페이지 진입만으로 YouTube iframe을 만들지 않는다(성능·쿠키).
- `youtube_id`는 `^[A-Za-z0-9_-]{11}$`만 허용, 아니면 그 항목을 버린다(URL 주입 방지).
- 영상이 하나도 없으면 영역 자체를 숨긴다(빈 상태 문구 없이). 에러는 영역 안에 작은 재시도.

## 7. 스타일·접근성
- 반투명 패널(`.panel`), 연구동 색은 토큰만. `.vue`에 HEX·`rgb()` 금지.
- 점수 요약·맞음/틀림은 화면 읽기 프로그램이 읽을 수 있는 글자로. 페이지 `<title>` = "결과 · <실험 제목>".
- 터치 영역 44px 이상. 카드 목록은 데스크톱 3열 / 태블릿 2열 / 모바일 1열(Bootstrap 그리드).

## 8. 테스트 (Vitest + @vue/test-utils, API 모킹)
1. 결과 출처: 전달 저장소 있음 → 그대로 표시, 없음 + 로그인 → `/me/attempts` 문제별 최신 풀이, 없음 + 비로그인 → EmptyState + 추천·영상은 표시, 다른 실험 slug의 전달 데이터는 무시.
2. 실험 404 → 안내.
3. 지도교수 안내 4가지 조건(인증 사용자 오답 / 미인증 오답 / 비로그인 / advisor 과제) + 모두 정답이면 표시 안 함.
4. 추천 위젯: 요청 쿼리(`context`·`experiment`·`limit`, limit 11 → 10으로 제한), `reason` 표시, 클릭 시 clicks POST + 이동(POST 실패해도 이동), Enter 키, 빈 목록, 에러 재시도, 404 응답도 에러 상태, props 같으면 재요청 없음.
5. 영상: 개념 3개 초과 시 3개만 요청, 중복 제거, 잘못된 `youtube_id` 버림, 클릭 전 iframe 없음 → 클릭 후 nocookie iframe, 영상 0개면 영역 숨김.
6. 색만으로 구분하지 않음(맞음/틀림 글자 존재).

## 9. 검증 (모두 통과한 결과를 보고)
```bash
cd frontend
pnpm install
pnpm lint
pnpm typecheck
pnpm format:check
pnpm test
pnpm build
```
- 가능하면 `pnpm dev` + 백엔드로 S13 ①~④ → S14까지 진행해 콘솔 에러가 없는지 확인한다. 추천 API가 아직 없으면 추천 영역이 에러 상태로 **깨지지 않고** 표시되는지 확인한다. 데스크톱·모바일(375px) 스크린샷 첨부. 띄운 프로세스는 끝나면 정리한다. 메인 DB를 지우거나 초기화하지 않는다.
- 실패한 검사는 "통과"라고 쓰지 않는다. 출력과 원인 추정을 그대로 보고한다.

## 10. 커밋 (Conventional Commits, 의미 단위 — 각 커밋에서 테스트 통과)
1. `feat(S14): 결과 화면 — 채점 결과·해설·지도교수 안내`
2. `feat(F-REC): 추천 위젯 RecommendationList (이유 노출·클릭 기록)`
3. `feat(S14): 관련 강의 영상 목록 (클릭 후 임베드)`
- `git add -A` 금지. 커밋 메시지·코드·주석에 AI 도구 서명(Co-Authored-By, "Generated with …")을 넣지 않는다.

## 11. 완료 보고 (AGENTS.md §8 형식) + 이 작업의 필수 항목
1. 브랜치·커밋 SHA·push 여부
2. 구현 요약 + 스크린샷
3. 명세에 없어서 정한 것(D 후보): 새로고침 시 결과 복원(`/me/attempts`), 지도교수 안내 조건(폴링 없음), 추천 응답 임시 타입, 영상 클릭 후 임베드·최대 3개, 추천 클릭 기록을 기다리지 않음
4. 검증 결과(명령별, 테스트 개수)
5. **변경 요청**:
   - (F-REC 백엔드 — B) 추천 응답 형식을 §5 가정과 맞추거나, 다르면 위젯 타입 교체
   - (A) S26에서 `RecommendationList context="post" :post="id"` 사용
   - (A, 선택) S21 도서관에서 `VideoList` 재사용
6. 남은 일: F-REC 백엔드 연결 확인, T1 위젯 배치(F-TERM)
