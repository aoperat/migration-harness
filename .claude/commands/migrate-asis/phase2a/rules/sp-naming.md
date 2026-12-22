# Repository · Service · Controller 규칙

## Repository: `<MODULE>/<SUBMODULE>/Repositories/<SubModule>/<TOBE_ID>Repository.cs`

**🚨 필수 `using Acme.App.Dac;` (빌드 필수)**

- `IDapperRepository` 인터페이스(및 `DapperContext` 등 Dapper 저장소 계약)는 **`namespace Acme.App.Dac`** 에 정의됨 (`00.Common\acme.app.dac\IDapperRepository.cs`).
- 신규·수정 **모든** Repository 클래스 파일에 **`using Acme.App.Dac;`를 반드시 포함**한다. Common.Helper만 추가하고 Dac를 빼는 패턴은 **금지** — `CS0246: 'IDapperRepository' 형식 또는 네임스페이스 이름을 찾을 수 없습니다`가 발생한다.
- 파일 생성 직후 **using 블록을 한 번 더 점검**한다 (Phase 3 체크리스트 동일 항목).

**🚨 SP명 결정 — TOBE SP명 사용 필수 (ASIS SP명 직접 사용 금지)**

Repository 코드에는 반드시 TOBE SP명(`차세대_` 접두사)을 사용한다.

- SPEC `### SP 목록`에 TOBE SP명이 있으면 → 그대로 사용
- ASIS SP명만 있으면 → `refs/sp-creation-rules.md` 규칙에 따라 TOBE SP명 확인/생성 후 사용

```csharp
// ❌ 금지 — ASIS SP명 직접 사용
await _dapRepo.GetProc<T>("appdb1", "appdb1.산학_산학협력사업_샘플센터_우편물관리", param);

// ❌ 금지 — ASIS 대분류(산학협력사업)를 subsystem_nm으로 그대로 쓴 경우
await _dapRepo.GetProc<T>("appdb1", "appdb1.차세대_산학_산학협력사업_샘플센터_우편물관리_조회", param);

// ✅ 올바른 패턴 — taa003m에서 조회한 subsystem_nm(산학관리) 사용
await _dapRepo.GetProc<T>("appdb1", "appdb1.차세대_산학_산학관리_샘플센터_우편물관리_조회", param);
```

> ⚠️ **ASIS 대분류 ≠ TOBE subsystem_nm**  
> ASIS SP명의 두 번째 세그먼트(대분류, 예: `산학협력사업`)는 TOBE `subsystem_nm`과 다르다.  
> `subsystem_nm`은 반드시 `taa003m`에서 DB 조회(`refs/sp-creation-rules.md §1-2 Step 2`)로 확인한다.  
> 예) ASIS `산학협력사업` → `taa003m` 조회 → TOBE `산학관리`

**🚨 Repository 작성 전 필수: DB에서 SP 필수 파라미터 조회 (매번 실행)**

ASIS SetParam 목록만 믿으면 누락 파라미터로 런타임 오류가 발생한다.
(`SqlException: 매개 변수 '@xxx' 이(가) 필요하지만 제공되지 않았습니다.`)

Repository 메서드를 작성하기 **전에**, 대상 SP에 대해 아래 SQL을 `mcp__app-sql-server__execute_sql`로 실행해 필수 파라미터 목록을 확인한다:

```sql
SELECT
    p.name                                 AS param_name,
    t.name                                 AS type_name,
    p.has_default_value,
    CAST(p.default_value AS nvarchar(200)) AS default_value
FROM sys.parameters p
JOIN sys.types t ON p.user_type_id = t.user_type_id
WHERE p.object_id = OBJECT_ID(N'schema.프로시저명')
  AND p.parameter_id > 0
ORDER BY p.parameter_id;
```

> 🚨 **`has_default_value`로 필수 여부를 판정하지 말 것 (GC-006 · KI-080)** — SQL Server는 **T-SQL 프로시저에 이 컬럼을 채우지 않는다**(항상 0, CLR 오브젝트 전용). 기본값 있는 SP도 전부 "필수"로 오판된다.

**필수 여부 판정 — `OBJECT_DEFINITION` 파라미터 선언부 파싱 (정본):**

```sql
SELECT OBJECT_DEFINITION(OBJECT_ID(N'appdb1.프로시저명'));
```

- 본문 헤더의 파라미터 선언에서 `@param 타입 = 값` 형태로 **`=` 기본값이 있으면 선택**, 없으면 **필수**.
- `sys.parameters` 쿼리는 파라미터 **목록·타입 확인용**으로만 사용한다.

