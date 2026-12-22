# 07. 디자인 가이드 (v2)

> v2 프론트엔드 UI 기반은 **Bootstrap 5.3 + 디자인 토큰(CSS 변수)**이다(D46). 색상·대비·장면 톤·물리적 비유·3D 품질 규칙은 v1을 그대로 유지한다.

시안: `docs/design/mockups/` (핵심 장면: `key/CampusMap` S10 지도, `key/Experiment` S13 실험, `key/GoldenBellHost` G7 골든벨)
원본 캔버스: https://claude.ai/artifact/6m7ruF1F42gahTHvHiga6Z (비공개, 최재호 소유)

## 1. 시각 언어
| 요소 | 규칙 |
|---|---|
| UI 프레임워크 (v2) | **Bootstrap 5.3** 그리드·컴포넌트 기반 위에 아래 디자인 토큰(CSS 변수, `frontend/src/styles/tokens.css`)을 덮어쓴다. 화면 컴포넌트에 임의 HEX 하드코딩 금지 |
| 연구동 색 | OS `#F28C38` · 네트워크 `#3B8BEB` · DB `#2FB57A` · 자료구조 `#9B6BE8` — 핀, 연구실 조명, 노선도, 퀴즈 태그에 **같은 색 반복** |
| 시설 색 | 관제실 `#22C7D6` · 대강당(골든벨) `#FFC24B` · 내 연구실 `#DDE6F0` · 도서관 `#D8BC8E` · 라운지 `#F07167` · 학회장 `#DF67AD` — 연구동 4색과 겹치지 않는 비충돌 팔레트 |
| 공사·예정 부지 색 | 모의 면접장(공사 중) `#A69E92` · 컴퓨터구조 연구동(예정, `arch`) `#788DA4` — 저채도 점선 테두리(`border-style: dashed`) 핀으로 운영 건물보다 시각 위계 하향 |
| 바탕·글자 중립색 | 아래 중립색 10종 토큰(`--color-base`~`--color-live`)만 사용 |
| 패널 | 실사 배경 위 반투명 어두운 패널 (`rgba(12,16,22,0.75~0.9)`), 1px 밝은 테두리(10~12% 흰색 또는 건물 대표 색), 모서리 10~16px |
| 데이터 표현 | 데이터·패킷·프로세스·접속자는 **빛나는 입자/블록**으로 통일 |
| 글꼴 | 제목 Space Grotesk(영문)·Noto Sans KR(한글), 수치·코드 JetBrains Mono |
| 아이콘 | 선 아이콘 하나의 세트로 통일. 이모지 금지 |
| 대비·접근성 | 본문 대비 4.5:1 이상(건물 12색 모두 `#0C1016` 패널 대비 5.1:1~15.1:1, 쌍별 ΔE ≥ 23.3), 터치 영역 44px 이상 |

