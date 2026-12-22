# Phase 3 스캔 + 자동 수정

TOBE 페이지 `$ARGUMENTS`를 스캔하고 FAIL 항목을 표준에 따라 자동 수정한다.

> 본 커맨드는 **파일 수정 + DB 변경 + SP ALTER**를 수행한다. 사용자 확인 없이 자동 진행하므로 신중히 사용한다.

---

## 인자

- `$ARGUMENTS` 형식: `<TOBE_ID>`
- 예시: `/scan-fix SIB004`

> `--since`/`--fail` 옵션은 사용하지 않는다 (FAIL 분석을 위해 전체 결과가 필요).

---

## 실행 절차

### 1단계 — 초기 스캔
`bash .claude/commands/migrate-asis/phase3/scan.sh $ARGUMENTS`

결과를 분석해 FAIL 항목 목록을 만든다.

### 2단계 — FAIL 분류

각 FAIL 항목을 다음으로 분류한다:

| 분류 | 처리 |
|---|---|
| **자동 수정 가능** | 표준 규칙(sp-content-rules.md / known-issues.md)에 따라 코드/SP 수정 |
| **수동 수정 필요** | 사용자에게 보고 — 비즈니스 로직, 외부 시스템 의존, 판단 필요 |

### 3단계 — 자동 수정 적용

**대상 파일 계층**:
- TSX (`*.tsx`) — 컴포넌트 props, searchParams, 핸들러
- TS 인터페이스 (`interfaces/*.ts`) — DTO 필드명·타입
- C# DTO (`Dtos/*.cs`) — 필드명·타입·JsonIgnore
- C# Repository (`Repositories/*.cs`) — SP 파라미터 매핑
- SP (MSSQL) — `mcp__mssql__execute_sql`로 `create or alter procedure` 실행 — **이번 마이그레이션이 신규 생성한 SP에 한함**
  - ⛔ **재사용 SP(다른 화면 Repository가 호출하거나 이 마이그레이션 이전부터 존재)는 ALTER 금지** — scan 출력의 `[재사용 SP]` 표시·`SP-REUSE-ALTER` 항목 참조. 재사용 SP FAIL은 "수동 수정 필요"로 보고만 한다 (GC-026, `sp-creation-rules.md §8`)
  - 헤더 주석(`/*---...---*/`) 보존 필수
  - 직접 SQL 전송 (EXEC 래핑 금지 — 헤더 주석 손실됨)

**자동 수정 패턴 예시** (sp-content-rules.md §X 참조):

| FAIL 패턴 | 자동 수정 |
|---|---|
| DTO `string? PageNo/PageSize` (§12) | `int? CurrentPage/PageSize`로 변경 |
| Repository `dto.CurrentDeptCd` 등 (§16/KI-029) | 프론트 전달 패턴 + DTO 필드 추가로 변경 |
| TSX `searchParams: { currentPage: 1, pageSize: 20 }` (§12) | 페이징 필드 제거 |
| Repository `?? 1`/`?? 20` 강제 (§12) | NULL 그대로 전달로 변경 |
| Repository `catch (SqlException)` 흡수 (§17) | catch 블록 제거 또는 throw 추가 |
| SP `@page_no` 비표준 명명 (§12) | `@current_page`로 ALTER |
| SP 페이징 + total_count 누락 (§15) | `count(*) over() as total_count` 컬럼 추가 |
| SP OFFSET-FETCH + ORDER BY 누락 (§18) | `order by` 절 추가 |
| 한글 변수명 (DTO/TS) | `column_map` DB 조회 후 영문 변환 |
| Repository `using Acme.App.Dac` 누락 | using 추가 |
| GridCtrl `dataSource` prop | `data` prop으로 변경 |

### 4단계 — 재검증

수정 후 `bash .claude/commands/migrate-asis/phase3/scan.sh $ARGUMENTS` 재실행.

- PASS 전체 → 작업 완료
- FAIL 잔존 → 잔존 항목 분석:
  - 자동 수정 누락 → 추가 수정 시도
  - 수동 수정 필요 → 사용자에게 명확히 보고

### 5단계 — 결과 보고

다음을 표로 정리한다:

```
| 항목 | 분류 | 처리 결과 |
|---|---|---|
| §12 DTO int? | 자동 수정 | ✅ PageNo→CurrentPage |
| §15 total_count | 자동 수정 (SP ALTER) | ✅ count(*) over() 추가 |
| 학년도-학기 분리 라벨 | 수동 수정 필요 | ⚠️ 라벨 통합 검토 요청 |
```

변경된 파일 목록과 함께 보고한다.

---

## 제약 사항

### 외부 저장소 파일 수정 (`LegacySolution2026/`)
본 저장소(`ACME.AI2026.sqlite-migration`)에서 외부 파일 수정은 가능하나, **소스제어는 사용자가 직접 처리**한다 (CLAUDE.md 규칙). 본 커맨드는 외부 파일을 수정하더라도 커밋·푸시하지 않는다.

### SP ALTER 시 주의
- **재사용 SP는 ALTER 대상이 아니다** (GC-026) — 신규 생성 SP만. `SP-REUSE-ALTER` FAIL(재사용 SP에 마이그레이션 흔적)은 자동 수정이 아니라 **소유자 원복 요청** 대상이다
- 헤더 주석(`/*---...---*/`)을 반드시 포함해 전송
- 수정이력에 본 작업 추가 (예: `-- 수정이력 : 페이징 표준화 (sp-content-rules.md §12)`) — 신규 SP 한정
- EXEC()로 감싸지 않음 — 동적 SQL은 OBJECT_DEFINITION 헤더 보존 실패

### 비표준 명명 변경 (예: `@page_no` → `@current_page`)
- SP 파라미터명 변경은 호출부(Repository) 동시 수정 필요
- 같은 단일 작업으로 묶어 적용 (SP만 변경 시 호출 실패)

### 자동 수정 불가 항목
다음은 사용자 판단이 필요하므로 자동 수정하지 않는다:
- 비즈니스 로직 변경 (검색 필수 조건, 권한 분기 등)
- UI 레이아웃 (컬럼 순서, 폼 구조)
- Playwright/외부 시스템 의존 항목
- 데이터 마이그레이션 (TBE/TAA 테이블 변경)

---

## 후속 작업

- 모든 PASS 시: `git status`로 변경 파일 확인 후 사용자에게 커밋 진행 여부 질문
- FAIL 잔존 시: 잔존 항목별 수정 가이드 제공
