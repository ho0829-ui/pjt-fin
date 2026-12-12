# 작업 지시서 — F-CONF (백엔드): 학회장 제출·좋아요·검수, 연구원 프로필·팔로우

- 담당: B 최기영 · 기능 ID: **F-CONF** · 요구사항: **F1303**(커뮤니티, 필수), F1318(관리자 검수), F1304(RESTful)
- 브랜치: `feat/F-CONF-api`
  - **선행 조건**: F-LAB 백엔드(`ExperimentType`·`ExperimentProgress`)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 멈춘다.
  - 라운지(F-LOUNGE, A)의 `Post` 모델이 `main`에 **있으면** §3의 `post` FK와 채택 시 토론 글 자동 생성까지 하고, **없으면** `post` 필드 없이 진행하고 변경 요청에 남긴다(아래 §5).
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `backend/CLAUDE.md`(전부), `docs/spec/04-api.md` §0·"학회장·연구원 프로필·팔로우"·"관리자"(`/admin/submissions*`)·"내 정보"(`/me/submissions`), `docs/spec/03-database.md` `conference` 표·`Submission`·`SubmissionLike`·`Follow`, `docs/spec/01-scope.md` 연구원 커뮤니티, `docs/spec/00-overview.md` D53·D54

## 1. 목표
사용자가 실험 설정(`config`)을 학회에 제출 → 관리자 검수 → 채택되면 갤러리 공개·좋아요. 연구원 프로필과 팔로우. 추천(F-REC)의 팔로우 신호가 쓸 `Follow`를 만든다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `backend/apps/conference/models.py`, `admin.py` | `Submission`, `SubmissionLike`, `Follow` |
| `backend/apps/conference/migrations/0001_initial.py` | 🔒 **A 승인 필요.** `makemigrations`로만 생성 |
| `backend/apps/conference/{views,serializers,urls,services,permissions}.py` | API 전부(§4) |
| `backend/apps/conference/tests/` | 테스트 |
- 범위 밖(변경 요청으로): 🔒 `backend/config/`, `apps/common/`, `pyproject.toml`·`uv.lock`·`conftest.py`, 다른 앱(`lounge`·`quizzes`·`labs`·`accounts`는 읽기만), `docs/`, `frontend/`, F-REC의 팔로우 신호(별도 PR).

## 3. 모델 (`03-database.md` 그대로)
- **세 모델(`Submission`·`SubmissionLike`·`Follow`) 모두 `apps.common.models.TimeStampedModel`을 상속한다.** `created_at`·`updated_at`은 여기서 오므로 직접 선언하지 않는다(아래 인덱스의 `created_at`도 이 필드).

| 모델 | 요점 |
|---|---|
| `Submission` | `user` FK, `title`(1~100자), `abstract`(1~2,000자), `type` FK → `ExperimentType`(`db_column="type_key"`), `config` JSON, `status`(`draft`/`reviewing`/`accepted`/`rejected`, 기본 `reviewing`), `review_note`(기본 `''`), `post` FK NULL → `lounge.Post`(§5), `like_count`(기본 0). 인덱스 `(status, -created_at)`, `(user, -created_at)` |
| `SubmissionLike` | `submission` FK, `user` FK. `UniqueConstraint(submission, user)` |
| `Follow` | `follower` FK, `following` FK(둘 다 User). `UniqueConstraint(follower, following)`, `CheckConstraint(follower ≠ following)`, 인덱스 `(follower, -created_at)`, `(following, -created_at)` |
- `type` FK의 파이썬 속성은 `type_id`(의도), 응답 이름은 `type_key`.
- 사용자 삭제(소프트 삭제)는 행을 지우지 않는다. 탈퇴 판정은 `is_active=False` **또는** `deleted_at IS NOT NULL`을 함께 본다. 탈퇴 사용자의 제출물은 갤러리·프로필에서 숨긴다.

