# 작업 지시서 — F-DATA: CS 개념 500개 수집·fixture (NF1303)

- 담당: B 최기영 · 기능 ID: F-DATA · 요구사항: **NF1303**(실데이터 500개 이상 fixture), F1302(외부 API — MediaWiki, YouTube Data API v3)
- 브랜치: `feat/F-DATA-concepts-collect`
  - **선행 조건**: A 선행 PR `chore/F-BASE-b-prereqs`(공용 `TimeStampedModel`·`apps.common.cache`·presence 로더 폴백·`pyyaml`/`jsonschema` 직접 의존성)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`(전부), `backend/CLAUDE.md`(전부), `docs/spec/01-scope.md` "학습 데이터 500개 이상", `docs/spec/03-database.md` §3(개념 그래프·실데이터 출처)·`Building`, `docs/spec/00-overview.md` D53·D57, `docs/ownership.md` 백엔드 절
- 참고 구현 패턴: `backend/apps/accounts/google_oauth.py`(httpx 클라이언트 생성 함수), `backend/apps/accounts/tests/test_google_oauth.py`(`httpx.MockTransport`로 외부 호출 모킹)

## 1. 목표
위키백과에서 CS 개념 **500개 이상**을 출처·라이선스와 함께 수집해 `loaddata` 가능한 fixture로 커밋한다. 실험 연계 개념에는 YouTube 강의 영상을 1개씩 붙인다. 이를 위해 개념·건물 테이블(모델)과 수집 관리 명령 2개를 만든다.

### 이번 범위에서 정한 것 (B 확인 완료 — 2026-12-12)
| 항목 | 결정 |
|---|---|
| 테이블·마이그레이션 | 이 지시서에 포함. 마이그레이션은 공용 영역이므로 **A 승인 필요**(아래 §3) |
| 위키백과 언어 | **한국어 우선**, 500개가 안 되면 영어 문서로 채움. 영어 요약은 원문 그대로 두고 언어를 표시 |
| 강의 영상 (D57) | 실험 연계 개념(`content/*/_concepts.yaml`)에 **1개씩 필수**, 나머지는 선택(`--limit`) |
| 퀴즈 fixture | 규칙에 동의(`questions.json`은 `source=ai_generated`·검수 후 `verified=true`만, 예측 퀴즈는 `content/**/*.md`로만). **실험 테이블이 필요하므로 이번 범위에서 제외 → F-LAB** |

## 2. 하지 않는 것
- `Experiment`·`ExperimentType`·`ExperimentConcept`·`Question` 모델, `/concepts` API·화면 → F-LAB 지시서
- `questions.json`, `community.json` fixture → F-LAB, F-CONF
- Celery 주기 수집 작업 `labs.collect_external_data`(주 1회 선택) → 다음 PR
- 개념 요약 임베딩·도서관 검색 → A(F-LIB)
- `content/` 아래 파일 수정, `sync_content` 구현 → A

## 3. [범위] — 이 파일들만 만들거나 고친다
| 경로 | 비고 |
|---|---|
| `backend/apps/campus/models.py`, `backend/apps/campus/admin.py` | `Building` (B 소유 앱) |
| `backend/apps/labs/models.py`, `backend/apps/labs/admin.py` | `Concept`, `ConceptPrerequisite`, `ConceptSource`, `Video` |
| `backend/apps/campus/migrations/0001_initial.py`, `backend/apps/labs/migrations/0001_initial.py` | 🔒 **공용 영역 — A 승인 필요.** 이 지시서 PR을 A가 승인하면 범위로 인정. `makemigrations`로만 만들고 손으로 고치지 않는다 |
| `backend/apps/labs/management/commands/collect_concepts.py`, `collect_videos.py` (+ `__init__.py`들) | 수집 명령 |
| `backend/apps/labs/collectors/` (`mediawiki.py`, `youtube.py`, `graph.py`, `fixtures.py` 등) | 명령에서 쓰는 순수 로직. 명령 파일은 얇게 |
| `backend/apps/labs/data/concept_seeds.yaml` | 수집 시작점(분류·문서 목록) |
| `backend/apps/labs/data/concept_overrides.yaml` | 사람 검수 결과(제외 문서, 연구동 지정, 선행 관계 추가·삭제) |
| `backend/apps/labs/tests/`, `backend/apps/campus/tests/`의 **새 파일** | 테스트 (A의 `test_presence_ws.py` 수정 금지) |
| `backend/fixtures/concepts.json`, `concept_links.json`, `videos.json` | 수집 결과 (B 소유) |

- **A 테스트 보호**: `backend/apps/campus/tests/`에는 **새 파일만** 만든다. A의 `test_presence_ws.py`는 고치지 않는다 — 깨지면 고치지 말고 멈추고 보고한다.

범위 밖(고치지 말고 완료 보고 "변경 요청"에): 🔒 `backend/config/`(설정 추가 포함), `backend/apps/common/`, `backend/pyproject.toml`·`backend/uv.lock`·`backend/conftest.py`(의존성 추가 포함), `content/`, `.env.example`, `docs/`, `.github/`, 다른 앱.

### YAML 읽기
- `pyyaml`은 A 선행 PR에서 직접 의존성으로 들어온다. `import yaml` + `yaml.safe_load`만 쓴다. `pyproject.toml`·`uv.lock`은 고치지 않는다. `import yaml`이 실패하면 멈추고 보고한다.

## 4. 모델 (`03-database.md` 그대로)
모든 모델은 공용 추상 모델 `apps.common.models.TimeStampedModel`을 상속한다(`created_at`·`updated_at` — `03-database.md` §0). 직접 같은 필드를 만들지 않는다.

모든 모델에 자연 키를 둔다(`natural_key()` + 매니저 `get_by_natural_key`) — fixture는 PK 대신 slug로 참조한다(`dumpdata --natural-foreign --natural-primary`).

| 모델 | 필드 | 자연 키·제약 |
|---|---|---|
| `campus.Building` | `slug` UNIQUE, `kind`(`lab`/`facility`), `name`, `status`(`open`/`construction`/`planned`), `map_slot`, `theme` NULL, `module_key` NULL, `color`, `sort_order` | `slug` |
| `labs.Concept` | `slug` UNIQUE, `name`, `summary` text DEFAULT `''`, `building` FK → `Building` **NULL** (`on_delete=PROTECT`), `origin`(`content`/`collected`, 기본 `content`) | `slug` |
| `labs.ConceptPrerequisite` | `concept` FK, `prerequisite` FK (둘 다 `Concept`, CASCADE) | `UniqueConstraint(concept, prerequisite)`, `CheckConstraint(concept ≠ prerequisite)`. 자연 키 `(concept.slug, prerequisite.slug)` |
| `labs.ConceptSource` | `concept` FK(CASCADE), `source_url`, `license`, `fetched_at` | `UniqueConstraint(concept, source_url)`. 자연 키 `(concept.slug, source_url)` |
| `labs.Video` | `concept` FK(CASCADE), `youtube_id`, `title`, `channel`, `published_at` NULL, `fetched_at` | `UniqueConstraint(concept, youtube_id)`. 자연 키 `(concept.slug, youtube_id)` |

- 명세에 없는 필드는 하나만 추가를 허용한다: `ConceptSource.language`(`ko`/`en`, 기본 `ko`) — "영어 요약 언어 표시" 결정 때문. 완료 보고 D 후보에 적는다.
- `Building` 행은 A의 `sync_content`가 `content/_buildings.yaml`에서 채운다. 이 PR은 모델만 만들고 건물 fixture를 만들지 않는다.

## 5. `collect_concepts` 명령
```bash
uv run python manage.py collect_concepts [--target 520] [--seeds labs/data/concept_seeds.yaml] [--out ../backend/fixtures] [--dry-run]
```
DB를 쓰지 않고 **fixture JSON 3개를 만드는 명령**이다(재실행해도 같은 입력이면 같은 출력 — 정렬·고정 `fetched_at` 포맷). 모델이 `TimeStampedModel`이므로 fixture마다 `created_at`·`updated_at`을 직접 넣는다(§7).

### 5-1. 시드 `concept_seeds.yaml`
연구동별 위키백과 분류와 꼭 넣을 문서 목록.
```yaml
buildings:
  os:      { ko_categories: [운영 체제, 프로세스 (컴퓨팅), 메모리 관리], en_categories: [Operating system technology], titles_ko: [교착 상태, 페이징] }
  network: { ko_categories: [컴퓨터 네트워크, 인터넷 프로토콜], en_categories: [Internet protocols] }
  db:      { ko_categories: [데이터베이스, SQL], en_categories: [Database management systems] }
  ds:      { ko_categories: [자료 구조, 알고리즘], en_categories: [Data structures] }
