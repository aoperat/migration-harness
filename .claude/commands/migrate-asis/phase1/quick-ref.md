# Phase 1 Quick-Ref — ASIS 분석 핵심 규칙

> 상세 규칙은 `analyze.md` 참조. 이 파일은 핵심만 요약한다.
>
> **참조 데이터 조회 (한글→영문 컬럼)**: `column-naming-map.md` 또는 SQL 직접 조회
> → `sqlite3 "{DB_PATH}" "SELECT english, dto_name, ts_name FROM column_map WHERE korean=?"`
> 자세한 패턴: `refs/db-access.md`

## 탐색 순서
1. Glob: `{ASIS_2024_ROOT}\**\{ASIS_ID}.aspx` → 없으면 2015 사용
2. Glob: `{확정된_디렉터리}\{ASIS_BASE_ID}_*.aspx` → 서브페이지 목록 확보

## 분석 범위
- **요청된 SUBPAGE만 상세 작성** (나머지는 이름만 나열)
- SUBPAGE=MAIN → `{ASIS_BASE_ID}.aspx` + `.aspx.cs`
- SUBPAGE=_NN → 부모 `.aspx.cs` (컨텍스트) + `_NN.aspx` + `_NN.aspx.cs`

## 🚨 페이지 제목(프로그램명) 결정 규칙

1. **우선**: `appdb1.taa005m`에서 조회
   ```sql
   SELECT convert(nvarchar(200), program_nm) AS program_nm FROM appdb1.taa005m WHERE program_id = '{ASIS_BASE_ID}'
   -- convert 필수 (KI-090 한글 깨짐) · 괄호 포함 원문 그대로 사용 (GC-040)
   ```
   - 2건 이상이면 ASIS URL과 일치하는 행의 `program_nm` 사용
2. **Fallback**: DB 조회 실패/결과 없으면 → `.aspx`의 `<caption>` 또는 `Title` 속성 사용

## 파일 업로드 감지 (물리파일 → 파일서비스 변환)

> 📎 ASIS `.aspx.cs`에 `SaveFile`/`Server.MapPath`/`FilePath`(폴더 경로)/`DownloadFile`/`file_nm`·`file_path` 컬럼이 보이면 **물리파일 페이지**다. TOBE는 파일서비스(GUID) 모델로 **변환**한다 — `refs/file-upload-pattern.md` 표준대로 SPEC 작성. `file_nm`/`file_path` 1:1 번역 금지(KI-072). 백엔드 SP는 GUID(`files_id`)를 받아 저장, 프론트는 FileUploadCtrl 자체 다운로드 사용.

## 출력 전용 페이지 감지 (백엔드 생성 여부 판별)

> 🖨️ ASIS `.aspx.cs`에 그리드 바인딩·`SaveCmd`·`DeleteCmd`가 전혀 없고, 오직 조회조건폼 + `PrintCmd`(→ `showCR*`/리포트 팝업)만 있으면 **출력 전용 페이지**다. 이 경우 아래 기준으로 백엔드 생성 여부를 판별해 SPEC에 `## 백엔드 생성 여부` 섹션으로 명시한다 (2026-07-08 도입, 근거: BIC04P/SOC006, 선례 SOC003·SOC005).

| 조건 | 판정 | SPEC 기재 |
|---|---|---|
| 리포트 파라미터(`ShowReport` 인자)가 전부 **조회조건 폼 필드값 + `/auth/user` 로그인 사용자 정보**만으로 클라이언트에서 안전하게 조합 가능 (서버 전용/비밀 값 불필요) | **백엔드 생성 생략** | `## 백엔드 생성 여부: 생략 (출력전용)` + 근거 1줄 + 리포트 params 조합식(ASIS `ShowReport` 인자 순서 그대로) 명시. Phase 2b는 SOC003 `printParams` 패턴(프론트 직접 join, API 호출 없음)으로 구현 |
| 파라미터 중 하나라도 **서버 전용 판단값**(관리자 여부 등 `BaseDto.CurrentPageIsAdmin` 류 — 클라이언트가 알거나 조작하면 안 되는 값)이 필요 | **경량 백엔드 생성** | `## 백엔드 생성 여부: BuildReportPayload 경량 패턴` + 근거. Controller(`POST .../BuildReportPayload` 엔드포인트 1개)+Service(패스스루)+Repository(**SP 호출 없이 파라미터 문자열만 조립**, `Task.CompletedTask`)+DTO(SearchDto+ReportDto) 4개만 생성 — 그리드 조회 SP·CRUD 없음. 레퍼런스: `SOC005Repository.cs` |
| 위 둘 다 아님 (실제 그리드·저장·삭제 CRUD 존재) | 일반 페이지 | 통상 6개 파일 생성 규칙 그대로 적용 |

