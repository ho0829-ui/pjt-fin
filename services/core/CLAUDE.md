# services/core — Core API 규칙

먼저 읽기: 루트 `CLAUDE.md`, `docs/ownership.md`(도메인별 담당), `docs/spec/03-database.md`, `docs/spec/04-api.md`

## 구조
```
app/
├── main.py                     # 🔒 F-BASE에서 모든 도메인 라우터를 미리 등록. 이후 수정하지 않는다
├── routers/<도메인>.py        # auth, me, my_lab, campus, experiments, questions, advisor, library, lounge,
│                               # conference, golden_bell, control_room, content_admin
├── services/<도메인>.py
├── repositories/<도메인>.py
└── schemas/                    # OpenAPI와 일치하는 Pydantic 모델
tests/test_<도메인>.py
```
도메인 담당자는 `docs/ownership.md`. 관리자 엔드포인트도 해당 도메인 파일에 둔다 (`/admin/golden-bell/*` → `golden_bell.py`).

## 규칙
- 라우터: 입력 검증·의존성·서비스 호출만. 로직은 services, DB 접근은 repositories
- DB 모델·세션·에러·인증 의존성은 `packages/common`에서 가져온다 (여기서 정의 금지)
- 응답·에러 형식은 04-api.md 공통 규칙. 새 에러 코드는 변경 요청으로
- 비밀번호: Argon2. 로그인 실패 카운트·잠금은 Redis `auth:fail:{email}`
- `/auth/password/forgot`, `/auth/verify-email/resend`는 계정 존재·인증 여부와 무관하게 같은 응답 (요청 수 제한 포함)
- 미인증 계정도 로그인 허용. `events:attempt`는 이메일 인증 사용자만 발행 (지도교수 = AI)
- Google callback은 refresh 쿠키만 설정하고 `/auth/google/done`으로 리디렉트. access 토큰을 URL에 넣지 않는다
- 로컬 메일은 `MAIL_BACKEND=smtp`(Mailpit), 운영은 `ses`
- `/auth/test-token`은 `ENV=test`일 때만 라우터 등록
- 캐시: 키 `cache:<도메인>:<식별자>`, TTL 명시, 쓰기 시 무효화
- 목록 API는 커서 페이지네이션 헬퍼 사용
- 무거운 후처리(지도교수 분석, 조회수 반영)는 Redis Streams 발행만 하고 바로 응답
- 비로그인 허용 API(지도·연구동·실험 조회, 퀴즈 조회·채점·힌트)는 기록을 저장하지 않는다. 채점은 IP당 요청 수 제한

## 골든벨 (04-api.md 골든벨 진행)
- `join`은 멱등: 같은 `user_id`·`guest_id`면 기존 참가자를 돌려주고 새 티켓만 발급 (부분 UNIQUE 제약)
- 관리자 진행 API(`start`/`next`/`reveal`/`end`)는 `gb:{id}:state`를 바꾸고 `gb:{id}:broadcast`로 방송한다. 잘못된 순서(예: 마감 전 `reveal`)는 409 `INVALID_STATE`
- `reveal`은 마감 + `GB_ANSWER_GRACE_MS`가 지난 뒤에만. 채점 대기(`HLEN answered:{seq}` − `SCARD graded:{seq}`)가 0이 될 때까지 최대 3초 기다리고, 남으면 409 `grading_pending`(일부만 채점된 채로 탈락시키지 않는다)
- `end`는 `gb:{id}:answers`에 `kind=end`를 넣는다. 최종 순위는 Worker가 저장하고, 그 전까지 `results`는 409 `not_finalized`
- 게스트는 `join`·`results`에만 `Authorization: Bearer <guest_token>`(점 없는 값 = Redis `guest:{token}`)
