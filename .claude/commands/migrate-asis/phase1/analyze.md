# 00 — ASIS 전체 분석 + SPEC 파일 생성

## 역할
모든 ASIS 파일을 읽고 `{SPECS_ROOT}/{TOBE_ID}_SPEC.md`를 생성한다.
이 SPEC 파일이 Phase 2 생성 에이전트들의 유일한 소스가 된다.
**ASIS 파일을 직접 읽는 것은 이 에이전트만 담당한다.**

---

## 0단계 — 인자 수신
```
ASIS_ID: (예: CDB29U)
TOBE_ID: (예: TCF099)
NOTES: (예: "그리드 없이 폼 입력만 사용" 또는 "없음")
```

NOTES가 "없음"이 아닌 경우, SPEC.md 맨 앞(글로벌 설정 위)에 `## 특이사항` 섹션을 추가한다 (아래 5단계 참조).

---

## 0.5단계 — proc-mapping.json 확인 (TOBE 프로시저 존재 여부 판단)

`Read` tool로 `{COMMANDS_ROOT}\refs\proc-mapping.json`을 읽는다.  
`mappings` 배열에서 `asis_id === ASIS_ID` 인 항목을 찾는다.

### 판단 기준

| 상황 | 처리 |
|------|------|
| 항목이 없음 | proc-mapping에 미등록 → `/getmap` 실행 후 재시도 권고, 이후 단계 진행 시 TOBE proc 미존재로 간주 |
| 항목 있음 + `tobe_procs` 값 있음 | TOBE proc 이미 존재 → 2단계에서 DB 조회로 proc body 확인 |
| 항목 있음 + `tobe_procs` 비어있음 | TOBE proc 미존재 → **Phase 2c 필요** (SP 신규 생성 대상) |

### SPEC 기재

SPEC `## 글로벌 설정` 바로 아래에 다음을 추가:

```markdown
## 프로시저 매핑
- ASIS proc: {asis_procs 목록}
- TOBE proc: {tobe_procs 목록} 또는 **미존재 (Phase 2c 신규 생성 필요)**
- 담당자: {developer}
- 참조 TOBE ID: {ref_tobe_id} 또는 없음
```

> proc-mapping.json에 `tobe_module`, `tobe_submodule`, `tobe_subfolder` 값이 있으면 SPEC `## 글로벌 설정`의 모듈·경로 정보로 활용한다.

---

## 1단계 — ASIS 루트 결정 + 서브페이지 전체 목록 확보

### 1-1. 메인 파일 탐색 (2024 우선)
```
Glob: {ASIS_2024_ROOT}\**\{ASIS_ID}.aspx
Glob: {ASIS_2015_ROOT}\**\{ASIS_ID}.aspx
```
2024에 있으면 → 2024 루트 사용. 없으면 2015 사용.

### 1-2. 서브페이지 전체 목록 Glob (필수)
메인 파일 디렉터리 확정 후 즉시:
```
Glob: {확정된_디렉터리}\{ASIS_ID}_*.aspx
```
발견된 모든 번호를 기록 (예: _01, _02, _03, _04, _05, _06, _07, _11, _12, _13, _14, _15, _16, _21)

---

## 2단계 — 파일 전체 읽기

이 순서대로, 하나도 빠짐없이 읽는다:

1. `{ASIS_ID}.aspx` — 메인
2. `{ASIS_ID}.aspx.cs` — 메인 코드비하인드
3. Glob으로 발견된 모든 `{ASIS_ID}_NN.aspx` + `{ASIS_ID}_NN.aspx.cs` (번호 오름차순)

각 .aspx 파일에서 추출:
- **페이지 제목 (프로그램명)** — 아래 우선순위로 결정한다:
  1. **우선**: `appdb1.taa005m` 테이블에서 `program_id = '{ASIS_BASE_ID}'` 조회 → `program_nm` 값 사용
     ```sql
     SELECT convert(nvarchar(200), program_nm) AS program_nm FROM appdb1.taa005m WHERE program_id = 'EDC01U'
     -- ⚠️ convert(nvarchar) 필수 (KI-090): varchar 그대로 받으면 한글이 깨져 괄호 등 원문을 잃는다
     ```
     - 조회 결과가 2건 이상이면 ASIS URL과 일치하는 행의 `program_nm` 사용
  2. **Fallback**: DB 조회 실패 또는 결과 없으면 → `.aspx`의 `<caption>` 또는 `Title` 속성 값 사용
  - SPEC `### 기본 정보` → `- 페이지 제목:` 에 기재 — **괄호·특수문자 포함 원문 그대로** (SP명 프로그램명 세그먼트가 이 값을 쓴다, GC-040)
- 모든 컨트롤 (타입, ID, CodeType/P3, label)
- **숫자 전용 입력 감지** — 아래 단서 중 하나라도 해당하면 SPEC 컨트롤 목록에 `inputType=number|decimal|currency|tel` 표기:
  - `.aspx`: `onkeypress`/`onkeydown`에 숫자 필터링 JS 함수 연결 (예: `fn_OnlyNum`, `isNumber`, `keyCheck`)
  - `.aspx`: `TextMode="Number"` 또는 `type="number"` 속성
  - `.aspx`: `MaxLength` + 필드명이 금액/수량/건수/번호 등 숫자 성격
  - `.aspx.cs`: 해당 필드에 `int.Parse`, `decimal.Parse`, `Convert.ToInt32` 등 숫자 변환 사용
  - `.aspx.cs`: SP SetParam에서 해당 필드 값을 숫자형으로 전달
  - `.aspx.cs`: 유효성 검사에서 숫자 여부 체크 (`Regex`, `IsNumeric` 등)
  - **inputType 결정 기준:**
    - 순수 정수 (건수, 차수, 학번, 사번 등) → `number`
    - 소수점 포함 (성적, 비율, 평점 등) → `decimal`
    - 금액 (천단위 쉼표 필요) → `currency`
    - 전화번호/팩스 → `tel`
- 그리드 컬럼 전체 (DataField, 헤더명, 타입)
- **그리드 이벤트 전체 추출 (누락 금지)** — 아래 항목을 빠짐없이 SPEC에 기재:
  - `.aspx`: GridView의 `OnRowCommand`, `OnSelectedIndexChanged`, `OnRowDataBound`, `OnSorting` 이벤트
  - `.aspx`: GridView 내 `<asp:LinkButton>`, `<asp:HyperLink>`, `<asp:ImageButton>` CommandName/CommandArgument
  - `.aspx`: GridView 컬럼의 `<asp:TemplateField>` 안에 있는 클릭 가능한 컨트롤 (버튼, 링크, 체크박스)
  - `.aspx.cs`: `RowCommand` 핸들러 내 CommandName별 분기 (예: `"Select"`, `"Detail"`, `"Delete"`, `"Edit"`)
  - `.aspx.cs`: `SelectedIndexChanged` 핸들러 — 행 선택 시 동작 (상세 조회, 하위 그리드 리로드 등)
  - `.aspx.cs`: `RowDataBound` 핸들러 — 조건부 셀 스타일링, 합계 계산, 동적 컨트롤 가시성
  - `.aspx`: 그리드 행 클릭 시 JavaScript 호출 (`onclick`, `__doPostBack`, `grdList_Click` 등)
  - **SPEC 기재 형식:**
    ```markdown
    ### 그리드 이벤트
    #### Grid01
    - RowCommand "Select": 행 클릭 → {동작 설명} (예: 하위 Grid02 조회, 상세 팝업 열기)
    - RowCommand "Delete": 행 삭제 → SP 호출: {SP명}
    - SelectedIndexChanged: 행 선택 → {동작 설명}
    - RowDataBound: {조건부 스타일링/합계 로직 설명}
    - LinkButton "{컬럼명}": 클릭 → {동작 설명} (예: 팝업 열기, 서브페이지 이동)
    ```
