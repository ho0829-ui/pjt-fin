# 10. 역할 분담·일정

> 2026-12-10 확정 (D21). 학습 목표가 아니라 **크리티컬 패스·작업량·결합도** 기준으로 나눈 분담이다.
> 내 담당이 아닌 영역은 작업 일지(`docs/worklog/`)의 "공부할 것"에 적어 두고 나중에 채운다.
> 경로 단위 소유권은 `docs/ownership.md`.

## 팀
| 역할 | 이름 | GitHub | 맡는 일의 성격 |
|---|---|---|---|
| **A** | 최재호 (조장) | `ho0829-ui` | 공용 영역 소유. 백엔드·AI·실시간·인프라 중심 + 그 기능의 화면. **모든 PR 최종 리뷰** |
| **B** | 최기영 (조원) | `kyzxyzxyz` | 앱 셸·디자인 시스템·3D·시뮬레이터 중심 + 그 기능의 백엔드 |

A의 Claude 사용량 여유가 더 커서 A가 더 많은 기능을 맡는다 (대략 A 60 : B 40).

## 분담 원칙
1. **기능 단위 풀스택 (D19 유지)**: 한 기능의 API와 화면을 같은 사람이 만든다 → 두 사람 사이의 대기·통합 비용 최소화
2. **크리티컬 패스는 A**: 모든 작업의 선행(F-BASE)과 발표 핵심(골든벨)은 A
3. **같은 기술끼리 묶기**: 도서관 검색은 조교 RAG와 같은 검색 엔진 → A. 시뮬레이터 엔진과 콘텐츠 정답 검증 → B
4. **UI 일관성은 B 소유**: 디자인 토큰·공용 컴포넌트·앱 셸·화면 라우트·단말기 프레임은 B. A의 화면도 이것을 가져다 쓴다

## 기능 ID와 담당
| ID | 기능 | 포함 | 담당 |
|---|---|---|---|
| F-BASE | 공용 뼈대 | 모노레포, `packages/common`, 마이그레이션, `docs/openapi`(실험 설정 스키마 포함), 목업 서버(Prism), docker-compose, CI, pre-commit | **A** |
| F-INFRA | 인프라·배포 | Terraform(AWS), CD, CloudFront 경로 분기, 비용 관리 | **A** |
| F-AUTH | 인증 | `/auth/*`, `/me`, S01~S06 | **A** |
| F-SHELL | 앱 셸·디자인 시스템 | 라우트 등록, Tailwind 테마, 공용 컴포넌트, `pnpm gen:api`, Vite 프록시, 단말기 프레임, E01~E03 | **B** |
| F-MAP | 캠퍼스 지도 | S10, S11, S25, `/campus/map`, `/buildings/*` (접속자 WS 서버는 F-RT) | **B** |
| F-LAB | 연구실·실험 | S12~S14, `/experiments/*`, `/questions/*`, `/concepts/*`, `/me/progress`, `/me/attempts` | **B** |
| F-SIM | 시뮬레이터 | `cpu_scheduler`, `url_journey`, `db_index`, `hash_table`, `panel` (엔진 + 화면), 콘텐츠 정답 검증 스크립트 | **B** |
| F-TERM | 연구원 단말기 | T1, T4, T5, T6 (T2 화면은 F-TA, T3 화면은 F-ADV) | **B** |
| F-MYLAB | 내 연구실 | S20, `/me/lab`, `/me/submissions` | **B** |
| F-CONF | 학회장 | S23, A2, `/conference/*` — 여유 시 | **B** |
| F-TA | 조교·콘텐츠 파이프라인 | AI Service(목업 모드·GMS 점검·RAG·SSE·가드), Worker(content), T2, A3, A4 | **A** |
| F-ADV | 지도교수 | 에이전트(목업 → 실제), `/advisor/*`, T3 | **A** |
| F-RT | 실시간 공통 | Realtime 서비스 뼈대, WS campus(접속자) | **A** |
| F-GB | 골든벨 | Core `/golden-bell/*`, Realtime 골든벨, Worker(answers), G1~G7, A1 | **A** |
| F-CTRL | 관제실 | Prometheus·Grafana, `/control-room/*`, S24, `cache_toggle` | **A** |
| F-LIB | 도서관 | `/library/*`(하이브리드 검색), S21 | **A** |
| F-LOUNGE | 라운지 | `/lounge/*`, S22, Worker(views) — 여유 시 | **A** |
| F-ASSET | 디자인 에셋 | 생성: A의 Antigravity 세션(Nano Banana·Higgsfield) / 압축·화면 적용: B | A·B |
| F-CONTENT | 실험 콘텐츠 24개 | 초안: Antigravity / 검수: A = os·network, B = db·ds | A·B |
| F-PERF | 성능 | 백엔드·k6·인프라 확장: A / 3D·모바일 품질 단계·지도 첫 화면: B | A·B |

