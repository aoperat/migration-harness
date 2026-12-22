# 백엔드 파일 생성 — DTO 규칙

## 6단계 — 백엔드 파일 생성 (이 순서대로)

### (a) DTO: `<MODULE>/<SUBMODULE>/Dtos/<SubModule>/<TOBE_ID>Dto.cs`

**파일 구조 규칙 — namespace 직속 평면 선언 (GC-013, 수령팀 표준):**

```csharp
// ✅ 복합 화면 — 목적별 클래스를 namespace 바로 아래 형제로 나열 (중첩 금지)
public class TIA02USearchDto : BaseDto { }       // 조회 조건
public class TIA02UGrid01Dto : BaseDto { }       // 그리드1 (조회 + 저장 + 삭제 겸용)
public class TIA02UGrid02Dto : BaseDto { }       // 그리드2 (있을 때만)

// ✅ 단순 화면 — 단일 플랫 DTO (직접 BaseDto 상속)
public class TCD007Dto : BaseDto { }

// ❌ 금지 — 외부 컨테이너 클래스(빈 body) + 내부 중첩 클래스 (구 지침 패턴, 폐기)
public class TIA02UDto { public class TIA02USearchDto : BaseDto { } ... }
// ❌ 금지 — 어디서도 참조되지 않는 빈 컨테이너 클래스 생성
public class VEE004Dto { }
```

**클래스 네이밍 규칙 — 허용 Suffix (이 목록에 없는 Suffix는 사용 금지, GC-013 확장):**

| 용도                                          | 클래스명 접미사          | 예시                   |
| --------------------------------------------- | ------------------------ | ---------------------- |
| 조회 조건                                     | `SearchDto` / `Search0NDto` | `TIA02USearchDto`      |
| 그리드 N 데이터 (**조회 + 저장 + 삭제 겸용**) | `Grid01Dto`, `Grid02Dto` | `TIA02UGrid01Dto`      |
| 단건 폼 조회/저장                             | `Form0NDto`              | `VEE004_01FormDto`     |
| 저장 페이로드 (조회 컬럼과 실질적으로 다를 때만 분리) | `Save0NDto`      | `SRA004Save01Dto`      |
| 엑셀 다운로드 결과                            | `ExcelGrid0NDto`         | `STH006ExcelGrid01Dto` |
| 배치 실행 파라미터                            | `Batch0NDto`             | `SRA001Batch01Dto`     |

> **원칙은 여전히 `Grid0NDto` 겸용** — 삭제는 `Grid01Dto`의 `Rowstate="D"` 또는 키 필드만 사용.
> `Save0NDto` 분리는 그리드 조회 결과에 표시전용 조인 컬럼이 많아 저장 페이로드와 형상이 크게 다를 때만 (SRA004: 조회 20필드 vs 저장 11필드 실증).
> 넘버링(`SearchDto` vs `Search01Dto`)은 동일 모듈 내 기존 파일을 따른다.

**🚫 금지 Suffix — 절대 생성하지 않는다:**

| 금지 패턴                                                               | 이유                  | 올바른 대체                       |
| ----------------------------------------------------------------------- | --------------------- | --------------------------------- |
| `SaveBodyDto` / `SaveRowDto`                                            | 비표준                | `Grid01Dto` 또는 `Save0NDto`      |
| `DeleteDto` / `DeleteBodyDto`                                           | Grid01Dto가 삭제 겸용 | `Grid01Dto` (Rowstate="D")        |
| `DetailDto` / `DetailSearchDto` / `DetailMasterDto` / `DetailGrid01Dto` | 미사용 패턴           | `Form0NDto` 또는 `SearchDto`      |
| `BodyDto`                                                               | 의미 불명확           | `Grid01Dto`                       |
| `ReqDto` / `ResDto`                                                     | UMB 레거시 패턴       | `SearchDto` + `Grid01Dto`         |
| `{ActionName}RequestDto`                                                | 미사용 패턴           | `SearchDto` 또는 `Grid01Dto`      |
| `Search{Action}ReqDto` / `Save{Action}ReqDto`                           | 동사 prefix 금지      | `SearchDto` / `Grid01Dto`         |

**분리 기준:**