- SetWindowOpen 호출 전체 (팝업 URL, 전달 파라미터, 리턴 대상)
  → `refs/popup-registry.md`의 "ASIS→TOBE 매핑표"에서 대응 componentCode 즉시 조회해 SPEC에 기재
  → 매핑표에 없으면 ASIS 팝업 .aspx.cs의 SP명을 SPEC에 기재 (신규 마이그레이션 필요 표시)
  → **신규 팝업 componentCode/파일명 결정 규칙 (필수, 재추정 금지 — SQE003_02 오명명 사고 재발방지)**:
    이 팝업을 호출하는 부모 화면이 몇 곳인지 실제로 확인한다 — 이 ASIS 화면(부모) 1곳뿐이면 **단일 부모 전용 팝업**, 여러 ASIS 화면에서 동일 팝업을 연다면(또는 향후 재사용이 명시적으로 요구되면) **범용 공용 팝업**이다.
    - **단일 부모 전용** (대다수 케이스): componentCode·파일명 모두 **부모 TOBE_ID의 다음 서브페이지 넘버링(`{부모TOBE_ID}_NN`)을 그대로 사용**한다. 의미론적 이름(예: `XxxPopYyySearch`)을 새로 짓지 않는다. 실례: `UAB011_01`/`UAB011_02`, `UAB013_01`~`_03`, `UAD004_01`, `UAE021_01`, `UAG001_01`/`_02` — 전부 부모 파일 안에서 `componentCode="{TOBE_ID}_NN"`으로 자기 자신의 서브페이지를 연다.
    - **범용 공용** (드묾 — 여러 화면이 이미 공유 중이거나 공유가 확정된 경우만): `apps/system/src/pages/common/pop/` 등 공용 위치에 의미론적 이름 사용. 실례: `SosogSearch`(202곳), `ReportPopup`(628곳), `PopMulpumNoSearch`/`PopSabeonHagbeonSearch`. **"기존 시스템에 의미론적 이름을 쓰는 공용 팝업이 있다"는 사실만으로 이 카테고리를 선택하지 않는다** — 반드시 이번 팝업도 실제로 여러 곳에서 재사용되는지를 확인한 뒤 판단한다(확인 방법: `grep -rl 'componentCode="후보명"' apps/**/*.tsx`로 호출처 개수 확인).
    - 판단이 애매하면 기본값은 **단일 부모 전용(`_NN`)**이다 — 이 규칙 확립 전 SPEC(`SQE003_02`)이 반대로 판단해 재작업이 발생한 사례가 있다.
- 툴바 버튼 가시성 (SearchVisible, SaveVisible 등)
- **폼/섹션 초기 가시성 분석 (필수)** — 아래 기준으로 SPEC의 `### 폼/섹션 초기 가시성` 섹션에 명시:
  - `Visible="False"` 또는 코드에서 `xxx.Visible = false`로 초기화된 요소 → `조회 후 표시`
  - `Visible` 속성 없거나 `Visible="True"`인 요소 → `항상 표시`
  - **특히 중요**: 폼 테이블/Panel은 항상 보이는데 그 안의 툴바만 조건부인 경우를 구분하여 기재
  - SPEC 기재 예시:
    ```markdown
    ### 폼/섹션 초기 가시성
    - 입력폼 테이블 (writeType div): 항상 표시 (ASIS Visible 속성 없음)
    - ExToolBar2 (저장/Etc 버튼): 조회 후 표시 (ASIS: Retrieve() 성공 시 Visible=true, 실패 시 false)
    - ExToolBar1 (조회 버튼): 항상 표시
    ```
- Panel/div 조건부 표시
- **입력폼 레이아웃 태그 파악** — **영역 성격 + ASIS 테이블 구조**를 함께 판단한다.
  - **조회 조건 영역** (search-box 내부) → 구조 무관, 항상 `div.form-table` 패턴
  - **데이터 영역 — 아래 조건 중 하나라도 해당** → `<table className="table table-bordered">` + `<colgroup>` + `<th scope="row">` 패턴
    - ① rowspan ≥ 2 존재
    - ② ASIS colgroup 컬럼 ≥ 6 (th/td 쌍 ≥ 3개/행)
    - ③ 행마다 컬럼 수가 달라 colspan으로 빈 td를 채우는 구조
    - ④ 같은 tr 안에 대분류 th + 소분류 th 혼재 (2계층 헤더)
  - **데이터 영역 — 위 조건 미해당** → `div.form-table` + `item-tit` / `item-cont` 패턴
  - SPEC에 아래 형식으로 반드시 기재 **(필수)**:
    ```markdown
    ### 입력폼 레이아웃 구조 — {폼 명칭}
    - ASIS 컬럼 수: N열 (colgroup 기준)
    - ROWSPAN 사용: YES/NO
    - COLSPAN 사용: YES/NO (빈 셀 fill 여부)
    - 2계층 헤더: YES/NO
    - TOBE 패턴: table / form-table
    - (table인 경우만) colgroup: [10%, 20%, 15%, ...]
    - (table인 경우만) colspan/rowspan 셀: [{행, 열, 값, 컨트롤ID/라벨}]
    ```

- **ASIS `<table>` 행·열·셀 병합 SPEC 기록 — 필수** (`refs/patterns.md` §SPEC 기록 — 규칙: HTML 발췌 + 요약 격자표 둘 다 필수, rowspan/colspan≥2 반드시 표기, 열 순서 변경 금지)
  - 검색조건·목록(Repeater/Grid 상위)·통계/요약 등 **화면 내 모든 `<table>`** 에 적용한다.
  - 각 테이블마다 **(1) `.aspx` 마크업 발췌** + **(2) 좌→우 요약 격자표**를 SPEC에 둔다. `rowspan`/`colspan` ≥ 2는 발췌 또는 표 중 하나에 **반드시** 드러나야 한다.
  - 조회 전용 `div.form-table`로 TOBE를 쓰더라도, SPEC의 **열 순서·행 순서**는 ASIS 격자표와 동일해야 한다.

- **인터랙션/이벤트 분석 — 필수** (모든 클릭·팝업 호출·키보드·포커스 이벤트 SPEC 고정)

  Phase 2b는 이 섹션만 보고 이벤트 핸들러를 생성한다. **여기서 누락된 이벤트는 TOBE에서도 누락**된다.  
  아래 ASIS 소스 패턴을 **모두** 스캔해 SPEC에 기재한다.

  **스캔 대상 (.aspx + .aspx.cs 양쪽 모두 확인):**

  | 패턴 | 위치 | 예시 |
  |------|------|------|
  | `onclick="PopUp(...)"` / `onclick="popPrint()"` | .aspx 인라인 | 달력 날짜 클릭 → 일별 상세 팝업 |
  | `string.Format("<a onclick='...'>...</a>")` | .aspx.cs 동적 생성 | `SetMonthlyScheduleTable` 내부 |
  | `OnClick="btnXxx_Click"` | .aspx ASP.NET 버튼 | `btnPrev_Click`, `btnNext_Click` |
  | `OnRowCommand`, `OnSelectedIndexChanged` | .aspx.cs Grid 이벤트 | 그리드 행 클릭/선택 |
  | `window.open(...)` | script 태그 / .cs RegisterStartupScript | 팝업 열기 |
  | `SetWindowOpen(...)` | .cs RegisterStartupScript | 사내 공통 팝업 |
  | `onkeydown`, `onblur`, `ondblclick` | .aspx / script | 엔터 검색·포커스 로직 |
  | `Response.Redirect(...)` | .aspx.cs | 페이지 이동 |

  **SPEC 기재 형식 — 필수:**
  ```markdown
  ### 이벤트/인터랙션 분석
  
  #### 달력 날짜 셀 클릭 (ASIS 소스 라인 N 참조)
  - 트리거: `<a onclick="PopUp('EDE46U_01.aspx?year={yy}&month={mm}&gb={gb}&dt={yyyyMMdd}');">`
  - 발생 위치: 달력 각 날짜 셀 (A/B/C/X 조건과 무관하게 모든 셀)
  - 전달 파라미터: year, month, gb(saeobjang_gb), dt(yyyyMMdd 정수)
  - ASIS 대상: EDE46U_01.aspx (서브페이지)
  - TOBE 대상: VJD036_01 (DynamicModal)
  - 파라미터 매핑: {year, month, gb, dt}
  - 닫기 동작: 조회 전용 팝업 → onClose 시 재조회 불필요
  - 날짜 색상 규칙: 평일=검정, 토요일=파랑, 일요일/공휴일=빨강 (ASIS `holiday_YN` 기준)
  
  #### 출력(리포트) 버튼 클릭
  - 트리거: `OnCommand="PrintCmd"` 또는 `popPrint()` JavaScript 함수
  - ASIS 로직: `showCRLandscape('GEFF/CORP/C', "CAC46P", sabeon + "," + yyMm)`
  - TOBE 로직: {리포트 경로 / ID / 파라미터}
  - 담당자 확인 필요 여부: YES/NO
  
  #### 이전/다음 달 버튼
  - 트리거: `btnPrev_Click` / `btnNext_Click`
  - ASIS 로직: `Response.Redirect("EDE46U.aspx?year={yy}&month={mm}")`
  - TOBE 로직: **페이지 이동 없이 React state 변경** (SPA 특성)
  - 비고: ASIS 주석 처리된 `calendarType` div를 보면 버튼이 원래 설계에는 있었음
  
  #### 부서원 검색 버튼 (조건부)
  - 트리거: `btnSearch_Click`
  - 조건: `COMMCookies.APP_EobmuBuCd != '11025'`
  - 팝업: `CAPopSawoen_04.aspx`
  - TOBE 대상: {기존 공통 검색 팝업 / 미사용}
  ```

  **Phase 2b 체크포인트**: SPEC `### 이벤트/인터랙션 분석`에 나열된 모든 이벤트는 TSX에 1:1로 구현되어야 한다. 하나라도 누락 금지.

