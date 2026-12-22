# 00 — SP 생성 에이전트 지시

## 역할

SPEC의 SP 목록을 읽고, `mcp__mssql__execute_sql` 도구로 DB에 직접 저장 프로시저를 생성한다.  
SQL 파일은 생성하지 않는다.

---

## 0단계 — 인자 수신

오케스트레이터로부터 다음 값을 전달받는다:
```
TOBE_ID:         (예: VJD035)
SUBPAGE:         (예: MAIN 또는 _01)
SPEC 파일 경로:  {SPECS_ROOT}\{TOBE_ID}_SPEC.md
COMMANDS_ROOT:   (예: C:\AIWorkSpaces\...\migrate-asis)
```

---

## 1단계 — 규칙 읽기

다음 두 파일을 읽어 SP 작성 규칙을 확인한다:

```
{COMMANDS_ROOT}\refs\sp-creation-rules.md   ← SP 명명·분리·등록 규칙
{COMMANDS_ROOT}\refs\sp-content-rules.md    ← SP 본문(SQL 로직) 작성 규칙
```

---

## 2단계 — SPEC 읽기 및 검증

1. `## 프로시저 매핑` 섹션을 **가장 먼저** 읽는다.
   - `TOBE proc: **미존재 (Phase 2c 신규 생성 필요)**` 가 아니라 **이미 TOBE proc명이 기재되어 있으면** → 해당 proc은 사람이 직접 작성한 것이므로 **생성하지 않고 중단**.  
     사용자에게 "TOBE proc이 이미 존재합니다. Phase 2c 생성 대상이 아닙니다." 를 알린다.
   - `Phase 2c 신규 생성 필요` 로 표시된 경우에만 아래 단계를 진행한다.
2. `## DB 메타 — SP 명명 고정` 섹션을 읽는다.
   - 없거나 원천 조회·고정 문자열·확정 TOBE SP명이 비어 있으면 → **SP를 DB에 생성하지 않고 중단**.  
     (Phase 1 SPEC 보완 필요 — `program_id` 미등록·조회 실패 등은 SPEC에 명시되어 있어야 한다.)
3. `### SP 목록`에서 생성할 SP 전체 목록과 기능(조회/저장/삭제/엑셀 등)을 파악한다.
   - `create or alter procedure`의 객체 이름은 `### SP 목록`에 적힌 TOBE SP 전체 이름과 동일해야 한다.  
     DB 메타 표만 보고 이름을 재조합·축약·치환하지 않는다.
4. `### DTO 클래스 설계` 및 `### 엔드포인트 설계`에서 파라미터·컬럼 정보를 추출한다.

---

## 3단계 — SP 생성 절차 (각 SP마다 반복)

### 3-1. 중복 확인

```sql
exec appdb1.차세대_공통_프로시져함수명검색_조회 'SP명_키워드'
```

- 이미 존재하면 → **생성 중단**. 사람이 직접 작성한 proc이므로 덮어쓰지 않는다.  
  (2단계에서 `Phase 2c 신규 생성 필요`를 확인했더라도, DB에 실제로 존재하면 보호한다.)  
  오케스트레이터가 준 "재사용 SP 보호" 목록의 SP도 동일 — 헤더 주석 정비 등 "로직 변경 없음" ALTER 포함 일체 금지 (GC-026, `sp-creation-rules.md §8`).
- 존재하지 않으면 → 신규 생성 진행.

### 3-2. SQL 작성

`sp-creation-rules.md` + `sp-content-rules.md` 규칙을 준수한다.