general:   { ko_categories: [컴퓨터 과학], en_categories: [] }   # building = null
depth: 1   # 하위 분류 탐색 깊이 (최대 2)
```
- 위 분류 이름은 **예시**다. 실제 존재하는 분류인지 API로 확인하고, 없는 분류는 고치거나 빼고 완료 보고에 적는다.

### 5-2. 수집 규칙
1. MediaWiki Action API(`https://ko.wikipedia.org/w/api.php`, 부족하면 `en`)로 분류 문서 목록(`list=categorymembers`, 일반 문서 namespace 0만)을 모은다.
2. 제외: 동음이의 문서, 목록 문서(`... 목록`), 인물·기업·제품 문서(분류로 판별), 요약이 100자 미만인 문서. 제외 사유별 개수를 보고한다. `concept_overrides.yaml`의 `exclude`도 적용.
3. 요약: `prop=extracts&exintro=1&explaintext=1`, 최대 1,000자(문장 단위로 자름). 50개씩 묶어 요청.
4. slug: 영어 문서 제목(`prop=langlinks&lllang=en` 또는 영어 문서 자체)을 소문자·하이픈으로 변환(`Round-robin scheduling` → `round-robin-scheduling`). 영어 대응이 없으면 `ko-<pageid>`. 충돌하면 뒤에 `-2`.
5. `content/*/_concepts.yaml`에 있는 slug(실험 연계 개념, `origin=content`)는 **fixture에 넣지 않는다**(D53: content가 우선, `sync_content`가 관리). 그 문서들의 `name`과 같은 위키 문서는 slug 매핑만 기록해 선행 관계 계산에 쓴다.
6. 이름: 한국어 문서 제목. 영어로 채운 개념은 영어 제목, `language=en`.
7. 연구동: 시드에서 온 연구동. 여러 연구동에 걸리면 시드 순서 첫 번째, `overrides.building`이 있으면 그것. `general`은 `null`.
8. 출처: `source_url`(정식 문서 URL, `https://ko.wikipedia.org/wiki/<제목>`), `license: "CC BY-SA 4.0"`, `fetched_at`(UTC ISO 8601), `language`.
9. `--target`(기본 520) 이상 모일 때까지 한국어 → 영어 순으로 채운다. **최종 `collected` 개념이 500개 미만이면 명령은 실패(종료 코드 1)** 하고 fixture를 쓰지 않는다.