⚠️ **오판 금지**: ASIS 툴바에 `SearchText`/`ModifyText` 라벨이 있어도 code-behind에 대응 `OnCommand` 핸들러(`SearchCmd`/`ModifyCmd` 오버라이드)가 없으면 실제로 동작하지 않는 버튼이다 — 라벨 존재만으로 "조회/저장 기능 있음"으로 오판하지 말고 핸들러 존재 여부로 판별한다.

⚠️ **DB 메타 — SP 명명 고정 예외**: 위 표에서 백엔드 생성 생략/경량 패턴으로 판정되어 신규 SP가 없으면, `## DB 메타 — SP 명명 고정` 섹션은 빈 칸으로 두지 말고 `SP 없음 — 출력전용 백엔드 {생략/경량}` 으로 명시한다.

## 절대 누락 금지 항목

| 항목 | 확인 방법 |
|------|----------|
| **TOBE 컨트롤 id 표기** | SPEC(컨트롤 변환·레이아웃 정답지 TOBE 칸)에 `id="…"` 를 적을 때는 `{TOBE_ID}(_NN)?_{약어}{PascalName}` (약어 lbl/btn/file/sbtn/txt/chk/rbt/img/ddl/dt/pop — `phase2b/rules/core.md` 규칙 F, GC-032). 구 관례 `{TOBE_ID}_Name` 금지 — Phase 2b 는 SPEC 의 id 를 그대로 옮긴다 |
| **DB 메타 — SP 명명 고정** | `## DB 메타 — SP 명명 고정` 섹션 필수: `taa005m`→`taa003m`→`taa004m`→`taa002m` **조회 결과를 SPEC에 그대로 붙임** + 시스템명(약칭) 확정 + 6세그먼트 고정표 + **확정 TOBE SP명 전체 목록**. Phase 2a·2c는 여기서 벗어나 SP명을 만들지 않음 (`phase1/analyze.md`, `refs/sp-creation-rules.md` 1-2절·실행 시 단일 원천) |
| **TOBE SP명 도출** | `### SP 목록`의 TOBE SP명은 **위 메타의 확정 목록과 동일**해야 함. 패턴: `차세대_{시스템명(약칭)}_{subsystem_nm}_{소분류}_{프로그램명}_{기능어}`. ASIS/TOBE 병기 (`refs/sp-creation-rules.md`)<br>⚠️ **`시스템명(약칭)` 공식 매핑표(2024 명명규칙) — ASIS 첫 세그먼트를 아래로 변환. `taa003m.subsystem_id`(영문 코드: CURM·BUDG·GENA 등) 절대 사용 금지.**<br>• 일반_ → `일반` &nbsp;• 산학_·연구_ → `산학` &nbsp;• 부속_ → `부속` &nbsp;• 공통_ → `공통` &nbsp;• 학사_·학사행정_ → `학사` &nbsp;• 공학_ → `공학` &nbsp;• 학사_입시 → `입학`<br>🚫 **폐기 접두사 금지 (2026-07-06 정정)**: `차세대_일반행정_`·`차세대_연구_`·`차세대_학사행정_` (DB 표준: `차세대_일반_` 1,780건).<br>매핑표에 없는 접두사면 사용자에게 알린다. |
| **파라미터 변환 분류** | @id/@ip → [BaseDto 자동주입] / `@rowstate` → **단일 분기 `_조회`·`_삭제`에서는 제거 · 조회 분기 2개 이상이면 `_조회`에 필수 유지(Repository 명시 전달) · `_저장`은 ASIS 유지** (`refs/sp-creation-rules.md` 3절) / ISNULL → [null 변환 필요] / 나머지 → [직접 매핑] |
| **SP 분리 여부** | @rowstate 단일 ASIS SP → **`_조회`·`_삭제`는 분리**(단, 조회 분기가 2개 이상이면 `_조회`에 `@rowstate` 필수 유지), **`_저장`은 rowstate 분기 유지** 한 개로 명시 |
| **반환 타입** | SELECT → `IEnumerable<Dto>` / INSERT·UPDATE·DELETE → `Task<int>` |
| 응답 컬럼 타입 | DB 컬럼별 타입 명시 (string\|int\|decimal\|DateTime) |
| **날짜 outputFormat** | ASIS `.Replace(".", "")` 있으면 → `outputFormat="yyyyMMdd"` SPEC 명시. Repository 변환 금지 |
| 그리드 이벤트 | RowCommand(분기별) / SelectedIndexChanged / RowDataBound 전부 |
| **이벤트/인터랙션 분석** | `### 이벤트/인터랙션 분석` 섹션 필수: 달력/테이블 셀 클릭(PopUp/window.open), `string.Format("<a onclick='...'>")` 동적 생성 링크, `onkeydown`/`ondblclick`/`onblur` 전부. 트리거·파라미터·대상 팝업·색상 규칙까지 SPEC에 고정 (Phase 2b가 SPEC만 보고 1:1 구현) |
| **비-입력폼 테이블 분석** | `### 테이블 레이아웃 분석` 섹션 필수: 입력폼·그리드·달력을 제외한 `<table>`(건수요약/집계/결과)의 구조 유형·헤더 순서·rowspan/colspan·좌우 분할·범례. ASIS 구조를 **임의 변형 금지** — 세로 목록·반응형 카드로 변환 불가 (`refs/patterns.md` 테이블 레이아웃 보존 원칙 참조) |
| **ASIS 테이블 행·열·병합** | **모든** `<table>`(검색·목록·통계 포함): SPEC에 **HTML 발췌 + 요약 격자표** 필수 — rowspan/colspan≥2는 발췌·표 중 하나에 반드시 표기. 좌→우 열 순서 고정, 원본에 없는 컬럼 추가 금지 (`refs/patterns.md` §SPEC 기록 참조) |
| DDL 패턴 A | `.aspx` P1/P2/P3 속성 → `selectType="p"` |
| DDL 패턴 B | `.aspx.cs` SetDDL() 호출 → `selectType="c"`, aTableNm 값 그대로 |
| 폼 초기 가시성 | `Visible="False"` → 조회 후 표시 / 없으면 항상 표시 |
| 입력폼 레이아웃 | 검색조건 → `div.form-table` (항상) / 데이터 영역 → ①rowspan≥2 ②colgroup≥6컬럼 ③colspan fill ④2계층th 중 하나라도 해당 시 `<table>`, 아니면 `div.form-table` |
| yy 컨트롤 타입 | ① 날짜선택기(ExCalendar/dpk*)→DxDateCtrl ② TextBox+haggi(학사)→DxDateCtrl+DDLCommCdCtrl(E82) ③ TextBox 연도 단독(비학사)→TextCtrl 유지 |
| yy 컨트롤 세부사항 | SPEC에 반드시 명시: 라벨=`학년도-학기`(분리·`년도` 표기 금지), displayFormat/outputFormat=`yyyy`, 초기값=`SCFFCommonHelper.getYyHaggi(sosogCd, eobmuGb)`, 학기=`DDLCommCdCtrl selectType=p P1=10 P3=E82 P6={Y/N/%}` (값=app_cd1; TextCtrl/SelectCtrl 금지). P6는 ASIS 학기옵션(정규=Y/계절=N/전체=%) 따라 SPEC에 명시. `yy`만 있고 `haggi` 없으면 라벨=`학년도`. **`displayFormat="yyyy"` 단독이면 SPEC에 `calendarOptions zoomLevel='decade'` 필수 명시** (KI-042 — 누락 시 캘린더 풀모드+onChange 미트리거). `yyyyMM`이면 `'year'`. |
| **사용자 정보 참조** | ASIS `COMMCookies.APP_*` 사용 여부 분석. TOBE는 `/auth/user` API 호출로 변환 — SPEC에 사용 여부 및 변환 필요 명시 (`sessionStorage` 직접 참조 금지). **매핑(GC-033 — ASIS `COMMCookies.cs` 쿠키 키 = TOBE 필드명)**: `APP_EobmuCheoCd`→`user.daehag2` / `APP_EobmuBuCd`→`user.hagbu2` / `APP_EobmuSosogCd`→`user.sosog2` / `APP_EobmuSosogNm`→`user.sosogNm2` / `APP_InsaSosogCd`→`user.sosogCd` / `APP_InsaSosogNm`→`user.sosogNm` / `APP_GaeinNo`→`user.sabeon`. `user.eobmuSosog`=합본 표시 텍스트("11333 11335 11335 OO처 OO팀") — **코드 비교·API body 코드 필드에 절대 사용 금지** (KI-040·KI-069). 전체 표: `phase2b/rules/controls.md` "IUserInfo 필드 → ASIS COMMCookies 매핑" |
| **권한·사용자조건 분기표** | ASIS `.aspx.cs`·`.aspx`에서 **사용자 속성으로 분기하는 모든 `if`/삼항**(`COMMCookies.APP_*`, `IsAdmin`, `srvCmn.IsAdmin`, `IsYesanAdmin(...)`, `APP_RoleCd`, 사번 비교 등)을 `### 권한·사용자조건 분기표` 섹션에 **한 분기 = 한 행**으로 기록한다 (아래 형식). 해당 분기가 없으면 섹션에 `없음 (grep 0건)`을 명시. 게이트가 ASIS grep 건수와 행 수를 대조한다 (GC-033) |
| SetParam 전체 | 조회/저장/삭제/엑셀 모든 분기 |
| **ASIS SP명 보고 / 미존재 테이블** | `### SP 목록`의 ASIS SP명을 빠짐없이 적는다 — 코어가 이 SP들의 참조 객체를 DB에서 실측한다(GC-034). ASIS SP 원문의 테이블이 DB에 없으면 **비슷한 이름의 테이블로 바꿔 적지 말고** 원문 이름 그대로 두고 "확인 필요"로 표시 (VFC001 `tke217d`→`tke217h` 임의 치환 실사고) |
| **ROWSTATE 'I' 감지** | SetParam에서 `rowstate='I'` 사용 시 SPEC에 명시 — `_저장` SP가 `I` 분기를 유지하면 프론트·Service도 ASIS와 동일 값 전달 |
| **API URL 형식** | SPEC의 API URL에 `[controller]` 토큰 절대 금지 — 반드시 실제 TOBE_ID 값 기재 |
| Search 유무 | `btnSearch_Click` 있으면 O, `Page_Load` 직접조회면 X |
| 저장/삭제 처리 흐름 | `btnSave_Click`/`btnDelete_Click` 검증 로직 + 처리 순서 |
| 페이지 초기 로드 동작 | `Page_Load` 초기값 세팅 + 자동 조회 함수명 |
| **버튼 기능 매핑 인벤토리** | `### 버튼 기능 매핑 인벤토리` 섹션 필수: 버튼별 ① ASIS CMD명 ② ASIS SP+rowstate ③ TOBE SP+엔드포인트 ④ rowstate 결정 로직 ⑤ 파라미터 소스 ⑥ 다건여부 ⑦ 후속처리. Phase 3 매핑 검증의 단일 원천 |