- **비-입력폼 테이블 (통계/요약/결과) 레이아웃 분석 — 필수** (`refs/patterns.md` §테이블 레이아웃 보존 원칙 참조 — 유형 A 가로격자·유형 B 좌우분할, 세로목록·반응형 카드로 변형 절대 금지)
  - 대상: 입력폼·그리드·달력을 **제외한** 모든 `<table>` (예: 건수 요약, 집계표, 결과 요약, 범례표 등)
  - **ASIS 원본 구조를 그대로 보존**한다. 임의로 "세로 목록" 또는 "구분|값|비고" 패턴으로 **변형하지 않는다**.
  - 아래 정보를 SPEC에 반드시 기재:
    ```markdown
    ### 테이블 레이아웃 분석 — {테이블 명칭}
    - 위치: {본문 상단/하단/좌측/우측}
    - 분류: {통계 요약 / 집계 / 결과 요약 / 범례 / 기타}
    - 구조 유형: {유형 A — 가로 3열 격자 (헤더행+값행 교대) / 유형 B — 단일 헤더+데이터행 / 유형 C — 좌우 분할 / ...}
    - 컬럼 수: N (col width: {33%/33%/나머지} 등)
    - 행 구성: {헤더행 M개 + 값행 M개, 총 2M행} 또는 {thead 1행 + tbody N행}
    - 헤더 순서 (ASIS 원본 그대로):
      | 1행 | 항목1 | 항목2 | 항목3 |
      | 2행 | 값1   | 값2   | 값3   |
      | 3행 | 항목4 | 항목5 | 항목6 |
      ...
    - rowspan/colspan: {없음 / 있음 — [{행, 열, 값}]}
    - 좌우 분할: {NO / YES — 왼쪽 {내용}(col-lg-N) + 오른쪽 {내용}(col-lg-M)}
    - 데이터 바인딩: {SP 결과셋 N의 어떤 필드 / 집계 방식(reduce, sum, ...)}
    - 범례/부가 텍스트: {정확한 원문 그대로} 또는 없음
    ```
  - **Phase 2b는 이 섹션만 보고 동일 구조를 재현**한다. Phase 1이 SPEC에 기재하지 않으면 Phase 2b가 임의로 구조를 재해석하게 된다 (금지).

각 .aspx.cs 파일에서 추출:
- 클래스 레벨 변수 (→ DTO 필드 + SP 파라미터)
- 모든 SP 이름 (`AddService` 인자) — 분기별 전부
- **ASIS SP 원문 조회 (필수)** — SP명 확보 후 즉시 DB에서 원문 조회:
  ```sql
  SELECT OBJECT_DEFINITION(OBJECT_ID(N'appdb1.{ASIS_SP명}'))
  ```
  조회된 원문을 SPEC 해당 SP 항목의 `#### ASIS SP 원문` 코드블록에 첨부한다.
  조회 결과가 NULL이면 `-- SP 원문 조회 실패 (권한 없음 또는 미존재)` 로 표기.

- **TOBE SP 원문 조회 (0.5단계 결과에 따라 분기)** — `tobe_procs` 값이 있는 경우에만 실행:
  ```sql
  SELECT OBJECT_DEFINITION(OBJECT_ID(N'appdb1.{TOBE_SP명}'))
  ```
  조회된 원문을 SPEC 해당 SP 항목의 `#### TOBE SP 원문` 코드블록에 첨부한다.  
  이 원문을 기반으로 DTO 필드·파라미터를 확정한다 (ASIS SP 원문보다 우선).  
  `tobe_procs`가 비어있으면 이 단계를 건너뛰고 ASIS SP 원문 기반으로 진행한다.
- 모든 SetParam 키 — 조회/저장/삭제/엑셀 등 모든 분기
- rowstate/kind/type 값 → 엔드포인트 매핑
- **ROWSTATE 'I' 패턴 감지 (필수)** — SetParam 또는 조건 분기에서 `rowstate = 'I'`(INSERT) 사용 시
  → SPEC `### SP 목록`에 ASIS 동작을 명시한다. **`_저장` SP가 `@rowstate`를 유지**하면 TOBE에서도 `"I"`/`"C"`/`"U"`를 ASIS와 동일하게 전달한다 (임의로 전부 `"C"`로 통일하지 않음 — `refs/sp-creation-rules.md` 3절).
- Response.Redirect 대상
- **날짜 파라미터 포맷 분석 (SPEC 기재 필수)** — SetParam에서 날짜 필드를 어떤 형식으로 SP에 전달하는지 확인:
  - `.Replace(".", "")` 또는 `.ToString("yyyyMMdd")` 등 점(`.`) 제거 처리가 있으면 → SP가 `yyyyMMdd` 형식을 요구
    → SPEC 컨트롤 항목에 `outputFormat="yyyyMMdd"` 명시 (⚠️ Repository에서 변환 금지 — DxDateCtrl/DatePickerCtrl의 outputFormat으로 처리)
  - 처리 없이 값을 그대로 전달하면 → SP가 `yyyy.MM.dd` 형식 허용
    → SPEC 컨트롤 항목에 `outputFormat="yyyy.MM.dd"` 명시

