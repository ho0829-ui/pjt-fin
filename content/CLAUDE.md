# content — 실험 콘텐츠 규칙

먼저 읽기: 루트 `CLAUDE.md`, `docs/spec/01-scope.md`, `docs/spec/06-ai.md#1`

- 실험 1개 = 파일 1개: `content/<building_slug>/<experiment_slug>.md`
- 형식은 `content/_template.md`를 그대로 따른다 (머리말 필드 누락 금지)
- 본문은 `##` 소제목 단위로 작성 (RAG 청크 단위)
- 예측 퀴즈 2~3개, 각 퀴즈에 힌트 3단계(되묻기 → 개념 힌트 → 정답 설명)
- 출처: 직접 작성 또는 위키백과(문서명·URL·라이선스 표기). 블로그·교재 문장 복사 금지
- AI가 만든 초안은 `status: draft`. 사람이 검수한 뒤 `published`로 바꾼다
- `config`는 해당 `type`의 설정 형식을 따른다 (대표 시뮬레이터의 기본 세팅)
