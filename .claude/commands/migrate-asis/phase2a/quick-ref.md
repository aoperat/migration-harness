# Phase 2a Quick-Ref — 백엔드 생성 핵심 규칙

> 상세 규칙은 `instructions.md` + `rules.md` 참조.

## 🚨 시작 전 필수 확인 — 백엔드 생성 생략 여부

SPEC 파일 맨 앞부분에 `## 백엔드 생성 여부: 생략 (출력전용)` 이 있으면 **파일을 하나도 생성하지 말고 즉시 종료**한다 (출력전용 페이지 — `phase1/quick-ref.md` "출력 전용 페이지 감지" 참조). 정상 오케스트레이션이면 이 에이전트 자체가 디스패치되지 않지만, 방어적으로 이 문구를 항상 먼저 grep한다:
```bash
grep -q "^## 백엔드 생성 여부: 생략" "{SPEC 경로}" && echo SKIP
```
`SKIP`이면 "출력전용 — 백엔드 생성 생략(SPEC 지침)"만 보고하고 종료. DTO/Repository/Service/Controller 생성 절대 금지.

`## 백엔드 생성 여부: BuildReportPayload 경량 패턴` 이면 통상 4파일을 생성하되, Repository는 **SP 호출 없이 SPEC에 명시된 파라미터 문자열만 조립**한다 (SP명·GetProc/ExcuteProc 호출 금지, 레퍼런스: `SOC005Repository.cs`).

## 📎 파일 저장 SP (KI-072)

> 파일 업로드 페이지면 ASIS `file_nm`/`file_path`(텍스트) 1:1 번역 금지. TOBE 파일서비스 **GUID(`files_id`/`woonyoung_file`)를 받아 저장**(전용 GUID 컬럼 또는 기존 `varchar` 컬럼 재활용). 조회 SP는 GUID 반환(ASIS `REPLACE(file_path,'\\IP','')` 경로 정규화는 GUID 모델에서 불필요·제거). `refs/file-upload-pattern.md` / 레퍼런스 `Repositories/D/SID006_02Repository.cs`.

## DTO 핵심 규칙

| 규칙 | 내용 |
|------|------|
| **DTO 선언 구조** | **namespace 직속 평면 선언** — 외부 컨테이너 중첩·빈 컨테이너 클래스 금지 (GC-013) |
| **허용 suffix** | `Search0NDto`, `Grid0NDto`, `Form0NDto`, `Save0NDto`(조건부), `ExcelGrid0NDto`, `Batch0NDto` (core.md 표) |
| **금지 suffix** | `DeleteDto`, `DetailDto`, `BodyDto`, `ReqDto` 등 목록 외 일체 금지 |
| `Grid01Dto` 역할 | 조회 + 저장 + 삭제 겸용 원칙 — 저장 페이로드 형상이 크게 다를 때만 `Save0NDto` 분리 |
| 모든 프로퍼티 | nullable (`string?`, `int?`) + `[JsonIgnore(...WhenWritingNull)]` |
| 한글 속성명 | 절대 금지 |
| **🚨 컬럼 영문명 원천** | **SP·테이블 실컬럼명이 column_map보다 항상 우선** (GC-007 · KI-080) — SP가 `hagbeon`/`gubun`을 반환하는데 매핑표 따라 `hakbeon`/`gb`로 선언하면 Dapper 매핑 실패로 데이터가 빈 채로 온다. DTO 작성 전 SP 최종 SELECT alias를 실측 대조 |
| **🚨 `Rowstate`** | `BaseDto`에 없음 — `_저장` SP에 `@rowstate` 파라미터가 있으면 **`Grid01Dto`에 직접** `public string? Rowstate { get; set; }` 선언 필수. 누락 시 CS1061. |
| **🚨 `Current*` 필터 프로퍼티** | `BaseDto`에 없음 — Repository param 블록에서 `dto.CurrentHagbuCd` 등 현재 컨텍스트 값을 참조하면 **`SearchDto`에 직접** 선언 필수. 누락 시 CS1061. (KI-014) |
| **🚨 SF 함수 결과 컬럼** | SP 본문이 `SF_공통_코드관리_PrintSeq조회`, `sf_*_seq*`, `SF_*_PrintSeq*` 등 **varchar 반환 SF 함수**를 호출해 만든 alias 컬럼(`seq`, `print_seq`, `tag_seq` 등)은 **반드시 `string?`** (절대 `int?` 금지). `int?`로 선언하면 Dapper 매핑 단계에서 OverflowException → 응답 직렬화 시 System.Reflection.MethodBase 직렬화 불가로 500 (KI-041). |

