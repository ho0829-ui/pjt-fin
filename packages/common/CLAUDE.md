# packages/common — 공용 Python 패키지 🔒

소유: A 최재호 (F-BASE). 다른 세션은 수정하지 않고 변경 요청만 남긴다.
먼저 읽기: 루트 `CLAUDE.md`, `docs/spec/03-database.md`, `docs/spec/04-api.md#0`, `docs/spec/09-conventions.md`

## 들어 있는 것
| 모듈 | 내용 |
|---|---|
| `config` | pydantic-settings. 환경 변수 이름은 `.env.example`과 1:1. 기본값에 비밀값 금지 |
| `db` | async 엔진·세션 (`DATABASE_URL`, worktree마다 다른 DB) |
| `models` | `03-database.md`의 SQLAlchemy 모델. 명세에 없는 컬럼을 추가하지 않는다 |
| `migrations` | Alembic. 첫 마이그레이션에서 `vector`, `pg_trgm` 확장 생성 |
| `errors` | 공통 예외 → `{ "error": { code, message, details, trace_id } }`. 코드는 04-api.md 목록만 |
| `auth` | 인증 의존성: 로그인 필수 / 선택(비로그인 허용) / 이메일 인증 필수 / admin / 내부 토큰 |
| `time` | UTC 저장, `service_date()` = KST 날짜 (일일 한도·오늘의 복습) |
| `redis` | 클라이언트 + 키 헬퍼 (03-database.md Redis 키 표와 1:1) |

## 규칙
- 마이그레이션은 A만 생성한다. head가 갈라지면 머지 전에 A가 정리한다
- `rag_chunks`, `ta_semcache`는 초기 마이그레이션과 분리한다 (임베딩 차원 1536)
- 모델 변경은 `03-database.md` 변경과 같은 PR에서 한다
- 호환이 깨지는 변경(필드 삭제·이름 변경)은 그 필드를 쓰는 서비스 수정과 같은 PR에서 한다
