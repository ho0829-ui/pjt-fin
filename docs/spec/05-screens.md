# 05. 화면 목록

- 모든 화면: 로딩 / 비어 있음 / 에러 상태 정의. AI 화면은 예산 초과 상태 추가
- 🖥 데스크톱 중심 · 📱 모바일 중심 · 🖥📱 둘 다
- 시안: `docs/design/mockups/` (핵심 장면 S10·S13·G7은 `key/`) · 원본 캔버스 https://claude.ai/artifact/6m7ruF1F42gahTHvHiga6Z (비공개, 최재호 소유)

## A. 진입·인증
| ID | 화면 | 경로 | 주요 요소 | API |
|---|---|---|---|---|
| S01 | 랜딩 🖥📱 | `/` | 인트로 영상, 한 줄 소개, 로그인·둘러보기, 골든벨 배너 | `GET /golden-bell/events` |
| S02 | 로그인 🖥📱 | `/login` | 이메일·비밀번호, Google, 비밀번호 찾기, 잠금 안내 | `POST /auth/login`, `GET /auth/google/start` |
| S03 | 회원가입 🖥📱 | `/signup` | 이메일, 비밀번호(강도), 닉네임 → 인증 메일 안내 | `POST /auth/signup` |
| S04 | 이메일 인증 결과 🖥📱 | `/auth/verify-email` | 인증 메일 링크 대상(토큰은 `#token=` 프래그먼트로 받음. 서버·CDN 로그와 Referer에 남지 않게). 성공·만료(인증 메일 다시 받기 버튼) | `POST /auth/verify-email`, `POST /auth/verify-email/resend` |
| S05 | 비밀번호 찾기·재설정 🖥📱 | `/auth/password` | 재설정 메일 링크 대상(토큰은 `#token=` 프래그먼트로 받음). 요청 폼·재설정 폼 | `/auth/password/*` |
| S06 | Google 처리 🖥📱 | `/auth/google/done` | 로딩 → access 발급 → 이동. 실패 시 S02로 | `POST /auth/refresh` (쿠키는 callback이 설정) |
- 로그인 후 이메일 미인증이면 상단에 인증 안내 배너 (AI 기능을 쓰려면 인증 필요, 재발송 버튼)

## B. 캠퍼스
| ID | 화면 | 경로 | 주요 요소 | API |
|---|---|---|---|---|
| S10 | 캠퍼스 지도 🖥📱 | `/campus` | 조감도, 연구동·시설 핀(이름·인원), 접속자 캐릭터(도로 경로 이동), 공사 부지, 골든벨 배너, 단말기 | `GET /campus/map`, WS campus |
| S11 | 진입 전환 🖥📱 | `/campus/enter/:slug` | 전환 영상(건너뛰기) → S12 | 정적 (CDN) |
| S12 | 3D 연구실 🖥📱 | `/labs/:slug` | 실험대 슬롯(대표 강조), 진행 표시. 모바일은 품질 단계 적용, 저사양은 2D 목록 | `GET /buildings/{slug}` |
| S13 | 실험 🖥📱 | `/experiments/:slug` | 2D 패널: ① 설명 ② 예측 ③ 조작 ④ 결과. 조교 패널. 지도교수 과제 배너(미리 세팅된 config, `?assignment={id}`). 비로그인: 채점·힌트는 되지만 "기록이 저장되지 않아요" 안내, 조교 패널은 로그인 유도 | `/experiments/*`, `/questions/*`, `POST /ai/v1/ta/chat` |
| S14 | 퀴즈 결과 | `/experiments/:slug/result` | 정답·해설, 지도교수 알림 | (S13) |

