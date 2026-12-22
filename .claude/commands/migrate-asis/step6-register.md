# Step 6 — 프로그램 등록 + EE001U 권한 등록 (형식 A 전용)

> **실행 조건**: 인자 형식 A (`-AS-IS: ... -TO-BE: ...`)로 실행했고, `SUBPAGE = MAIN`인 경우만 실행한다.  
> 서브페이지(`_NN`)는 별도 프로그램이 아니므로 등록하지 않는다.  
> 형식 B이면 이 단계를 **건너뛰고** 사용자에게 안내한다.

> **⚠️ SystemCd/SubsystemCd/EobmuCd 단글자 코드 규칙 (필수)**  
> taa004m FK 제약으로 ECFF/CORP/VJD 같은 경로 코드를 그대로 쓰면 `FK_TAA005M_TAA004M` 오류 발생.  
> taa005m에 실제 저장되는 코드는 **단글자**다:
>
> | TOBE_PATH | system_cd | subsystem_cd | eobmu_cd |
> |-----------|-----------|--------------|----------|
> | ECFF/CORP/A | V | J | A |
> | ECFF/CORP/C | V | J | C |
> | ECFF/CORP/D | V | J | D |
> | ECFF/CORP/F | V | J | F |
>
> TOBE_ID 첫 글자로도 확인 가능: VJD025 → V/J/D  
> 기존 동일 모듈 program_id를 조회해 확인: `SELECT TOP 1 system_cd, subsystem_cd, eobmu_cd FROM appdb1.taa005m WHERE program_id LIKE 'VJD%'`

**1) ProgramNm 추출 (Bash)**

```bash
grep -m1 "화면명" "{SPECS_ROOT}/{TOBE_ID}_SPEC.md" | sed 's/.*\*\*화면명\*\*: //' | tr -d '\r'
```

→ 출력값을 `REG_PROGRAM_NM`으로 기억한다.  
비어 있으면 SPEC에서 `Title` 또는 첫 번째 `#` 제목을 대신 사용한다.

**2) mcp__mssql__execute_sql로 직접 등록**

> register-program.ps1은 bash에서 PowerShell 해시테이블 처리 오류(`Params` 인수 변환 실패)로 동작하지 않으므로, `mcp__mssql__execute_sql`로 직접 SP를 호출한다.

**2-0) Step 4.7 `pipelineInputs` 반영 (있으면 필수 — SPEC보다 우선)**

Step 4.7(본류 적대적 검증)이 반환한 `pipelineInputs` 에 **등록 코드체계·url 권고**가 있으면 그 값을 채택한다.
SPEC이 코드체계를 "재확인 필요"로 유보한 경우가 흔하고, 그때 ASIS 값을 그대로 쓰면 **오류 없이 조용히 구계열 트리에 배치**되어 형제 페이지와 다른 메뉴 위치에 뜬다.

> 실증(SOA004, 2026-08-04): SPEC은 ASIS `BIA01U` 의 `B/I/A` 를 유보 상태로 남겼으나, 형제 `SOA001/002/005~008` 실등록값은 전부 `S|O|A` 였다. 검증이 이를 잡아내 `S/O/A` 로 등록 — taa004m FK가 양쪽 다 유효해서 **틀려도 오류가 안 난다.** 반드시 형제 행을 확인할 것.

**2-1) 단글자 코드 확인 (실행 전 필수)**

```sql
SELECT TOP 1 system_cd, subsystem_cd, eobmu_cd
FROM appdb1.taa005m
WHERE program_id LIKE '{REG_EOBMU_CD}%'
ORDER BY program_id
```

→ 결과값을 `SYS_CD`, `SUB_CD`, `EBM_CD`로 기억한다. 결과 없으면 알려진 매핑표로 추출.

**2-1.5) 개인정보 출력·엑셀 여부 판정 (Bash) — GC-047**

```bash
python "{WORKSPACE_ROOT}/tools/pii-check.py" {TOBE_ID} "{TOBE_ROOT}"
```

마지막 줄 `PII_RESULT excel=? print=?` 로 `REG_GAEIN_EXCEL` / `REG_GAEIN_PRINT` 를 정한다 (JSON 의 `GaeinExcelYn` / `GaeinPrintYn`).

| 결과 | 값 | 기준 |
|---|---|---|
| `Y` | `true` | 주민·외국인등록번호·계좌·여권·카드번호를 내보냄 (strong) |
| `W` | 사람(학생·교직원·신청자) 대상 화면이면 `true`, 기업·기관 연락처만이면 `false` | 연락처·주소·이메일·생년월일만 (weak) |
| `N` | `false` | 개인정보 컬럼 없음 |
| `?` | `false` + 최종 보고에 "개인정보 여부 미판정(DB 오류)" 명시 | |

