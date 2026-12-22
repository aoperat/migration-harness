# Phase 2b Rules — 인덱스 (조건부 로딩 가이드)

> **목적**: 프론트엔드 생성 에이전트가 **SPEC 특성에 맞는 규칙 파일만** 선택적으로 읽도록 가이드.  
> 과거 단일 80KB 파일을 주제별 5개로 분할 (총합 동일, 로드량 50~70% 감축).

---

## 로딩 순서

1. **`quick-ref.md`** (먼저 필독) — 핵심 요약. 이걸로 충분하면 아래 rules를 읽지 않는다.
2. **`rules/core.md`** (항상 로드) — TOP 규칙 A/B/C/D, 파일 경로, Interface, PageHeader, 가시성, lint, 공통 컨트롤, 페이지 구조, lazy map.
3. **조건부 서브 파일** — 아래 매핑 표 참조.

---

## SPEC 특성 → 서브 파일 매핑

| SPEC에 다음 요소가 있으면 | 추가 로드 |
|---|---|
| 조회 조건 영역(search-box) / 입력폼(rowspan 유무 무관) / 학년도-학기 / 복합 입력 컨트롤 | `rules/forms.md` |
| GridCtrl 정렬 / Checkbox·Radiobox / DDLCommCdCtrl / 로그인 사용자 / TextCtrl type / DxDateCtrl | `rules/controls.md` |
| 조회 Validation / 저장 Validation / 그리드 저장 Validation | `rules/validation.md` |
| 툴바 버튼(INSERT/SAVE/DELETE/SEARCH/ETC/PRINT) / 그리드 추가·삭제·편집취소 / keepPaging / 상태관리 훅 / 아이콘·출력 버튼 | `rules/actions.md` |

> 애매하면 로드한다. 반대로 **SPEC에 전혀 해당 요소가 없으면 건너뛴다.**  
> 예: 조회만 있는 단순 페이지 → core + controls(getMsg·드롭다운 부분) + actions(SEARCH 버튼 부분) 로 충분.

---

## 파일별 크기 (참고)

| 파일 | 크기 | 역할 |
|---|---|---|
| `rules/core.md` | ~17KB | 항상 로드 |
| `rules/forms.md` | ~17KB | 조건부 |
| `rules/controls.md` | ~22KB | 조건부 |
| `rules/validation.md` | ~7KB | 조건부 |
| `rules/actions.md` | ~19KB | 조건부 |
| **합계** | ~82KB | 분할 전 단일 파일 80KB와 동등 |

---

## 원본 보존

분할 전 원본은 `rules.md.bak` 으로 보존되어 있다. 필요 시 `diff rules.md.bak <(cat rules/*.md)` 로 원문 대조 가능 (헤더 문구 차이는 의도된 것).

---

## 정본 우선순위

- **SP 명명·분리·`@rowstate`·본문 패턴** → `refs/sp-creation-rules.md`, `refs/sp-content-rules.md` (규범)
- **table vs form-table 판단 기준** (영역 성격 + ①rowspan≥2 ②컬럼≥6 ③colspan fill ④2계층th) → `rules/forms.md`
- **팝업 컴포넌트 매핑** → `refs/popup-registry.md` (SPEC에 팝업 있을 때만 로드)