**검증 절차:**
1. `sys.parameters`로 파라미터 목록·타입 확보 + `OBJECT_DEFINITION` 선언부에서 기본값 유무 판정
2. ASIS SetParam 목록과 교차 대조
3. 기본값 없는(필수) 파라미터가 모두 `param` 객체에 있는지 확인 — **Repository 익명객체 키 집합 ↔ SP 파라미터 집합을 1:1 전수 대조**
4. 확인 후 Repository 코드 작성

**🚨 동일 SP를 사용하는 다른 메서드도 함께 점검 (필수):**
ASIS가 단일 SP + rowstate였던 화면은 TOBE에서 **`_조회` / `_저장`(rowstate 유지) / `_삭제`** 로 나뉜다. `_저장` SP는 여전히 여러 rowstate 분기를 포함하므로, **해당 SP의 필수 파라미터**는 ASIS 원문·SPEC SetParam 기준으로 모두 채운다.
한 메서드에서 누락 파라미터 오류가 발생하면, **같은 파일에서 같은 SP를 호출하는 모든 메서드를 동시에 점검**하고 수정한다.
미사용 파라미터는 `null` 전달로 처리한다.

```csharp
// 인벤토리의 SP 목록 각각에 대해 별도 메서드 작성
// param 객체 명시적으로 빌드 (snake_case 키 유지)
// SP 이름/DB 키 코드에 노출 (상수로 숨기지 않음)
// BaseDto 필드는 dto.CurrentUserId 등으로 매핑
```

**🚨 IDapperRepository 메서드명 — 실제 사용 코드 기준으로 반드시 아래 이름만 사용**

> **근거 파일**: `00.Common\acme.app.dac\IDapperRepository.cs` (인터페이스 원본)
> **실사용 확인**: `ECFF/CORP/Repositories/` 하위 기존 파일들에서 아래 이름만 사용 중

| 용도 | 메서드명 | 실사용 파일 |
|------|----------|-------------|
| 조회 (SELECT) | `GetProc<T>` | `VJA001Repository.cs`, `VJH001Repository.cs` 등 |
| 단건 실행 (INSERT/UPDATE/DELETE) | `ExcuteProc` | `VJC003Repository.cs` |
| 트랜잭션 단건 실행 | `ExcuteTranProc` | `IDapperRepository.cs` L110 정의 |
| 트랜잭션 다건 실행 (목록) — **다건 저장·삭제 기본** | `ExecuteTranProcListResult` | 코드베이스 423개 Repository |
| `GridSaveDto<T>` 3분할 저장 (Insert/Update/Delete SP 분리) | `GridSaveExcuteTranProc` | 코드베이스 152개 Repository (`IDapperRepository.cs` L112-116) |
| `GridSaveDto<T>` 3분할 저장 (리스트 param) | `GridSaveExcuteListTranProc` | `IDapperRepository.cs` L118 |

- `_저장` SP가 채번 결과를 `SELECT`로 되돌려주면 저장이라도 `GetProc<T>` + `FirstOrDefault()` 사용, Service·Controller 반환 타입은 `T?` (VEE004_02 실증).
- 단건 조회(`SearchForm0N`)는 Repository·Service 모두 `Task<T?>`로 선언.
- SP 이름 표기는 **대괄호 없는** `"appdb1.차세대_..."` 형태로 통일.

**Repository 메서드 주석 — `asis:`/`tobe:` SP 매핑 병기 (필수, GC-015):** `_dapRepo.*`를 호출하는 메서드마다 XML 주석에 원본·대상 SP를 남긴다. 코드만으로 ASIS↔TOBE 추적이 가능해지고, 주석↔코드 불일치가 SP 오지정 버그를 드러낸다 (VEE005_01 실증).

```csharp
/// <summary>예정가격 목록 조회</summary>
/// asis: [appdb1].[산학_구매관리_입찰관리_예정가격등록_조회]
/// tobe: appdb1.차세대_산학_구매관리_입찰관리_예정가격등록_조회_01
```