### 건물별 대표 색 (`buildings.color` · CSS 변수 토큰)
| 구분 | slug | 이름 | HEX | 톤 / 핀 스타일 |
|---|---|---|---|---|
| 연구동 (`open`) | `os` | 운영체제 연구동 | `#F28C38` | 엔진룸 오렌지 · 실선 핀 |
| 연구동 (`open`) | `network` | 네트워크 연구동 | `#3B8BEB` | 네트워크 블루 · 실선 핀 |
| 연구동 (`open`) | `db` | 데이터베이스 연구동 | `#2FB57A` | 서고 에메랄드 · 실선 핀 |
| 연구동 (`open`) | `ds` | 자료구조 연구동 | `#9B6BE8` | 사물함 바이올렛 · 실선 핀 |
| 시설 (`open`) | `control-room` | 관제실 | `#22C7D6` | 텔레메트리 시안 (어두운 모니터 벽·실시간 그래프) · 실선 핀 |
| 시설 (`open`) | `hall` | 대강당 (골든벨) | `#FFC24B` | 골든벨 골드 (어두운 무대 + 금색 강조) · 실선 핀 |
| 시설 (`open`) | `my-lab` | 내 연구실 | `#DDE6F0` | 아이스 실버 (개인 홈, 공사·예정 회색과 구분) · 실선 핀 |
| 시설 (`open`) | `library` | 도서관 | `#D8BC8E` | 웜 샌드스톤 (위키·검색, DB 그린과 분리) · 실선 핀 |
| 시설 (`open`) | `lounge` | 라운지 | `#F07167` | 테라코타 코랄 (커뮤니티·휴식, 자료구조 보라와 분리) · 실선 핀 |
| 시설 (`open`) | `conference` | 학회장 | `#DF67AD` | 로즈 마젠타 (발표·실험 공유 쇼케이스) · 실선 핀 |
| 시설 (`construction`) | `interview-hall` | 모의 면접장 | `#A69E92` | 웜 콘크리트 (공사 부지) · 점선 핀 |
| 연구동 (`planned`) | `arch` | 컴퓨터구조 연구동 | `#788DA4` | 블루프린트 슬레이트 (확장 예정 부지) · 점선 핀 |

> 참고 시안 (경량 WebP 프리뷰): [`docs/design/references/campus-aerial-palette-v1.webp`](../design/references/campus-aerial-palette-v1.webp), [`docs/design/references/facility-buildings-study-v1.webp`](../design/references/facility-buildings-study-v1.webp). 색을 미세 조정할 때는 `07-design-guide.md`·`01-scope.md`·`content/_buildings.yaml`을 함께 갱신한다.

### 바탕·글자 중립색 (CSS 변수 · Bootstrap 5.3 다크 테마 매핑)
핵심 시안(`docs/design/mockups/key/CampusMap.dc.html`)에서 추출한 다크 UI 중립·상태 토큰이다. Bootstrap 5.3 CSS 변수(`--bs-body-bg`, `--bs-body-color`, `--bs-border-color`, `--bs-card-bg` 등)를 아래 토큰에 매핑한다.

| 토큰 (`--color-*`) | HEX | 용도 |
|---|---|---|
| `base` | `#0C1016` | 앱 기본 바탕 및 반투명 패널 원색 (`rgba(12,16,22,0.75~0.9)`) |
| `device` | `#10151C` | 연구원 단말기 바탕 |
| `device-frame` | `#262C35` | 연구원 단말기 외곽 프레임 |
| `card` | `#1A2230` | 단말기·대시보드 내부 카드 바탕 |
| `line` | `#2C3746` | 입력창·카드 구분선 |
| `ink-strong` | `#F4F6F8` | 기본 본문·제목·포커스 외곽선 |
| `ink` | `#C9D1D9` | 보조 본문·핀 부가 정보 |
| `ink-muted` | `#A3ADB9` | 설명문·플레이스홀더·비활성 탭 |
| `ink-subtle` | `#8B96A3` | 섹션 라벨·캡션 |
| `live` | `#4ADE80` | 실시간 접속·활성 상태 점 표시 |

### 컴포넌트·상태 공통 규칙
- 모든 화면은 로딩(스켈레톤/스피너), 비어 있음(Empty state + 다음 행동 버튼), 에러(원인 안내 + 재시도 버튼) 상태를 공통 Vue 컴포넌트로 제공한다.
- AI 화면(T2·S13 조교 패널)은 `ai_mode=mock` 목업 배지, 이메일 미인증 안내(`EMAIL_NOT_VERIFIED`), 예산 초과 정적 힌트 대체(E02) 상태를 함께 제공한다.
- 카드·모달·폼·내비게이션은 Bootstrap 5.3 기본 구조와 간격 체계(`--bs-spacer` 4/8/16/24px)를 따르되, 색·테두리·반투명 패널은 디자인 토큰 클래스를 사용한다.