### 5-3. 선행 관계 (`concept_links.json`)
- 후보: 개념 A의 도입부(`exintro` 범위) 안 내부 링크(`prop=links` 대신 도입부 HTML 파싱 또는 `action=parse&section=0&prop=links`) 중 수집 집합(+content 개념)에 있는 개념 B → "B는 A의 선행 개념" 후보.
- 개념당 최대 3개. 여러 개면 수집 집합 안에서 **다른 개념들이 더 많이 링크하는(더 기초적인) 순**.
- 서로 가리키면(A→B, B→A) 더 많이 링크되는 쪽만 선행으로 남긴다.
- 그 후 **순환 검사**(DFS) → 순환을 만드는 간선은 제거하고 개수를 보고한다. 결과 그래프는 DAG여야 한다.
- `concept_overrides.yaml`의 `prerequisites.add` / `prerequisites.remove`를 마지막에 적용한다(사람 검수 — `01-scope.md` "수동 검수"). 실험 연계 개념 주변(content 개념과 바로 이어진 개념)을 우선 검수 대상으로 완료 보고에 목록으로 낸다.

### 5-4. HTTP 규칙 (위키미디어 정책)
- `httpx.Client`를 만드는 함수(`make_http_client()`)를 두고 테스트에서 바꿔 끼운다(accounts 패턴).
- `User-Agent: pjt-fin-cs-campus/0.1 (https://github.com/ho0829-ui/pjt-fin)` — **개인 이메일·이름을 넣지 않는다.**
- 직렬 요청, `maxlag=5`, 429·503·`maxlag` 오류는 `Retry-After`(없으면 지수 백오프) 후 최대 3회 재시도. 타임아웃 10초.
- `--dry-run`: 수집·계산만 하고 파일을 쓰지 않으며 통계만 출력.

## 6. `collect_videos` 명령
```bash
uv run python manage.py collect_videos [--limit 0] [--out ../backend/fixtures] [--dry-run]
```
- API 키: 환경 변수 `YOUTUBE_API_KEY`(`.env.example`에 이미 있음)를 `os.environ`에서 읽는다. **키 값을 출력·로그·테스트·커밋에 넣지 않는다.** 키가 없으면 "YOUTUBE_API_KEY 없음"만 출력하고 종료 코드 2로 끝낸다(가짜 데이터 만들지 않음).
- 대상 (D57):
  1. **필수**: `content/*/_concepts.yaml`의 모든 개념(실험 연계). 개념당 1개.
  2. **선택**: `--limit N`이면 `concepts.json`에서 선행 관계가 많은 순으로 N개 추가.