## 버튼 기능 매핑 인벤토리 형식

각 SUBPAGE의 `### 버튼 기능 매핑 인벤토리` 섹션에 아래 표로 기록한다.

| 버튼 | ASIS CMD | ASIS SP + rowstate | TOBE SP + 엔드포인트 | rowstate 결정 로직 | 파라미터 소스 | 다건 여부 | 후속 처리 |
|------|----------|--------------------|--------------------|-------------------|-------------|-----------|----------|
| Search | SearchCmd | `SP명` (S분기) | `차세대_..._조회` `POST /SearchList` | — (조회 SP에 rowstate 없음) | 조회조건 폼 필드 | 단건 | 그리드 데이터 갱신 |
| Save | SaveCmd | `SP명` (C/U) | `차세대_..._저장` `POST /Save` | `pkField=='' → "C"` / 값→`"U"` | 입력폼 formData 전체 | 단건 | Retrieve() + 저장 메시지 |
| Delete | DeleteCmd | `SP명` (D분기) | `차세대_..._삭제` `POST /Delete` | — (삭제 SP에 rowstate 없음) | 체크 선택 행 PK | 다건(foreach) | Retrieve() + 삭제 메시지 |
| New | NewCmd | — | — | — | — | — | 폼 초기화(Clear) + rowstate="C" 리셋 |
| Etc1 (예: 이관) | Etc1Cmd | `SP명` (E) | `차세대_..._저장` `POST /Save` | 고정 `"E"` | SPEC 명시 필드 (날짜범위 등) | 단건 | Retrieve() + 완료 메시지 |
| Etc2 (예: 수령) | Etc2Cmd | `SP명` (T) | `차세대_..._저장` `POST /Save` | 고정 `"T"` | 체크 선택 행 PK | 다건(foreach) | Retrieve() + 완료 메시지 |

