# content — 실험 콘텐츠 규칙

먼저 읽기: 루트 `CLAUDE.md`, `docs/spec/01-scope.md`, `docs/spec/06-ai.md#1`, `docs/spec/11-experiment-types.md`
검수 담당: os·network = 최재호, db·ds = 최기영 (`docs/ownership.md`)

- 실험 1개 = 파일 1개: `content/<building_slug>/<experiment_slug>.md`
- 형식은 `content/_template.md`를 그대로 따른다 (머리말 필드 누락 금지)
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