- **DB 메타 — SP 명명 고정 (SPEC 필수, 프로시저·Repository 생성 전 단일 원천)**  
  Phase 2a·2c는 **이 섹션과 `### SP 목록`에 적힌 문자열만** 사용한다. program_id·ASIS SP명·URL·TOBE 경로만 보고 세그먼트를 **추정해 SP명을 바꾸는 것을 금지**하기 위해, Phase 1에서 DB 조회 결과를 SPEC에 **고정**한다.

  **배치**: `## 글로벌 설정`(또는 모듈 설정) **다음**, `[SUBPAGE: …]` 상세 및 `### SP 목록` **이전**에 `## DB 메타 — SP 명명 고정` 제목으로 둔다.

  **포함할 하위 구조 (템플릿 그대로 채움):**

  1. **원천 조회** — 아래 쿼리를 MCP/DB에서 실행한 **결과를 잘라 붙여** 표로 기록한다 (추측 문구 금지).

  | 단계 | 쿼리 요지 | 결과 (DB 출력 그대로) |
  |------|-----------|----------------------|
  | A | `taa005m`: `program_id = '{TOBE_ID}'` AND `app_cd = 'H'` (실제 운영 코드가 다르면 그 값) | `program_nm`, `system_cd`, `subsystem_cd`, `eobmu_cd` |
  | B | `taa003m`: A의 `system_cd`, `subsystem_cd` | `subsystem_nm` |
  | C | `taa004m`: A의 세 코드 + `eobmu_cd` | `eobmu_nm` (소분류) |
  | D | `taa002m`: A의 `system_cd` | `system_nm` |

  - A에서 **행 없음**이면: `program_id` 미등록 등으로 표시하고, **임의의 program_nm·코드로 SP명을 채우지 않는다.** 사용자/DB 등록 후 재실행 등 후속 조치를 SPEC에 명시한다.

  2. **시스템명(약칭) 확정** — ASIS SP명 첫 세그먼트를 `refs/sp-creation-rules.md` 1-2절 Step 4 **공식 매핑표(2024 명명규칙)**로 변환해 SP 두 번째 세그먼트에 쓸 **최종 약칭 한 줄**을 명시한다 (예: `산학`). 매핑: 일반_→`일반`, 산학_·연구_→`산학`, 부속_→`부속`, 공통_→`공통`, 학사_·학사행정_→`학사`, 공학_→`공학`, 학사_입시→`입학`. 🚫 `차세대_일반행정_` 등 폐기 접두사 금지 (2026-07-06 정정).

  3. **SP 6세그먼트에 넣을 문자열 (고정표)** — 기능어 제외 4요소 + 프로그램명은 **반드시 A의 `program_nm` 원문**과 일치해야 한다.

  | 순서 | 의미 | SP에 넣을 문자열 (최종 확정) |
  |------|------|------------------------------|
  | 1 | 시스템명(약칭) | (위 2에서 확정) |
  | 2 | subsystem_nm | (B 결과) |
  | 3 | 소분류 | (C의 eobmu_nm) |
  | 4 | 프로그램명 | (A의 program_nm, 축약·별칭 금지) |
  | 5 | 기능어[+인덱스] | `_조회`/`_저장`/`_삭제`/`_엑셀`/`_출력` 5종만 사용. 같은 화면에 같은 기능어 SP가 2개 이상이면 두 번째부터 `_01`, `_02` 부여 (`refs/sp-creation-rules.md` §4) |

  4. **확정 TOBE SP명 (전체 목록)** — 이 화면에서 사용하는 **모든** TOBE SP를 `appdb1.` 접두 포함 또는 생략 일관되게 **한 줄씩** 나열한다. `### SP 목록`의 TOBE SP명은 **이 목록과 완전히 동일**해야 한다.

  5. **인덱싱 결정 절차 (sp-creation-rules.md §4 표준)** — 이 화면에서 신규로 작성하는 모든 SP의 인덱스를 다음 절차로 확정한다:

     **5-1. 페이지 범위 확정** — 1단계 1-2에서 Glob한 하위페이지 목록(`{ASIS_ID}_*.aspx`) 전체를 메인페이지와 함께 **하나의 화면**으로 본다. 카운터는 메인 → `_01` → `_02` → … 순서로 끊김 없이 이어진다.

     **5-2. 기능어별 SP 수 집계** — 메인 + 모든 하위페이지의 SP를 기능어(조회/저장/삭제/엑셀/출력)별로 분류해 페이지 순서대로 나열한다.

     **5-3. 인덱스 부여** — 기능어별 독립 카운터로 첫 SP는 인덱스 없음, 두 번째부터 `_01`, `_02`, …
     ```
     예) 메인 조회 3 + _01 조회 2 + _02 조회 1
       → 조회, 조회_01, 조회_02, 조회_03, 조회_04, 조회_05
     ```

     **5-4. 기존 SP 충돌 확인** — 다음 쿼리로 기존 인덱스 사용 현황을 조회한다:
     ```sql
     exec appdb1.차세대_공통_프로시져함수명검색_조회 '{program_nm}_조회'
     exec appdb1.차세대_공통_프로시져함수명검색_조회 '{program_nm}_저장'
     -- 필요 시 _삭제 / _엑셀 / _출력 도 동일하게 조회
     ```
     - 기존 SP가 있으면 **현재 최대 인덱스 + 1**부터 부여 (중간 누락 인덱스 메우지 않음 — §4-4-2)
     - 첫 번째 SP(인덱스 없음)가 누락된 화면은 §4-4-3 규칙 적용

     **5-5. TAB / 의미 접미사 변형** — 탭이 4개 이상이고 각 탭이 독립 데이터 영역인 경우에만 `_TAB{탭명}_` 변형(§4-5) 허용. 단순 코드/참조 조회 보조 SP에 한해 `_조회_{의미접미사}` 변형(§4-6) 허용. 의문 시 기본 규칙(§4-1) 우선.

     **5-6. 확정 결과 기재** — 위 5-1~5-5 결과를 4번 항목의 "확정 TOBE SP명 (전체 목록)"에 그대로 반영한다. Phase 2a·2c는 이 목록만 사용한다.

- **ASIS → TOBE SP 변환 분석 (SPEC 기재 필수)** — 위 **DB 메타**를 먼저 작성한 뒤, 추출된 SP마다 아래를 분석하여 SPEC `### SP 목록`에 기재:
  1. **TOBE SP명** (`refs/sp-creation-rules.md` 1장·1-2절 적용):
     - **패턴**: `차세대_{시스템명(약칭)}_{subsystem_nm}_{소분류}_{프로그램명}_{기능어}` (6세그먼트)
     - **조합에 사용하는 문자열은 오직 위 `## DB 메타 — SP 명명 고정`의 고정표와 확정 목록뿐**이다. 같은 절차를 머릿속으로 다시 해석해 다른 철자의 SP를 만들지 않는다.
     - 상세 DB 조회 절차는 `refs/sp-creation-rules.md` 1-2절 — Phase 1은 그 **결과를 메타 섹션에 이미 기록**했어야 한다.
     - 기능어 표준화 (`_등록`/`_생성` → `_저장`, `_레포트` → `_출력`, `_EXCEL` → `_엑셀`)
     - `@rowstate`로 분기하는 단일 ASIS SP → TOBE에서 **조회/저장/삭제 3종만** (`refs/sp-creation-rules.md` 3절):
       - `@rowstate = 'S'` **단일 조회 분기**만 → `차세대_..._조회` (**시그니처에 `@rowstate` 없음**)
       - **조회용 rowstate 분기가 2개 이상**(예: `'A'`/`'B'`/`'C'`로 서로 다른 결과셋·집계·목록 구분) → `차세대_..._조회` (**`@rowstate char(1)` 필수 파라미터 유지**, ASIS 분기 본문 그대로 이관). SPEC `### SP 목록`에 `rowstate 유지 (분기: A/B/C)` 명시 — Repository가 모든 호출에서 rowstate 명시 전달(메인 'A', 서브 'B'/'C'), 누락 시 500/KI-007
       - `@rowstate = 'C'/'U'/'I'` 등 **저장용 분기 전부** → `차세대_..._저장` (**ASIS와 동일하게 `@rowstate` 파라미터·IF 분기 유지**)
       - `@rowstate = 'D'` 본문만 → `차세대_..._삭제` (**시그니처에 `@rowstate` 없음**)
       - `@rowstate = 'E'(이관)`, `'T'(수령)` 등 **Etc 버튼 전용 분기** → `_저장` SP 안의 `IF @rowstate = 'E' … IF @rowstate = 'T' …` 분기로 포함. **`_이관`, `_수령` 등 임의 기능어 SP 생성 절대 금지** (`refs/sp-creation-rules.md` §3-1)
     - **허용 기능어는 `_조회`, `_저장`, `_삭제`, `_엑셀`, `_출력` 5종뿐** — SPEC `## DB 메타 — SP 명명 고정`의 확정 목록도 이 5종 기준으로만 작성한다
     - **인덱스 부여**: 메인페이지와 모든 하위페이지를 하나의 화면으로 묶어, 기능어별 독립 카운터로 부여한다 (`refs/sp-creation-rules.md` §4):
       - 첫 번째 SP: 인덱스 없음 (예: `..._조회`)
       - 두 번째부터: `_01`, `_02`, … 두 자리 0패딩 순차 증가
       - 카운터는 메인 → `_01` → `_02` → … 페이지 순서로 끊김 없이 이어진다
       - 기능어별로 별도 카운터 (조회/저장/삭제/엑셀/출력 각각 독립)
       - 상세 절차는 `## DB 메타 — SP 명명 고정` 의 5번 항목(인덱싱 결정 절차) 참조
  2. **파라미터 변환 분류** — SetParam 키마다 아래 태그를 SPEC에 표기:
     - `@id`, `@ip`, `@iblyeog_id`, `@deungnok_id`, `@sujeong_id`, `@iblyeog_ip`, `@deungnok_ip`, `@sujeong_ip` → `[BaseDto 자동주입]`
     - `@rowstate` → **`_저장` SP 호출 시 [직접 매핑] 또는 DTO `Rowstate`로 전달** / 단일 분기 `_조회`·`_삭제` SP에는 해당 파라미터 없음 (본문만 S·D 분기) / **조회 분기가 2개 이상이면 `_조회`에도 `@rowstate` 필수 유지 → [직접 매핑]으로 전달** (`refs/sp-creation-rules.md` 3절)
     - SP 내 `ISNULL(@param, ...)` 또는 nullable 검색 조건 (선택적 필터) → `[null 변환 필요]`
     - 나머지 → `[직접 매핑]`
  3. **반환 타입 결정**:
     - SELECT SP → `IEnumerable<{TOBE_ID}Grid0NDto>` 또는 `IEnumerable<{TOBE_ID}ExcelGrid0NDto>`
     - INSERT/UPDATE/DELETE SP → `Task<int>`