> - Etc rowstate 값·파라미터 소스·분기 조건은 ASIS `.aspx.cs` 코드에서 직접 확인하여 기재한다.
> - 버튼이 없는 경우 해당 행 생략. 추가 Etc 버튼(Etc3~)은 행을 늘려 기재.
> - `다건(foreach)` = ASIS 그리드 체크박스 순회 처리 / `단건` = 단일 API 호출.

## 권한·사용자조건 분기표 형식 (GC-033)

ASIS는 버튼·패널·탭·컬럼 노출과 조회 범위를 공통 권한이 아니라 **페이지 코드에 하드코딩**한다. TOBE `taa151m` 버튼권한은
이 분기를 대신하지 않으므로(미등록 = 전부 노출), 각 분기를 SPEC에 고정해 Phase 2b가 1:1로 옮기게 한다.

**수집 (기계적으로)** — 아래 grep 결과의 각 줄이 표의 한 행이 된다 (주석 처리된 줄 `//` 은 제외하고 행 수에서도 뺀다):
```bash
grep -HnE "if\s*\(.*(COMMCookies\.APP_|IsAdmin|IsYesanAdmin|APP_RoleCd)|(COMMCookies\.APP_|IsAdmin|IsYesanAdmin)[^;]*\?|switch\s*\(.*(COMMCookies\.APP_|IsAdmin)|\.(Visible|Enabled|ClientEnabled|ReadOnly|[A-Za-z0-9]*Visible)\s*=\s*[^;=]*(COMMCookies\.APP_|IsAdmin|IsYesanAdmin)" {ASIS}.aspx.cs {ASIS}.aspx \
  | grep -vE "^\S+:[0-9]+:\s*//"
```
> 잡는 형태: `if (…조건…)` / 삼항 `… ? :` / `switch (COMMCookies.APP_…)` / 직접 대입 `btnX.Visible = srvCmn.IsAdmin;`·`txt.ReadOnly = !(COMMCookies… == "11851")`.
> `bool IsAdmin = …IsYesanAdmin(sabeon);` 같은 변수 캡처 줄은 세지 않는다 — 그 변수를 쓰는 `if (IsAdmin)` 줄이 이미 잡히므로 이중 집계가 된다.
> `switch`는 한 줄로 잡히지만 표에는 `case`별로 행을 나눠 적는다(행 수 ≥ grep 줄 수 유지).