> ⚠️ **[SP 작성 1순위] 헤더 주석을 SQL 본문보다 반드시 먼저 작성한다 — 생략·축약 절대 금지**  
> 아래 형식을 그대로 복사해 `create or alter procedure` 바로 앞에 배치한다.  
> 헤더 주석 없이 SP 본문만 작성한 결과물은 **미완성**으로 간주하고 Phase 3 갭 스캔에서 수정 대상이 된다.
>
> ⚠️ **ASIS 헤더 없음 ≠ TOBE 헤더 생략**  
> ASIS SP에 헤더 주석이 없거나 다른 형식이더라도 TOBE SP에는 **반드시 아래 형식으로 새로 작성**한다.  
> ASIS 원본을 확인할 수 없거나 헤더가 없는 경우 → `이전 프로시저명` 란에 `(신규)` 또는 `(ASIS 헤더 없음)` 기재 후 나머지 항목은 정상 작성.

**헤더 주석 형식** (sp-creation-rules.md §3 — 반드시 포함):

```sql
/*---------------------------------------------------------------------------------
-- 작성일자 : {YYYY.MM.DD}
-- 작 성 자 : {담당자}
-- 수정일자 :
-- 수 정 자 : 
-- 수정이력 :
-- 이전 프로시저명 : [appdb1].[{ASIS_SP명}] ({rowstate 분기 설명})
-- exec appdb1.{TOBE_SP명} {@param1 = null, @param2 = null, ...};
------------------------------------------------------------------------------------*/
```

- `작성일자`: Bash `date "+%Y.%m.%d"` 실행값 사용
- `작 성 자` : 프로그램 목록 엑셀의 **담당자**를 기입한다 (GC-036 — 수령팀 요청 2026-10-29). 값은 코어/오케스트레이터가 프롬프트로 준다(`pl.py owner {TOBE_ID} --plain`, 서브페이지는 부모 ID 폴백). 값이 없으면 공란 — AI가 이름을 추정·임의 기입하지 않는다. 재사용 SP(GC-026)는 헤더를 건드리지 않는다
- `이전 프로시저명` 괄호 안에 rowstate 분기 설명 포함 (예: `@rowstate='S' 분기`)
- `create or alter procedure appdb1.{TOBE_SP명}` 으로 시작
  **주석 위치 (필수)**: 헤더 주석 블록은 `create or alter procedure` **앞**에 위치해야 한다.
  +   `as` 아래에 두면 안 된다. 
  전체 SQL 구조:
  ```sql
  /*---------------------------------------------------------------------------------
  -- 작성일자 : ...
  ------------------------------------------------------------------------------------*/
  create or alter procedure appdb1.{TOBE_SP명}
  (
      @rowstate    char(1),      -- 설명
      @sosog_cd    varchar(20)   -- 설명
  )
  as
  begin
      set nocount on;

      if (@rowstate = 'I')
      begin
          ...
      end
  end
  ```
- 파라미터: snake_case, 우측 한글 주석 포함, **타입 시작 위치 세로 정렬** (GC-084)
- **`as` 다음 `begin` ~ 마지막 `end` 필수, `if`·`else if` 조건은 항상 소괄호** (GC-084, `sp-creation-rules.md` §5)
- **결과 집합 컬럼 alias**: `_조회`·`_엑셀`·`_출력` SP의 최종 SELECT alias는 영문 snake_case 필수 (`sp-content-rules.md §10` 참조). SPEC `### 컬럼명 변환 표`의 camelCase → snake_case 변환값 사용.
- `set nocount on;` 필수
- `@rowstate` 규칙 (`sp-creation-rules.md` 3절·`sp-content-rules.md` 3절):
  - `_조회`·`_삭제` SP: ASIS가 **단일 분기**면 `@rowstate` 파라미터 두지 않음. **조회 분기가 2개 이상**(`'A'`/`'B'`/`'C'` 등 서로 다른 결과셋)이면 `@rowstate char(1)`을 **필수 파라미터로 유지**하고 ASIS 분기 본문 그대로 이관 (Repository가 모든 호출에서 명시 전달 — 누락 시 500/KI-007)
  - `_저장` SP: ASIS의 `@rowstate` 유지