- **저장/삭제 유효성 검증 추출** — `btnSave_Click`, `btnDelete_Click` 핸들러에서:
  - 필수 입력 체크 (`if (string.IsNullOrEmpty(...))`) → SPEC 컨트롤 목록에 `Required=True` 표기
  - 권한/상태 분기 로직 → SPEC `### 저장/삭제 처리 흐름` 섹션에 기재
- **페이지 초기 로드 동작 추출** — `Page_Load` 핸들러에서:
  - 컨트롤 초기값 세팅 (날짜 범위, 드롭다운 기본값, 텍스트박스 기본값) → SPEC에 초기값으로 기재
  - 자동 조회 여부: `Search: X` 화면에서 Page_Load 내 조회 함수 호출 → `### 페이지 초기 로드 동작` 섹션에 기재
- **DDL 드롭다운 전체 추출 (필수)** — 두 가지 패턴을 모두 찾아 기록한다:

  **패턴 A — `.aspx` 태그 P1/P2/P3 속성 직접 선언 (`selectType="p"` 대상):**
  - `<cc1:ExDropDownList id="..." P3="C57" P2="1" P1="4" />`
  - `<cc1:ExDropDownList id="..." P1="TBG001M" P2="13%" CodeType="_일반" />` (장학코드)
  - 추출 값: 컨트롤 ID, P1, P2, P3, CodeType, pType (TBG001M이면 `"AN"`)
  - **SPEC `selectType` 컬럼에 `p`로 기재**

  **패턴 B — `.aspx.cs` `SetDDL()` 함수 호출 (`selectType="c"` 대상):**
  - `COMMCommon.SetDDL(컨트롤, P1, P2, P3, P4, ...)` — P1=aSystemCd, P2=aTableNm, P3=aTableColumn, P4=aCd1
  - `COMMDxControl.SetDDL(...)` / `ADFFCommon.SetDDL(...)` — 동일 구조
  - 추출 값: 컨트롤 ID, P1→aSystemCd, **P2→aTableNm (값 그대로 기록, 예: `"TAA020M"`)**, P3→aTableColumn, P4→aCd1
  - ⚠️ `aTableNm`은 P2 값을 **그대로** 기록한다. SP명에서 추출하거나 `"COMM"` 등 임의값 사용 금지.
  - **SPEC `selectType` 컬럼에 `c`로 기재**

  - **SPEC에 `### DDL 공통코드 목록` 섹션으로 기재 (아래 SPEC 포맷 참조)**

  > ⚠️ **CheckBoxList / RadioButtonList 제외 규칙**:
  > ASIS `CheckBoxList` 또는 `RadioButtonList`가 `GetCommCodeList` / `SetDDL`로 항목을 로드하더라도,
  > **`### DDL 공통코드 목록`에 포함하지 않는다.**
  > 이 컨트롤들은 TOBE에서 `CheckboxCtrl` / `RadioboxCtrl`로 변환되며,
  > data 로드 방식은 `### 검색 조건 컨트롤` 또는 `### 데이터 입력 컨트롤` 섹션에 아래 형식으로 명시한다:
  > ```
  > - chk근로요일: CheckboxCtrl label="근로요일" | data: GetCommCodeList("U59") | 선택값 콤마 구분 저장
  > ```

---

## 3단계 — TOBE 참조 스타일 수집

같은 모듈 기존 TOBE 파일에서 각 1개씩 읽어 코드 스니펫 추출한다.

**참조 파일 선택 기준 (우선순위 순서대로 시도):**
1. 같은 SubModule 디렉토리 내 수정일 가장 최근 파일
2. 없으면 상위 모듈 전체에서 수정일 가장 최근 파일
3. 없으면 해당 섹션 `(참조 파일 없음 — SKIP)` 으로 명시하고 건너뜀

**백엔드 루트 결정 (2가지 패턴이 공존):**
프로젝트마다 폴더 구조가 다르므로, 아래 두 Glob을 순서대로 시도하여 결과가 있는 쪽을 사용한다:
1. `{MODULE}/{SUBMODULE}/Controllers/**/*.cs` (직접 하위 — 예: `GEFF/GENA/Controllers/`)
2. `{MODULE}/{SUBMODULE}/Acme.App.{MODULE}.{SUBMODULE}/Controllers/**/*.cs` (중첩 — 예: `GEFF/BUDG/Acme.App.GEFF.BUDG/Controllers/`)

> `{MODULE}/{SUBMODULE}`는 ASIS 디렉터리 구조에서 파악한 모듈 경로 (예: `GEFF/BUDG`, `SCFF/REGI`, `ADFF/COMM`).
> `GEFF/` 뿐 아니라 모든 도메인(SCFF, ADFF, ECFF, 10.System 등)에 동일 규칙 적용.

```
-- 백엔드 (위 두 패턴 중 결과가 있는 쪽 사용):
Glob: {BACKEND_ROOT}/Controllers/**/*.cs   → 1개 읽기
Glob: {BACKEND_ROOT}/Repositories/**/*.cs  → 1개 읽기
Glob: {BACKEND_ROOT}/Services/**/*.cs      → 1개 읽기
Glob: {BACKEND_ROOT}/Dtos/**/*.cs          → 1개 읽기

-- 프론트엔드:
Glob: 80.Client/acme.app.client/apps/{MODULE}/{SUBMODULE}/src/pages/**/*.tsx  → 1개 읽기
Glob: 80.Client/acme.app.client/apps/{MODULE}/{SUBMODULE}/src/interfaces/**/*.ts → 1개 읽기
```
이 스니펫들을 SPEC의 `## 참조 스타일` 섹션에 그대로 포함한다.
확정된 `{BACKEND_ROOT}` 경로를 SPEC의 `## 글로벌 설정 > TOBE 백엔드 루트`에 기록한다.

---

## 4단계 — TOBE SubModule 폴더명 결정

