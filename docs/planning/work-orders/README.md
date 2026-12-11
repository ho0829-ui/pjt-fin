# B(최기영) 작업 지시서 목록

D49 방식: 지시서 → Antigravity 구현·커밋 → Claude 리뷰 → 조정자 재검증 → A 병합.
**선행 조건이 모두 `main`에 머지된 지시서만** 넘긴다. 각 지시서 첫머리의 "선행 조건"이 기준이다.

## 넘기는 순서
| 단계 | 지시서 | 선행 조건 |
|---|---|---|
| 1 | [F-SHELL](F-SHELL-vue-init.md) Vue 뼈대 | — |
| 1 | [F-DATA](F-DATA-concepts-collect.md) 개념 500+ 수집 | — |
| 2 | [F-SIM](F-SIM-engines-port.md) 엔진 이식 | F-SHELL |
| 2 | [F-LAB API](F-LAB-api.md) 실험·퀴즈·개념 | F-DATA |
| 2 | [T6](T6-settings.md) 설정 | F-SHELL |
| 3 | [S13](S13-experiment-screen.md) 실험 화면 + CPU 스케줄링 | F-SHELL, F-SIM, F-LAB |
| 3 | [F-REC API](F-REC-api.md) 추천 | F-LAB |
| 3 | [F-MYLAB API](F-MYLAB-api.md) `/me/lab` | F-LAB |
| 3 | [F-CONF API](F-CONF-api.md) 학회장·팔로우 | F-LAB |
| 3 | [S10](S10-campus-map.md) 캠퍼스 지도 | F-SHELL, F-LAB |
| 3 | [S12](S12-lab-3d.md) 3D 연구실 | F-SHELL, F-LAB |
| 3 | [verify-content](verify-content.md) 예측 퀴즈 정답 검증 | F-SIM |
| 4 | [S14](S14-experiment-result.md) 결과 + 추천 위젯 | S13 |
| 4 | [T7](T7-interest-onboarding.md) 관심사 문답 | F-SHELL, F-REC |
| 4 | [SIM url_journey](SIM-url-journey-ui.md) · [db_index](SIM-db-index-ui.md) · [hash_table](SIM-hash-table-ui.md) 화면 | S13 |
| 4 | [S11](S11-enter-transition.md) 진입 전환 | S10, S12 |
| 4 | [S25](S25-construction-site.md) 공사 부지 | S10 |
| 4 | [T4](T4-metro-map.md) 학습 노선도 | F-DATA, F-LAB, F-MYLAB |
| 4 | [T5](T5-my-lab-summary.md) 내 연구실 요약 | F-MYLAB |
| 4 | [S23](S23-conference-gallery.md) 학회장 갤러리 · [S30](S30-researcher-profile.md) 연구원 프로필 | F-SHELL, F-CONF |
| 4 | [S29](S29-submission-form.md) 학회 제출 | F-CONF, S13, F-SIM |
| 4 | [F-REC 팔로우 신호](F-REC-follow-signal.md) | F-REC, F-CONF |
| 5 | [T1](T1-terminal-home.md) 단말기 홈 | S14, F-REC |
| 5 | [S20](S20-my-lab.md) 내 연구실 | F-MYLAB, F-CONF |
| 5 | [S28](S28-submission-detail.md) 제출물 상세·실행 | S23, S13, 시뮬레이터 화면 |
| 6 | [A2](A2-admin-conference.md) 학회 검수 | F-CONF, S28 |
| 대기 | [S10 접속자](S10-presence.md) 수·캐릭터 | A의 F-RT(#37), S10 |

## A(최재호)에게 모아 둔 요청
- 🔒 마이그레이션: `campus`·`labs 0001`(F-DATA), `labs 0002`·`quizzes 0001`(F-LAB), `recommendations 0001`(F-REC), `conference 0001`(F-CONF)
- 🔒 CI가 `frontend/`를 검사하도록(F-SHELL), `verify:content` 단계 추가(verify-content)
- 🔒 `pyyaml`·`jsonschema` 직접 의존성, Celery Beat `recommendations.recompute_similarities` 등록
- 연결: S03·S06 → T7 이동, S27이 시뮬레이터 상태 첨부 받기, S26 추천 위젯, 조교 패널(`AssistantPanel`) 소유 방식, 라운지 `Post` 연결(F-CONF 토론 글·F-REC `context=post`)
- 확인: 지도교수 응답 필드, 서비스 이름, 미결 1(TresJS)·3(CC BY-SA 표기)

## 사람이 할 일
- Blender 연구실 모델 4종(S12), 진입 전환 영상 4종(S11), YouTube API 키(F-DATA), 실험 콘텐츠 작성·검수(db·ds는 B)
