# APP 프로그램 등록 Skill

APP TOBE 시스템의 taa005m 프로그램 등록 + EE001U 권한 부여 작업을 수행한다.

## 단글자 코드 규칙 (필수)

taa004m FK 제약으로 ECFF/CORP/VJD 같은 경로 코드 직접 사용 불가.
TOBE_PATH → 단글자 매핑:

| TOBE_PATH | system_cd | subsystem_cd | eobmu_cd |
|-----------|-----------|--------------|----------|
| ECFF/CORP/A | V | J | A |
| ECFF/CORP/C | V | J | C |
| ECFF/CORP/D | V | J | D |
| ECFF/CORP/F | V | J | F |

불확실하면 DB에서 확인:
```sql
SELECT TOP 1 system_cd, subsystem_cd, eobmu_cd
FROM appdb1.taa005m WHERE program_id LIKE '{EobmuCd}%'
ORDER BY program_id
```

## 작업 절차

### 1. 프로그램 등록

```sql
EXEC appdb1.차세대_부속_시스템관리_프로그램등록_프로그램등록_저장
    @json = N'[{"AppCd":"H","SystemCd":"{SYS_CD}","SubsystemCd":"{SUB_CD}","EobmuCd":"{EBM_CD}",
               "ProgramId":"{TOBE_ID}","ProgramNm":"{PROGRAM_NM}",
               "Url":"/{SYSTEM_PATH}/{SUBSYSTEM_PATH}/{PAGE_FOLDER}/",
               "Seq":1,"SortSeq":{SORT_SEQ},
               "DispYn":true,"SayongYn":true,"MobileYn":true,"KorYn":false,
               "Bigo1Yn":true,"Bigo2Yn":true,"GaeinPrintYn":false,"GaeinExcelYn":false,
               "LogYeoeYn":false,"GroupwareYn":false,
               "ProgramFrDt":"{YYYY-MM-DD}T00:00:00","ProgramToDt":"2099-12-31T00:00:00",
               "Id":"SYSTEM","Ip":"127.0.0.1"}]',
    @rowstate = N'C',
    @id = N'SYSTEM',
    @ip = N'127.0.0.1'
```

### 2. EE001U 권한 부여

```sql
EXEC appdb1.차세대_부속_시스템관리_권한관리_Role별프로그램등록_저장
    @role_id    = N'EE001U',
    @program_id = N'{TOBE_ID}',
    @app_cd    = N'H',
    @seq        = 1,
    @ip         = N'127.0.0.1',
    @id         = N'SYSTEM'
```

### 3. 등록 확인

```sql
SELECT program_id, program_nm, system_cd, subsystem_cd, eobmu_cd, url, sort_seq
FROM appdb1.taa005m WHERE program_id = '{TOBE_ID}'
```

## 주의사항

- register-program.ps1은 bash에서 PowerShell 해시테이블 처리 오류로 동작 불가 → mcp__mssql__execute_sql 직접 사용
- 등록 후 반드시 로그아웃/재로그인해야 메뉴에 반영됨
- 이미 등록된 경우 SP가 UPDATE 처리하므로 중복 등록 오류 없음