```csharp
// ✅ 조회 — GetProc<T> (_조회 SP)
var result = await _dapRepo.GetProc<VJC003Grid01Dto>("appdb1", "appdb1.차세대_..._조회", param);

// ✅ 저장 단건 — ExcuteProc (_저장 SP — SPEC에 따라 rowstate 등 ASIS와 동일 param)
var result = await _dapRepo.ExcuteProc("appdb1", "appdb1.차세대_..._저장", param);

// ✅ 삭제 다건 트랜잭션 — ExecuteTranProcListResult (_삭제 SP)
var result = await _dapRepo.ExecuteTranProcListResult(con, "appdb1.차세대_..._삭제", paramsList, tran, 60);

// ✅ 삭제 다건 foreach — ExcuteProc 반복 (_삭제 SP, rowstate 파라미터 없음)
foreach (var dto in dtoList)
{
    total += await _dapRepo.ExcuteProc("appdb1", "appdb1.차세대_..._삭제", param);
}
```

**⚠️ 빈 문자열 → NULL 변환 규칙 (필수 점검)**

SP가 `ISNULL(@param, 기본값)` 패턴을 사용하는 경우, 프론트엔드에서 미입력 필드를 `""`(빈 문자열)로 보내면 `ISNULL("", 기본값)` → `""` 이 되어 기본값이 동작하지 않는다. SQL Server에서 빈 문자열은 NULL이 아니다.

SP를 읽은 뒤 각 파라미터에 대해 반드시 확인:

| SP 내부 패턴               | 프론트에서 미입력 시 전달값 | Repository 처리       |
| -------------------------- | --------------------------- | --------------------- |
| `ISNULL(@param, 기본값)`   | `""`                        | → `null` 로 변환 필수 |
| `@param IS NULL` 분기      | `""`                        | → `null` 로 변환 필수 |
| `LIKE ISNULL(@param, '%')` | `""`                        | → `null` 로 변환 필수 |

> 변환 시 `.Trim()` 동반은 허용 (무해·실무 관행): `string.IsNullOrEmpty(dto.X) ? (string?)null : dto.X.Trim()`
> 단, **SP 조건을 보지 않은 전 파라미터 무차별 변환은 금지** — `= @param` 단순 비교 파라미터는 그대로 전달한다.
> 날짜 문자열 `.Replace(".", "")` 변환은 Repository에서 **절대 금지** — 포맷 책임은 프론트 DxDateCtrl `outputFormat` (sp-content-rules §5).
| `= @param` (단순 비교)     | `""`                        | 그대로 전달 가능      |

변환 예시:

```csharp
var param = new
{
    YY = dto.Yy,                                                              // 필수값 — 그대로
    wannab_yn = dto.WannabYn,                                                 // '%' 유효값 — 그대로
    amt = string.IsNullOrEmpty(dto.Amt) ? (string?)null : dto.Amt,           // ISNULL 패턴 → null 변환
    sayong_fr_dt = string.IsNullOrEmpty(dto.SayongFrDt) ? (string?)null : dto.SayongFrDt,
    sayong_to_dt = string.IsNullOrEmpty(dto.SayongToDt) ? (string?)null : dto.SayongToDt,
};
```

**파일 작성 후 체크:** 인벤토리의 SP 개수 == Repository 메서드 개수인지 확인

---

**🛡️ MCP DB 수정 시 백업 필수 규칙 (BLOCKING, 반드시 준수)**

`mssql` MCP(`execute_sql`)로 DB 오브젝트(테이블, 프로시저, 뷰, 함수)를 **수정·생성·삭제**하기 전에
반드시 아래 절차를 수행한다.

> ⚠️ `ALTER`, `CREATE OR ALTER`, `DROP`, `UPDATE`, `DELETE`, `INSERT` 등 **데이터/스키마를 변경하는 모든 SQL** 실행 전에 적용한다.
> `SELECT` 조회 전용 SQL은 백업 불필요.

**백업 절차:**

1. **프로시저 백업** — 수정 전 현재 정의를 파일로 저장:

   ```sql
   -- 현재 SP 정의 조회 (이 결과를 백업 파일로 저장)
   SELECT OBJECT_DEFINITION(OBJECT_ID(N'스키마.SP명'))
   ```

   저장 경로: `tools/db-backups/{YYYYMMDD}_{SP명}_BEFORE.sql`

2. **테이블 백업** — 구조 + 데이터 모두 보존:

   ```sql
   -- 테이블 구조 + 데이터 백업 (같은 DB 내 백업 테이블 생성)
   SELECT * INTO [백업스키마].[테이블명_BK_YYYYMMDD] FROM [원본스키마].[테이블명]
   ```

