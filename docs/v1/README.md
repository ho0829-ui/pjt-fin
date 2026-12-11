# v1 아카이브 안내 (FastAPI 4서비스 + React 19)

이 디렉토리는 SSAFY 13회차 관통 프로젝트 v2 전환(Django REST Framework + Vue 3 SPA, 결정 D46) 이전의 **v1 문서 보관본**이다.

- `spec/`: v2 전환 직전 `docs/spec/` 전체 복사본(수정 없이 보관)
- [`ownership.md`](ownership.md): v1 경로별 담당표(원본 `docs/ownership.md` 복사본)
- `first-session-prompts.md`: v1 전용 첫 세션 프롬프트(원본 `docs/first-session-prompts.md`에서 이동)
- v1 OpenAPI 계약(`docs/openapi/`)은 v2 이식 참고용으로 기존 경로에 그대로 둔다.

## 코드 보관 위치 (GitHub `ho0829-ui/pjt-fin`)

| 구분 | 이름 | 설명 |
|---|---|---|
| 태그 | `v1-fastapi` (`main` `fc3e246`) | v1 마지막 `main` 스냅샷 |
| 아카이브 브랜치 | `archive/v1-F-LIB-CTRL-backend` | 도서관·관제실 FastAPI 백엔드 |
| 아카이브 브랜치 | `archive/v1-F-GB-backend` | 골든벨 FastAPI·Realtime·Worker 백엔드 |
| 아카이브 브랜치 | `archive/v1-F-ADV-backend` | 지도교수 FastAPI·Worker 백엔드 |
| 아카이브 브랜치 | `archive/v1-F-INFRA-terraform` | v1 4서비스 기준 Terraform AWS 뼈대 |

## 참고 원칙

- v1의 프레임워크 무관 설계 결정(D01~D45)과 도메인 로직(골든벨 Lua CAS·Redis TIME·채점, 지도교수 SM-2·멱등 키, 조교 RRF 하이브리드 검색·예산·의미 캐시 등)은 v2 명세([docs/spec/00-overview.md](../spec/00-overview.md))로 이어받았다.
- 새 v2 코드에서 v1 디렉토리(`services/`, `apps/web/`, `packages/common/`)를 import하지 않는다.
