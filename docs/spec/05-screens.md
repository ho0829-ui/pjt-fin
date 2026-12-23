# 05. 화면 목록 (v2 — 43개)

- 총 **43개 화면** (NF1304 페이지 5개 이상 충족). 경로는 **Vue Router** 기준이다.
- v2 신규 화면: **S26·S27**(라운지 상세·작성), **S28·S29**(학회 상세·제출), **S30**(연구원 프로필·팔로우), **T7**(관심사 문답).
- 모든 화면: **로딩 / 비어 있음 / 에러** 상태 정의(NF1310). AI 화면은 **예산 초과·목업 모드** 상태 추가.
- 🖥 데스크톱 중심 · 📱 모바일 중심 · 🖥📱 둘 다
- 담당: `A` = 최재호(23개), `B` = 최기영(20개). [`10-roles-schedule.md`](10-roles-schedule.md)와 일치한다.
- 시안: `docs/design/mockups/` (핵심 장면 S10·S13·G7은 `key/`).

## A. 진입·인증 (6개)
| ID | 화면 | 경로 | 주요 요소 | API (`/api/v1`) | 요구사항 | 담당 |
|---|---|---|---|---|---|---|
| S01 | 랜딩 🖥📱 | `/` | 인트로 영상, 한 줄 소개, 로그인·둘러보기, 골든벨 배너 | `GET /golden-bell/events` | — | A |
| S02 | 로그인 🖥📱 | `/login` | 이메일·비밀번호, Google, 비밀번호 찾기, 잠금 안내 | `POST /auth/login`, `POST /auth/google` | F1306 | A |
| S03 | 회원가입 🖥📱 | `/signup` | 이메일, 비밀번호(강도), 닉네임 → 인증 메일 안내 | `POST /auth/signup` | F1306 | A |
| S04 | 이메일 인증 결과 🖥📱 | `/auth/verify-email` | 인증 메일 링크 대상, 성공·만료(재발송 버튼) | `POST /auth/verify-email`, `/auth/verify-email/resend` | F1306 | A |
| S05 | 비밀번호 찾기·재설정 🖥📱 | `/auth/password` | 재설정 요청 폼·재설정 확정 폼 | `POST /auth/password/reset`, `/auth/password/reset/confirm` | F1306 | A |
| S06 | Google 로그인 처리 🖥📱 | `/auth/google/done` | 로딩 → 토큰 교환/세션 확정 → 이동. 실패·409 `EMAIL_TAKEN`(동일 이메일 로컬 계정 안내) 시 S02로 | `POST /auth/google`, `POST /auth/token/refresh` | F1302, F1306 | A |

- 로그인 후 이메일 미인증이면 상단에 인증 안내 배너(AI 기능 사용 시 인증 필요, 재발송 버튼).

## B. 캠퍼스·실험 (5개)
| ID | 화면 | 경로 | 주요 요소 | API (`/api/v1`, `/ws`) | 요구사항 | 담당 |
|---|---|---|---|---|---|---|
| S10 | 캠퍼스 지도 🖥📱 | `/campus` | 3D 캠퍼스(못 띄우면 정지 그림), 낮밤 전환, 연구동·시설 핀(이름·인원), 접속자 캐릭터, 공사 부지, 골든벨 배너, 단말기 | `GET /campus/map`, WS `/ws/campus/` | F1307 | B |
| S11 | 진입 전환 🖥📱 | `/campus/enter/:slug` | 전환 영상(건너뛰기) → S12 | 정적 (CDN) | F1308 | B |
| S12 | 3D 연구실 🖥📱 | `/labs/:slug` | 실험대 슬롯(대표 강조), 진행 표시. 모바일 품질 단계·저사양 2D 대체 | `GET /buildings/{slug}` | F1308 | B |
| S13 | 실험 🖥📱 | `/experiments/:slug` | 2D 패널: ① 설명 ② 실험 ③ 문제 ④ 결과(앞 단계의 버튼을 눌러야 다음이 열리고, ④에 들어갈 때 채점). 조교 패널, "이 실험 질문하기"(→ S27), 지도교수 과제 배너(`?assignment={id}`). 비로그인 시 저장 안 됨 안내 | `/experiments/*`, `/questions/*`, `POST /ta/chat` | F1309, F1311 | B |
| S14 | 퀴즈 결과 + 다음 실험 추천 🖥📱 | `/experiments/:slug/result` | 정답·해설, 지도교수 알림, **다음 실험 추천(F1301)** + 추천 이유·클릭 기록, 관련 강의 영상 | `GET /recommendations?context=result&experiment={slug}`, `POST /recommendations/{log_id}/clicks`, `GET /concepts/{slug}/videos` | F1310, **F1301** | B |