3. **백업 파일 기록** — SPEC 파일(`{SPECS_ROOT}/{TOBE_ID}_SPEC.md`)의 `## 기타 변경사항` 섹션에 추가
   (마이그레이션 로그 파일은 Phase 3가 SPEC에서 읽어 이관 — Phase 2a는 로그 파일 직접 수정 금지):

   ```
   | DB 백업 | {오브젝트명} | {백업 경로 또는 백업 테이블명} | {변경 사유} |
   ```

4. **수정 후 검증** — 변경된 SP/테이블이 의도대로 동작하는지 `SELECT` 조회로 확인 후 다음 단계 진행.

**백업 없이 DB 오브젝트를 수정하는 것은 금지다. 승인 없이 실행하지 않는다.**

---

**🚨 필수 SP 파라미터 누락 방지 규칙 (BLOCKING, 반드시 준수)**

`SqlException: ... 매개 변수 '@xxx'이(가) 필요하지만 제공되지 않았습니다.` 오류는
ASIS `SetParam("@xxx", ...)` 매핑 누락으로 발생한다.

Repository 구현 전에 아래 절차를 **반드시** 수행한다:

1. **SP 파라미터를 DB에서 직접 조회한다 (필수 단계):**

```sql
-- SP 파라미터 목록 및 필수 여부 확인
SELECT p.name AS param_name, t.name AS param_type,
       p.max_length, p.has_default_value, p.default_value
FROM sys.procedures sp
INNER JOIN sys.parameters p ON sp.object_id = p.object_id
INNER JOIN sys.types t ON p.user_type_id = t.user_type_id
WHERE sp.name = N'SP한글명'   -- 예: N'일반행정_예산관리_공통관리_공통코드DDLB'
ORDER BY p.parameter_id
```

- 필수 여부는 `has_default_value`가 아니라 **`OBJECT_DEFINITION` 선언부의 `= 기본값` 유무**로 판정한다 (T-SQL SP는 has_default_value가 항상 0 — GC-006 · KI-080)
- **ASIS SetParam 목록보다 DB 조회 결과를 우선**한다 (ASIS에서 미사용 파라미터도 DB에는 필수일 수 있음)

2. ASIS `.aspx.cs`에서 해당 SP 호출 블록의 `SetParam` 키를 전부 추출한다.
3. 추출한 키를 인벤토리에 `Required/Optional`로 구분해 기록한다.
4. Repository `param` 객체에 **DB 조회 기준** 모든 필수 파라미터가 포함되는지 대조한다.
5. 키가 하나라도 없으면 구현 완료로 간주하지 않는다. (다음 단계 진행 금지)

**⚠️ 공통코드DDLB SP 특별 주의사항:**

`일반행정_예산관리_공통관리_공통코드DDLB`, `공통_코드관리_공통코드DDLB` 등 공통코드 조회 SP는
**모든 파라미터(p1~p7)에 default 값이 없어 전부 필수**이다.
ASIS에서 일부만 SetParam하더라도 TOBE에서는 미사용 파라미터를 `null`로 명시 전달해야 한다.

```csharp
// ✅ 올바른 패턴 — DynamicParameters.Add() 명시 전달 (익명 객체 null 속성 생략 방지)
// 일반행정_예산관리_공통관리_공통코드DDLB: @p1~@p7 모두 필수
var dp = new Dapper.DynamicParameters();
dp.Add("P1", "4");
dp.Add("P2", "1");
dp.Add("P3", "H01");
dp.Add("P4", "CC");                            // 값이 있는 파라미터
dp.Add("P5", null, System.Data.DbType.String); // 미사용 파라미터 — DbType 지정 필수
dp.Add("P6", null, System.Data.DbType.String);
dp.Add("P7", null, System.Data.DbType.String);
await _dapRepo.GetProc<T>("appdb1", "appdb1.일반행정_예산관리_공통관리_공통코드DDLB", dp);

// ❌ 잘못된 패턴 1 — 필수 파라미터 누락
var param = new { P1 = "4", P2 = "1", P3 = "H02" };  // @p4~@p7 누락 → SqlException

// ❌ 잘못된 패턴 2 — 익명 객체 null 속성 (Dapper가 생략할 수 있음)
var param2 = new { P1 = "4", P2 = "1", P3 = "H02", P4 = (string?)null }; // 불안정
```

> **왜 DynamicParameters.Add()를 써야 하는가:**
> Dapper의 `new DynamicParameters(anonymousObject)` 생성자는 익명 객체의 null 속성을 파라미터 목록에서 생략하는 경우가 있다.
> `dp.Add("P4", null, DbType.String)` 방식은 `@P4 = NULL`을 SQL Server에 명시적으로 전달하므로 안전하다.

