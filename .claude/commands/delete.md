# 마이그레이션 파일 전체 삭제

지정한 ProgramId에 해당하는 TOBE 구현 파일과 산출물(SPEC, 로그, tools)을 모두 삭제합니다.

## 사용법

```
/delete VJA006
/delete VJC001
```

## 실행 절차

### 1. ProgramId 파싱

`$ARGUMENTS`에서 ProgramId를 파싱한다. 값이 없으면 아래 안내 후 중단:

```
ProgramId를 입력하세요. 예: /delete VJA006
```

### 2. config.md 읽기

`.claude/commands/migrate-asis/config.md`를 읽어 아래 경로를 확인한다:

- `TOBE_ROOT`
- `SPECS_ROOT`
- `LOGS_ROOT`

### 3. 삭제 대상 탐색

아래 Bash 명령으로 삭제 대상 파일을 탐색한다:

```bash
# TOBE 구현 파일 (백엔드 + 프론트엔드)
find "{TOBE_ROOT}" -name "{ProgramId}*" -type f

# 이 저장소 산출물
find "{SPECS_ROOT}" -name "{ProgramId}_SPEC.md" -type f
find "{LOGS_ROOT}" -name "{ProgramId}_MIGRATE_LOG.md" -type f

# tools 스크립트 (소문자 매칭)
find "C:/AIWorkSpaces/Acme/AIPrompt/ACME.AI2026/tools" -iname "*{ProgramId}*" -type f
```

### 4. DB 프로시저 조회

`mcp__mssql__execute_sql`로 해당 ProgramId와 연관된 TOBE 프로시저를 조회한다:

```sql
exec appdb1.차세대_공통_프로시져함수명검색_조회 '{ProgramId}'
```

조회 결과를 아래 형식으로 정리한다:

```
[DB 프로시저 목록]
- appdb1.차세대_{계층명}_{ProgramId 관련명}_조회
- appdb1.차세대_{계층명}_{ProgramId 관련명}_저장
- appdb1.차세대_{계층명}_{ProgramId 관련명}_삭제
(없으면 "DB 프로시저 없음"으로 표시)
```

> 조회 결과에 ProgramId와 무관한 SP가 포함될 수 있으므로, 이름을 확인 후 삭제 목록에 포함할지 판단한다.

### 5. 삭제 전 확인

탐색된 파일 목록과 DB 프로시저 목록을 사용자에게 출력하고, **삭제 전 반드시 확인**을 구한다:

```
삭제할 파일 목록 ({N}개):
- (파일 경로 목록)

삭제할 DB 프로시저 목록 ({M}개):
- appdb1.{SP명1}
- appdb1.{SP명2}
...

모두 삭제하시겠습니까? (y/n)
```

사용자가 `y` 또는 `yes`로 답하면 6단계로 진행. 그 외는 중단.

### 6. 파일 삭제 + 프로시저 DROP

**6-1. 파일 삭제:**

```bash
rm -f "{파일경로1}" "{파일경로2}" ...
```

**6-2. DB 프로시저 DROP** (4단계에서 확인된 SP 각각):

```sql
DROP PROCEDURE IF EXISTS appdb1.{SP명};
```

SP별로 개별 실행하고, 각 결과를 확인한다.

### 7. 결과 보고

삭제 완료된 파일 목록과 DROP된 프로시저를 함께 출력한다.

```
[ProgramId] 삭제 완료

파일 ({N}개 삭제됨):
- ...

DB 프로시저 ({M}개 DROP됨):
- appdb1.{SP명1}
- appdb1.{SP명2}

없음 (스킵):
- ...
```