## Repository 핵심 규칙
- **🚨 필수 `using`**: `IDapperRepository`·`DapperContext` 등 Dapper 계약은 **`Acme.App.Dac`** 네임스페이스에 있음. **모든 `*Repository.cs` 파일 상단에 `using Acme.App.Dac;`를 반드시 포함**한다. 누락 시 `CS0246` 등 컴파일 오류가 난다.
- **SP명**: SPEC `### SP 목록`의 TOBE SP **전체 이름을 그대로** `GetProc`/`ExcuteProc`에 사용 (`차세대_` 접두). ASIS SP명 직접 사용 금지. `## DB 메타 — SP 명명 고정`만 보고 이름을 재조합·축약하지 않음 (`refs/sp-creation-rules.md`)
- SPEC SetParam 키 == param 객체 키 **1:1 완전 일치** (누락 = 런타임 오류)
- `[BaseDto 자동주입]` → `dto.CurrentSabeon` / `dto.CurrentIp` 사용
- **🚨 빈 값 전달은 SP 본문의 NULL 처리를 읽고 고른다 (KI-091 · GC-049)** — ASIS `SetParam` 은 빈 문자열을 **DBNull** 로 넘긴다. 그래서 ASIS SP 의 `IF @p IS NULL SET @p = '%'` 는 "공란 = 전체" 로 동작했다. TOBE 가 `''` 를 넘기면 이 분기를 타지 않아 **0건**이 된다(VFE004 Critical). `?? string.Empty` 를 기본 패턴으로 쓰지 않는다.
  ```csharp
  // ① SP 에 `if @p is null …` 또는 `isnull(@p, 'X') =` (X 가 '' 도 '%' 도 아님) → null 로 넘긴다
  sosog_cd = string.IsNullOrWhiteSpace(dto.SosogCd) ? null : dto.SosogCd.Trim(),
  // ② SP 가 '%' 를 기대 (`col like @p`, NULL 처리 없음) → '%' 로 넘긴다
  gubun = string.IsNullOrEmpty(dto.Gubun) ? "%" : dto.Gubun,
  // ③ 금액·수치 범위 → 0 (SP 가 0 을 '조건 없음' 으로 다룰 때)
  fr_amt = dto.FrAmt ?? 0,
  ```
  `isnull(@p, '') + '%'` 처럼 `''` 와 NULL 이 같은 결과를 내는 SP 만 `?? string.Empty` 를 써도 된다. 날짜 `char(8)` 범위(`between @fr_dt and @to_dt`)도 ① 을 따른다 — `''` 를 넘기면 기간 조건이 무너진다. scan(sp-checker Rule 31 `REPO-EMPTY-VS-NULL`, High)이 ① 위반을 검출한다.
- **🚨 DDL 전체선택 `'%'` → SP sentinel 변환**: `DDLCommCdCtrl`의 `aAll="%"`로 "전체"를 선택하면 `'%'`가 전달된다. SP 필터 조건이 `isnull(@param, '') in ('*', column)` 패턴이면 `'%'`는 매칭 실패 → **결과 0건**. Repository에서 반드시 변환한다:
  ```csharp
  // ✅ aAll="%" DDL이 있으면 반드시 변환
  param = (string.IsNullOrEmpty(dto.Param) || dto.Param == "%") ? "*" : dto.Param
  // SP 조건이 IS NULL 패턴이면: null 변환 사용
  param = (string.IsNullOrEmpty(dto.Param) || dto.Param == "%") ? (string?)null : dto.Param
  ```
  → 변환 방향은 **SP 필터 조건**을 읽고 결정한다 (`in ('*', col)` → `'*'`, `IS NULL` 분기 → `null`). (→ KI-017)