### 담당 요약
- **A 최재호**: F-BASE, F-INFRA, F-AUTH, F-TA, F-ADV, F-RT, F-GB, F-CTRL, F-LIB, F-LOUNGE + 에셋 생성, 콘텐츠 검수(os·network), 성능(백엔드), 전체 리뷰
- **B 최기영**: F-SHELL, F-MAP, F-LAB, F-SIM, F-TERM, F-MYLAB, F-CONF + 에셋 적용, 콘텐츠 검수(db·ds), 성능(3D·모바일)

### 두 사람이 만나는 지점 (계약)
| 지점 | 주는 쪽 → 받는 쪽 | 계약 문서 |
|---|---|---|
| API 전체 | A → B | `docs/openapi/*.yaml` + Prism 목업 |
| 실험 설정 형식 | B(시뮬레이터) ↔ A(지도교수·콘텐츠 동기화) | `docs/spec/11-experiment-types.md` → `docs/openapi/schemas/experiment-types/` |
| 시뮬레이터 상태 | B → A(조교) | `simulator_state` (11-experiment-types.md) |
| 공용 UI | B → A | `apps/web/src/components/`, Tailwind 테마, `src/routes.tsx` |
| 접속자 WS | A → B(지도 캐릭터) | 04-api.md §3 |
| 지도교수 과제 → 실험 화면 | A → B | `advisor_assignments.simulator_config`로 S13 열기 (`?assignment={id}`) |

## 일정 (마감: 12/24 오전)
| 날짜 | A 최재호 | B 최기영 | 체크포인트 |
|---|---|---|---|
| 12/10(목) | 명세 수정·머지, 최기영 초대, F-BASE 시작 (모노레포·compose·openapi 1차: campus·buildings·experiments) | 개발 도구 설치, 문서 읽기, apps/web 초기화 + 테마 + 화면 라우트 등록 (정적 JSON) | 명세 main 머지 |
| 12/11(금) | F-BASE 마무리: common·마이그레이션·CI·pre-commit, AI 목업 클라이언트·GMS 점검 | `gen:api` + Prism 연결, S10 지도 셸, 단말기 프레임, 공용 컴포넌트 | 뼈대 main 머지 |
| 12/12(토)~13(일) | F-AUTH(API + S01~S06), 첫 AWS 배포 | F-LAB API(experiments·questions), S12·S13 뼈대, `cpu_scheduler` 엔진 | **걸어 다니는 뼈대**: 로그인 → 지도 → 실험 1개 → API 1개 (로컬 + AWS) |
| 12/14(월)~16(수) | F-TA(콘텐츠 파이프라인·검색·목업 조교·T2), F-RT, F-GB 시작 | 시뮬레이터 3종(url_journey·db_index·hash_table) + panel, S13 완성, 3D 연구실 | 매일 저녁 머지·데모 |
| 12/17(목)~18(금) | F-GB 완성(G1~G7·A1), F-ADV(목업 지도교수·T3) | 단말기 T1·T4·T5·T6, S20, S11 전환, 콘텐츠 정답 검증 | |
| 12/19(토) | F-CTRL(S24), F-LIB(S21), 여유 시 F-LOUNGE | 지도 접속자 캐릭터, 여유 시 F-CONF | |
| **12/20(일)** | **기능 동결** · 부하 테스트·최적화 | 3D·모바일 품질 단계 | 이후 버그 수정만 |
| 12/21(월)~22(화) | 안정화, 시드 데이터 | 안정화, UI 다듬기 | 전체 리허설 |
| 12/23(수) | 인프라 확장 리허설, 백업 영상 | 발표 자료 | |
| 12/24(목) 오전 | 발표 준비 완료 | | |

- **GMS 키 수령 즉시 (A)**: `LLM_MODE=live` 전환 → GMS 점검 → 콘텐츠 재임베딩 → 조교·지도교수를 실제 모델로 (06-ai.md §0)
- 라운지(F-LOUNGE)·학회장(F-CONF)은 12/19까지 못 하면 범위에서 뺀다

## 매일 루틴
- 아침 10분: main rebase, 오늘 작업(기능 ID·화면 ID) 공유
- 저녁 15분: 최재호가 PR 리뷰·머지, 화면 데모, 각자 작업 일지 작성(`docs/worklog/`), 내일 막힐 것 공유
- Claude 한도 소진 시: Antigravity로 콘텐츠·테스트·리뷰 보조
