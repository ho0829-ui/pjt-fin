# 이미지·영상 생성 프롬프트 기록

생성할 때마다 아래 형식으로 추가한다. 재생성·수정 시 같은 결과를 내기 위해서다.

| 날짜 | 도구 | 용도 | 참조 이미지 | 프롬프트 | 결과 파일(경량 프리뷰 / 원본 경로) | 채택 |
|---|---|---|---|---|---|---|
| 2026-12-10 | Nano Banana (Antigravity 내장) | 캠퍼스 조감도 + 시설 색 기준 시안 (16:9, 글자 없음) | — | 아래 `캠퍼스 조감도 v1` 참조 | `docs/design/references/campus-aerial-palette-v1.webp` (196KB 프리뷰, 원본 별도 보관) | 후보 (B 확인 대기) |
| 2026-12-10 | Nano Banana (Antigravity 내장) | 운영 시설 6종 건축·색상 스터디 (2×3, 16:9, 글자 없음) | — | 아래 `시설 6종 컬러 스터디 v1` 참조 | `docs/design/references/facility-buildings-study-v1.webp` (74KB 프리뷰, 원본 별도 보관) | 참고용 |

## 스타일 기준
- 기준 이미지 후보: `docs/design/references/campus-aerial-palette-v1.webp` (최기영(B) 검토 후 확정 시 원본 S3 경로 기입)
- 공통 키워드: `photorealistic architectural visualization, natural daylight, soft shadows, no text`

### 캠퍼스 조감도 v1 (2026-12-10)
```text
Photorealistic architectural visualization render, high-angle bird's-eye view of a modern computer science research campus, bright late-afternoon daylight with soft shadows, clean dark asphalt grid roads, manicured lawns and trees, no text, no labels, no logos, 16:9:
- Upper-left OS lab (industrial steel & exposed machinery, #F28C38 orange fascia trim)
- Upper-right Network lab (rooftop antenna arrays & satellite dishes, #3B8BEB blue trim)
- Lower-left Database lab (modern glass archive building with towers, #2FB57A emerald trim)
- Lower-right Data Structures lab (modular locker-like facade, #9B6BE8 violet trim)
- Center-south Grand Hall (curved domed auditorium, #FFC24B gold dome ribs)
- Center-north Control Center (dark-glass server building with cooling units, #22C7D6 cyan trim)
- Four facility pavilions: terraced sandstone Library (#D8BC8E), bright silver-white glass My Lab (#DDE6F0), terracotta-coral Lounge cafe with timber deck (#F07167), rose-magenta finned Conference Hall (#DF67AD)
- East edge active construction site with tower crane & scaffolding (#A69E92)
- Northeast corner landscaped future expansion lot with cool blue-slate curbing (#788DA4)
```

### 시설 6종 컬러 스터디 v1 (2026-12-10)
```text
Clean 2x3 photographic architectural color-study grid on dark charcoal (#0C1016) background, thin borders, zero text or labels, blue-hour architectural photography, 16:9:
Top row: Server Control Room (#22C7D6 cyan trim & monitor wall), Grand Domed Auditorium (#FFC24B gold ribs), Personal Research Lab (#DDE6F0 ice-silver glass & aluminum).
Bottom row: Knowledge Library (#D8BC8E warm sandstone & visible bookshelves), Researcher Lounge (#F07167 terracotta-coral canopy & timber deck), Conference Showcase Hall (#DF67AD rose-magenta vertical facade fins).
```