## C. 연구원 단말기 (7개 — 데스크톱 오버레이 / 모바일 전체 화면)
| ID | 화면 | 경로 | 주요 요소 | API (`/api/v1`) | 요구사항 | 담당 |
|---|---|---|---|---|---|---|
| T1 | 단말기 홈 🖥📱 | `/campus/terminal/home` | **오늘의 추천(F1301)**, 오늘의 복습, 지도교수 과제, 골든벨 | `GET /recommendations?context=home`, `/advisor/reviews/today`, `/advisor/assignments`, `/golden-bell/events` | **F1301**, F1312, F1314 | B |
| T2 | 조교 채팅 🖥📱 | `/campus/terminal/ta` | 힌트 3단계, 정답 보기, 출처, 남은 횟수, 목업 배지(`ai_mode=mock`), 미인증 안내 | `POST /ta/chat`, `GET /ta/conversations/{id}`, `GET /me/ai-usage` | F1311 | A |
| T3 | 지도교수 과제함 🖥📱 | `/campus/terminal/assignments` | 오개념 재현 과제 목록 → S13(`?assignment={id}`), 완료 처리 | `GET /advisor/assignments`, `/advisor/assignments/{id}`, `PATCH /advisor/assignments/{id}` | F1312 | A |
| T4 | 학습 노선도 🖥📱 | `/campus/terminal/metro` | 지하철 노선도형 개념 지도(500+ 개념·선후 관계) | `GET /me/progress`, `GET /concepts`, `GET /concepts/{slug}` | F1310 | B |
| T5 | 내 연구실 요약 🖥📱 | `/campus/terminal/my-lab` | 진행도·최근 실험 요약 → S20 | `GET /me/lab` | F1315 | B |
| T6 | 설정 🖥📱 | `/campus/terminal/settings` | 닉네임, 관심사 수정(→ T7), 로그아웃, 탈퇴 | `GET·PATCH·DELETE /me`, `POST /auth/logout` | F1306 | B |
| T7 | 관심사 문답 (v2) 🖥📱 | `/campus/terminal/onboarding` | 추천 초기 설정 3문항(관심 연구동·학습 목표·수준) | `PUT /me/interests` | **F1301** | B |

