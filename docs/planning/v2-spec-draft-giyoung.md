# CS 실험 캠퍼스 프로젝트 명세서 v2 (Django REST + Vue 3)

Dec 11, 2026 · @최기영

## 1. 개요

이 명세서는 'AI 기반 인터랙티브 CS 실험 캠퍼스'를 SSAFY 13회차 관통 프로젝트 기준(Django REST Framework + Vue 3 SPA)으로 다시 정의한다. 기능 범위는 기존 명세를 모두 유지하고, PDF 필수 요구사항(추천, 커뮤니티, 데이터 500개, RESTful, Git, API Key, 페이지 5개 이상)을 필수로 올린다.

- **주제(자율 주제)**: CS 학습. PDF의 '도서'를 '실험·개념'으로 바꿔 적용한다. 추천 대상 = 다음에 할 실험, 커뮤니티 = 연구원 간 질문·실험 공유.
- **세계관**: 사용자는 신입 연구원이다. 캠퍼스 지도에서 연구동(운영체제·네트워크·DB·자료구조)에 들어가 시뮬레이터로 실험한다. AI 조교(RAG)와 지도교수(에이전트)가 돕고, 대강당에서 실시간 CS 골든벨이 열린다.
- **프로젝트 이름**: GitLab `13-pjt` (팀 대표 계정, 담당 강사 Maintainer).

### 기존 명세 대비 바뀌는 것

| 항목 | 기존 (v1) | 새 명세 (v2) |
| --- | --- | --- |
| 백엔드 | FastAPI 4개 서비스 (Core·AI·Realtime·Worker) | Django 5.2 + DRF 단일 프로젝트, 앱 단위 분리 |
| 실시간 | FastAPI WebSocket | Django Channels (Redis 채널 레이어) |
| 비동기 작업 | Redis Streams + 자체 Worker | Celery + Redis (또는 Django 관리 명령 소비자, 미결 1) |
| 프론트 | React 19 + Tailwind + R3F | Vue 3 SPA + Bootstrap 5.3 + Three.js(TresJS) |
| HTTP 클라이언트 | openapi-fetch | Axios |
| 인증 | 자체 JWT + Google | dj-rest-auth + django-allauth (JWT, Google) |
| 마이그레이션 | Alembic (packages/common) | Django migrations (앱별) |
| 추천 | 지도교수 과제·복습 안에 포함 | **F1301 독립 기능**: 다음 실험 추천 |
| 커뮤니티 | 라운지·학회장 '여유 시' | **F1303 필수**: 라운지·학회장·팔로우 |
| 데이터 | 실험 콘텐츠 24개 | **실제 데이터 500개 이상**, fixture 제공 |
| 저장소 | GitHub | GitLab `13-pjt` (제출용) |

그대로 유지: 연구동·시설 구성, 시뮬레이터 4종 + panel, 조교 힌트 3단계, 지도교수, 골든벨, 관제실, 3D·모바일 품질 단계, AWS 배포, 화면 ID·기능 ID 체계.

## 2. 개발 환경

PDF 선택지 중 'Django REST Framework & Vue 3 SPA'를 쓴다. 백엔드는 Django 하나, 프론트는 Vue 하나다. FastAPI는 쓰지 않는다.

| 구분 | 기술 | 비고 |
| --- | --- | --- |
| 언어 | Python 3.11, HTML·CSS·JS(TypeScript), Node.js LTS | PDF 지정 |
| 백엔드 | Django 5.2, Django REST Framework | PDF 지정 |
| 인증 | dj-rest-auth, django-allauth, djangorestframework-simplejwt | 이메일 인증·비밀번호 재설정·Google 로그인 |
| 실시간 | Django Channels, channels-redis, Daphne(ASGI) | 골든벨, 캠퍼스 접속자 |
| 비동기 작업 | Celery + Redis | 골든벨 채점 저장, 지도교수 실행, 임베딩, 조회수 반영 |
| API 문서 | drf-spectacular (OpenAPI 3) | 프론트 타입 생성·Swagger UI |
| 환경 변수 | python-dotenv (Django), Vite `.env` (Vue) | NF1302 |
| DB | PostgreSQL 16 + pgvector + pg\_trgm | 조교 검색(벡터 + 키워드) |
| 캐시·큐 | Redis | 캐시, 요청 수 제한, 순위표, Channels, Celery 브로커 |
| 프론트 | Vue 3 (Composition API), Vite, Vue Router, Pinia, Axios | PDF 지정 |
| UI | Bootstrap 5.3 + 디자인 토큰(CSS 변수) | Tailwind 대신 |
| 3D | Three.js + TresJS | 3D 연구실, 지도 효과 |
| 생성형 AI | GMS 키 + OpenAI 호환 Python 라이브러리 | 조교·지도교수 (심화 과제) |
| 배포 | AWS (ECS Fargate 또는 EC2), Nginx, CloudFront + S3 | F1305 선택 |
| 도구 | VS Code, Chrome, Docker Compose, pytest, Vitest, ruff, ESLint |  |