기존 파일의 경로에서 서브폴더 문자(A, B, C, F 등)를 확인한다:
```
GEFF/ACNT/Controllers/F/  → SubModule 폴더: F
GEFF/GENA/Controllers/A/  → SubModule 폴더: A
```
없으면 ASIS 디렉터리 마지막 세그먼트를 사용.

---

## 5단계 — SPEC.md 생성

**파일 경로:** `{SPECS_ROOT}/{TOBE_ID}_SPEC.md`

### SPEC.md 포맷 (이 형식을 정확히 따른다)

```markdown
# {TOBE_ID} Migration SPEC
생성일시: {YYYY-MM-DD HH:mm}
ASIS_ID: {ASIS_ID}
TOBE_ID: {TOBE_ID}
ASIS 루트: {2024 또는 2015}
ASIS 경로: {절대 경로}

---

## 특이사항

> (NOTES가 "없음"이면 이 섹션을 생략한다)
> NOTES가 있으면 아래와 같이 기재한다:
>
> **요청자 지시:** {NOTES 원문 그대로}
>
> **적용 방향:** {NOTES를 어떻게 구현에 반영할지 1~3문장으로 설명}

---

## 글로벌 설정

- 모듈: {예: GEFF/ACNT}
- SubModule 폴더: {예: F}
- TOBE 백엔드 루트: {예: GEFF/ACNT/Acme.App.GEFF.ACNT}
- TOBE 프론트 루트: {예: 80.Client/acme.app.client/apps/GEFF/ACNT/src}
- 인터페이스 루트: {예: 80.Client/acme.app.client/apps/GEFF/ACNT/src/interfaces}  ← 화면 전용은 apps/ 하위, 공통/팝업은 packages/lib/interface/

---

## 서브페이지 목록

MAIN, _01, _02, _03, _04, _05, _06, _07, _11, _12, _13, _14, _15, _16, _21

(Glob으로 발견된 실제 목록. MAIN은 항상 포함)

---

## 참조 스타일

### Controller 패턴
```csharp
(기존 Controller 파일에서 발췌한 클래스 구조 스니펫 — Route, ServiceFilter, 메서드 예시)
```

### Repository 패턴
```csharp
(기존 Repository 파일에서 발췌 — DapperRepository 주입, GetProc 호출 예시)
```

### Service 패턴
```csharp
(기존 Service 파일에서 발췌)
```

### DTO 패턴
```csharp
(기존 Dto 파일에서 발췌 — BaseDto 상속, JsonIgnore 속성 예시)
```

### TSX 패턴
```tsx
(기존 .tsx 페이지에서 발췌 — import 구조, GridCtrl 사용 예시, api.post 호출 예시)
```

### TypeScript 인터페이스 패턴
```typescript
(기존 .ts 인터페이스에서 발췌)
```

---

## [SUBPAGE: MAIN]

### 기본 정보
- ASIS 파일: {ASIS_ID}.aspx / {ASIS_ID}.aspx.cs
- 페이지 제목: {Title 값}
- 페이지 타입: 일반목록 | 팝업(PopUp.Master 사용 시)
- TOBE TSX: {TOBE 프론트 루트}/pages/{SubModule}/{TOBE_ID}.tsx
- TOBE Controller: {TOBE 백엔드 루트}/Controllers/{SubModule}/{TOBE_ID}Controller.cs
- TOBE Service: {TOBE 백엔드 루트}/Services/{SubModule}/{TOBE_ID}Service.cs
- TOBE Repository: {TOBE 백엔드 루트}/Repositories/{SubModule}/{TOBE_ID}Repository.cs
- TOBE DTO: {TOBE 백엔드 루트}/Dtos/{SubModule}/{TOBE_ID}Dto.cs
- TOBE Interface: {인터페이스 루트}/{SubModule}/{TOBE_ID}.ts

### DTO 클래스 설계
```
{TOBE_ID}Dto (컨테이너 — BaseDto 미상속)
  {TOBE_ID}SearchDto : BaseDto       ← 조회 조건 (검색 폼 필드)
  {TOBE_ID}Grid01Dto : BaseDto       ← 그리드1 (조회 + 저장 + 삭제 겸용, Rowstate 포함)
  {TOBE_ID}Grid02Dto : BaseDto       ← 그리드2 결과 (있을 때)
  {TOBE_ID}ExcelGrid01Dto : BaseDto  ← 엑셀 다운로드 (있을 때)