## C. 연구원 단말기 (데스크톱 오버레이 / 모바일 전체 화면)
| ID | 화면 | 경로 | API |
|---|---|---|---|
| T1 | 홈: 오늘의 복습, 지도교수 과제, 골든벨 | `/campus/terminal/home` | `/advisor/reviews/today`, `/advisor/assignments`, `/golden-bell/events` |
| T2 | 조교 채팅: 힌트 단계, 정답 보기, 출처, 남은 횟수, 목업 모드 배지(`ai_mode=mock`), 미인증 안내(`EMAIL_NOT_VERIFIED`) | `/campus/terminal/ta` | `/ai/v1/ta/chat`, `/ai/v1/me/usage` |
| T3 | 지도교수 과제함 → S13 | `/campus/terminal/assignments` | `/advisor/assignments/*` |
| T4 | 학습 노선도 (지하철 노선도형 개념 지도) | `/campus/terminal/metro` | `/me/progress`, `/concepts/{slug}` |
| T5 | 내 연구실 요약 → S20 | `/campus/terminal/my-lab` | `/me/lab` |
| T6 | 설정 | `/campus/terminal/settings` | `/me`, `/auth/logout` |

## D. 시설
| ID | 화면 | 경로 | API |
|---|---|---|---|
| S20 | 내 연구실 🖥📱 | `/my-lab` | `/me/lab`, `/me/attempts`, `/me/submissions` |
| S21 | 도서관 🖥📱 | `/library/*` | `/library/*` |
| S22 | 라운지 🖥📱 (목록·상세·작성) | `/lounge/*` | `/lounge/*` |
| S23 | 학회장 🖥 (갤러리·상세·제출) | `/conference/*` | `/conference/*` |
| S24 | 관제실 🖥 (실시간 지표, 서버 수, 캐시 끄기) | `/control-room` | `/control-room/*` |
| S25 | 공사 부지 🖥📱 (예정 시설 소개) | `/campus/sites/:slug` | `/campus/map` |

## E. 골든벨
참가자(G1~G6)는 단일 경로 `/golden-bell/:eventId`에서 WS 상태(`phase`)로 화면을 전환하고, 호스트(G7)만 `/golden-bell/:eventId/host`를 쓴다 (D36).

| ID | 화면 | 경로 | API |
|---|---|---|---|
| G1 | 입장 📱 (QR → 닉네임 또는 로그인) | `/golden-bell/:eventId` | `/auth/guest`, `/golden-bell/events/{id}/join` |
| G2 | 대기실 📱 | `/golden-bell/:eventId` | WS `state` |
| G3 | 문제 📱 | `/golden-bell/:eventId` | WS `question`, `answer`, `ack`, `rejected` |
| G4 | 정답 공개 📱 | `/golden-bell/:eventId` | WS `reveal` |
| G5 | 탈락·관전 📱 | `/golden-bell/:eventId` | WS `eliminated`, `board` |
| G6 | 최종 결과 📱 (게스트: 가입 유도) | `/golden-bell/:eventId` | WS `ended`, `/results` |
| G7 | 호스트 스크린 🖥 (QR, 생존/참가, 문제, 실시간 선택 비율, 순위, 서버 상태) + 진행 버튼(시작·다음 문제·정답 공개·종료) | `/golden-bell/:eventId/host` | WS 호스트 모드, `/admin/golden-bell/events/{id}/*` |

## F. 관리자 🖥
| ID | 화면 | 경로 | API |
|---|---|---|---|
| A1 | 골든벨 회차 관리·시작 | `/admin/golden-bell` | `/admin/golden-bell/*` |
| A2 | 학회 검수 | `/admin/conference` | `/admin/conference/*` |
| A3 | 콘텐츠 동기화 | `/admin/content` | `/admin/content/sync` |
| A4 | AI 연결 상태 (GMS 점검 결과, 현재 모드) | `/admin/ai` | `/ai/v1/admin/llm-check` |

## G. 공통
| ID | 화면 | 경로 |
|---|---|---|
| E01 | 404·에러 | `*` |
| E02 | AI 예산 초과(정적 힌트 대체) | `/errors/ai-budget` |
| E03 | 점검 중 | `/maintenance` |

## 핵심 흐름
1. 첫 방문: S01 → S02/S03 → S10 → S11 → S12 → S13
2. 학습 반복: S13 예측 → 조작 → 오답 → (지도교수) → T3 → S13 오개념 재현 → 며칠 뒤 T1 복습
3. 골든벨: G7 QR → G1 → G2 → (G3 → G4)×N → G6. 동시에 S10에서 캐릭터가 대강당으로 이동
