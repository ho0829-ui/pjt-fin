# content — 실험 콘텐츠 규칙 (v2)

먼저 읽기: 루트 [`AGENTS.md`](../AGENTS.md), [`CLAUDE.md`](../CLAUDE.md), [`docs/spec/01-scope.md`](../docs/spec/01-scope.md), [`docs/spec/06-ai.md`](../docs/spec/06-ai.md), [`docs/spec/11-experiment-types.md`](../docs/spec/11-experiment-types.md)
검수 담당: os·network = 최재호, db·ds = 최기영 ([`docs/ownership.md`](../docs/ownership.md))

- 실험 1개 = 파일 1개: `content/<building_slug>/<experiment_slug>.md`
- 형식은 `content/_template.md`를 그대로 따른다 (`_template.md`에서 `(선택)`이 아닌 머리말 필드는 빠뜨리지 않는다)
- 개념은 `content/<building_slug>/_concepts.yaml`에 정의한다 (`slug`, `name`, `prerequisites`). 실험의 `concepts`는 여기 있는 slug만 쓴다
- 본문은 `##` 소제목 단위로 작성 (RAG 청크 단위)
- 문제(퀴즈) 2~3개. 실험을 해 본 뒤 ③ 문제 단계에서 푼다. 각 퀴즈에:
  - `id` (실험 안에서 고유, 한 번 정하면 바꾸지 않는다 — 풀이 기록이 이 키로 연결된다)
  - 힌트 3단계 (되묻기 → 개념 힌트 → 정답 설명)
  - `answer` 형식: `predict`·`choice` = 선택지 문자열 그대로, `ox` = `true`/`false`
  - 틀리면 드러나는 오개념이 있으면 `misconception`으로 `misconceptions[].id`를 연결
  - 대표 시뮬레이터의 `predict` 퀴즈는 `verify` 블록을 넣는다 → CI가 순수 TS 시뮬레이터 엔진으로 정답 확인
  - `golden_bell_ok`: 실험 화면 없이 10초 안에 풀 수 있는 문제만 `true`
- `misconceptions[].config`는 오개념이 실제로 드러나는지 **계산해서 확인**한 설정만 넣는다
- 출처: 직접 작성 또는 위키백과(문서명·URL·라이선스 표기). 블로그·교재 문장 복사 금지
- AI가 만든 초안은 `status: draft`. 사람이 검수한 뒤 `published`로 바꾼다
- `config`는 해당 `type`의 설정 형식(`docs/spec/11-experiment-types.md` · `docs/openapi/schemas/experiment-types/*.json`)을 따른다

## DB 동기화 (v2: `assistant` 앱 관리 명령 + Celery, F-TA · D53)
- 수동 실행: `backend/`에서 `assistant` 앱 관리 명령(`python manage.py sync_content --dry-run` 검증 후 `--dry-run` 없이 반영, `--only <건물>`·`--force`·`--json` 지원)으로 동기화한다.
- 운영·관리자 트리거: CI 또는 `POST /api/v1/admin/content/sync`가 Celery 작업(`assistant.sync_and_embed_content`)을 실행한다.
- 동기화 규칙(D40·D53 유지): 건물은 `content/_buildings.yaml`, 실험 타입은 `docs/openapi/schemas/experiment-types/*.json`이 원천이다. 오류가 하나라도 있으면 DB를 바꾸지 않고 전부 출력한다. 자연 키(`slug`, `experiment_types.key`, 퀴즈 `(experiment_id, key)`)로 단일 트랜잭션에서 갱신해 id와 풀이 기록을 유지하며(`source=content` 퀴즈만 생성·삭제, `ai_generated`는 건드리지 않음), 바뀐 파일(`content_hash`)만 다시 쓴다. 개념은 `origin=content`만 생성·삭제한다(`collected` 개념은 건드리지 않으며 같은 slug면 `content`가 우선). 파일이 사라진 실험은 `draft`로 내려가고, 풀이 기록이 있는 퀴즈는 지울 수 없다(동기화 실패). 시설 실험도 같은 규칙이다(예: `content/control-room/<slug>.md`).

## RAG 임베딩 (v2: `assistant` 앱 관리 명령 + Celery → `ai-proxy/`, F-TA · D53·D57)
- 동기화가 커밋되면 `assistant` 앱 관리 명령(`python manage.py embed_content`) 또는 Celery 작업이 published 실험 본문을 `##` 절 단위 청크(1,200자 초과 시 문단 단위 분할)로 나눠 내부 전용 `ai-proxy/`(`AI_PROXY_URL`, `INTERNAL_API_TOKEN` 필요 — 로컬은 `ai-proxy/`를 목업 모드로 띄운다) `/internal/embed`로 임베딩해 `rag_chunks`를 맞춘다(D41·D47).
- 같은 `(content_hash, embed_model)` 행은 유지하고 바뀐 청크만 임베딩하며, `draft` 실험의 청크는 지운다(`--dry-run`, `--only <건물>`, `--all` 지원). `collected` 개념 summary 청크(`experiment_id NULL`)도 함께 조정하되 도서관 하이브리드 검색에서만 사용하고 조교 RAG는 published 실험 청크만 쓴다(D57). 출처(`sources`)는 `experiments.sources`에 저장되어 조교 답의 출처 표기에 쓰인다.