| # | ASIS 위치 | 조건식 (원문) | 영향 대상 | 영향 종류 | TOBE 조건 (매핑) | 판단 위치 |
|---|---|---|---|---|---|---|
| 1 | `.aspx.cs:122` | `APP_EobmuBuCd == "11027" \|\| == "11803"` | `tlbBtn.Etc2` (완료취소) | 가시성 | `['11027','11803'].includes(user.hagbu2)` | 프론트 |
| 2 | `.aspx.cs:327` | `srvCmn.IsAdmin \|\| srvCmn.IsIPP` | 조회 대상 학번 | 데이터 범위 | 관리자면 쿼리스트링 학번, 아니면 본인 | 백엔드(`dto.CurrentPageIsAdmin`) |

- **영향 종류**: `가시성`(Visible) / `활성`(Enabled·ClientEnabled·ReadOnly) / `데이터 범위`(조회 파라미터·대상 고정) / `기본값`(초기 선택값) / `기타`
- **TOBE 조건**: `phase2b/rules/controls.md` 매핑표로 필드를 변환해 적는다. `user.eobmuSosog`(합본)는 금지.
- **판단 위치**: DB를 조회해야 아는 값(`IsAdmin`·`IsYesanAdmin` 등)은 `백엔드`. 쿠키 값 비교만이면 `프론트`.
- 같은 조건이 `if/else`로 여러 컨트롤을 바꾸면 한 행에 대상 컨트롤을 모두 나열한다(행 = 조건 분기 1개).
- 조건 분기가 실제로 UI·데이터에 영향이 없으면(로그·주석성 코드) 행은 남기고 영향 종류=`기타`, TOBE 조건=`이전 불필요 — {사유}`.