> Repository 안의 `throw new ArgumentException` 방어 코드는 **넣지 않는다** (GC-015 강등) — 수령팀 코드베이스는 try/catch·방어 throw 없이 전역 예외 처리에 위임하는 설계라 이물질이 된다. 부득이 catch 를 쓰는 경우는 `rules/core.md` "예외 처리(try/catch) 작성 규칙"(GC-030 — 빈 catch·return만 금지, 특정 예외 선행, 마지막 `catch (Exception ex)` 필수)을 따른다. 파라미터 누락은 런타임 방어가 아니라 위 **생성 시점 DB 대조**로 잡는다. 트랜잭션도 단건은 없음·다건은 Tran 계열 메서드 위임이 표준이며 수동 `BeginTransaction` 작성 금지. 다건 메서드 서두에는 빈 리스트 조기 반환을 넣는다: `if (dtoList?.Any() != true) return 0;`

프론트엔드는 필수값 검증 후 API를 호출한다:

- 저장/조회 버튼 핸들러에서 필수 파라미터 미입력 시 `viewAlert` 후 호출 중단
- 라우트/팝업 전환 시 전달 파라미터(`searchParams`) 누락 여부 사전 검증

최종 점검 체크리스트(필수):

- [ ] ASIS `SetParam` 목록과 Repository `param` 키가 완전 일치
- [ ] Required 파라미터 누락 시 Controller 진입 전에 차단(프론트/서비스 중 최소 1곳)
- [ ] Required 파라미터 누락 케이스 수동 테스트 1회 수행
- [ ] SQL Server `@required_param not supplied` 오류 재현이 되지 않음

### (c) Service: `<MODULE>/<SUBMODULE>/Services/<SubModule>/<TOBE_ID>Service.cs`

```csharp
// Repository 메서드 1:1 위임
// 비즈니스 로직이 있으면 여기서 처리
```

### (d) Controller: `<MODULE>/<SUBMODULE>/Controllers/<SubModule>/<TOBE_ID>Controller.cs`

```csharp
// Route 패턴: api/{MODULE}/{SUBMODULE}/{SubFolder}/[controller]
// {MODULE}/{SUBMODULE} = 프로젝트 모듈 (예: GEFF/GENA, GEFF/BUDG, SCFF/REGI)
// {SubFolder} = 서브모듈 폴더 (예: A, B, D, E, F)
// [controller] = ASP.NET이 Controller 클래스명에서 자동 추출
[Route("api/GEFF/GENA/A/[controller]")]
[ApiController]
[ServiceFilter(typeof(DtoContextFilterAttribute))]
public class TIA02UController : BaseApiController
{
    // 인벤토리의 모든 엔드포인트를 빠짐없이 구현. 응답은 반드시:
    //   return ApiActionResultHelper.Ok("Success", result);
    // 엑셀다운로드가 있으면 → [HttpPost("ExcelDownload")] 반환 FileStreamResult
}
```

**엔드포인트 명명표 (GC-014, 수령팀 표준 — `Save`/`Delete` 번호 없는 형태는 사용하지 않는다):**

| 액션 | 엔드포인트 | 비고 |
|---|---|---|
| 그리드 N 조회 | `SearchGrid0N` | |
| 단건 폼 조회 | `SearchForm0N` | 반환 `Form0NDto?` |
| 그리드 다건 저장 | `SaveGrid0N` | `[FromBody] List<T>` 또는 `GridSaveDto<T>` |
| 단건 저장 | `Save0N` | |
| 다건 삭제 | `DeleteGrid0N` | 삭제는 rowstate 재분기 대신 엔드포인트 분리 |
| 배치 실행 | `Batch0N` | |

- 그리드 아님(단건 헤더 조회 등)에 `SearchGrid0N`을 기계 채번하지 말 것 — 성격에 맞는 이름(`SearchForm0N` 등)을 쓴다.
- 다건 바디 바인딩 선택: 단일 동작 다건(일괄 저장·일괄 삭제) = 최상위 `List<T>`, insert/update/delete 3분할 = `GridSaveDto<T>` + `GridSaveExcuteTranProc`.

**파일 작성 후 체크:** 인벤토리의 엔드포인트 목록 == Controller Action 목록인지 확인

**csproj 등록 확인:** Wildcard include이면 추가 불필요. 명시적 include이면 추가한다.
