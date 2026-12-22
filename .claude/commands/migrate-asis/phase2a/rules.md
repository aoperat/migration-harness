# Phase 2a 백엔드 생성 규칙 — 인덱스

> **항상 로드**: `rules/core.md` (DTO 규칙 307줄)  
> **조건부 로드**: SPEC 특성에 따라 아래 표를 참고해 추가 로드한다.

## SPEC 특성 → 서브파일 매핑

| SPEC에 다음이 있으면 | 추가 로드 파일 | 설명 |
|---|---|---|
| 팝업 인벤토리에 "생성 필요" 항목 존재 | `rules/popup.md` | 팝업 선처리 절차 |
| Repository 작성 필요 (모든 화면) | `rules/sp-naming.md` | SP명 결정 + Repository/Service/Controller 구현 규칙 |

> **안전망**: 애매하면 모두 로드한다. `rules/core.md`는 항상 로드.

## 파일 목록

| 파일 | 줄 수 | 내용 |
|------|-------|------|
| `rules/popup.md` | 23줄 | 팝업 페이지 선처리 — 메인보다 먼저 팝업 백엔드/프론트 생성 |
| `rules/core.md` | 307줄 | DTO Suffix 규칙, JsonIgnore, nullable, Rowstate, BaseDto 자동매핑, 한글컬럼→영문 변환 |
| `rules/sp-naming.md` | 278줄 | Repository SP명 결정, IDapperRepository 메서드명, 빈문자열→NULL, 필수파라미터 검증, Service/Controller |

## 로드 순서 (Phase 2a Task 프롬프트 기준)

```
1. rules/core.md          — 항상 로드
2. rules/popup.md         — 팝업 생성 필요 시
3. rules/sp-naming.md     — Repository 구현 시 (모든 화면)
```

## 완료 체크

- [ ] DTO Suffix: SearchDto / Grid01Dto / ExcelGrid01Dto 외 없음
- [ ] 모든 DTO 프로퍼티: nullable(`?`) + `[JsonIgnore]` 적용
- [ ] Repository SP명: TOBE `차세대_` 접두사 사용 (ASIS SP명 직접 사용 금지)
- [ ] Repository 작성 전 DB에서 필수 파라미터 조회 완료
- [ ] 한글 컬럼명 → 영문 변환 완료 (SPEC `## 컬럼 변환 이력` 기록)