## D. 시설·커뮤니티 (11개)
| ID | 화면 | 경로 | 주요 요소 | API (`/api/v1`) | 요구사항 | 담당 |
|---|---|---|---|---|---|---|
| S20 | 내 연구실 🖥📱 | `/my-lab` | 내 진행도, 풀이 기록, 내 게시글·제출물, 팔로우 목록 | `/me/lab`, `/me/attempts`, `/me/submissions`, `GET /posts?author=me`, `/me/following`, `/me/followers` | F1315 | B |
| S21 | 도서관 🖥📱 | `/library`, `/library/docs/:slug` | 검색 전에는 건물별 문서 목록. 하이브리드 검색(Enter·버튼으로만, `?q=&building=` 유지) → 실험 문서의 절(그 절로 이동)과 위키백과 개념(출처·라이선스 표시, 강의 영상은 누를 때 불러옴). 문서 읽기: 목차·본문·출처·관련 개념·관련 강의 영상(YouTube 임베드)·S13 이동 | `GET /library/search`, `/library/docs`, `/library/docs/{slug}`, `/concepts/{slug}/videos` | F1316, F1302 | A |
| S22 | 라운지 목록 🖥📱 | `/lounge` | 질문·자유·학회 카테고리 필터, 개념·실험 태그, 검색, 글쓰기(→ S27) | `GET /posts` | **F1303** | A |
| S26 | 라운지 글 상세 (v2) 🖥📱 | `/lounge/posts/:id` | 본문(DOMPurify 정화), 첨부한 실험(CPU 스케줄링은 글 안에서 돌리고 바꿔 견준다. 나머지는 상태 미리보기), 좋아요, 댓글·대댓글, 질문 답변 채택, **관련 실험 추천** | `GET /posts/{id}`, `/posts/{id}/comments`, `/posts/{id}/like`, `PUT·DELETE /posts/{id}/accepted-comment`, `GET /recommendations?context=post&post={id}` | **F1303**, **F1301** | A |
| S27 | 라운지 글 작성·수정 (v2) 🖥📱 | `/lounge/write`, `/lounge/posts/:id/edit` | 카테고리, 개념·실험 태그, 시뮬레이터 상태 첨부(S13 연동) | `POST /posts`, `PATCH /posts/{id}` | **F1303** | A |
| S23 | 학회장 갤러리 🖥📱 | `/conference` | 채택된 실험 설정 갤러리, 좋아요 순/최신 순, 제출 버튼(→ S29) | `GET /submissions` | **F1303** | B |
| S28 | 학회 제출물 상세·실행 (v2) 🖥📱 | `/conference/:id` | 실험 설정 설명(마크다운), 제출한 설정으로 시뮬레이터 바로 실행(바꾼 값은 저장하지 않음, 제출한 설정으로 되돌리기), 좋아요, 연결된 라운지 토론 이동. 작성자에게는 검수 상태·의견과 수정(→ S29)·삭제(채택 전만). 미채택 글을 남이 열면 404 안내 | `GET·DELETE /submissions/{id}`, `POST·DELETE /submissions/{id}/like` | **F1303** | B |
| S29 | 학회 제출 (v2) 🖥 | `/conference/submit`, `?edit=<id>` | 실험 타입 선택 + 설정(`config`) 편집·미리보기 → 제목·설명 → 제출(→ S28 검수 중 안내). 로그인 필요. 수정은 검수 중·반려된 내 제출물만, 고치면 다시 검수 중 | `POST /submissions`, `GET·PATCH /submissions/{id}` | **F1303** | B |
| S30 | 연구원 프로필·팔로우 (v2) 🖥📱 | `/researchers/:nickname` | 연구원 진행도 요약, 작성 글, 채택 제출물, 팔로우/언팔로우 | `GET /researchers/{nickname}`, `GET /posts?author={nickname}`, `POST·DELETE /researchers/{nickname}/follow` | **F1303** | B |
| S24 | 관제실 🖥 | `/control-room` | 실시간 서비스 지표(5초마다, 화면을 연 뒤의 p95·적중률·초당 요청 그래프), ASGI/Celery 서버 수, 요청 30번 보내 응답 시간 재기(공개), 캐시 끄기 시연(admin + 시연 환경) | `GET /control-room/metrics`, `PUT /control-room/cache` | F1317 | A |
| S25 | 공사 부지 🖥📱 | `/campus/sites/:slug` | 모의 면접장·컴퓨터구조 연구동 예정 소개 | `GET /campus/map` | F1319 | B |

## E. 골든벨 (7개)
참가자(G1~G6)는 단일 경로 `/golden-bell/:eventId`에서 WS 상태(`phase`)로 화면을 전환하고, 호스트(G7)만 `/golden-bell/:eventId/host`를 쓴다 (D36).