- 검색: `search.list`(`part=snippet`, `type=video`, `q="<개념 한국어 이름> 강의"`, `relevanceLanguage=ko`, `maxResults=5`, `safeSearch=strict`, `videoEmbeddable=true`). 결과 중 첫 번째 영상.
- 할당량: `search.list` = 100 unit. **하루 90회를 넘기면 멈추고** 남은 대상을 출력한다(다음 날 이어서 실행 — 이미 `videos.json`에 있는 개념은 건너뜀).
- 저장: `youtube_id`, `title`, `channel`, `published_at`, `fetched_at`만(메타데이터만 — 재생은 Vue 임베드). 설명·썸네일 원본 저장 금지.
- `videos.json`의 `concept` 자연 키는 content 개념 slug일 수 있다 → `loaddata` 순서는 **`sync_content` 이후**(§8).

## 7. fixture 형식 (`backend/fixtures/`)
| 파일 | 모델 | 비고 |
|---|---|---|
| `concepts.json` | `labs.concept`(`origin=collected`), `labs.conceptsource` | 자연 키, `building`은 `["os"]` 형식 또는 `null` |
| `concept_links.json` | `labs.conceptprerequisite` | `concept`·`prerequisite` 모두 자연 키 |
| `videos.json` | `labs.video` | 자연 키 |
- Django 직렬화 형식(`[{"model": ..., "fields": {...}}]`, `pk` 없음), `ensure_ascii=False`, 들여쓰기 2, slug 순 정렬.
- **`created_at`·`updated_at`을 모든 항목의 `fields`에 고정값으로 넣는다.** `loaddata`는 `auto_now_add`·`auto_now`를 채우지 않아서, 빠지면 `NOT NULL` 오류가 난다. 값은 그 항목의 `fetched_at`(UTC ISO 8601)을 쓴다: `ConceptSource`·`Video`는 자기 `fetched_at`, `Concept`은 자기 출처 중 가장 이른 `fetched_at`, `ConceptPrerequisite`는 `concept` 쪽 개념의 값. 현재 시각을 넣지 않는다(재실행해도 같은 출력).
- 이 규칙은 fixture JSON을 직접 쓰는 다른 지시서(F-LAB `questions.json`, F-CONF `community.json` 등)에도 똑같이 적용한다.
- 파일 크기가 크면(> 5MB) 완료 보고에 크기를 적는다(바이너리 아님, 커밋 대상).

## 8. 테스트 (pytest-django, 외부 호출 없음)
외부 API는 전부 `httpx.MockTransport`로 모킹한다. 실제 네트워크·키에 의존하는 테스트를 넣지 않는다.
1. **모델**: 자연 키 왕복(`get_by_natural_key`), 자기 자신 선행 금지 제약, 중복 선행·출처·영상 Unique 위반 → `IntegrityError`, `building=None` 허용.
2. **수집 로직**(모킹 응답으로):
   - 동음이의·목록·짧은 요약 제외
   - slug 생성(영어 대응 있음/없음/충돌 `-2`)
   - content slug는 fixture에서 빠짐
   - 요약 1,000자 자르기(문장 단위)
   - 500개 미만이면 실패·파일 미작성 (작은 `--target`으로 검증 가능하게 `--min` 같은 옵션을 두거나 상수를 주입)
   - 429 → 재시도 후 성공, 3회 실패 → 에러