## 버튼 조건별 메시지 명세 형식

각 SUBPAGE의 `### 버튼 조건별 메시지 명세` 섹션에 아래 표로 기록한다.  
버튼별 **모든 조건 분기(성공 / 실패 / 빈 선택 / confirm)** 를 행으로 분리하여 기재한다.

**msg_ko.json 경로**: `{TOBE_ROOT}\90.Web\acme.app.web\wwwroot\common\locale\msg_ko.json`

| 버튼 | 조건 | ASIS 메시지 원문 | TOBE getMsg 코드 | 실제 문자열 | 결정 |
|------|------|----------------|----------------|-----------|------|
| Save | 성공 | "저장 완료" | `'69'` | 저장되었습니다. | 기존 사용 |
| Delete | 빈 선택 | — | `'10'` | 삭제 할 자료가 없습니다. | 기존 사용 |
| Delete | 성공 | "삭제 되었습니다." | `'128'` | 삭제되었습니다. | 기존 사용 |
| Etc (이관) | confirm | — | `'443'` | 이관하시겠습니까? | 기존 사용 |
| Etc (다건) | 빈 선택 | — | `'31'` | 선택된 데이터가 없습니다. | 기존 사용 |
| Etc | 성공 | "XXX 처리되었습니다." | `'26'` | 처리 되었습니다. | 기존 사용(근사) |

> **결정 값 3가지:**
> - `기존 사용` — msg_ko.json에 동일 의미 코드 존재 → 해당 코드 사용
> - `기존 사용(근사)` — 완전 일치 없으나 의미 동일·UX 영향 없음 → 가장 가까운 코드 사용
> - `신규 생성` — 완전 일치 코드 없고 의미 차이가 사용자에게 중요 → taa096m INSERT + msg_ko.json 추가 후 코드 기재

**표준 공통 메시지 코드표 (msg_ko.json 검색 전 우선 확인):**