### 저장소 구조

```
13-pjt/
├── README.md
├── backend/                 # Django 프로젝트
│   ├── config/              # settings(base·dev·prod), urls, asgi, celery
│   ├── apps/
│   │   ├── accounts/        # 사용자·인증·프로필·팔로우
│   │   ├── campus/          # 연구동·시설·지도
│   │   ├── labs/            # 실험·실험 타입·개념
│   │   ├── quizzes/         # 퀴즈·풀이·진행도
│   │   ├── recommendations/ # 다음 실험 추천 (F1301)
│   │   ├── assistant/       # 조교 RAG·SSE
│   │   ├── advisor/         # 지도교수·복습
│   │   ├── goldenbell/      # 골든벨 API + Channels consumer
│   │   ├── lounge/          # 게시판 (F1303)
│   │   ├── conference/      # 실험 공유 (F1303)
│   │   ├── library/         # 검색
│   │   └── control_room/    # 지표·캐시 끄기
│   ├── fixtures/            # 500개 이상 실데이터 + 커뮤니티 샘플 (NF1303)
│   └── requirements.txt
├── frontend/                # Vue 3 SPA
│   └── src/{router, stores, api, views, components, simulators, three}
├── content/                 # 실험 마크다운 원본
├── docs/                    # 기획·설계 문서, ERD, 스크린샷
└── docker-compose.yml
```

### 시스템 구성

- 브라우저 → CloudFront: `/`는 S3(Vue 빌드·에셋), `/api`·`/ws`는 Nginx를 거쳐 Django로 간다.
- Django는 HTTP(DRF)와 WebSocket(Channels)을 ASGI 서버 하나로 처리한다. 서버 여러 대로 늘릴 수 있다.
- Celery 워커가 Redis 큐에서 비동기 작업을 처리한다. Celery beat가 매일 복습·과제 만료를 돌린다.

## 3. 기능적 요구사항

F1301\~F1305는 PDF 원문 번호와 기준을 그대로 쓴다. F1306부터는 우리 서비스 기능이다. 기능 ID(F-xxx)는 역할 분담에 쓰는 기존 ID다.