| ID | 화면 | 경로 | API (`/api/v1`, `/ws`) | 요구사항 | 담당 |
|---|---|---|---|---|---|
| G1 | 입장 📱 (QR → 닉네임 또는 로그인) | `/golden-bell/:eventId` | `POST /auth/guest`, `POST /golden-bell/events/{id}/join` | F1313 | A |
| G2 | 대기실 📱 | `/golden-bell/:eventId` | WS `/ws/golden-bell/{id}/` (`state`) | F1313 | A |
| G3 | 문제 📱 | `/golden-bell/:eventId` | WS `question`, `answer`, `ack`, `rejected` | F1313 | A |
| G4 | 정답 공개 📱 | `/golden-bell/:eventId` | WS `reveal` | F1313 | A |
| G5 | 탈락·관전 📱 | `/golden-bell/:eventId` | WS `eliminated`, `board` | F1313 | A |
| G6 | 최종 결과 📱 (게스트: 가입 유도) | `/golden-bell/:eventId` | WS `ended`, `GET /golden-bell/events/{id}/results` | F1313 | A |
| G7 | 호스트 스크린 🖥 (QR, 생존/참가, 문제, 선택 비율, 순위, 서버 상태, 진행 버튼) | `/golden-bell/:eventId/host` | WS 호스트 모드, `/admin/golden-bell/events/{id}/*` | F1313 | A |

## F. 관리자 (4개 🖥)
| ID | 화면 | 경로 | API (`/api/v1`) | 요구사항 | 담당 |
|---|---|---|---|---|---|
| A1 | 골든벨 회차 — 목록, 상세(문제·정답), 만들기(제목·시작 시각 KST·제한 시간·문제 고르기). 시작·진행 버튼은 참가자·호스트 화면(G1~G7)이 생길 때까지 두지 않고 준비 중이라고 알린다 | `/admin/golden-bell` (`?event=`, `?new=1`) | `GET·POST /admin/golden-bell/events`, `GET /admin/golden-bell/events/{id}`, `GET /admin/golden-bell/questions` | F1318 | A |
| A2 | 학회 검수 — 검수 대기·채택·반려 탭, 제출물(제목·작성자·종류·설명·설정 요약) 확인 후 채택·반려(의견 필수), 채택하면 토론 글 링크 | `/admin/conference` (`/admin`도 여기로 온다) | `GET /admin/submissions?status=reviewing\|accepted\|rejected`, `PATCH /admin/submissions/{id}` | F1318 | B |
| A3 | 콘텐츠·데이터 동기화 — 최근 결과, 대기·실패 수, 지금 동기화(AI 모드를 먼저 보여 주고 목업이면 경고·확인), 끝날 때까지 3초마다 다시 읽음 | `/admin/content` | `GET·POST /admin/content/sync`, `GET /me/ai-usage`(모드) | F1318 | A |
| A4 | AI 연결 상태 — 현재 모드, 버튼을 눌렀을 때만 GMS 5항목 점검(결과·걸린 시간·실패 이유) | `/admin/ai` | `GET /admin/ai/check`, `GET /me/ai-usage`(모드) | F1318 | A |

## G. 공통 (3개)
| ID | 화면 | 경로 | 요구사항 | 담당 |
|---|---|---|---|---|
| E01 | 404·에러 | `/:pathMatch(.*)*` (`*`) | NF1310 | B |
| E02 | AI 예산 초과(정적 힌트 대체) | `/errors/ai-budget` | NF1308 | B |
| E03 | 점검 중 | `/maintenance` | — | B |

## 핵심 흐름
1. **첫 방문·추천**: S01 → S02/S03 → T7(관심사 문답) → S10 → S11 → S12 → S13 → S14(**다음 실험 추천**).
2. **학습 반복**: S13 실험 → 문제 → 오답 → (지도교수 Celery) → T3 → S13 오개념 재현 → 며칠 뒤 T1 복습.
3. **커뮤니티**: S13("이 실험 질문하기") → S27 → S26(댓글·채택·관련 실험 추천) → S30(팔로우) / S23 → S28(학회 제출 실행·좋아요).
4. **골든벨**: G7 QR → G1 → G2 → (G3 → G4)×N → G6. 동시에 S10에서 캐릭터가 대강당으로 이동.