| 용도 | getMsg 코드 | 실제 문자열 |
|------|------------|------------|
| 저장 성공 | `'69'` | 저장되었습니다. |
| 삭제 성공 | `'128'` | 삭제되었습니다. |
| 처리 완료(범용) | `'26'` | 처리 되었습니다. |
| 삭제할 항목 없음 | `'10'` | 삭제 할 자료가 없습니다. |
| 선택된 항목 없음 | `'31'` | 선택된 데이터가 없습니다. |
| 처리할 항목 없음 | `'14'` | 처리할 데이터가 존재하지 않습니다. |
| 이관할 데이터 없음 | `'13'` | 이관 데이터가 존재하지 않습니다. |
| 저장 confirm | `'412'` | 변경된 정보를 저장하시겠습니까? |
| 삭제 confirm | `'413'` | 삭제하시겠습니까? |
| 이관 confirm | `'443'` | 이관하시겠습니까? |

**메시지 코드 결정 프로세스:**
1. 위 표준 코드표에서 먼저 확인
2. 없으면 msg_ko.json 키워드 검색 (`{TOBE_ROOT}\90.Web\acme.app.web\wwwroot\common\locale\msg_ko.json`)
3. 결정 후 SPEC `### 버튼 조건별 메시지 명세` 표에 기재
4. `신규 생성` 결정 시:
   ```sql
   -- 다음 사용 가능한 ID 확인 (기존 항목 절대 삭제·수정 금지)
   SELECT MAX(msg_id) + 1 AS next_id FROM appdb1.taa096m WHERE app_cd = 'H'
   -- 신규 INSERT
   INSERT INTO appdb1.taa096m (app_cd, msg_id, msg, lang_cd, iblyeog_id, iblyeog_dt, iblyeog_ip)
   VALUES ('H', {next_id}, '{메시지 내용}', 'ko', '{sabeon}', GETDATE(), '{ip}')
   ```
   이후 msg_ko.json 끝에 `"{next_id}": "{메시지 내용}"` 추가

> ⚠️ **기존 메시지 코드 삭제·수정 절대 금지** — 다른 페이지에서 이미 사용 중인 코드를 변경하면 해당 페이지 전체에 메시지 오류 발생

### 메시지 결정 강화 규칙 (필수)

- **메시지 추정 금지**: ASIS 원문 확인 없이 "의미상 맞는 코드"를 먼저 고르는 방식 금지
- **신규/수정(rowstate C/U)별 confirm 임의 분기 금지**: ASIS에 분기 코드가 없으면 TOBE에도 분기 추가 금지
- **저장 confirm 기본 원칙**: ASIS에서 Save 버튼에 confirm이 없으면 TOBE도 confirm 생략을 우선 검토하고, 적용 시 반드시 근거를 로그에 남김

**3점 교차 검증(모두 통과해야 확정):**
1. ASIS 페이지 코드(`.aspx.cs`)의 Save/Delete 버튼 onClick/스크립트 바인딩 확인
2. 공통 메시지 스크립트(`CommonMessage.js`)의 실제 문구/코드 확인 (`msgList101`, `msgList103` 등)
3. TOBE 페이지의 `getMsg(코드)` 사용 위치와 SPEC `### 버튼 조건별 메시지 명세` 표 일치 확인

> 위 3점 중 하나라도 미확인 상태면 메시지 코드를 확정하지 않는다.

**메시지 코드 실재 확인 (필수 — GC-025):** SPEC에 기재하는 **모든** getMsg 코드는 기재 전에
`refs/getmsg-map.json`을 grep 해 실재를 확인한다 (`grep '"코드"' refs/getmsg-map.json` — 값이 null이면 부재).
- 부재 코드는 기재 금지 — 실재하는 근사 코드로 대체하거나 위 `신규 생성` 절차를 따른다
- SPEC 교차검증 문구("실문자열 대조 완료" 등)에는 **실제 대조한 코드만** 나열한다 — 대조하지 않은
  코드를 포함해 단정하면 게이트 Critical 사유다 (TJA009 실사고: 부재 코드 208·27 지정 → 알림 빈 문자열)

## SP 변환 규칙 요약 (빠른 참조)