| 번호 | 분류 | 요구사항명 | 요구사항 상세 | 기능 ID | 우선순위 |
| --- | --- | --- | --- | --- | --- |
| F1301 | 기능 구현 | 실험 추천 | 사용자에게 다음에 할 실험을 추천한다 (도서 → 실험) | F-REC | 필수 |
| F1302 | 기능 구현 | API 활용 | 생성형 AI(GMS), Google OAuth, YouTube Data API 등 직접 구현하기 힘든 기능을 외부 API로 제공 | F-AUTH, F-TA, F-LIB | 필수 |
| F1303 | 기능 구현 | 연구원 커뮤니티 | 라운지 게시판, 학회장 실험 공유, 팔로우로 사용자가 소통 | F-LOUNGE, F-CONF | 필수 |
| F1304 | 설계 | RESTful 원칙 | 리소스 중심 URL, 알맞은 HTTP Method만 허용, 상황에 맞는 상태 코드 | 전체 | 필수 |
| F1305 | 배포 | 서비스 배포 | AWS로 인터넷에서 접속 가능하게 배포 | F-INFRA | 선택 |
| F1306 | 기능 구현 | 회원·인증 | 이메일+비밀번호 가입, 이메일 인증, 비밀번호 재설정, Google 로그인, 게스트(골든벨 전용) | F-AUTH | 필수 |
| F1307 | 기능 구현 | 캠퍼스 지도 | 조감도 + 연구동·시설 핀, 실시간 접속자 캐릭터, 공사 부지 | F-MAP | 필수 |
| F1308 | 기능 구현 | 3D 연구실 | 진입 전환 영상, 3D 연구실 템플릿 + 테마 스킨, 저사양 2D 대체 | F-MAP, F-LAB | 필수 |
| F1309 | 기능 구현 | 실험·시뮬레이터 | 설명 → 예측 퀴즈 → 조작 → 결과. cpu\_scheduler, url\_journey, db\_index, hash\_table, panel | F-LAB, F-SIM | 필수 |
| F1310 | 기능 구현 | 퀴즈·학습 기록 | 퀴즈 채점, 힌트 단계 기록, 실험 진행도, 학습 노선도 | F-LAB, F-TERM | 필수 |
| F1311 | 기능 구현 | AI 조교 | RAG 질의응답, 힌트 3단계, 시뮬레이터 상태 반영, SSE 스트리밍, 예산 초과 시 정적 힌트 | F-TA | 필수 |
| F1312 | 기능 구현 | 지도교수 | 오답에서 오개념 분석 → 재현 실험 과제, 간격 반복 복습 | F-ADV | 필수 |
| F1313 | 기능 구현 | CS 골든벨 | 실시간 10문제, 탈락·순위, 게스트 참여, 호스트 화면 | F-GB | 필수 |
| F1314 | 기능 구현 | 연구원 단말기 | 스마트폰 UI 메뉴 (데스크톱 오버레이 / 모바일 전체 화면) | F-TERM | 필수 |
| F1315 | 기능 구현 | 내 연구실 | 내 진행도, 풀이 기록, 내 게시글·제출물, 팔로우 목록 | F-MYLAB | 필수 |
| F1316 | 기능 구현 | 도서관 | 실험 문서 하이브리드 검색 + 관련 강의 영상(YouTube) | F-LIB | 필수 |
| F1317 | 기능 구현 | 관제실 | 실시간 서비스 지표, 서버 수, 캐시 끄기 시연 | F-CTRL | 필수 |
| F1318 | 기능 구현 | 관리자 | 골든벨 회차 관리, 학회 검수, 콘텐츠 동기화, AI 연결 상태 | F-ADMIN | 필수 |
| F1319 | 기능 구현 | 모의 면접장 | 공사 중 시설 (예정 소개만) | — | 선택 |

## 4. 비기능적 요구사항

NF1301\~NF1304는 PDF 원문 번호와 기준을 그대로 쓴다. NF1305부터는 기존 명세의 성능·보안·운영 기준이다.

| 번호 | 분류 | 요구사항명 | 요구사항 상세 | 우선순위 |
| --- | --- | --- | --- | --- |
| NF1301 | 프로젝트 관리 | Git 활용 | 브랜치·커밋 원칙을 정하고 지킨다. 종료 시 README에 원칙·브랜치 용도·커밋 스크린샷 | 필수 |
| NF1302 | 보안 | API Key 관리 | 키·비밀번호는 `.env`로만 관리. Django는 python-dotenv, Vue는 공개해도 되는 값만 `VITE_` 변수 | 필수 |
| NF1303 | 서비스 품질 | 학습 데이터 | 실제 데이터 500개 이상을 `loaddata` 가능한 fixture로 포함 | 필수 |
| NF1304 | 서비스 품질 | 페이지 다양성 | URL·페이지 5개 이상 (계획 40개 이상), 커뮤니티 데이터 일부 fixture 포함 | 필수 |
| NF1305 | 성능 | 응답 속도 | 지도 첫 화면 2.5초, 데스크톱 60fps·모바일 30fps, 공개 조회 API는 캐시 | 필수 |
| NF1306 | 성능 | 대규모 동시 접속 | 골든벨 동시 참여 부하 테스트(k6), 서버 수평 확장 시연 | 필수 |
| NF1307 | 보안 | 인증·남용 방지 | JWT 회전, 요청 수 제한(로그인·퀴즈·AI), CORS·CSRF, WebSocket Origin 검사 | 필수 |
| NF1308 | 비용 | AI 예산 | 일일 토큰 예산 상한, 사용자 일일 질문 한도, 의미 기반 캐시, 목업 모드 | 필수 |
| NF1309 | 품질 | 테스트·CI | 기능마다 테스트 1개 이상, 린트·테스트 CI 통과 후 머지 | 필수 |
| NF1310 | 사용성 | 상태 처리 | 모든 화면에 로딩·비어 있음·에러 상태, AI 화면은 예산 초과·목업 상태 | 필수 |
| NF1311 | 사용성 | 모바일 3D | 기기 성능별 품질 단계(높음·중간·낮음) + 저사양 2D 대체 | 필수 |

## 5. 필수 요구사항 상세

### 5.1 Git 활용 (NF1301)