## 2. 장면별 톤
| 장면 | 톤 |
|---|---|
| 캠퍼스 지도 | S01은 실사풍 건축 조감도(자연광, 높은 각도), S10은 3D 모형(낮·밤, #90). 글자는 이미지에 넣지 않고 HTML 오버레이 |
| 연구실 | 연구동 테마 스킨(엔진룸 / 항구·우체국 / 도서관 서고 / 사물함실), 따뜻한 실내 조명 |
| 골든벨 | 어두운 무대 + 금색 강조 |
| 관제실 | 어두운 모니터 벽 + 실시간 그래프 |

## 3. CS 개념의 물리적 비유 (대표 시뮬레이터)
| 실험 | 화면 |
|---|---|
| CPU 스케줄링 | 프로세스 = 빛나는 블록, 컨베이어(준비 큐) → CPU 코어 기계, 아래에 간트 차트가 실시간으로 그려짐. RR은 퀀텀마다 블록이 튕겨 나와 줄 뒤로 |
| URL을 치면 일어나는 일 | 패킷 캐릭터가 미니 도시 여행: DNS 안내소 → TCP 다리(악수 3번) → TLS 금고 → 서버 건물. 손실을 켜면 떨어지고 재전송 |
| 인덱스 | 인덱스 없음 = 사서가 책장 전체를 훑음 / 있음 = B+트리 안내판을 따라 몇 번 만에 도착. 소요 시간 비교 |
| 해시 테이블 | 해시 기계가 사물함 번호를 뽑음. 충돌 시 사물함 안에 줄줄이, 가득 차면 사물함 벽이 커지며 재배치 |
| 캐시 끄기 (관제실) | 캐시를 끄면 응답 시간 그래프가 치솟고, 켜면 내려감 |

## 4. 이미지·영상 생성 규칙 (Nano Banana, Higgsfield)
- **스타일 기준 이미지**를 먼저 1장 확정하고, 이후 생성 시 항상 참조 이미지로 첨부
- 사용한 프롬프트는 `docs/design/prompts.md`에 기록 (재생성·수정 가능하도록)
- 이미지에 **글자를 넣지 않는다** (오타·수정 불가). 글자는 HTML로
- 웹 사용 전: WebP/AVIF 변환, 표시 크기에 맞춰 리사이즈, 1장당 용량 예산(예: 300KB, 지도 원본 제외)
- 원본은 저장소 밖(S3·드라이브), 웹용만 배포 경로에
- 생성 이미지의 사용 조건은 각 도구 약관을 확인

### 조감도 기준 프롬프트 (출발점)
```text
Photorealistic architectural visualization render, high-angle bird's-eye view
of a modern computer science research campus, natural daylight with soft shadows,
grid layout of clean asphalt roads, landscaped lawns and trees,
research buildings with distinct identities:
operating systems lab with industrial steel and exposed machinery,
network lab with rooftop antenna arrays and satellite dishes,
database lab as a modern glass library with archive towers,
data structures lab with modular locker-like facade,
a curved domed seminar hall near the center,
a compact glass server control center with cooling units,
one active construction site with a tower crane and scaffolding,
no text, no labels, ultra detailed, 16:9
```

## 5. 3D·성능 규칙
- 3D 엔진: **Three.js** (`TresJS` 사용 여부는 강사 확인 후 결정 — `00-overview.md` 미결 1).
- glTF + Draco(메시)·KTX2(텍스처) 압축, 반복 소품은 인스턴싱.
- 모바일 품질 단계: 높음(데스크톱) / 중간(렌더 해상도 상한, 그림자 끔, 텍스처 절반) / 낮음(LOD, 캐릭터 수 축소, 30fps) / 대체(2D) — `detect-gpu`로 판별.
- 프레임 목표: 데스크톱 60fps, 모바일 30fps.
- 지도 접속자 캐릭터는 2D 오버레이(도로 경로 따라 이동), 최대 표시 수 제한 + "1명 = N명" 묶음 표시.
