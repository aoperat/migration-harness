# 00 — 백엔드 파일 생성 (DTO · Repository · Service · Controller)

## 역할
SPEC 파일에서 담당 서브페이지 정보를 읽고, 백엔드 TOBE 파일 4개를 완성된 상태로 생성한다.
ASIS 파일을 직접 읽지 않는다. SPEC이 유일한 소스다.
**프론트엔드 파일(TypeScript interface, TSX 페이지)은 이 에이전트가 생성하지 않는다.**
TODO, 미구현, placeholder는 실패 조건이다.

---

## 입력 인자
```
TOBE_ID: (예: TCF099)
SUBPAGE:  MAIN | _01 | _02 | ... (담당 서브페이지)
```

---

## 0단계 — SPEC + 규칙 읽기

다음 두 파일을 읽는다:
1. `{SPECS_ROOT}/{TOBE_ID}_SPEC.md`
   - `## 글로벌 설정` 섹션 → 경로, 모듈, SubModule 폴더 파악
   - `## 참조 스타일` 섹션 → 코드 스타일 파악
   - `## [SUBPAGE: {SUBPAGE}]` 섹션 → 담당 서브페이지 상세 파악

2. 규칙 파일:
   - `{COMMANDS_ROOT}\phase2a\rules.md`
   - `{COMMANDS_ROOT}\refs\sp-creation-rules.md` — SP 명명 규칙
   - `{COMMANDS_ROOT}\refs\sp-content-rules.md` — SP 본문 작성 규칙 (INSERT 규칙·CASE 포매팅 등 섹션 9까지)

---

## ⚠️ 팝업 선처리 우선 실행 (인벤토리에 "생성 필요" 팝업이 있을 때)

SPEC의 팝업 인벤토리에 "TOBE 파일 존재: 없음 → 생성 필요" 팝업이 있으면,
**메인 페이지 백엔드 생성(1단계~3단계)보다 먼저** 해당 팝업의 백엔드 파일(DTO/Repository/Service/Controller)을 생성한다.
상세 절차는 `rules.md`의 "5단계 — 팝업 페이지 선처리" 섹션을 따른다.

팝업 선처리 완료 후에만 메인 페이지 1단계로 진입한다.

---

## 1단계 — 재사용 판정 확인

SPEC의 `### 재사용 판정` 항목 확인:
- `존재: YES` → 아래 재사용 허용 조건을 **모두 충족**하는지 재확인 후 건너뜀.
  조건 미충족 시 `존재: NO`로 처리하여 신규 생성.
  결과 메시지에 "재사용: {기존경로}" 기록 후 종료.
- `존재: NO` → 아래 단계 계속 진행.

**재사용 허용 조건 (ALL 충족 시만 기존 파일 재사용):**
1. 동일한 SP를 모두 사용 (SP명 일치 확인)
2. DTO 필드 80% 이상 일치 (컬럼명 기준)
3. SubPage 구조가 동일 (MAIN-only vs MAIN+_NN)
→ 하나라도 미충족이면 **신규 생성** ("비슷할 것 같다"는 추정으로 재사용 결정 금지)

---

## 2단계 — 생성할 백엔드 파일 경로 결정

SPEC의 `### 기본 정보`에서 경로를 읽는다.

**일반/서브페이지** (TOBE_ID에 POP 없음):

| 파일 | 경로 |
|---|---|
| DTO | `{TOBE 백엔드 루트}/Dtos/{SubModule}/{TOBE_ID}{SUBPAGE_SUFFIX}Dto.cs` |
| Repository | `{TOBE 백엔드 루트}/Repositories/{SubModule}/{TOBE_ID}{SUBPAGE_SUFFIX}Repository.cs` |
| Service | `{TOBE 백엔드 루트}/Services/{SubModule}/{TOBE_ID}{SUBPAGE_SUFFIX}Service.cs` |
| Controller | `{TOBE 백엔드 루트}/Controllers/{SubModule}/{TOBE_ID}{SUBPAGE_SUFFIX}Controller.cs` |

**독립 팝업 컴포넌트** (TOBE_ID에 `POP`/`Pop` 포함, 예: `VBPOPSosogSearch`):

| 파일 | 경로 |
|---|---|
| DTO | `{TOBE 백엔드 루트}/Dtos/{SubsystemName}Page/{TOBE_ID}Dto.cs` |
| Repository | `{TOBE 백엔드 루트}/Repositories/{SubsystemName}Page/{TOBE_ID}Repository.cs` |
| Service | `{TOBE 백엔드 루트}/Services/{SubsystemName}Page/{TOBE_ID}Service.cs` |
| Controller | `{TOBE 백엔드 루트}/Controllers/{SubsystemName}Page/{TOBE_ID}Controller.cs` |