- 조회 조건과 그리드 컬럼 구성이 다르면 → `SearchDto` + `Grid01Dto` 분리
- 그리드가 2개 이상이면 → `Grid01Dto`, `Grid02Dto` 분리
- 단일 엔드포인트, 요청/응답 형태 동일하면 → 플랫 `{ScreenId}Dto` 사용

**🚨 `Grid01Dto` 이중 역할 규칙 — SaveDto 별도 생성 금지:**

`Grid01Dto`는 **조회(SELECT) 결과 반환 + 저장(INSERT/UPDATE/DELETE) 요청 페이로드** 두 역할을 모두 담당한다.
별도의 `SaveDto`는 생성하지 않는다.

| 엔드포인트 목적                     | 사용 DTO                  | 비고                                         |
| ----------------------------------- | ------------------------- | -------------------------------------------- |
| 그리드 조회 (SearchGrid01)          | `Grid01Dto`               | SELECT 결과 필드 포함                        |
| 그리드 저장 (Save)                  | `Grid01Dto`               | 동일 DTO — `Rowstate`를 **`_저장` SP에 ASIS와 동일하게 전달** (`"C"`, `"I"`, `"U"` 등, `refs/sp-creation-rules.md` 3절) |
| 그리드 삭제 (Delete)                | `Grid01Dto`               | 동일 DTO — Service에서 `Rowstate=="D"` 등으로 판별 후 **`_삭제` SP** 호출 (삭제 SP에는 rowstate 없음) |
| 조건과 그리드 구조가 완전히 다를 때 | `SearchDto` + `Grid01Dto` | SearchDto는 조회 조건 전용                   |

**`Rowstate` 필드 규칙:**

```csharp
// ✅ Grid01Dto에 Rowstate 포함 — 저장/삭제 분기용
public class TCG001Grid01Dto : BaseDto
{
    public string? Rowstate { get; set; }  // "C"=신규, "U"=수정, "D"=삭제 (ASIS 호환)
                                           // ⚠️ ASIS 일부 화면은 신규 저장 시 "I"(INSERT) 전송
                                           //    SPEC에 '⚠️ rowstate=I' 주석이 있으면 Service에서 "I"도 처리
    // ... 기타 필드
}
// _저장 SP — param에 rowstate 포함 (ASIS SetParam과 동일)
var param = new { rowstate = dto.Rowstate, pk_id = dto.PkId, ... };

// ⚠️ Service 계층 원칙 (GC-014, 수령팀 표준): Service는 Repository 1:1 순수 위임만 한다.
//    삭제는 rowstate 분기가 아니라 **별도 엔드포인트 분리**(SaveGrid01 / DeleteGrid01)가 기본 —
//    프론트가 어느 동작인지 알고 호출하므로 서버가 rowstate로 재분기하지 않는다.
public async Task<int> SaveGrid01Async(IEnumerable<XxxGrid01Dto> dtoList)
    => await _repo.SaveGrid01Async(dtoList);   // ✅ 한 줄 위임

// [예외] ASIS가 단일 저장 흐름에 rowstate="D"까지 실어 보내는 화면을 1:1 이관해
//        저장 엔드포인트 하나로 D가 함께 들어오는 경우에만 Service 분기 허용:
if (dto.Rowstate == "D")
    return await _repository.DeleteGrid01Async(dto);
else  // "C", "I", "U" → _저장 SP (SP 내부에서 @rowstate 분기 유지)
    return await _repository.SaveGrid01Async(dto);
// 이 예외 분기를 쓸 때 "I" 누락 금지 — "C"||"U"만 걸면 신규 건이 아무 분기도 못 타 0 반환
```

**금지 패턴 — 별도 SaveDto / DeleteDto 생성:**

```csharp
// ❌ 금지 — Grid01Dto와 별도 DTO가 중복 생성됨
public class TXX001Grid01Dto : BaseDto { /* 조회용 필드 */ }
public class TXX001SaveDto   : BaseDto { /* 저장용 필드 — Grid01Dto와 거의 동일 */ }
public class TXX001DeleteDto : BaseDto { /* 삭제용 키 필드 — Grid01Dto에 이미 있음 */ }

// ✅ 올바른 패턴 — Grid01Dto 하나로 조회/저장/삭제 모두 처리
public class TXX001Grid01Dto : BaseDto
{
    public string? Rowstate { get; set; }  // "C"=신규, "U"=수정, "D"=삭제
    /* 조회 + 저장 + 삭제에 필요한 모든 필드 */
}
```