- **브랜치**: GitHub Flow. `main`은 항상 배포 가능. 작업은 `feat/<기능·화면 ID>-<설명>`, `fix/…`, `docs/…` 브랜치에서 하고 MR(PR)로 병합한다.
- **커밋**: Conventional Commits (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`). 테스트가 통과하는 의미 단위마다 커밋한다.
- **리뷰**: 모든 MR은 CI 통과 + 조장 승인 후 squash 병합. force push 금지.
- **문제 기록**: 충돌·되돌리기 등 브랜치 문제는 원인을 작업 일지에 남기고 README에 정리한다.

### 5.2 API Key 관리 (NF1302)

- Django: `python-dotenv`로 `.env`를 읽는다. `SECRET_KEY`, DB 비밀번호, GMS 키, Google OAuth 비밀값, YouTube 키는 서버에만 둔다.
- Vue: Vite `.env`의 `VITE_` 변수는 빌드 결과에 들어가 공개된다. 그래서 API 주소 같은 공개 값만 넣고, 비밀 키가 필요한 외부 API는 Django가 대신 호출한다.
- `.env`는 `.gitignore`에 넣고, 키 이름만 있는 `.env.example`을 커밋한다.

### 5.3 학습 데이터 확보 (NF1303)

PDF의 '도서 500권'을 'CS 학습 데이터 500개 이상'으로 바꾼다. 모두 실제 출처가 있는 데이터를 수집하고, 항목마다 출처 URL과 라이선스를 저장한다.

| 데이터 | 목표 개수 | 출처(후보) | 쓰임 |
| --- | --- | --- | --- |
| CS 개념 | 500개 이상 | 위키백과 CS 문서 (MediaWiki API, CC BY-SA 4.0) | 학습 노선도, 추천, 도서관 검색, 조교 RAG |
| 개념 선후 관계 | 개념당 1\~3개 | 위키백과 문서 간 링크 + 수동 검수 | 추천(선수 개념), 노선도 |
| 강의 영상 | 개념당 1개 | YouTube Data API 검색 결과(제목·채널·ID만 저장) | 도서관, 실험 결과 화면 |
| 실험 콘텐츠 | 24개 | 직접 작성(출처 표기) | 실험 화면 |
| 퀴즈 문항 | 200개 이상 | 실험 콘텐츠에서 작성 + AI 보강(검수 후) | 예측 퀴즈, 골든벨 |

- fixture: `backend/fixtures/concepts.json`, `concept_links.json`, `videos.json`, `questions.json` → `python manage.py loaddata`로 로드.
- 수집 명령: `python manage.py collect_concepts`(위키백과), `collect_videos`(YouTube). 주기 업데이트는 Celery beat로 주 1회(선택).
- 표준화: 출처마다 다른 속성을 `name`, `summary`, `building`, `source_url`, `license`, `fetched_at`으로 맞춘다.
- 데이터 증강(AI 퀴즈 보강)은 허용되지만, 전부 생성한 데이터는 쓰지 않는다.

### 5.4 RESTful 원칙 (F1304)

- 페이지 URL은 사이트 구조를 따른다: `/campus` → `/labs/:slug` → `/experiments/:slug`, `/lounge/posts/:id`.
- API URL은 리소스 명사 복수형 + 관계 표현: `/api/v1/experiments/{slug}/questions`, `/api/v1/posts/{id}/comments`.
- Method: 조회 GET, 생성 POST, 부분 수정 PATCH, 삭제 DELETE. DRF `ViewSet`의 `http_method_names`로 허용 Method를 제한한다.
- 상태 코드: 200 조회·수정, 201 생성, 204 삭제, 400 검증 실패, 401 미인증, 403 권한 없음, 404 없음, 405 허용 안 된 Method, 409 상태 충돌, 429 요청 수 초과.
- 에러 본문은 `{"error": {"code", "message", "details"}}` 하나로 통일한다 (DRF 예외 처리기).
- 목록은 커서 페이지네이션(기본 20, 최대 100).

### 5.5 실험 추천 (F1301)

추천은 세 곳에서 동작한다: 실험 결과 화면(다음 실험), 단말기 홈(오늘의 추천), 라운지 글 상세(관련 실험). 점수는 아래 네 신호의 가중합이고, 추천마다 이유 문구를 함께 보여준다.

| 신호 | 계산 | 가중치(초안) | 이유 문구 예 |
| --- | --- | --- | --- |
| 선수 개념 충족 | 실험 개념의 선수 개념을 이미 마쳤는가 (개념 그래프) | 0.35 | "프로세스를 끝냈으니 다음은 스케줄링" |
| 오개념 보강 | 최근 오답의 개념과 겹치는 정도 | 0.30 | "지난 퀴즈에서 틀린 개념을 다시 다뤘요" |
| 협업 필터링 | 나와 풀이 기록이 비슷한 연구원들이 다음에 한 실험 (아이템 기반, 코사인 유사도) | 0.20 | "비슷한 연구원들이 다음에 한 실험" |
| 팔로우 활동 | 내가 팔로우한 연구원이 최근 완료·좋아요한 실험 | 0.15 | "팔로우한 연구원 3명이 한 실험" |

- 이미 완료한 실험은 빼고, 같은 연구동만 나오지 않게 다양성을 보정한다. 기록이 없는 사용자(콜드 스타트)에게는 입문 개념 실험과 인기 실험을 보여준다.
- 문답형 추천: 단말기에서 "관심 분야·목표(면접 준비 등)" 3문항에 답하면 초기 가중치를 정한다.
- 협업 필터링 유사도 표는 Celery가 1시간마다 다시 계산해 테이블에 저장한다. 추천 노출·클릭은 로그로 남겨 README의 기술 설명에 쓴다.

### 5.6 API 활용 (F1302)

| 외부 API | 기능 | 호출 위치 |
| --- | --- | --- |
| GMS(생성형 AI, OpenAI 호환) | 조교 답변, 지도교수 분석, 임베딩 | Django 서버 |
| Google OAuth | Google 로그인 | django-allauth |
| YouTube Data API v3 | 개념별 강의 영상 검색·재생 | Django 수집 명령 + Vue 임베드 |
| MediaWiki API | CS 개념 데이터 수집 | Django 수집 명령 |

### 5.7 연구원 커뮤니티 (F1303, NF1304)

- **라운지**: 질문·자유 게시판. 글·댓글·대댓글·좋아요, 개념·실험 태그, 질문 글 채택. 실험 화면에서 "이 실험 질문하기"로 시뮬레이터 상태를 첨부한다.
- **학회장**: 내가 만든 실험 설정(config)을 제출하고, 검수를 통과하면 갤러리에 올라간다. 다른 연구원이 바로 실행·좋아요할 수 있다. 채택되면 라운지 토론 글이 생긴다.
- **팔로우·프로필**: 연구원 프로필(진행도, 글, 제출물), 팔로우/언팔로우, 팔로우 피드. 추천의 팔로우 신호로 쓴다.
- 커뮤니티 샘플 데이터(사용자 10명, 글 30개, 댓글 60개, 학회 제출 5개)를 `community.json` fixture로 넣는다.

### 5.8 서비스 배포 (F1305, 선택)

- AWS: Django(ASGI)·Celery는 컨테이너(ECS Fargate 또는 EC2 + Docker Compose), DB는 RDS PostgreSQL, Redis는 ElastiCache, 프론트·에셋은 S3 + CloudFront.
- 비용: 발표 기간에만 확장하고, 끝나면 리소스를 줄인다. 도메인은 연 단위 결제라 사전에 합의한다.

## 6. 화면·URL 목록

화면은 43개이고 NF1304(5개 이상)를 충족한다. 화면 ID는 기존 것을 그대로 쓰고, 새 화면은 S26\~S30, T7을 붙인다. 경로는 Vue Router 기준이다. 모든 화면은 로딩·비어 있음·에러 상태를 갖는다.

| ID | 화면 | 경로 | 요구사항 |
| --- | --- | --- | --- |
| S01 | 랜딩 | `/` |  |
| S02 | 로그인 | `/login` | F1306 |
| S03 | 회원가입 | `/signup` | F1306 |
| S04 | 이메일 인증 결과 | `/auth/verify-email` | F1306 |
| S05 | 비밀번호 찾기·재설정 | `/auth/password` | F1306 |
| S06 | Google 로그인 처리 | `/auth/google/done` | F1302, F1306 |
| S10 | 캠퍼스 지도 | `/campus` | F1307 |
| S11 | 진입 전환 | `/campus/enter/:slug` | F1308 |
| S12 | 3D 연구실 | `/labs/:slug` | F1308 |
| S13 | 실험 | `/experiments/:slug` | F1309, F1311 |
| S14 | 퀴즈 결과 + 다음 실험 추천 | `/experiments/:slug/result` | F1310, **F1301** |
| T1 | 단말기 홈: 오늘의 추천·복습·과제·골든벨 | `/campus/terminal/home` | **F1301**, F1312 |
| T2 | 조교 채팅 | `/campus/terminal/ta` | F1311 |
| T3 | 지도교수 과제함 | `/campus/terminal/assignments` | F1312 |
| T4 | 학습 노선도 | `/campus/terminal/metro` | F1310 |
| T5 | 내 연구실 요약 | `/campus/terminal/my-lab` | F1315 |
| T6 | 설정 | `/campus/terminal/settings` | F1306 |
| T7 | 관심사 문답(추천 초기 설정) | `/campus/terminal/onboarding` | **F1301** |
| S20 | 내 연구실 | `/my-lab` | F1315 |
| S21 | 도서관: 검색·문서·강의 영상 | `/library`, `/library/docs/:slug` | F1316, F1302 |
| S22 | 라운지 목록 | `/lounge` | **F1303** |
| S26 | 라운지 글 상세 | `/lounge/posts/:id` | **F1303** |
| S27 | 라운지 글 작성·수정 | `/lounge/write`, `/lounge/posts/:id/edit` | **F1303** |
| S23 | 학회장 갤러리 | `/conference` | **F1303** |
| S28 | 학회 제출물 상세·실행 | `/conference/:id` | **F1303** |
| S29 | 학회 제출 | `/conference/submit` | **F1303** |
| S30 | 연구원 프로필·팔로우 | `/researchers/:nickname` | **F1303** |
| S24 | 관제실 | `/control-room` | F1317 |
| S25 | 공사 부지 | `/campus/sites/:slug` | F1319 |
| G1\~G6 | 골든벨 참가자(입장·대기·문제·정답·탈락·결과) | `/golden-bell/:eventId` | F1313 |
| G7 | 골든벨 호스트 | `/golden-bell/:eventId/host` | F1313 |
| A1 | 골든벨 회차 관리 | `/admin/golden-bell` | F1318 |
| A2 | 학회 검수 | `/admin/conference` | F1318 |
| A3 | 콘텐츠·데이터 동기화 | `/admin/content` | F1318 |
| A4 | AI 연결 상태 | `/admin/ai` | F1318 |
| E01 | 404·에러 | `*` | NF1310 |
| E02 | AI 예산 초과 | `/errors/ai-budget` | NF1308 |
| E03 | 점검 중 | `/maintenance` |  |

주요 흐름: 첫 방문 S01 → S02/S03 → T7 → S10 → S12 → S13 → S14(다음 실험 추천). 커뮤니티 S13 → S27(실험 질문) → S26 → S30(팔로우).

## 7. 데이터 모델 (ERD)

Django 앱마다 모델을 둔다. 기존 테이블 설계를 그대로 옮기고, 추천·팔로우·학습 데이터 출처 모델을 새로 더한다. ERD 그림은 `django-extensions graph_models`로 만들어 README에 넣는다. 빠르게 변하는 상태(골든벨 진행, 접속자, 요청 수 제한, AI 예산)는 Redis에 둔다.

| 앱 | 모델 | 핵심 관계 | 비고 |
| --- | --- | --- | --- |
| accounts | User, **Follow**, **InterestProfile** | User 1:N Follow(follower→following) | User는 AbstractUser 확장(nickname, role, email\_verified\_at). Google 계정은 allauth SocialAccount |
| campus | Building | Building 1:N Experiment | kind = lab / facility, status = open / construction |
| labs | ExperimentType, Experiment, Concept, ConceptPrerequisite, ExperimentConcept, **ConceptSource**, **Video** | Experiment N:M Concept, Concept N:M Concept(선수) | config는 JSONField + 타입별 JSON Schema 검증. ConceptSource = 출처 URL·라이선스 |
| quizzes | Question, QuestionConcept, QuizAttempt, ExperimentProgress | User 1:N QuizAttempt, (User, Experiment) 1:1 Progress | best\_score·attempts는 서버 계산 |
| recommendations | **ItemSimilarity**, **RecommendationLog** | Experiment N:M Experiment(유사도) | Celery가 1시간마다 유사도 갱신. 노출·클릭 로그 |
| assistant | Conversation, Message, RagChunk, SemanticCache | User 1:N Conversation 1:N Message | RagChunk·SemanticCache에 pgvector 필드 |
| advisor | AgentRun, Assignment, ReviewSchedule | User 1:N Assignment, (User, Concept) 1:1 ReviewSchedule |  |
| goldenbell | GbEvent, GbQuestion, GbParticipant, GbAnswer | GbEvent 1:N GbParticipant 1:N GbAnswer | 진행 중엔 Redis, 종료 후 저장 |
| lounge | Post, Comment, PostLike, PostTag | Post 1:N Comment(대댓글 self FK), Post N:M User(좋아요) | category = question / free / conference |
| conference | Submission, **SubmissionLike** | Submission 1:1 Post(채택 시) | status = draft / reviewing / accepted / rejected |

굵은 글씨 = v2에서 새로 추가하는 모델.

## 8. API 목록

모든 REST API는 `/api/v1/` 아래에 두고, WebSocket은 `/ws/` 아래에 둔다. 상세 계약은 drf-spectacular가 만드는 OpenAPI 문서(`/api/schema/`, Swagger UI `/api/docs/`)가 원천이다. 아래는 리소스별 대표 엔드포인트다.

| 앱 | Method · URL | 설명 | 인증 |
| --- | --- | --- | --- |
| accounts | POST `/auth/signup`, `/auth/login`, `/auth/logout`, `/auth/token/refresh` | 가입·로그인·토큰 (dj-rest-auth) | — |
| accounts | POST `/auth/verify-email`, `/auth/password/reset`, `/auth/password/reset/confirm` | 이메일 인증·비밀번호 재설정 | — |
| accounts | POST `/auth/google`, POST `/auth/guest` | Google 로그인, 골든벨 게스트 토큰 | — |
| accounts | GET·PATCH `/me`, PUT `/me/interests` | 내 정보, 관심사 문답 | 필수 |
| accounts | GET `/researchers/{nickname}`, POST·DELETE `/researchers/{nickname}/follow`, GET `/me/following`, `/me/followers` | 프로필·팔로우 | 조회 공개 |
| campus | GET `/campus/map`, `/buildings/{slug}` | 지도·연구동 | 공개 |
| labs | GET `/experiments/{slug}`, `/concepts`, `/concepts/{slug}` | 실험·개념 | 공개 |
| quizzes | GET `/experiments/{slug}/questions`, POST `/questions/{id}/attempts`, GET `/questions/{id}/hints/{level}` | 퀴즈·채점·힌트 | 선택(비로그인은 저장 안 함) |
| quizzes | GET `/me/progress`, `/me/attempts` | 진행도·풀이 기록 | 필수 |
| recommendations | GET `/me/recommendations?context=result&experiment={slug}` (context: result / home / post) | 다음 실험 추천 + 이유 | 선택(비로그인은 인기·입문) |
| recommendations | POST `/recommendations/{log_id}/clicks` | 추천 클릭 기록 | 필수 |
| assistant | POST `/ta/chat` (SSE), GET `/ta/conversations/{id}`, GET `/me/ai-usage` | 조교 | 필수(이메일 인증) |
| advisor | GET `/advisor/assignments`, POST `/advisor/assignments/{id}/complete`, GET `/advisor/reviews/today` | 지도교수 | 필수 |
| goldenbell | GET `/golden-bell/events`, POST `/golden-bell/events/{id}/join`, GET `/golden-bell/events/{id}/results` | 골든벨 | 게스트 가능 |
| lounge | GET·POST `/posts`, GET·PATCH·DELETE `/posts/{id}` | 게시글 CRUD | 쓰기 필수 |
| lounge | GET·POST `/posts/{id}/comments`, PATCH·DELETE `/comments/{id}`, POST·DELETE `/posts/{id}/like`, POST `/posts/{id}/accept/{comment_id}` | 댓글·좋아요·채택 | 쓰기 필수 |
| conference | GET·POST `/submissions`, GET·PATCH·DELETE `/submissions/{id}`, POST·DELETE `/submissions/{id}/like` | 학회 제출·좋아요 | 쓰기 필수 |
| library | GET `/library/search?q=`, `/library/docs/{slug}`, `/concepts/{slug}/videos` | 검색·문서·강의 영상 | 공개 |
| control\_room | GET `/control-room/metrics`, PUT `/control-room/cache` | 지표·캐시 끄기 | 조회 공개, 변경 admin |
| admin | `/admin/golden-bell/events/{id}/start·next·reveal·end`, `/admin/submissions/{id}/review`, `/admin/content/sync`, `/admin/ai/check` | 관리자 기능 | admin |

WebSocket (Django Channels): `/ws/campus/`(접속자, 공개), `/ws/golden-bell/{id}/`(참가자·호스트, 티켓 인증). 메시지 형식은 기존 `{type, ...}` 규칙을 그대로 쓴다.

## 9. 역할·일정·산출물

### 9.1 역할

기존 분담(A 60 : B 40)을 유지하고, 새 필수 기능을 더한다.

| 역할 | 이름 | 담당 기능 |
| --- | --- | --- |
| A (조장) | 최재호 | Django 뼈대·설정·CI(F-BASE), 배포(F-INFRA), 인증(F-AUTH), 조교(F-TA), 지도교수(F-ADV), Channels(F-RT), 골든벨(F-GB), 관제실(F-CTRL), 도서관(F-LIB), 라운지(F-LOUNGE), 전체 리뷰 |
| B | 최기영 | Vue 앱 셸·디자인 시스템(F-SHELL), 지도·연구실(F-MAP), 실험·퀴즈(F-LAB), 시뮬레이터(F-SIM), 단말기(F-TERM), 내 연구실(F-MYLAB), 학회장·팔로우(F-CONF), **추천(F-REC)**, **학습 데이터 수집(F-DATA)** |

### 9.2 일정 (마감 12/24 오전)

| 날짜 | A 최재호 | B 최기영 | 체크포인트 |
| --- | --- | --- | --- |
| 12/11(금)\~12(토) | Django 뼈대, 앱 구조, 인증, CI, GitLab `13-pjt` | Vue 뼈대·라우터·Bootstrap 테마, 기존 시뮬레이터 엔진 이식, 데이터 수집 명령 | 로그인 → 지도 → 실험 1개 |
| 12/13(일)\~15(화) | 조교(RAG·SSE), Channels 접속자, 라운지 API | 실험·퀴즈 API+화면, 개념 500개 fixture, 추천 v1(선수 개념·오개념) | **필수 요건 1차 충족** (추천·커뮤니티·데이터) |
| 12/16(수)\~18(금) | 골든벨, 지도교수 | 학회장·팔로우, 단말기, 추천 v2(협업 필터링·팔로우), 3D 연구실 | 매일 머지·데모 |
| 12/19(토) | 관제실, 도서관(YouTube) | 내 연구실, 지도 접속자 캐릭터 |  |
| **12/20(일)** | **기능 동결**, 부하 테스트 | 3D·모바일 품질 단계 | 이후 버그 수정만 |
| 12/21(월)\~23(수) | 배포·안정화 | README·ERD·스크린샷·발표 자료 | 리허설 |

일정이 밀리면 내리는 순서: 모의 면접장 → 3D 연구실(2D 목록으로 대체) → 관제실 캐시 끄기 → 지도 접속자 캐릭터. PDF 필수(F1301\~F1304, NF1301\~NF1304)는 내리지 않는다.

### 9.3 산출물·제출

- 코드: GitLab `13-pjt` (팀 대표 계정, 팀원 push, 담당 강사 Maintainer). 발표 자료: edu.ssafy.com.
- README.md 포함 내용:
  - [ ] 팀원 정보 및 업무 분담
  - [ ] 목표 서비스와 실제 구현 정도 (요구사항 번호별 체크)
  - [ ] ERD
  - [ ] 추천 알고리즘 기술 설명 (5.5절)
  - [ ] 핵심 기능 설명
  - [ ] 생성형 AI 활용 부분 (조교·지도교수·개발 도구)
  - [ ] 배포 URL
  - [ ] Git 원칙, 브랜치 용도, 커밋 스크린샷
  - [ ] 단계별 배운 점·어려웠던 점·느낀 점
- 화면별 실행 캐처, 기획·설계 문서 전체(v1 명세 포함).

### 9.4 미결 사항

- [ ] Celery·Channels·TresJS가 'Django·Vue 외 프레임워크 활용 불가'에 걸리는지 강사 확인 (안 되면 Celery → Django 관리 명령 + Redis, TresJS → Three.js 직접)
- [ ] 학습 데이터 500개의 종류·출처 확정 (위키백과 CC BY-SA 표기 방법 포함)
- [ ] YouTube Data API 키 발급·일일 할당량 확인
- [ ] 기존 GitHub 저장소 코드 중 재사용 범위 (시뮬레이터 엔진은 순수 TS라 Vue에서 그대로 쓸 수 있음)
- [ ] 전체 범위 재구현이 13일 안에 가능한지 12/15 체크포인트에서 다시 판단
- [ ] 이 문서를 `docs/spec/`에 반영할지 조장 결정