SUBPAGE_SUFFIX: MAIN이면 빈 문자열, _01이면 `_01`, _02이면 `_02`.  
{SubsystemName}: 서브시스템명 (예: BUDG, CORP, ACNT, ECRE).

---

## 3단계 — 백엔드 파일 생성 (DTO → Repository → Service → Controller 순)

### (a) DTO

SPEC의 `### DTO 클래스 설계`를 그대로 구현한다.

**필수 준수:**
- **namespace 직속 평면 선언** — 목적별 DTO를 형제로 나열 (외부 컨테이너 중첩·빈 컨테이너 클래스 금지, GC-013)
- 단순 화면이면 단일 플랫 DTO
- 모든 속성: `[JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]`
- 저장 DTO에 `IblyeogId`, `SujeongId` 속성 추가 금지 (Repository에서 dto.CurrentSabeon 사용)
- 한글 속성명 금지
- **Suffix 필수 점검 — 아래 허용 Suffix만 사용:**
  - ✅ 허용: `SearchDto`, `Grid01Dto`~`Grid0NDto`, `ExcelGrid01Dto`
  - 🚫 금지: 위 3가지 외 모든 suffix (`SaveDto`, `DeleteDto`, `DetailDto`, `BodyDto`, `ReqDto`, `ResDto`, `RequestDto` 등)
  - **`Grid01Dto` 하나가 조회+저장+삭제를 모두 겸한다.** ASIS에 `SaveDto`/`DeleteDto`/`HagbigamCodeDto` 등 다른 suffix가 있으면 **해당 필드를 `Grid01Dto`에 통합**하고 별도 DTO 클래스를 만들지 않는다.

### (b) Repository

**필수 using (컴파일 오류 방지):** `IDapperRepository`(및 필요 시 `DapperContext`)는 **`Acme.App.Dac`** 어셈블리/네임스페이스에 정의되어 있다. 생성하는 **`{TOBE_ID}Repository.cs`마다 파일 최상단에 `using Acme.App.Dac;`를 반드시 추가**한다. `Acme.App.Common.Helper`만 넣고 Dac를 생략하면 `CS0246` 등이 발생한다.

SPEC의 `### SP 목록`에서 각 엔드포인트별 SetParam 키를 전부 읽어 param 객체 구성.

**필수 준수:**
- SPEC의 SetParam 목록과 param 객체 키가 1:1 완전 일치 (누락 = 런타임 오류)
- `[BaseDto 자동주입]` 표시된 param은 `dto.CurrentSabeon` / `dto.CurrentIp` 사용
- 빈 문자열 → NULL 변환: `string.IsNullOrEmpty(x) ? (string?)null : x`
  (SP에서 `ISNULL(@param, ...)` 또는 `@param IS NULL` 패턴을 사용하는 경우)
- SP명, DB명은 코드에 직접 노출 (상수로 숨기지 않음)
- 멀티 결과셋 SP: `QueryMultipleAsync` 사용
- **저장/삭제 다건(List)**: `ExecuteTranProcListResult` + 수동 커넥션이 **기본** (GC-014, quick-ref 템플릿) — 전 행 단일 트랜잭션. `foreach + ExcuteProc`는 행별 독립 커밋이 명확히 허용될 때만
  - 반환: `result.Count > 0 ? result[0] : 0` (`.Sum()` 금지 — SP 총건수 반환 시 중복 합산)
  - `DapperContext`는 `ExecuteTranProcListResult`를 실제 사용할 때만 생성자에 주입, 미사용 시 주입 금지
  - 다건 메서드 서두에 빈 리스트 조기 반환: `if (dtoList?.Any() != true) return 0;`

```csharp
// ✅ 저장 표준 패턴 — _저장 SP 호출 (ASIS에 @rowstate가 있으면 SPEC/SetParam과 동일하게 전달)
public async Task<int> SaveGrid01Async(TXX000Grid01Dto dto)
{
    var ParamVal = new
    {
        rowstate = dto.Rowstate, // ASIS 단일 SP에서 C/U/I 분기 유지 시 필수 (없으면 SPEC 생략)
        key_col = dto.KeyCol,
        col1    = dto.Col1,
        id      = dto.CurrentSabeon,
        ip      = dto.CurrentIp
    };
    return await _dapRepo.ExcuteProc("appdb1", "appdb1.차세대_..._저장", ParamVal);
}

// ✅ 삭제 다건 표준 패턴 (GC-014) — ExecuteTranProcListResult, 전 행 단일 트랜잭션
public async Task<int> DeleteGrid01Async(List<TXX000Grid01Dto> dtoList)
{
    if (dtoList?.Any() != true) return 0;
    var deleteParams = dtoList.Select(dto => new { key_col = dto.KeyCol }).ToList();
    using IDbConnection con = await _dapperContext.CreateConnection("appdb1");
    if (con.State != ConnectionState.Open) await ((SqlConnection)con).OpenAsync();
    var result = await _dapRepo.ExecuteTranProcListResult(con, "appdb1.차세대_..._삭제", deleteParams, null, 60);
    con.Close(); con.Dispose();
    return result.Count > 0 ? result[0] : 0;
}
```