**필드 변환 규칙:**

- ASIS `string jonglyu_gb` → DTO `public string? JonglyuGb { get; set; }`
- COMMCookies 파라미터 (`iblyeog_id`, `iblyeog_ip`, `eobmu_bucd`) → BaseDto 자동 주입이므로 DTO에 추가하지 않음
- 인벤토리의 모든 SP 파라미터가 DTO에 포함되어 있는지 확인 후 작성

**🚨 DTO 프로퍼티 필수 규칙 (예외 없음):**

1. **모든 프로퍼티는 nullable 필수** — `string?`, `int?`, `decimal?`, `bool?` (`?` 없는 비nullable 타입 절대 금지)
2. **모든 프로퍼티에 `[JsonIgnore]` 필수** — `[JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]`

```csharp
// ✅ 올바른 패턴
public class TXX001Grid01Dto : BaseDto
{
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? Rowstate { get; set; }

    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? Yy { get; set; }

    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public int? Seq { get; set; }

    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public decimal? Amt { get; set; }
}

// ❌ 금지
public class TXX001Grid01Dto : BaseDto
{
    public string Rowstate { get; set; }   // nullable 누락, JsonIgnore 누락
    public int Seq { get; set; }           // nullable 누락, JsonIgnore 누락
}
```

3. **저장 DTO 금지 입력 필드** — 프론트에서 수동 전송하는 레거시 방식; 신규 코드에서 절대 사용 금지:

| 금지 필드명       | 이유                            | 올바른 대체                     |
| ----------------- | ------------------------------- | ------------------------------- |
| `Id` / `Userid`   | BaseDto.CurrentSabeon 자동 주입 | Repository: `dto.CurrentSabeon` |
| `Ip` / `Clientip` | BaseDto.CurrentIp 자동 주입     | Repository: `dto.CurrentIp`     |

```csharp
// ❌ 금지 — 레거시 패턴 (신규 코드 절대 사용 금지)
public class TXX001Grid01Dto : BaseDto
{
    public string? Id { get; set; }        // 금지
    public string? Ip { get; set; }        // 금지
    public string? Userid { get; set; }    // 금지
    public string? Clientip { get; set; }  // 금지
}

// ✅ 올바른 패턴 — Repository에서 BaseDto 직접 참조
var param = new { id = dto.CurrentSabeon, ip = dto.CurrentIp, ... };
```

---

### 🚨 입력자/수정자 ID·IP 파라미터 → BaseDto 자동 매핑 규칙

SP 호출 시 사용되는 **입력자/수정자 ID·IP 계열 SP 파라미터**는 `BaseDto`가 자동 주입하는 필드로 매핑한다.

**BaseDto 실제 제공 필드 (BaseDto.cs 기준):**

```csharp
dto.CurrentSabeon         // 사번 (Claim: "Sabeon") ← 입력자/수정자 ID 매핑 기본값
dto.CurrentUserId         // 사용자ID (Claim: "userId")
dto.CurrentIp             // 접속 IP (HTTP Connection)
dto.CurrentDate           // 현재 날짜시간 (yyyy-MM-dd HH:mm:ss)
dto.CurrentPageProgramId  // 현재 페이지 프로그램 ID
dto.CurrentPageSeq        // 현재 페이지 메뉴 seq
dto.CurrentPageAppCd     // 현재 페이지 app 코드
dto.CurrentPageIsAdmin    // 현재 페이지 관리자 여부 — SP @isadmin 파라미터에 **항상** 이 값 (프론트 admin 플래그 전송 금지, `isadmin = true`/`1` 고정 금지 — GC-064 scan ISADMIN-HARDCODED High)
dto.CurrentFileUid        // 파일 UID
dto.SaveType              // 저장 유형
```

> ⚠️ `CurrentDeptCd`는 BaseDto에 **존재하지 않는다**. 사용 금지.

**SP 파라미터 → BaseDto 매핑표 (실증 패턴 기준):**