**접두사 선례 실측 (필수 — GC-025):** 확정 TOBE SP명을 SPEC에 쓰기 전에 반드시
`SELECT name FROM sys.procedures WHERE name LIKE '차세대%{프로그램명·업무 키워드}%'` 로
같은 업무 계열의 **기존 배포 SP(형제)를 검색해 접두사(시스템명 약칭)를 실측**한다.
- 형제 실측과 매핑표 도출값이 다르면 **형제 실측이 우선** — 채택 근거(형제 SP명 1~2개)를 SPEC
  "## DB 메타" 섹션에 기재한다 (TJA009 실사고: 매핑 도출 `차세대_산학_` 0건, 형제 실측 `차세대_일반_` 29건)
- 형제가 0건(완전 신규 계열)이면 매핑표 + `taa002m` 약칭 규칙 근거를 SPEC에 명시한다
- `subsystem_nm` "(신)" 병존 함정(KI-073)도 이 검색으로 함께 확인된다

| 상황 | TOBE 처리 |
|---|---|
| ASIS SP에 `@rowstate` 분기 | `_조회`(S)·`_삭제`(D) 분리 + **`_저장`에 C/U/I 등 rowstate 로직 유지** |
| `@id`, `@ip` 파라미터 | [BaseDto 자동주입] — `dto.CurrentSabeon` / `dto.CurrentIp` |
| `@rowstate` 파라미터 | **`_저장` SP에 유지** — 조회·삭제 SP에는 없음 |
| `ISNULL(@param, ...)` 패턴 | [null 변환 필요] — `string.IsNullOrEmpty(dto.X) ? (string?)null : dto.X` |
| SP명 기능어 변환 | `_등록`/`_생성` → `_저장` / `_레포트` → `_출력` / `_EXCEL` → `_엑셀` |
| 조회 SP 2개 이상 | `_조회_01`, `_조회_02` 인덱싱 |

## 참조 파일 선택 기준 (3단계 → 첫 번째 성공 시 사용)
1. **같은 SubModule 디렉토리** 내 수정일 가장 최근 파일
2. 없으면 **상위 모듈**에서 수정일 가장 최근 파일
3. 없으면 해당 섹션 `(참조 파일 없음 — SKIP)` 으로 기재

## SPEC 필수 섹션 체크리스트
- [ ] 글로벌 설정 (모듈, SubModule 폴더, TOBE 백엔드/프론트 루트)
- [ ] **백엔드 생성 여부** (일반 페이지면 생략 가능. 출력전용 페이지면 `## 백엔드 생성 여부: 생략/BuildReportPayload 경량 패턴` 판정 필수 — 위 "출력 전용 페이지 감지" 참조)
- [ ] **DB 메타 — SP 명명 고정** (원천 조회 표 + 고정 문자열 + 확정 TOBE SP명 목록 — 비어 있으면 Phase 2c 중단. 백엔드 생성 생략/경량이면 `SP 없음 — 출력전용 백엔드 {생략/경량}` 명시)
- [ ] 서브페이지 목록
- [ ] 참조 스타일 (없으면 SKIP 명시)
- [ ] [SUBPAGE: MAIN or _NN] 상세 섹션
  - [ ] DTO 클래스 설계 (허용 suffix: `SearchDto`, `Grid01Dto`, `ExcelGrid01Dto` 만)
  - [ ] SP 목록 — ASIS SP명 + TOBE SP명 + 파라미터 변환 표 + 응답 컬럼 타입 + 반환 타입
  - [ ] 그리드 컬럼 정의 + 그리드 이벤트
  - [ ] 툴바 버튼 (Search O/X 명확 판단)
  - [ ] 페이지 초기 로드 동작
  - [ ] 저장/삭제 처리 흐름 (버튼 있는 경우)
  - [ ] DDL 공통코드 목록 (selectType p/c 구분)
  - [ ] 폼/섹션 초기 가시성
  - [ ] 권한·사용자조건 분기표 (`### 권한·사용자조건 분기표` — 없으면 `없음 (grep 0건)` 명시, GC-033)
  - [ ] 한글→영문 컬럼 변환 표 (`column-naming-map.md` 참조)
- [ ] 마이그레이션 로그 초안