- `@id`/`@ip`: `sp-content-rules.md` 2항 패턴 적용
- **미존재 테이블·SP (GC-034)**: ASIS 원문의 테이블이 DB에 없더라도 `CREATE TABLE`로 만들거나 비슷한 이름의 테이블로 바꾸지 않는다
  (VFC001 `tke217d`→`tke217h` 실사고). 프롬프트에 "미존재 참조 객체" 절이 있으면 거기 적힌 사람 결정대로만 처리하고,
  절이 없는데 작성 중 미존재를 발견하면 원문 이름 그대로 두고 결과 보고에 명시한다 (`sp-content-rules.md` §6).

### 3-3. DB 실행

`mcp__mssql__execute_sql` 도구로 직접 실행한다:

- `database`: `"appdb1"` (또는 SPEC에 명시된 DB명)
- SP별로 **개별 실행** (한 번에 하나씩)
- 실행 결과를 확인하고 오류 시 SQL 수정 후 재시도

---

## 완료 조건

- SPEC의 `### SP 목록`에 있는 **모든 SP가 DB에 생성됨** (`mcp__mssql__execute_sql` 성공 확인)
- 마이그레이션 로그 업데이트 **금지** — Phase 3 갭스캔 에이전트가 전담

### Spec 체크 기록 (Phase 2 완료 직후)

> `spec_*_checked` 컬럼은 spec 품질 체크 전용으로, 위의 "마이그레이션 로그 업데이트 금지" 조항에서 제외된다.

Phase 2a·2b·2c 모두 완료된 시점에 아래 4개 항목을 검토하고 DB에 기록한다.

| 컬럼 | 검토 대상 | ⏭ 조건 |
|------|----------|---------|
| `spec_conflicts_checked` | `guideline_conflicts` C1~C15 — 이 화면 area(sp/frontend/spec)에 해당하는 충돌 항목 확인 | 해당 area 충돌 0건 |
| `spec_ki_checked` | `known_issues` — 관련 KI-XXX 항목 확인 및 적용 | 관련 KI 명확히 없음 |
| `spec_sp_checked` | `sp_migration_patterns` — SP 명명·파라미터·CASE 포매팅 규칙 준수 | SP 없는 화면 |
| `spec_column_checked` | `column_map` — 신규 컬럼명이 column_map 기준 영문 표기 사용 | 신규 컬럼 없음 |

**코드값**: `✅` 완료 / `⚠️` 해당항목있음(아래 notes 규칙 참조) / `⏭` 해당없음

**⚠️ 시 notes 기록 규칙**: `tracker.notes`에 항목 번호를 추가한다.

```
[spec-conflicts] C3, C7 해당 — headerAlign 필수 적용, calendarOptions 추가
[spec-ki] KI-034 적용 — etcId="search" 제거
```

**DB 기록 쿼리**:

```sql
UPDATE tracker SET
  spec_conflicts_checked = '✅',   -- ✅ / ⚠️ / ⏭ 중 선택
  spec_ki_checked        = '✅',
  spec_sp_checked        = '⏭',   -- SP 없는 화면 예시
  spec_column_checked    = '✅'
WHERE tobe_id = '{TOBE_ID}';
```

**참조 쿼리 — 해당 항목 조회**:

```sql
-- 이 화면 영역과 관련된 지침 충돌 목록
SELECT conflict_id, severity, title
FROM guideline_conflicts
WHERE area IN ('frontend', 'spec')   -- SP 화면이면 'sp' 포함
  AND status = 'open'
ORDER BY CASE severity WHEN 'CRITICAL' THEN 1 WHEN 'MAJOR' THEN 2 ELSE 3 END;

-- 미검토 현황 (작업 전 확인용)
SELECT tobe_id, menu_name FROM tracker
WHERE phase2c = '✅'
  AND (spec_conflicts_checked = '❓' OR spec_ki_checked = '❓'
       OR spec_sp_checked = '❓' OR spec_column_checked = '❓');
```