## 4. API (`/api/v1`, 끝 슬래시 없음)
| 메서드·경로 | 권한 | 규칙 |
|---|---|---|
| `GET /submissions` | 공개 | `accepted`만, 커서(기본 20·최대 100), `?sort=likes|latest`(기본 latest), `?type_key=`. 항목: id·title·abstract 앞 120자·type_key·작성자 닉네임·like_count·created_at·`liked_by_me`(로그인 시) |
| `POST /submissions` | 로그인 | `{title, abstract, type_key, config}` → `config`를 `ExperimentType.config_schema`(JSON Schema)로 검증, 실패 400(`details.config`에 경로별 메시지). 허용 타입은 시뮬레이터가 있는 4종(`cpu_scheduler`·`url_journey`·`db_index`·`hash_table`) — 그 외 400(**D 후보**). `config` JSON 직렬화 4,096바이트 이하. 201 + `reviewing`. 작성자당 분당 10회(`enforce_rate_limit("community_write", user.id, 10)`) 초과 429 |
| `GET /submissions/{id}` | 조건부 | `accepted`는 누구나, 그 외는 작성자·admin만(나머지 404). 전체 `abstract`·`config`·`review_note`(작성자·admin에게만)·`post_id` |
| `PATCH /submissions/{id}` | 작성자 | `reviewing`·`rejected`만 수정 가능(그 외 409 `INVALID_STATE`), 수정하면 `reviewing`으로, `review_note` 비움. 남의 것 404 |
| `DELETE /submissions/{id}` | 작성자 | `reviewing`·`rejected`만(그 외 409). 204 |
| `POST /submissions/{id}/like` | 로그인 | `accepted`만(그 외 404). 최초 201, 재요청 200(멱등). `like_count`는 `F()`로 원자 증가 |
| `DELETE /submissions/{id}/like` | 로그인 | 204(없어도 204), 있었으면 `like_count` 원자 감소(0 미만 금지) |
| `GET /me/submissions` | 로그인 | 내 제출물 전부(상태 무관), 커서, `review_note` 포함 |
| `GET /researchers/{nickname}` | 공개 | 닉네임은 대소문자 무시(`Lower`) 조회, 비활성·없음 404. `{nickname, joined_at, progress: {completed, total}, accepted_submissions: [최대 6], followers_count, following_count, is_following(로그인 시, 아니면 null), is_me}`. 작성 글은 프론트가 `/posts?author=`로 따로 부른다 |
| `POST /researchers/{nickname}/follow` | 로그인 | 자기 자신 400, 없는 대상 404, 최초 201·재요청 200 |
| `DELETE /researchers/{nickname}/follow` | 로그인 | 204(없어도 204) |
| `GET /me/following`, `GET /me/followers` | 로그인 | 커서, 항목 `{nickname, followed_at}`(비활성 사용자 제외) |
| `GET /admin/submissions` | admin | `?status=reviewing|accepted|rejected`(기본 reviewing), 커서, 오래된 순(reviewing) |
| `PATCH /admin/submissions/{id}` | admin | `{status: accepted|rejected, review_note}` — `reviewing`이 아니면 409 `INVALID_STATE`, `rejected`면 `review_note` 1자 이상 필수(400). `accepted`면 §5 |
- 권한: admin 판정은 `apps.common.permissions.IsAdminRole`(`user.role`만), 401/403/404 구분은 명세대로. 게스트 토큰 401.
- 허용 Method 제한(405), JSON만(415), 목록은 `DomainCursorPagination` + `pagination_domain_key`(`submissions`·`researchers`).
- drf-spectacular 연결(`--validate --fail-on-warn`).

## 5. 채택 시 라운지 토론 글 (라운지 모델 의존)
- `lounge.Post`가 `main`에 있으면: `post` FK(`on_delete=SET_NULL`)를 두고, `accepted` 처리와 **같은 트랜잭션**에서 라운지 쪽 서비스 함수로 토론 글을 1개 만든다(카테고리 학회, 제목 "[학회] {title}", 본문 = 초록 + 학회장 링크, 작성자 = 제출자). 서비스 함수 이름·인자는 A의 라운지 코드에서 확인하고, 없으면 만들지 말고 멈춰서 보고한다(`lounge`는 A 소유 — 직접 모델을 만들어 쓰지 않음).
- `lounge.Post`가 없으면: `post` 필드를 만들지 않고, 채택만 처리한다. 변경 요청: "라운지 머지 후 `post` FK 추가 마이그레이션 + 토론 글 생성 연결(후속 PR)".

## 6. 테스트 (pytest-django) — 엔드포인트마다 정상 + 400/401/403/404/409/429
1. 제출: 스키마 통과 201, 스키마 위반 400(`details.config`), 허용 외 타입 400, 4,097바이트 400, 비로그인 401, 11번째 429.
2. 조회 권한: 미채택은 작성자·admin만, 타인 404, `review_note`는 작성자·admin에게만.
3. 수정·삭제 상태 규칙(accepted 409), 수정 시 reviewing 전환.
4. 좋아요: 201→200 멱등, 취소 204 두 번, `like_count` 정확(동시 요청 2개에도 — `transaction`/`F()`), 미채택 404.
5. 갤러리: accepted만, 정렬 2종, `type_key` 필터, 커서, `liked_by_me`, 비활성 사용자 숨김.
6. 프로필: 대소문자 무시, 비활성 404, `is_following`·`is_me`, 진행 요약.
7. 팔로우: 자기 400, 201→200, 언팔로우 204, 목록 커서·비활성 제외, DB 제약(자기 팔로우 `IntegrityError`).
8. 검수: admin 아님 403, reviewing 아님 409, 반려 사유 없음 400, 채택 시(라운지 있으면) 토론 글 1개·`post` 연결·트랜잭션 롤백 확인.

## 7. 검증 · 커밋 · 완료 보고
```bash
cd backend
uv run ruff check . && uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py spectacular --file /dev/null --validate --fail-on-warn
uv run pytest apps/conference && uv run pytest
```
- JSON Schema 검증은 `jsonschema`(A 선행 PR에서 직접 의존성으로 추가됨)를 쓴다. `pyproject.toml`·`uv.lock`은 고치지 않는다. `import jsonschema`가 실패하면 멈추고 보고한다.
- Postgres·Redis가 필요하면 `docker compose up -d db redis`. `docker compose down` 금지, 메인 DB 초기화·삭제 금지. 실패한 검사는 그대로 보고한다.
- 커밋(의미 단위, 각 커밋 테스트 통과): 모델 → 🔒 마이그레이션 → 제출·조회·수정·삭제 → 좋아요 → 프로필·팔로우 → 관리자 검수. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(허용 타입 4종, 제목·초록 길이, 반려 사유 필수, 갤러리 초록 120자, 프로필 응답 형식), 변경 요청((A) 🔒 마이그레이션 승인, 라운지 서비스 함수·`post` FK 후속), 남은 일(F-REC 팔로우 신호 연결, `community.json` 샘플 fixture — 라운지 머지 후. 만들 때 F-DATA §7 규칙대로 모든 항목에 `created_at`·`updated_at` 고정값을 넣는다).