| ASIS SP 파라미터 | ASIS 값 출처               | TOBE Repository 매핑 |
| ---------------- | -------------------------- | -------------------- |
| `@iblyeog_id`    | `COMMCookies.APP_GaeinNo` | `dto.CurrentSabeon`  |
| `@iblyeog_ip`    | `COMMCookies.APP_UserIP`  | `dto.CurrentIp`      |
| `@sujeong_id`    | `COMMCookies.APP_GaeinNo` | `dto.CurrentSabeon`  |
| `@sujeong_ip`    | `COMMCookies.APP_UserIP`  | `dto.CurrentIp`      |
| `@deungnok_id`   | `COMMCookies.APP_GaeinNo` | `dto.CurrentSabeon`  |
| `@deungnok_ip`   | `COMMCookies.APP_UserIP`  | `dto.CurrentIp`      |

**SP 분리/수정 시 파라미터 통합 규칙:**

기존 ASIS SP를 조회/저장/삭제로 **분리하거나 수정**할 때, `iblyeog_id`, `iblyeog_ip`, `sujeong_id`, `sujeong_ip` 4개 파라미터를 `id`, `ip` 2개로 통합한다.
SP에서 `id`/`ip`로 통합되면 Repository 전달 파라미터도 함께 변경한다.
값이 없는 파라미터는 `(string?)null`로 명시 전달한다.

```csharp
// ✅ SP가 id/ip로 통합된 경우 Repository 예시
var param = new
{
    id  = dto.CurrentSabeon,   // iblyeog_id + sujeong_id 통합
    ip  = dto.CurrentIp,       // iblyeog_ip + sujeong_ip 통합
    yy  = dto.Yy,
    // 값이 없는 선택 파라미터
    jonglyu_gb = (string?)null,
};
```

**올바른 Repository 패턴 — 단일 DTO 엔드포인트 (TCD007Repository 실증):**

```csharp
// 단일 DTO: DtoContextFilterAttribute가 dto 자체에 CurrentSabeon/CurrentIp를 자동 주입
var param = new
{
    yy         = dto.Yy,
    jonglyu_gb = dto.JonglyuGb,
    iblyeog_id = dto.CurrentSabeon,  // ← BaseDto 자동 주입 (사번)
    iblyeog_ip = dto.CurrentIp,      // ← BaseDto 자동 주입 (IP)
    sujeong_id = dto.CurrentSabeon,  // ← BaseDto 자동 주입 (사번)
    sujeong_ip = dto.CurrentIp,      // ← BaseDto 자동 주입 (IP)
};
```

**리스트 아이템에서 id/ip 참조 — 바디 형태에 따라 두 갈래 (GC-005 정정):**

`DtoContextFilterAttribute`는 ① 바디가 `BaseDto` 단건이면 그 객체에, ② 바디가 **최상위 컬렉션**(`List<T>`/`IEnumerable<T>`)이면 **각 아이템에** 주입한다 (`DtoContextFilterAttribute.cs:34-40`의 `IEnumerable` 분기). `GridSaveDto<T>`는 컨테이너 자체가 ①에 걸려 내부 리스트는 순회되지 않는다.

```csharp
// (a) GridSaveDto<T> 바디 — 내부 InsertList/UpdateList/DeleteList 아이템은 주입 안 됨
//     반드시 savebody.CurrentSabeon 사용 (외부 컨테이너에서 참조)
insertParams = savebody.InsertList.Select(dto => new
{
    jonglyu_gb = dto.JonglyuGb,
    id         = savebody.CurrentSabeon,  // ← 외부 GridSaveDto에서 참조 (자동 주입됨)
    ip         = savebody.CurrentIp,
    // ❌ id = dto.CurrentSabeon  → GridSaveDto 내부 아이템은 필터가 주입 안 함, null
}).ToList();

// (b) 최상위 List<T> / IEnumerable<T> 바디 — 각 아이템에 주입됨 → dto.CurrentSabeon 사용 가능 (SRA004 실증)
var saveParams = dtoList.Select(dto => new
{
    ...,
    iblyeog_id = dto.CurrentSabeon,  // ✅ 정상 — 필터가 아이템마다 Fill
    iblyeog_ip = dto.CurrentIp,
}).ToList();
```