```
(단순 화면이면: `{TOBE_ID}Dto : BaseDto` 단일 플랫)

> **허용 suffix: `SearchDto`, `Grid01Dto`~`Grid0NDto`, `ExcelGrid01Dto` — 이 외의 suffix(SaveDto, DeleteDto, DetailDto, BodyDto 등)는 생성 금지**

### SP 목록 (엔드포인트 1개당 1항목)

> **SP 작성 원칙**: ASIS SP명과 TOBE SP명을 함께 기재하고, 각 파라미터에 변환 규칙 태그를 붙인다.
> Phase 2a(백엔드 생성) 에이전트는 ASIS 파일을 읽지 않으므로, 이 섹션이 SP 구현의 유일한 소스가 된다.

#### 엔드포인트: {EndpointName}
- ASIS SP: appdb1.{ASIS_SP원본명}
- TOBE SP: appdb1.차세대_{변환된_SP명}  ← sp-creation-rules.md 명명 규칙 적용 결과
- SP 분리: 단일 SP 유지 | @rowstate 단일 ASIS SP → `_조회`(S)·`_저장`(C/U/I·**rowstate 유지**)·`_삭제`(D) — 이 엔드포인트가 무엇인지 명시 (`refs/sp-creation-rules.md` 3절)
- DB: appdb1
- 반환 타입: IEnumerable<{TOBE_ID}{DTO명}> | Task<int>
- API URL: /api/{MODULE}/{SUBMODULE}/{SubFolder}/{TOBE_ID}/{EndpointName}
  (예: /api/GEFF/GENA/A/TIA02U/SearchGrid01)
  ⚠️ **API URL에 `[controller]` 토큰을 쓰지 않는다. 반드시 실제 TOBE_ID 값을 기재한다.**
  (❌ 잘못된 예: /api/GEFF/GENA/A/[controller]/SearchGrid01)
  (✅ 올바른 예: /api/GEFF/GENA/A/TIA02U/SearchGrid01)
- 파라미터 변환:
  | ASIS @param | 변환 규칙 | TOBE Repository 코드 |
  |---|---|---|
  | @id | [BaseDto 자동주입] | `id = dto.CurrentSabeon` |
  | @ip | [BaseDto 자동주입] | `ip = dto.CurrentIp` |
  | @rowstate | **`_저장` SP: [직접 매핑]** `rowstate = dto.Rowstate` (ASIS 동일) / **`_조회`·`_삭제` SP: 해당 파라미터 없음** | — |
  | @yy | [직접 매핑] | `yy = dto.Yy` |
  | @fr_dt | [null 변환 필요] | `fr_dt = string.IsNullOrEmpty(dto.FrDt) ? (string?)null : dto.FrDt` |
  | @cheoli_dt | [직접 매핑] | `cheoli_dt = dto.CheoliDt` ← ASIS `.Replace(".", "")` → DxDateCtrl `outputFormat="yyyyMMdd"`으로 처리. Repository 변환 금지 |
  (실제 SetParam 키 전부 행으로 추가)
  > ⚠️ **날짜 포맷 처리 원칙**: ASIS에서 `.Replace(".", "")` 또는 `.ToString("yyyyMMdd")`로 처리한 날짜 파라미터는
  > Repository에서 문자열 변환하지 않는다. 대신 SPEC 컨트롤 항목에 `outputFormat="yyyyMMdd"` 명시 → 프론트엔드에서 처리.
- 응답 컬럼:
  | DB 컬럼 | DTO 속성 | TS 필드 | 타입 | 캡션 |
  |---|---|---|---|---|
  | {db_col} | {PropName} | {fieldName} | string\|int\|decimal\|DateTime | {한글명} |
  (엑셀 전용 SP는 "엑셀 다운로드용 — 프론트 렌더링 없음" 으로 기재)
- ASIS SP 원문:
  ```sql
  {DB에서 조회한 ASIS SP 원문 전체}
  ```
  > SP 원문이 없으면 Phase 2a(백엔드 생성) 에이전트가 테이블명을 추측하게 되므로 반드시 첨부한다.

(SP 개수만큼 반복)

### 그리드 컬럼 정의

#### Grid01
| dataField | caption | type | 비고 |
|---|---|---|---|
| {camelCase} | {한글헤더} | text\|date\|number\|currency\|hyperlink\|checkbox | {예: onLinkClick → open _01} |

### 그리드 이벤트

#### Grid01
- {이벤트타입} "{CommandName/트리거}": {동작 설명} → TOBE: {onLinkClick | onRowClick | onChanged 등}
  (ASIS .aspx/.aspx.cs에서 추출한 모든 그리드 이벤트를 빠짐없이 기재)

### 툴바 버튼
- Search: O/X → handleSearch()
- New: O/X → handleNew() | {동작: open _01 or reset form}
- Save: O/X → handleSave()
- Delete: O/X → handleDelete()
- List: O/X → navigate back
- Print: O/X → ReportPopup | ASIS리포트명: {name} → TOBE리포트명: {PL 리포트 칸 TOBE명, 없으면 {TOBE_ID}P / 여러 개면 ASIS 순서대로 {TOBE_ID}P, {TOBE_ID}P_01, _02 … (결번 압축)} | path: {module}  ← ASIS명 유지 금지, '배포명 확인 필요'로 유보 금지 (GC-065)
- Etc1: O/X → {실제 동작 설명}
- Etc2: O/X → {실제 동작 설명}

> **⚠️ Search: O/X 판단 기준 (반드시 ASIS 패턴 그대로 따를 것)**
>
> | ASIS 패턴 | Search 값 |
> |---|---|
> | `btnSearch_Click` 핸들러 존재 또는 ExToolBar에 Search 버튼 | `O` |
> | `Page_Load`에서 직접 데이터 로드 함수 호출, 검색 버튼 없음 | `X` |
>
> **`Search: X` → 검색 조건 컨트롤 섹션에 아래 문구를 그대로 기재한다:**
> ```
> 검색 폼 없음 — 페이지 로드 시 전체 데이터 자동 조회 (ASIS Page_Load 패턴)
> ```
> **⚠️ TOBE에 조회 버튼을 추가하거나 search-box를 생성하도록 권장하는 문구를 절대 작성하지 않는다.**
> ASIS에 없는 기능을 TOBE에서 임의로 추가하는 것은 ASIS 충실도 위반이다.

> **Search: X 화면 SPEC 필수 기재**: `초기 자동 조회: {조회 함수명} (Page_Load 패턴)`  
> → TOBE 구현: `useEffect(() => { handleSearch(); }, [])` 자동 호출  
> → `search-box` 미생성, 조회 버튼 미추가

### 페이지 초기 로드 동작

> `Page_Load`에서 일어나는 초기화 로직을 기재한다.

- 초기 조회: {Search: X인 경우 Page_Load에서 호출되는 조회 함수명 및 조건 설명} | 없음
- 컨트롤 초기값:
  - {controlId}: {초기값 로직} (예: `DateTime.Now.ToString("yyyy")`, `SCFFCommonHelper.getYyHaggi(...)`)
- 권한/세션 초기화: {설명} | 없음
- 기타 초기화 로직: {설명} | 없음

### 폼/섹션 초기 가시성 ← **필수 섹션 (생략 금지)**

> 2단계에서 분석한 `Visible` 속성 결과를 여기에 반드시 기재한다.  
> 이 섹션이 없으면 Phase 3에서 ASIS 재분석이 발생하므로 Phase 1에서 반드시 작성한다.  
> ASIS에 `Visible` 속성 자체가 없는 컨트롤은 "항상 표시"로 명시한다.

- {섹션/컨트롤명} ({ASIS 요소 ID 또는 설명}): 항상 표시 | 조회 후 표시
  - 항상 표시: ASIS `Visible` 속성 없음 또는 `Visible="True"`
  - 조회 후 표시: ASIS `Visible="False"` 또는 코드에서 `.Visible = false` 초기화 → 조건 충족 시 `true`
- {예시}
  - 검색 폼 (search-box): 항상 표시
  - 입력 폼 (writeType div): 항상 표시 | 조회 후 표시
  - ExToolBar2 (저장/삭제 버튼 툴바): 항상 표시 | 조회 후 표시

### 저장/삭제 처리 흐름

> `btnSave_Click`, `btnDelete_Click` 핸들러의 유효성 검증 및 처리 순서를 기재한다.

#### 저장
- 필수 입력 검증: {controlId} — {검증 조건} (예: "IsNullOrEmpty(txt_Yy.Text) → 오류 메시지")
- 처리 순서: {단계별 설명} (예: "1. 유효성 체크 → 2. SP 호출 → 3. 성공 시 그리드 리로드")
- 성공 후 동작: {설명} (예: 그리드 재조회, 폼 초기화, navigate back)
- 없음 (Save 버튼 없는 화면)

#### 삭제
- 삭제 조건: {설명} (예: "그리드 선택 행 필수", "상태 코드 X일 때만 삭제 가능")
- 처리 순서: {단계별 설명}
- 없음 (Delete 버튼 없는 화면)

### 검색 조건 컨트롤 (search-box 영역)
- {controlId}: {컴포넌트타입} label="{한글}" | CodeType={코드타입} | {기타 속성} | inputType={number|decimal|currency|tel} (숫자 전용일 때만)

> **⚠️ 연도(yy) 입력 컨트롤 타입 결정 규칙 — 3가지 경우를 반드시 구분한다**
>
> **경우 1 — ASIS에 날짜 선택기 컨트롤(ExCalendar, ExDatePicker, dpk* 접두 컨트롤)가 있는 경우:**
> → TOBE: **DxDateCtrl** (날짜 선택기 → 날짜 선택기)
>
> **경우 2 — ASIS에 TextBox로 yy 입력 + haggi(학기) 입력이 함께 있는 경우 (학사 맥락):**
> → TOBE: **DxDateCtrl(yy) + DDLCommCdCtrl(haggi, E82)**
> ```
> - txt_Yy: DxDateCtrl label="학년도-학기" | displayFormat="yyyy" outputFormat="yyyy" | (txt_Haggi와 단일 라벨로 묶음)
> - txt_Haggi: DDLCommCdCtrl | selectType="p" P1="10" P3="E82" P6={ASIS 학기옵션 따라 Y/N/%} | 값=app_cd1 | (txt_Yy와 단일 라벨로 묶음)
> ```
> - 초기값은 `SCFFCommonHelper.getYyHaggi(sosogCd, eobmuGb)` 호출로 설정 (SPEC의 SP 분석 참고해 eobmuGb 코드 결정)
> - 라벨: `학년도-학기` (단일), `학년도` (단독) — `년도` 표기는 학사 맥락에서 **절대 금지**
> - **Phase1은 ASIS 학기 옵션을 보고 `P6` 값을 SPEC에 명시한다**: 정규학기(1·2)만 → `P6="Y"`, 계절학기(하계·동계)만 → `P6="N"`, 전체 → `P6="%"`. 값(value)=`app_cd1`(1학기=1·2학기=2·하계=3·동계=4) — `comm_cd`/`sebu_cd` 아님 (학기 표준 변경 2026-06).
>
> **경우 3 — ASIS에 TextBox로 연도만 단독 입력 (haggi 없음, 비학사 맥락):**
> → TOBE: **TextCtrl** (단순 텍스트 입력 유지 — DxDateCtrl 변환 금지)
> ```
> - txt_Yy: TextCtrl label="연도" | type="number" maxLength={4}
> ```
> ⚠️ **판단 기준**: ASIS에서 `.aspx`의 컨트롤이 `<asp:TextBox>` 계열이고, 같은 행/조건에 학기(haggi) 입력이 없으면 경우 3으로 판단한다.
> DxDateCtrl은 **날짜 선택기**이다 — 연도 단독 숫자 입력에 캘린더 UI를 적용하지 않는다.

### 데이터 입력 컨트롤 (search-box 미적용 영역)
- {controlId}: {컴포넌트타입} label="{한글}" | {속성} | inputType={number|decimal|currency|tel} (숫자 전용일 때만)

### 팝업 호출
1. ASIS 팝업 URL: {url}
   componentName: {GEFF/ACNT/F/TCF099_01 형식}
   trigger: {행클릭 | 버튼클릭 | 하이퍼링크클릭}
   searchParams: { {key}: {값 출처} }
   onClose 반환: { {field1}, {field2} }
   onClose 적용: { {state1} = result.{field1} }

### DDL 공통코드 목록
> ASIS `.aspx` / `.aspx.cs`에서 추출한 모든 DDL. 생성 에이전트가 DDLCommCdCtrl props를 정확히 설정하는 데 사용한다.
> ⚠️ ASIS `CheckBoxList` / `RadioButtonList`는 공통코드를 사용하더라도 **이 목록에 포함하지 않는다.**
> → `### 검색 조건 컨트롤` / `### 데이터 입력 컨트롤` 섹션에 `CheckboxCtrl` / `RadioboxCtrl`로 기재할 것 (controls.md 참조)

