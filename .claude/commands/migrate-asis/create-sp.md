# ASIS SP → TOBE SP 생성

ASIS 프로시저명과 TOBE 페이지 경로를 받아 TOBE SP를 DB에 직접 생성한다.

---

## 인자 형식

```
<ASIS_SP명> <TOBE_경로>
```

예시:
```
부속_산학협동관_기술이전사업_무형자산불용처리대상출력 /ECFF/CORP/D/VJD018
```

- 첫 번째 인자 = `ASIS_SP_NAME` (구 프로시저 전체 이름)
- 두 번째 인자 = `TOBE_PATH` (예: `/ECFF/CORP/D/VJD018`)
  - 마지막 세그먼트 = `TOBE_ID` (예: `VJD018`)
  - 나머지 = 경로 세그먼트 (예: `ECFF/CORP/D`)

---

## Step 1 — 규칙 파일 읽기

다음 두 파일을 읽어 SP 명명·작성 규칙을 확인한다:

```
{COMMANDS_ROOT}\refs\sp-creation-rules.md
{COMMANDS_ROOT}\refs\sp-content-rules.md
```

`COMMANDS_ROOT`는 이 파일이 위치한 디렉터리의 **상위** 경로
(예: `C:\AIWorkSpaces\Acme\AIPrompt\ACME.AI2026\.claude\commands\migrate-asis`)

---

## Step 2 — ASIS SP 정의 조회

```sql
select object_definition(object_id(N'appdb1.dbo.{ASIS_SP_NAME}'))
```

- 결과가 `NULL`이면 → **"ASIS SP를 DB에서 찾을 수 없습니다"** 출력 후 중단
- 결과가 있으면 전체 SP 본문을 보관한다

---

## Step 3 — TOBE 메타 DB 조회 (4단계)

`sp-creation-rules.md §1-2` 와 동일한 절차로 수행한다.

**Step 3-1 — taa005m (프로그램명 + 코드)**

```sql
select program_nm, system_cd, subsystem_cd, eobmu_cd
from appdb1.taa005m
where app_cd = 'H' and program_id = '{TOBE_ID}'
```

- 행 없음 → KI-002 패턴 적용:
  - ASIS SP명 첫 세그먼트로 ASIS `program_id` 추정 후 조회:
    ```sql
    select program_nm, system_cd, subsystem_cd, eobmu_cd
    from appdb1.taa005m
    where app_cd = 'H' and program_nm like '%{ASIS 마지막 세그먼트 키워드}%'
    ```
  - 결과를 임시 사용하고 `> ⚠️ TOBE program_id 미등록` 경고를 최종 보고에 포함

**Step 3-2 — taa003m (subsystem_nm)**

```sql
select subsystem_nm
from appdb1.taa003m
where app_cd = 'H'
  and system_cd    = '{Step 3-1의 system_cd}'
  and subsystem_cd = '{Step 3-1의 subsystem_cd}'
```

**Step 3-3 — taa004m (소분류 = eobmu_nm)**

```sql
select eobmu_nm
from appdb1.taa004m
where app_cd = 'H'
  and system_cd    = '{Step 3-1의 system_cd}'
  and subsystem_cd = '{Step 3-1의 subsystem_cd}'
  and eobmu_cd     = '{Step 3-1의 eobmu_cd}'
```

**Step 3-4 — taa002m (시스템명 약칭 확인)**

```sql
select system_nm
from appdb1.taa002m
where app_cd = 'H' and system_cd = '{Step 3-1의 system_cd}'
```

- ASIS SP명 첫 세그먼트를 `refs/sp-creation-rules.md §1-2 Step 4` **공식 매핑표(2024 명명규칙)**로 변환해 약칭을 확정한다
  - 예: ASIS `일반_...` → **`차세대_일반_...`** / `연구_...` → `차세대_산학_...` / `학사행정_...` → `차세대_학사_...` / `학사_입시` → `차세대_입학_...`
  - 🚫 `차세대_일반행정_` 등 폐기 접두사 생성 금지 (2026-07-06 정정 — DB 표준은 `차세대_일반_` 1,780건)

---

## Step 4 — ASIS SP 분석 및 TOBE SP 목록 결정

Step 2에서 얻은 ASIS SP 본문을 분석한다.

### 4-1. 기능 분기 파악

| ASIS `@rowstate` 값 | TOBE SP 기능어 |
|---|---|
| `'S'` (SELECT) | `_조회` |
| `'C'`, `'U'`, `'I'`, `'E'`, `'T'` 등 저장류 | `_저장` |
| `'D'` (DELETE) | `_삭제` |
| EXCEL/엑셀 전용 | `_엑셀` |
| 출력/레포트 전용 | `_출력` |

- `@rowstate` 분기가 없고 순수 SELECT면 → `_조회` 하나
- 출력 전용(ASIS SP명 끝에 `출력`/`레포트`)이면 → `_출력` 하나
- 조회 SP가 2개 이상 필요하면 `_조회`, `_조회_01`, `_조회_02` 인덱싱

### 4-2. TOBE SP명 조합

```
차세대_{시스템명약칭}_{subsystem_nm}_{eobmu_nm}_{program_nm}_{기능어}
```

예시:
```
차세대_산학_산학관리_기술이전사업_무형자산불용처리대상현황_출력
```

> ⚠️ `program_nm`은 taa005m 조회 원본 그대로 사용 — 임의 축약 금지

---

## Step 5 — 중복 확인

각 TOBE SP명에 대해 실행:

```sql
exec appdb1.차세대_공통_프로시져함수명검색_조회 '{SP명 키워드}'
```