> 수령팀 반복 지적(SOD013·SOB005: "엑셀/출력물에 개인정보 있어서 프로그램등록에서 개인정보여부 체크"). 종전 JSON 이 `false` 고정이라
> 개인정보 엑셀 화면 10곳 중 7곳이 N 으로 등록됐다 (2026-10-29 실측). 판정 결과(`Y`/`W` 근거 열)는 최종 상태 표에 함께 적는다.

**2-2) 프로그램 등록 SP 호출**

```sql
EXEC appdb1.차세대_부속_시스템관리_프로그램등록_프로그램등록_저장
    @json = N'[{"AppCd":"H","SystemCd":"{SYS_CD}","SubsystemCd":"{SUB_CD}","EobmuCd":"{EBM_CD}","ProgramId":"{TOBE_ID}","ProgramNm":"{REG_PROGRAM_NM}","Url":"/{REG_SYSTEM_CD}/{REG_SUBSYSTEM_CD}/{REG_PAGE_FOLDER}/","Seq":1,"SortSeq":{REG_SORT_SEQ},"DispYn":true,"SayongYn":true,"MobileYn":true,"KorYn":false,"Bigo1Yn":true,"Bigo2Yn":true,"GaeinPrintYn":{REG_GAEIN_PRINT},"GaeinExcelYn":{REG_GAEIN_EXCEL},"LogYeoeYn":false,"GroupwareYn":false,"ProgramFrDt":"{TODAY}T00:00:00","ProgramToDt":"2099-12-31T00:00:00","Id":"SYSTEM","Ip":"127.0.0.1"}]',
    @rowstate = N'C',
    @id = N'SYSTEM',
    @ip = N'127.0.0.1'
```

**2-3) EE001U 권한 부여**

```sql
EXEC appdb1.차세대_부속_시스템관리_권한관리_Role별프로그램등록_저장
    @role_id    = N'EE001U',
    @program_id = N'{TOBE_ID}',
    @app_cd    = N'H',
    @seq        = 1,
    @ip         = N'127.0.0.1',
    @id         = N'SYSTEM'
```

**2-4) 등록 확인**

```sql
SELECT program_id, convert(nvarchar(200), program_nm) AS program_nm, system_cd, subsystem_cd, eobmu_cd, url, sort_seq,
       gaein_print_yn, gaein_excel_yn
FROM appdb1.taa005m WHERE program_id = '{TOBE_ID}'   -- nvarchar 변환 필수 (KI-090)
```

**3) 결과 처리**

- 성공 →
  1. 시각 캡처: `date "+%Y-%m-%d %H:%M"` → `REG_END_TIME`으로 기억
  2. 마이그레이션 로그(`{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md`) 맨 끝에 아래 섹션 추가:
  ```markdown
  ## 프로그램 등록
  - ProgramId   : {TOBE_ID}
  - ProgramNm   : {REG_PROGRAM_NM}
  - Url         : /{REG_SYSTEM_CD}/{REG_SUBSYSTEM_CD}/{REG_PAGE_FOLDER}/
  - SystemCd    : {SYS_CD}
  - SubsystemCd : {SUB_CD}
  - EobmuCd     : {EBM_CD}
  - SortSeq     : {REG_SORT_SEQ}
  - 권한(RoleId): EE001U (롤별 프로그램 등록)
  - 등록 일시   : {REG_END_TIME}
  ```
  3. 마이그레이션 시간 섹션에서 아래 줄을 업데이트한다:
  ```
  - 프로그램 등록 완료 일시: (Step 6에서 기록, 형식A+MAIN만)  →  - 프로그램 등록 완료 일시: {REG_END_TIME}
  ```
- 실패(오류 발생) → 오류 메시지를 그대로 사용자에게 출력하고, 단글자 코드 확인 후 재시도를 안내한다.

**4) tracker 등록 컬럼 갱신 (Bash + sqlite3) — 성공 시만**

```bash
# REG_RESULT 예: '✅ (기존+EE001U)' / '✅ (신규+EE001U)' / '✅ (DB 확인)'
sqlite3 "{WORKSPACE_ROOT}/state/migration.db" \
  "UPDATE tracker SET register = '${REG_RESULT}' WHERE tobe_id = '{TOBE_ID}';"
```

- 등록 성공 → 위 UPDATE 실행 (`register` 컬럼만 갱신)
- 등록 실패 → 이 단계 건너뜀 (사용자에게 안내 후 종료)

> ⚠️ 형식 B이거나 `SUBPAGE != MAIN`이면 이 단계를 실행하지 않는다. Step 4.5의 `⏭` 상태로 유지된다.
> Markdown view(`specs/progress-tracker.md`)는 Step 7 종료 시 `tools/db-render-views.sh`가 일괄 갱신한다.
