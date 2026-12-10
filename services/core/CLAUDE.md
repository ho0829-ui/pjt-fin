# services/core — Core API 규칙

먼저 읽기: 루트 `CLAUDE.md`, `docs/spec/03-database.md`, `docs/spec/04-api.md`

## 구조
```
app/
├── main.py
├── routers/<도메인>.py        # auth, me, campus, experiments, questions, advisor, library, lounge, conference, golden_bell, control_room, admin
├── services/<도메인>.py
├── repositories/<도메인>.py
└── schemas/                    # OpenAPI와 일치하는 Pydantic 모델
tests/
```

## 규칙
- 라우터: 입력 검증·의존성·서비스 호출만. 로직은 services, DB 접근은 repositories
- DB 모델·세션·에러·인증 의존성은 `packages/common`에서 가져온다 (여기서 정의 금지)
- 응답·에러 형식은 04-api.md 공통 규칙. 새 에러 코드는 변경 요청으로
- 비밀번호: Argon2. 로그인 실패 카운트·잠금은 Redis `auth:fail:{email}`
- `/auth/password/forgot`은 계정 존재 여부와 무관하게 같은 응답
- `/auth/test-token`은 `ENV=test`일 때만 라우터 등록
- 캐시: 키 `cache:<도메인>:<식별자>`, TTL 명시, 쓰기 시 무효화
- 목록 API는 커서 페이지네이션 헬퍼 사용
- 무거운 후처리(지도교수 분석, 조회수 반영)는 Redis Streams 발행만 하고 바로 응답
- 비로그인 허용 API(지도·연구동·실험·퀴즈 조회)는 기록을 저장하지 않는다