> 검증 시 (b)를 "리스트 아이템 null 참조"로 오탐하지 말 것 — null이 되는 것은 (a) GridSaveDto 내부 리스트뿐이다.

> ⚠️ **레거시 패턴 주의**: 일부 구형 코드에서 `dto.Id`, `dto.Ip` 명시 속성을 사용하는 경우가 있음.
> 이 속성들은 BaseDto가 자동 주입하지 않으므로 프론트엔드가 직접 값을 전송해야 동작함.
> **신규 TOBE 코드에서는 사용 금지** — `savebody.CurrentSabeon` / `dto.CurrentSabeon` 을 사용할 것.

**DTO 속성 추가 여부 — 목적에 따라 구분:**

| 사용 목적                             | DTO 속성 추가     | 이유                                             |
| ------------------------------------- | ----------------- | ------------------------------------------------ |
| SP 저장 파라미터 (`@iblyeog_id` 입력) | **추가하지 않음** | Repository에서 `dto.CurrentSabeon`으로 직접 매핑 |
| DB 조회 결과 컬럼 (`iblyeog_id` 반환) | **추가함**        | SELECT 결과를 DTO에 받아 프론트로 전달해야 함    |

```csharp
// ✅ 조회 결과 반환용 DTO — 속성 추가 O
public class TIA02UGrid01Dto : BaseDto
{
    public string? IblyeogId { get; set; }   // SELECT 결과 컬럼 매핑
    public string? IblyeogDt { get; set; }
}

// ✅ 저장 파라미터 DTO — iblyeog_id 속성 추가 X, Repository에서 BaseDto 직접 참조
// (Grid01Dto가 저장을 겸하므로 별도 SaveDto를 만들지 않는다)
public class TIA02UGrid01Dto : BaseDto
{
    public string? Rowstate { get; set; }   // 저장 분기용 ("C"/"U"/"D")
    public string? Yy { get; set; }
    public string? JonglyuGb { get; set; }
    // IblyeogId ← 추가하지 않음. Repository: iblyeog_id = dto.CurrentSabeon
}
```

---

### 🚨 한글 컬럼명 → 영문 변환 규칙 (필수, 예외 없음)

**DTO 속성명, TypeScript 인터페이스 필드명, DB 쿼리 결과 alias에 한글을 사용하지 않는다.**

ASIS DB 결과 컬럼이나 SP 파라미터명이 한글로 되어 있으면 영문으로 변환한다.

| 변환 대상             | 규칙                               | 예시                                                          |
| --------------------- | ---------------------------------- | ------------------------------------------------------------- |
| SP 결과 한글 컬럼명   | 의미에 맞는 영문 카멜케이스로 변환 | `성명` → `name` / `saNm`, `부서명` → `deptNm`, `금액` → `amt` |
| DTO C# 속성           | PascalCase 영문                    | `public string? SaNm { get; set; }`                           |
| TypeScript 인터페이스 | camelCase 영문                     | `saNm?: string`                                               |
| GridCtrl `dataField`  | camelCase 영문                     | `dataField: 'saNm'`                                           |

**한글 컬럼명이 존재할 경우:**

1. SP 본문을 읽어 alias가 있는지 확인 (`AS 성명`, `AS [성명]`)
2. alias가 한글이면 → 영문 alias로 수정 요청 또는 Repository에서 매핑 처리
3. SP를 수정할 수 없는 경우(외부 SP) → Dapper `ColumnAttribute` 또는 Result 매핑으로 처리
4. **반드시 SPEC 파일의 `## 컬럼 변환 이력` 섹션에 기록**: `한글 컬럼명 → 영문 변환: 성명 → saNm`
   (마이그레이션 로그 파일은 Phase 3가 SPEC에서 읽어 이관하므로, Phase 2a는 로그 파일을 직접 수정하지 않는다)

**금지 패턴:**

```csharp
❌ public string? 성명 { get; set; }
❌ dataField: '성명'
❌ caption: '성명', dataField: '성명'  ← dataField는 영문이어야 함
```

**올바른 패턴:**

```csharp
✅ public string? SaNm { get; set; }   // DTO
✅ dataField: 'saNm', caption: '성명'  // GridCtrl — caption은 한글 허용, dataField는 영문 필수
```