| 컨트롤ID | 위치 | selectType | P1/aSystemCd | P2/aTableNm | P3/aTableColumn | P4/aCd1 | aAll | pType | 비고 |
|---|---|---|---|---|---|---|---|---|---|
| {ddlDaehagGb} | 검색 | p | 4 | 1 | C57 | - | % | - | ExDropDownList P3="C57" P2="1" P1="4" |
| {ddlJanghagCd} | 검색/입력폼 | p | TBG001M | 13% | - | - | % | AN | ExDropDownList P1="TBG001M" P2="13%" |
| {ddlJigeubGb} | 입력폼 | c | COMM | TAA020M | COMM_CD | D27 | - | - | SetDDL("COMM","TAA020M","COMM_CD","D27") |

> `selectType="p"` 항목: P1/P2/P3 컬럼을 사용. `aSystemCd`/`aTableNm`/`aTableColumn` 컬럼은 `-`로 표시.
> `selectType="c"` 항목: `aSystemCd`/`aTableNm`/`aTableColumn`/`aCd1` 컬럼 사용. P1/P2/P3 컬럼은 `-`로 표시.
> ⚠️ `selectType="c"` 항목에서 `aTableNm`은 SetDDL P2 값 그대로 기록 (예: `TAA020M`). `COMM` 등 임의값 금지.

### 연계 드롭다운 (AutoPostBack)
- {ddl1} 변경 시 → {ddl2} 옵션 리로드 → 엔드포인트: Get{Name}Codes

### 한글→영문 컬럼 변환
> `migrate-asis/refs/column-naming-map.md`의 고정 매핑을 우선 적용한다.  
> 목록에 없는 컬럼은 의미에 맞는 camelCase로 변환 후 해당 파일에 추가한다.  
> **⚠️ 미등록 컬럼 발견 시**: 아래 테이블 해당 행 한글명 앞에 `⚠️`를 붙여 표기하고,  
> SPEC 마지막 `## 컬럼명 변경` 섹션 아래에 별도 주석을 추가한다:
> ```
> <!-- ⚠️ column-naming-map.md 미등록 컬럼 — 검토 후 파일에 추가 요청 -->
> <!-- 예: | 처리상태 | CheoliState | cheoliState | 신규 추가 필요 | -->
> ```

| SP 컬럼 | DTO 속성 | TS 필드 | 캡션(한글유지) |
|---|---|---|---|
| {db_col} | {PropName} | {fieldName} | {한글명} |

---

## [SUBPAGE: _01]

(요청된 SUBPAGE만 상세 작성. 다른 서브페이지는 이름과 기본 정보만 기재하고 상세 섹션은 작성하지 않는다.)
(서브페이지가 많은 경우, 별도 SPEC 파일 `{TOBE_ID}_01_SPEC.md` 분리 가능 — 이 경우 메인 SPEC에 분리 파일 목록을 기재한다.)

### 기본 정보
- ASIS 파일: {ASIS_ID}_01.aspx / {ASIS_ID}_01.aspx.cs
- 페이지 제목: {Title}
- 페이지 타입: 팝업 (PopUp.Master)
- TOBE 파일 경로들: ...

### 재사용 판정
- [ ] 이 서브페이지의 기능을 담당하는 TOBE 파일이 이미 존재하는가?
  - 존재: YES → 기존 파일 경로: {경로} (새 파일 생성 불필요, generate 에이전트가 건너뜀)
  - 존재: NO → 신규 생성 필요
- 판정 근거: {실제 Glob 확인 결과 또는 기능 비교 근거}

(나머지 SP 목록, 그리드, 툴바 등 동일 형식)

---

## 마이그레이션 로그 초안

(파일 구조 변경 테이블, 컬럼명 변경 테이블 초안을 여기에 작성.
generate 에이전트가 migrate-log 파일 생성 시 이 초안을 사용한다.)
```

---

## 6단계 — 마이그레이션 로그 파일 생성

`{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md` 파일을 아래 템플릿으로 생성한다.
(파일 구조 변경 테이블에 SPEC에서 파악한 내용으로 초안 채우기)

```markdown
# {TOBE_ID} 마이그레이션 로그

## 마이그레이션 시간
- 시작 일시: {START_TIME}
- 완료 일시: (오케스트레이터가 Phase 3 완료 후 기록)
- 소요 시간: (오케스트레이터가 Phase 3 완료 후 기록)

## 기본 정보
| 항목 | 값 |
|---|---|
| ASIS ID | {ASIS_ID} |
| TOBE ID | {TOBE_ID} |
| ASIS 참조 루트 | {2024 or 2015} |
| ASIS 경로 | {절대 경로} |
| TOBE 백엔드 루트 | {BACKEND_ROOT} |
| TOBE 프론트 루트 | {FRONTEND_ROOT} |

---

## 파일 구조 변경

| 구분 | ASIS 파일 | TOBE 파일 | 변경 유형 | 사유 |
|---|---|---|---|---|

---

## 컬럼명 변경

| 구분 | ASIS 한글/구명 | TOBE 영문/신명 | 대상 (DTO/Interface/Grid) |
|---|---|---|---|

---

## SP 변경

| 구분 | ASIS SP명 | TOBE 엔드포인트 | rowstate → SaveType | 파라미터 변경사항 |
|---|---|---|---|---|

---

## 함수 통합 / 분리

| 구분 | 내용 | 사유 |
|---|---|---|

---

## UI 구조 변경

| ASIS 구조 | TOBE 구조 | 사유 |
|---|---|---|

---

## 기타 변경사항

| 항목 | ASIS | TOBE | 비고 |
|---|---|---|---|
```

⚠️ 시작 일시는 반드시 오케스트레이터로부터 전달받은 `{START_TIME}` 값을 그대로 사용한다.

---

## 완료 조건

- [ ] `{SPECS_ROOT}/{TOBE_ID}_SPEC.md` 파일 존재
- [ ] SPEC의 `## 서브페이지 목록` 라인에 Glob 결과가 모두 반영됨
- [ ] 요청된 SUBPAGE의 `[SUBPAGE: ...]` 섹션에 SP SetParam 키가 전부 기재됨 (분리 SPEC인 경우 해당 파일에)
- [ ] SPEC에 한글 컬럼이 있으면 영문 변환 표가 작성됨
- [ ] 참조 스타일 섹션에 실제 코드 스니펫이 포함됨
- [ ] `{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md` 파일 존재