- **🚨 ASIS 라우팅 파라미터 제거**: ASIS SP는 `@type`, `@kind`, `@gubun` 등으로 다중 쿼리를 라우팅했으나 TOBE는 SP를 분리(_조회/_저장/_삭제)한다. ASIS SetParam에서 가져온 `type = "A"` 같은 라우팅 파라미터가 TOBE Repository에 잔존하면 SP 실행 오류. **TOBE SP에 `@type`/`@kind`/`@gubun` 파라미터가 없으면 Repository param 블록에서 반드시 제거**한다. (→ KI-018)
- SP명, DB명은 코드에 직접 노출 (상수로 숨기지 않음)
- **저장**: `_저장` SP 호출 — ASIS에 `@rowstate`(C/U/I 등)가 있으면 **SPEC SetParam과 동일하게 param에 포함** (`refs/sp-content-rules.md` 3절)
- **삭제**: `_삭제` SP 호출, **rowstate 없음**, foreach + ExcuteProc

### 🚨 IDapperRepository 메서드명 — 실제 사용 코드 기준으로 반드시 아래 이름만 사용

> **근거**: `00.Common\acme.app.dac\IDapperRepository.cs` 인터페이스 정의 + 기존 Repository 파일 실사용 패턴

| 용도 | 메서드명 | 실사용 예 |
|------|----------|-----------|
| 조회 (SELECT) | `GetProc<T>` | `VJA001Repository.cs`, `VJH001Repository.cs` |
| 단건 실행 (INSERT/UPDATE/DELETE) | `ExcuteProc` | `VJC003Repository.cs` |
| 트랜잭션 단건 실행 | `ExcuteTranProc` | `IDapperRepository.cs` L110 |
| **다건 저장·삭제 기본** | `ExecuteTranProcListResult` | 코드베이스 423개 Repository |
| `GridSaveDto<T>` 3분할 저장 | `GridSaveExcuteTranProc` | 코드베이스 152개 Repository |

```csharp
// ✅ 조회
await _dapRepo.GetProc<VJC003Grid01Dto>("appdb1", "appdb1.SP명", param);

// ✅ 저장/삭제 단건
await _dapRepo.ExcuteProc("appdb1", "appdb1.SP명", param);

// ✅ 다건 저장·삭제 기본 패턴 (GC-014 역전) — ExecuteTranProcListResult + 수동 커넥션 개폐 (SRA004·VEE005 표준)
if (dtoList?.Any() != true) return 0;                       // 빈 리스트 조기 반환 (필수 서두)
var saveParams = dtoList.Select(dto => new { ... }).ToList();
using IDbConnection con = await _dapperContext.CreateConnection("appdb1");
if (con.State != ConnectionState.Open) await ((SqlConnection)con).OpenAsync();
var result = await _dapRepo.ExecuteTranProcListResult(con, "appdb1.차세대_..._저장", saveParams, null, 60);
con.Close(); con.Dispose();
return result.Count > 0 ? result[0] : 0;                    // ⚠️ .Sum() 금지 — SP가 총건수 반환 시 중복 합산
```

### 🚨 List 다건 처리 패턴 주의사항