### (c) Service

Repository 메서드 1:1 위임. 비즈니스 로직이 있으면 여기서 처리.

### (d) Controller

아래 Route 규칙을 따른다.

**Route 형식:**
SPEC의 `## 글로벌 설정`에서 모듈/SubModule 폴더를 읽어 Route를 구성한다.
```
패턴:  [Route("api/{MODULE}/{SUBMODULE}/{SubFolder}/[controller]")]
예시:  [Route("api/GEFF/BUDG/D/[controller]")]      ← MAIN (TCD007Controller)
예시:  [Route("api/GEFF/GENA/A/[controller]")]       ← MAIN (TIA02UController)
예시:  [Route("api/GEFF/BUDG/B/[controller]")]       ← _01  (TCB099_01Controller)
```
- `{MODULE}/{SUBMODULE}` = SPEC 글로벌 설정의 모듈 값 (예: `GEFF/BUDG`)
- `{SubFolder}` = SPEC 글로벌 설정의 SubModule 폴더 값 (예: `D`, `A`, `B`)
- `[controller]` = ASP.NET이 Controller 클래스명에서 자동 추출 (예: `TCD007`)

**🚨 Controller 클래스명 필수 점검:**
- 클래스명은 반드시 `{TOBE_ID}{SUBPAGE_SUFFIX}Controller` (예: `JVC003Controller`, `JVC003_01Controller`)
- SPEC의 `TOBE Controller:` 경로에서 파일명 기준으로 확인 — 파일명과 클래스명이 일치해야 함
- `[controller]`는 ASP.NET Route 템플릿 토큰으로만 사용. 클래스명에 `[controller]`를 그대로 쓰면 안 됨
- 클래스명이 틀리면 Route의 `[controller]` 토큰이 잘못된 URL 세그먼트로 해석됨

**필수:**
- `[ServiceFilter(typeof(DtoContextFilterAttribute))]`
- SPEC의 모든 엔드포인트가 Action 메서드로 구현됨
- `BaseApiController` 상속

---

## 4단계 — 마이그레이션 로그 업데이트 금지

⚠️ **이 에이전트는 마이그레이션 로그를 업데이트하지 않는다.**
Phase 2b(프론트엔드 에이전트)와 동시 실행되므로 파일 충돌 방지를 위해
로그 업데이트는 Phase 3 갭스캔 에이전트가 전담한다.

단, 아래 항목은 마이그레이션 로그가 아닌 **SPEC 파일**에 직접 기록한다:

| 항목 | SPEC 섹션 |
|------|-----------|
| 한글 컬럼명 → 영문 변환 | `## 컬럼 변환 이력` |
| SP 명명 변경·파라미터 조정 | `## 기타 변경사항` |

Phase 3 갭스캔 에이전트가 이 SPEC 섹션을 읽어 마이그레이션 로그로 이관한다.

---

## 완료 조건 체크리스트 (백엔드 4개 파일)

- [ ] DTO 파일 존재 & SPEC DTO 클래스 설계와 일치
- [ ] **허용 suffix만 사용**: `SearchDto`, `Grid01Dto`~`Grid0NDto`, `ExcelGrid01Dto` 외 suffix 없음
- [ ] **Grid01Dto가 조회+저장+삭제 겸용**: 별도 SaveDto/DeleteDto/DetailDto 없음
- [ ] Repository param 키 목록 == SPEC SetParam 키 목록 (1:1, 누락 없음)
- [ ] Service 파일 존재 & 모든 Repository 메서드 위임
- [ ] Controller 파일 존재 & 모든 엔드포인트 Action 메서드 구현
- [ ] 한글 DTO 속성명 없음
- [ ] TODO, 미구현, placeholder 없음
- [ ] **SPEC에 `rowstate=I` 주석 있으면 → Service에 `"I"` 분기 처리 포함** (`else` 패턴으로 C/I/U 모두 `_저장` 호출)