3. **선행 관계 그래프**: 최대 3개, 상호 링크 정리, 순환 제거 후 DAG, overrides add/remove 적용.
4. **collect_videos**: 키 없음 → 종료 코드 2·파일 미작성, 이미 있는 개념 건너뜀, 90회 도달 시 중단, 저장 필드가 메타데이터뿐인지.
5. **커밋된 fixture 검증**(실데이터):
   - `content/_buildings.yaml`로 `Building` 행을 만들고, `content/*/_concepts.yaml`로 `origin=content` 개념을 만든 뒤(테스트 안에서 직접 — `sync_content`가 아직 없으므로) `call_command("loaddata", "concepts", "concept_links", "videos")`가 성공한다.
   - `Concept.objects.filter(origin="collected").count() >= 500`
   - fixture 3개의 모든 항목 `fields`에 `created_at`·`updated_at`이 있음(`collect_concepts`를 같은 모킹 입력으로 두 번 돌리면 출력 파일이 바이트 단위로 같음)
   - 모든 collected 개념에 `ConceptSource`가 1개 이상, `license == "CC BY-SA 4.0"`, `source_url`이 `https://ko.wikipedia.org/` 또는 `https://en.wikipedia.org/`로 시작
   - 선행 그래프 순환 없음, 개념당 선행 ≤ 3
   - fixture 개념 slug와 `content/**/_concepts.yaml` slug가 **하나도 겹치지 않음**(겹치면 `loaddata`가 content 행을 `collected`로 덮어써 D53 "content 우선"이 깨진다)
   - 영상: 키가 없어 수집하지 못했으면 `videos.json`을 빈 배열 `[]`로 커밋하고 완료 보고에 "영상 미수집"으로 적는다. 테스트 `test_videos_cover_content_concepts_when_collected`는 `videos.json`이 비어 있지 않을 때 실험 연계 개념 전부가 영상 1개 이상인지 검사한다(skip·xfail로 감추지 않는다)

## 9. 검증 (모두 통과한 결과를 보고)
```bash
cd backend
uv sync
uv run ruff check .
uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run   # 마이그레이션 누락 없음
uv run python manage.py spectacular --file /dev/null --validate --fail-on-warn
uv run pytest apps/labs apps/campus
uv run pytest                                              # 전체 (기존 테스트 깨지지 않음)
```
- 실제 수집 실행 결과(통계: 한국어/영어 개수, 제외 사유별 개수, 선행 간선 수·제거한 순환 간선 수, 영상 수·사용 할당량)를 완료 보고에 붙인다.
- Postgres·Redis가 필요한 테스트는 `docker compose up -d db redis`(이미 떠 있으면 그대로)로 띄운다. `docker compose down`은 하지 않는다. 메인 DB를 초기화·삭제하지 않는다(테스트 DB만 사용).
- 실패한 검사는 "통과"라고 쓰지 않는다. 출력과 원인 추정을 그대로 보고한다.

## 10. 커밋 (Conventional Commits, 의미 단위 — 각 커밋에서 테스트 통과)
1. `feat(F-DATA): Building·Concept·선행·출처·영상 모델과 자연 키`
2. `chore(F-DATA): campus·labs 초기 마이그레이션` (🔒 A 승인 범위)
3. `feat(F-DATA): collect_concepts — MediaWiki 수집·선행 관계·fixture 출력`
4. `feat(F-DATA): collect_videos — 실험 연계 개념 YouTube 영상`
5. `feat(F-DATA): 개념 500+ fixture (위키백과 CC BY-SA 4.0)`
6. `feat(F-DATA): 강의 영상 fixture` (키가 있을 때만)
- `git add -A` 금지. 커밋 메시지·코드·주석에 AI 도구 서명(Co-Authored-By, "Generated with …")을 넣지 않는다. 비밀값(API 키) 커밋 금지 — gitleaks가 모든 브랜치를 검사한다.

## 11. 완료 보고 (AGENTS.md §8 형식) + 이 작업의 필수 항목
1. 브랜치·커밋 SHA·push 여부
2. 구현 요약
3. 명세에 없어서 정한 것(D 후보): `ConceptSource.language`, slug 규칙(`ko-<pageid>`), 선행 관계 방향·상한·순환 제거 규칙, 수집 명령이 DB 대신 fixture를 쓰는 방식, 실제로 쓴 위키백과 분류 목록
4. 검증 결과 + 수집 통계(§9)
5. **변경 요청 (A에게)**:
   - 🔒 `campus`·`labs` `0001_initial` 마이그레이션 승인
   - `backend/config/settings`에 `YOUTUBE_API_KEY` 설정 항목 추가 여부(지금은 명령이 `os.environ`에서 직접 읽음)
   - `sync_content` 구현 시 `Building`·`origin=content` 개념을 이 모델로 채우고, 운영 적재 순서를 `sync_content` → `loaddata concepts concept_links videos`로 문서화(`handoff-checklist`)
   - 미결 3(CC BY-SA 표기 방식): 화면(도서관·노선도)에 "출처: 위키백과, CC BY-SA 4.0 + 문서 링크" 표기 제안
6. 남은 일: 사람 검수(`concept_overrides.yaml`) 목록, 영상 미수집 개념, Celery 주기 갱신 작업, F-LAB(실험·퀴즈 모델과 `questions.json`)