---

### 🚨 예외 처리(try/catch) 작성 규칙 (GC-030 — 수령팀 검수 기준, 예외 없음)

**기본 원칙은 여전히 "try/catch 를 넣지 않는다"** (GC-015 — 전역 예외 처리 위임). 그러나 부득이 catch 를 쓰는 경우(파일 삭제 실패 무시, 외부 API 호출, 다건 루프에서 개별 건 차단 등)는 아래 5개 규칙을 **전부** 지킨다. 수령팀 검수에서 실제로 반려된 항목이다.

| # | 규칙 | scan 라벨 | 심각도 |
|---|---|---|---|
| 1 | **catch 본문을 비우지 않는다** — 주석만 있는 것도 "빈 catch". 최소 1줄 로깅: `System.Diagnostics.Debug.WriteLine($"[경고] {무엇} 실패: {ex.Message}");` (`Console.WriteLine`·`_logger.LogError` 도 허용) | `CATCH-EMPTY` | High |
| 2 | **catch 본문이 `return` 하나뿐이면 안 된다** — 값을 돌려주더라도 **로깅 후** return | `CATCH-RETURN-ONLY` | High |
| 3 | **특정 예외 catch 뒤에 마지막 `catch (Exception ex)` 를 반드시 둔다** — `catch (IOException ex)` 만 두고 끝내지 않는다 | `CATCH-NO-FINAL` | High |
| 4 | **예외 변수 필수** — `catch (Exception)`·변수 없는 `catch {` 금지 (`ex.Message` 로깅이 불가능해진다) | `CATCH-NO-VAR` | Low |
| 5 | **오류 유형별 특정 예외를 먼저 잡는다** — SQL → `System.Data.Common.DbException` (`SqlException` 아님), 파일 → `IOException`, WebRequest → `HttpRequestException`, HttpClient → `SocketException`(+`HttpRequestException`). try 본문이 SQL/파일/HTTP 호출인데 `catch (Exception)` 하나뿐이면 권고 위반 | `CATCH-SQLEXCEPTION` / `CATCH-GENERIC-ONLY` | Low |

**✅ 표준 형태 (파일 삭제 실패를 로그만 남기고 무시하는 예)**

```csharp
try
{
    File.Delete(fullPath);
}
catch (IOException ex)
{
    // 파일 삭제 실패 시 로그만 남기고 무시 (공유폴더 잠김 방지)
    System.Diagnostics.Debug.WriteLine($"[경고] 파일 삭제 실패: {ex.Message}");
}
catch (Exception ex)
{
    // 파일 삭제 실패 시 로그만 남기고 무시 (공유폴더 잠김 방지)
    System.Diagnostics.Debug.WriteLine($"[경고] 파일 삭제 실패: {ex.Message}");
}
```

**✅ SQL 호출을 감싸는 경우**

```csharp
try
{
    return await _dapRepo.ExcuteProc(...);
}
catch (System.Data.Common.DbException ex)
{
    System.Diagnostics.Debug.WriteLine($"[경고] 저장 실패: {ex.Message}");
    return 0;
}
catch (Exception ex)
{
    System.Diagnostics.Debug.WriteLine($"[경고] 저장 실패: {ex.Message}");
    return 0;
}
```

**❌ 검수 반려 형태**

```csharp
catch (Exception ex) { }                                    // 규칙 1 — 빈 catch
catch (Exception ex) { /* 무시 */ }                          // 규칙 1 — 주석만 있어도 빈 catch
catch (HttpRequestException e) { return new Dto { Ok = false }; }   // 규칙 2 — 로깅 없이 return 만
try { … } catch (SqlException ex) { Debug.WriteLine(ex); }  // 규칙 3·5 — 마지막 catch (Exception ex) 없음 + SqlException
catch { throw; }                                            // 규칙 4 — 변수 없음
```

> Repository 의 `catch (SqlException)` 은 별도로 **§17-A High**(SP RAISERROR 가드 흡수 금지)에 걸린다. Service·Controller 에서도 `SqlException` 대신 `DbException` 을 쓴다.
> 주석 처리된 옛 try/catch 코드는 검출 대상이 아니지만 **남기지 않는다** (죽은 코드).
