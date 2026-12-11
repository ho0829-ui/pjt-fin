# content — 실험 콘텐츠 규칙

먼저 읽기: 루트 `CLAUDE.md`, `docs/spec/01-scope.md`, `docs/spec/06-ai.md#1`, `docs/spec/11-experiment-types.md`
검수 담당: os·network = 최재호, db·ds = 최기영 (`docs/ownership.md`)

- 실험 1개 = 파일 1개: `content/<building_slug>/<experiment_slug>.md`
- 형식은 `content/_template.md`를 그대로 따른다 (`_template.md`에서 `(선택)`이 아닌 머리말 필드는 빠뜨리지 않는다)
- 개념은 `content/<building_slug>/_concepts.yaml`에 정의한다 (slug, name, prerequisites). 실험의 `concepts`는 여기 있는 slug만 쓴다
- 본문은 `##` 소제목 단위로 작성 (RAG 청크 단위)
- 예측 퀴즈 2~3개. 각 퀴즈에:
  - `id` (실험 안에서 고유, 한 번 정하면 바꾸지 않는다 — 풀이 기록이 이 키로 연결된다)
  - 힌트 3단계 (되묻기 → 개념 힌트 → 정답 설명)
  - `answer` 형식: predict·choice = 선택지 문자열 그대로, ox = true/false
  - 틀리면 드러나는 오개념이 있으면 `misconception`으로 `misconceptions[].id`를 연결
  - 대표 시뮬레이터의 `predict` 퀴즈는 `verify` 블록을 넣는다 → CI가 엔진으로 정답 확인
  - `golden_bell_ok`: 실험 화면 없이 10초 안에 풀 수 있는 문제만 true
- `misconceptions[].config`는 오개념이 실제로 드러나는지 **계산해서 확인**한 설정만 넣는다
- 출처: 직접 작성 또는 위키백과(문서명·URL·라이선스 표기). 블로그·교재 문장 복사 금지
- AI가 만든 초안은 `status: draft`. 사람이 검수한 뒤 `published`로 바꾼다
- `config`는 해당 `type`의 설정 형식(`docs/spec/11-experiment-types.md`)을 따른다

## DB 동기화 (Worker, F-TA-1)
`cd services/worker && uv run python -m app.content sync --dry-run`으로 먼저 검증하고, 문제가 없으면 `--dry-run` 없이 반영한다 (`--only <건물>`, `--force`, `--json`). 건물은 `content/_buildings.yaml`, 실험 타입은 `docs/openapi/schemas/experiment-types/*.json`이 원천이다. 오류는 `파일: 필드: 내용` 형식으로 전부 모아 보여 주고, 오류가 하나라도 있으면 DB를 바꾸지 않는다(종료 코드 1). 행은 slug·퀴즈 `id`로 찾아 갱신하므로 id와 풀이 기록이 유지되고, 바뀐 파일(`content_hash`)만 다시 쓴다. 파일을 지운 실험은 `draft`로 내려가고, 풀이 기록이 있는 퀴즈는 지울 수 없다(동기화 실패). 시설 실험도 같은 규칙이다 (예: `content/control-room/<slug>.md`).

## RAG 임베딩 (Worker, F-TA-2)
동기화가 끝나면 `cd services/worker && uv run python -m app.content embed`로 published 실험의 본문을 `##` 절 단위 청크로 나눠 AI 서비스(`AI_SERVICE_URL`, `INTERNAL_API_TOKEN` 필요 — 로컬은 AI 서비스를 목업 모드로 띄운다)로 임베딩해 `rag_chunks`를 맞춘다. 운영에서는 Worker(`python -m app`)가 동기화 뒤에 자동으로 한다. 바뀐 청크만 다시 임베딩하고, draft 실험의 청크는 지우며, `--dry-run`으로 계획만 보고 `--only <건물>`·`--all`(전부 다시)을 쓸 수 있다. 검색에 잘 걸리게 절 하나에 주제 하나를 쓰고, 절이 1,200자를 넘으면 문단 단위로 나뉜다. 출처(`sources`)는 실험 행에 저장되어 조교 답의 출처 표기에 쓰인다.