| 항목 | 내용 |
|------|------|
| **다건 저장·삭제 기본** | `ExecuteTranProcListResult` + 수동 커넥션 (위 템플릿). 전 행이 한 트랜잭션으로 묶임 |
| `foreach + ExcuteProc` | 행별 독립 커밋이라 **트랜잭션 불필요가 명확할 때만** (부분 실패 허용 배치 등) |
| 반환 | `result.Count > 0 ? result[0] : 0` — `.Sum()`은 SP가 총건수를 반환하면 중복 합산 위험 |
| **`DapperContext` 주입** | `ExecuteTranProcListResult` 실제 사용 시만 생성자에 추가. 미사용 시 주입 금지 |
| **🚨 try/catch (GC-030)** | 기본은 넣지 않음(GC-015). 쓴다면 ① 빈 catch·return만 금지 → `Debug.WriteLine($"[경고] … 실패: {ex.Message}")` 로깅 필수 ② 특정 예외(SQL `DbException`·파일 `IOException`·HTTP `HttpRequestException`/`SocketException`) 먼저 ③ 마지막 `catch (Exception ex)` 필수 ④ 예외 변수 필수. 상세 `rules/core.md` "예외 처리 작성 규칙" |

## 🚨 네임스페이스 (using) 표준

> 실제 프로젝트 파일 기준 — 임의 변형 금지

| 파일 | 표준 using |
|------|-----------|
| Controller | `using Acme.App.Common.Controllers;` `using Acme.App.Common.Dtos;` `using Acme.App.Common.Filters;` `using Acme.App.Common.Helper;` |
| Service | `using Acme.App.Common.Helper;` |
| Repository | **`using Acme.App.Dac;` (필수 — `IDapperRepository` 정의)** + 필요 시 `using Acme.App.Common.Helper;` 등 |

- **`Acme.App.Dac`** — Repository에서 **`반드시`** 포함. Helper만 넣고 Dac를 빼는 실수 금지.
- **`Acme.App.Common.Helper`** — 반드시 **단수** (`Helpers` 금지)
- namespace 선언도 동일: `namespace Acme.App.{MODULE}.{SUBMODULE}.Controllers.{SubFolder}`

## Controller Route 형식
```
[Route("api/{MODULE}/{SUBMODULE}/{SubFolder}/[controller]")]
예: [Route("api/GEFF/BUDG/D/[controller]")]
```
- `[ApiController]` + `[ServiceFilter(typeof(DtoContextFilterAttribute))]` 필수
- `BaseApiController` 상속 필수
- 모든 액션 반환: `return ApiActionResultHelper.Ok("Success", result);` (메시지 리터럴 `"Success"` 고정)
- 엔드포인트 명명: `SearchGrid0N` / `SearchForm0N` / `SaveGrid0N` / `Save0N` / `DeleteGrid0N` / `Batch0N` (sp-naming.md 표 — 번호 없는 `Save`/`Delete` 금지)
- **Service/Repository 클래스명은 반드시 `Service`/`Repository`로 끝나야 함** — Scrutor 어셈블리 스캔이 이름 suffix로 DI 자동 등록 (`Program.cs:215-217`). 어긋나면 조용히 미등록 → 런타임 DI 예외. 수동 `AddScoped` 작성 금지

## 재사용 판정 기준 — **ALL 충족 시만** 기존 파일 재사용
1. 동일한 SP를 모두 사용
2. DTO 필드 80% 이상 일치 (컬럼명 기준)
3. SubPage 구조가 동일 (MAIN-only vs MAIN+_NN)
→ 하나라도 미충족이면 **신규 생성**

## 완료 체크
- [ ] **팝업 선처리 완료** — SPEC 인벤토리에 '생성 필요' 팝업이 없거나, 메인 백엔드 생성 전에 선처리 완료
- [ ] 허용 suffix만 사용됨
- [ ] **Repository 파일에 `using Acme.App.Dac;` 존재** (`IDapperRepository` 컴파일)
- [ ] Repository param == SPEC SetParam (누락 없음)
- [ ] **Controller 클래스명 = `{TOBE_ID}Controller` (예: `JVC003Controller`)** — `[controller]`가 클래스명에 그대로 남아있지 않은지 확인
- [ ] **SPEC에 'rowstate=I' 주석 있으면 → Service 분기에 `"I"` 처리 포함** (`else` 패턴으로 "C"/"I"/"U" 모두 _저장 호출)
- [ ] 마이그레이션 로그 업데이트 **하지 않음** (Phase 3 전담)
- [ ] TODO/미구현/placeholder 없음
