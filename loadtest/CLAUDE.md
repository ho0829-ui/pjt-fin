# loadtest — 부하 테스트

소유: A 최재호 (F-PERF 백엔드).
먼저 읽기: 루트 `CLAUDE.md`, `docs/spec/08-performance.md`

- 시나리오: `browse.js`, `quiz.js`, `golden_bell.js`, `ta.js` (08-performance.md)
- 인증: `/auth/test-token` (`ENV=test` 전용). 발표·운영 환경에서의 인증 방식은 미정 — `docs/handoff-checklist.md` §7 보류 항목
- 실행 전 대상 환경·규모를 작업 일지에 적는다. 운영 환경 대상 부하는 사람의 명시적 승인 후에만 실행한다
- 결과: 개선 전/후 수치와 Grafana 스크린샷을 `docs/perf/`에 저장 (발표 자료)
- WebSocket 1만 연결은 노트북 한 대로 만들기 어렵다 → 부하 생성기를 큰 EC2 인스턴스 한 대 또는 여러 대로 나눈다
- AI 시나리오(`ta.js`)는 소량만. 목업 모드(`LLM_MODE=mock`)에서는 비용 없이 가드(요청 수 제한·예산) 로직만 측정한다