- 이미 존재 → **생성 중단** — 사람 또는 다른 화면 소유 SP이므로 덮어쓰지 않는다 (GC-026, `sp-creation-rules.md §8`). 헤더 정비 등 "로직 변경 없음" ALTER도 금지. 이 화면에 다른 동작이 필요하면 `_NN` 인덱스 사본으로 신규 생성한다.
- 없음 → 신규 생성

---

## Step 6 — SP 작성 및 DB 실행

각 SP마다 아래 순서를 반복한다.

### 6-1. 헤더 주석 (sp-creation-rules.md §5 형식 준수)

```sql
/*---------------------------------------------------------------------------------
-- 작성일자 : {YYYY.MM.DD}          ← Bash: date "+%Y.%m.%d"
-- 작 성 자 : {담당자}
-- 수정일자 :
-- 수 정 자 : 
-- 수정이력 :
-- 이전 프로시저명 : [appdb1].[{ASIS_SP_NAME}] ({rowstate 분기 설명})
-- exec appdb1.{TOBE_SP명} {@param1 = null, @param2 = null, ...};
------------------------------------------------------------------------------------*/
create or alter procedure appdb1.{TOBE_SP명}
```

- `작 성 자` : 프로그램 목록 엑셀의 **담당자**를 기입한다 (GC-036 — 수령팀 요청 2026-10-29). 단독 실행 시 Bash로 조회한다(`pl.py owner {TOBE_ID} --plain`, 서브페이지는 부모 ID 폴백). 값이 없으면 공란 — AI가 이름을 추정·임의 기입하지 않는다. 재사용 SP(GC-026)는 헤더를 건드리지 않는다
- `수정일자` / `수 정 자` / `수정이력` : 공란
- `이전 프로시저명` : ASIS SP 전체 이름 + 괄호 안에 rowstate 설명
  - 조회 SP: `(@rowstate='S' 분기)` 또는 `(조회 전용)`
  - 저장 SP: `(@rowstate='C','U' 분기)` 등 실제 rowstate 나열
  - 삭제 SP: `(@rowstate='D' 분기)`
  - ASIS SP 없음: `(신규)`
  - 출력 SP: `(출력 전용)`
  - ASIS SP 본문에 헤더 주석이 없는 경우: `(ASIS 헤더 없음)` 기재

> ⚠️ **ASIS 헤더 없음 ≠ TOBE 헤더 생략 — 절대 규칙**  
> ASIS SP에 헤더 주석이 없거나 형식이 다르더라도 TOBE SP에는 **반드시 위 형식으로 헤더를 새로 작성**한다.  
> 헤더 없이 `create or alter procedure`로 바로 시작하는 것은 **오류**다.

### 6-2. SP 본문 규칙

- **모든 SQL 키워드 소문자** 필수 (select, from, where, insert, update, delete, set …)
- `set nocount on;` 필수 (파라미터 선언 직후)
- 파라미터명: `snake_case`, 우측 한글 주석 포함
- `@rowstate` 처리 (`sp-creation-rules.md` 3절):
  - `_조회` / `_삭제` SP: ASIS **단일 분기**면 파라미터에 `@rowstate` 두지 않음. **조회 분기가 2개 이상**이면 `@rowstate char(1)`을 **필수 파라미터로 유지** + ASIS 분기 본문 이관 (Repository 명시 전달, 누락 시 500/KI-007)
  - `_저장` SP: ASIS의 `@rowstate` 파라미터·IF 분기 그대로 유지
- `@id` / `@ip`: sp-content-rules.md §2 패턴 적용 (BaseDto 자동 주입)

### 6-3. 소문자 갭 검사 (생성 후 필수)

SP 본문에 대문자 SQL 키워드 잔존 여부를 확인한다.

검사 대상 키워드 (대표):
`SELECT`, `FROM`, `WHERE`, `INSERT`, `UPDATE`, `DELETE`, `SET`, `AND`, `OR`,
`JOIN`, `LEFT`, `INNER`, `ON`, `ORDER`, `BY`, `GROUP`, `HAVING`, `CASE`, `WHEN`,
`THEN`, `ELSE`, `END`, `AS`, `IN`, `NOT`, `NULL`, `IS`, `TOP`, `DISTINCT`,
`BEGIN`, `DECLARE`, `EXEC`, `IF`, `ELSE`, `RETURN`, `WITH`, `VALUES`, `INTO`

- 대문자 키워드 **1건이라도 발견** → **실패** — 소문자로 수정 후 재실행·재검증
- `0건` 확인 후에만 완료 처리

### 6-4. DB 실행

`mcp__mssql__execute_sql` 도구 사용:
- `database`: `"appdb1"`
- SP별로 **개별 실행** (한 번에 하나씩)
- 오류 발생 시 SQL 수정 후 재시도

---

## Step 7 — 완료 보고

다음 형식으로 결과를 출력한다:

```
## SP 생성 완료

| TOBE SP명 | 기능 | 상태 |
|---|---|---|
| 차세대_..._조회 | 조회 | ✅ 생성 |
| 차세대_..._출력 | 출력 | ✅ 생성 |

### ASIS SP
- 이름: {ASIS_SP_NAME}
- TOBE_ID: {TOBE_ID}

### 주의사항 (있는 경우)
- ⚠️ TOBE program_id 미등록 — taa005m 수동 등록 후 SP명 재확인 필요
```

---

## 실패 조건

- ASIS SP가 DB에 없음 → 중단 (사용자에게 SP명 재확인 요청)
- taa005m 조회 실패 → KI-002 절차 적용 후 계속
- 대문자 SQL 키워드 잔존 → 소문자 수정 후 재실행
- "TODO", "미구현", `alert(` → 실패 조건
