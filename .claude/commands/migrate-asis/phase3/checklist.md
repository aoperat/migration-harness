# 05 — 마이그레이션 갭 스캔

## 8단계 — 마이그레이션 갭 스캔 (Zero Gap 달성 전 완료 불가)

> **필수 원칙: 생성된 코드는 반드시 지침 준수 여부를 검증하고, 미달 항목은 즉시 수정하여 완성된 결과물을 돌려줘야 한다.**
> 갭 스캔은 "확인만 하고 끝"이 아니라, **발견 즉시 수정 → 재검증 → 0건 달성**까지 반복하는 단계이다.

### 선행 필수 — 프로그램 자동 스캔

AI 검증 전에 반드시 아래 스크립트를 먼저 실행한다. FAIL 0건이 되어야 아래 체크리스트로 넘어간다.

```bash
bash .claude/commands/migrate-asis/phase3/scan.sh <TOBE_ID>
```

> 자동 검증 항목 목록은 `phase3/quick-ref.md` 0단계 참조.

---

인벤토리와 생성된 파일을 대조하여 아래 항목을 모두 체크한다.
미완성 항목이 발견되면 즉시 해당 단계로 돌아가 구현하고 다시 스캔한다.

> 반복 오류 패턴 사전 확인: SQLite `known_issues` 테이블 (70건+, 계속 증가 — `sqlite3 {DB_PATH} "SELECT ki_no,title FROM known_issues WHERE keywords LIKE '%키워드%' AND status='active'"`).
> `known-issues.md`는 자동 생성 view (126KB) — 통독 금지, 키워드 Grep만.

````
ScreenId: <TOBE_ID>
ASIS Source: <경로>
TOBE Backend: <파일 목록>
TOBE Frontend: <파일 목록>

[SP 매핑]
- [ ] ASIS SP 목록 추출 완료 (rowstate/kind 분기 포함)
- [ ] 모든 ASIS SP 호출에 대응하는 TOBE 엔드포인트 존재
- [ ] 요청 파라미터가 ASIS SetParam 키와 일치 (이름/형식)
- [ ] 응답 필드/테이블이 DTO/인터페이스에 매핑됨
- [ ] TOBE SP가 실제 DB에 존재함 (`exec appdb1.차세대_공통_프로시져함수명검색_조회 '{TOBE_ID키워드}'` 확인)
- [ ] SP 본문에 ASIS SF 호출 잔존 없음 — `sf_공통관리_*`, `SF_NS_COMM`, `sf_차세대_공통관리_*`, `sf_공통_*`(소문자) 패턴 0건 확인 (→ KI-010)
- [ ] TOBE SF명 대소문자·세그먼트 정확성 — `SF_차세대_` (대문자), 중간 분류 세그먼트 포함 여부 DB 확인 (→ KI-015)
- [ ] `_저장` SP에 `@rowstate='D'` 삭제 분기 없음 — `_삭제` SP가 있으면 `_저장`의 D 분기는 제거됨 (→ KI-011)
- [ ] Repository SP 호출 문자열에 불필요한 대괄호 없음 — 특수문자 없는 SP명은 `appdb1.SP명` 형식 (→ KI-012)
- [ ] 미사용 `_엑셀` SP 삭제 확인 — Controller에 `ExcelDownload` 없으면 `_엑셀` SP도 없어야 함 (→ KI-016)
- [ ] **신규 생성 SP에 한해** SP 헤더 주석 형식 준수 — `작성일자`/`작 성 자`/`이전 프로시저명`/`exec` 테스트 구문 포함, `create or alter` 바로 앞에 위치 (→ `sp-creation-rules.md §5`). **재사용 SP는 이 항목을 점검하지 않는다** (지적 → "헤더 정비" ALTER 유발, GC-026)
- [ ] **신규 생성 SP에 한해** 표기 3종 (수령팀 요청, 2026-10-29 이후 생성 SP — scan이 자동 검출): `작 성 자` = 프로그램 목록 담당자(GC-036 SP-AUTHOR) / 스키마 `appdb1.` 단일 표기, `appdb1.appdb1.` 금지(GC-037 SP-DOUBLE-SCHEMA) / alias 주석은 `as col, -- 설명` 한 칸(GC-038 SP-ALIAS-COMMENT). 재사용 SP는 점검 제외(GC-026)
- [ ] **신규 생성 SP에 한해** (2026-10-29 실측 기반 — scan 자동 검출): 프로그램명 괄호 원문 보존(GC-040) / 레거시 `sf_` → `sf_차세대_`(GC-039) / 단순 CASE 금지(GC-042) / 문자열 HTML 태그 금지(GC-041) / 조건 조립 동적 SQL 정적 전환(GC-043)
- [ ] 화면 TSX (tsx-style-checker): search-box 여백(GC-044) / 출력 title `{프로그램명} 출력`(GC-045) / 출력 버튼 필수 검색조건 onClick 검증(GC-046)
- [ ] **재사용 SP 무변경** — 프롬프트의 "재사용 SP 보호" 목록(또는 다른 화면 Repository가 호출하는 SP)은 어떤 이유로도 `create or alter` 하지 않았음. 5-1 ①②③(SF 교체·@rowstate 처리·임시테이블)도 신규 SP에만 적용. 재사용 SP 결함은 로그에 "보호 SP 결함(보고만)" (→ `sp-creation-rules.md §8`, GC-026)
- [ ] Repository param에 ASIS 라우팅 파라미터 잔존 없음 — `type`, `kind`, `gubun` 등이 TOBE SP에 없으면 제거 (→ KI-018)
- [ ] DDL 전체선택 `'%'` 변환 여부 — `aAll="%"` DDL 있으면 Repository에서 SP 조건에 맞게 `'*'` 또는 `null` 변환 확인. **조회 결과 0건인지 직접 테스트** (→ KI-017)

[팝업]
- [ ] 인벤토리의 팝업 개수 == DynamicModal 사용 개수
- [ ] 각 팝업의 componentName이 실제 파일 경로와 일치
- [ ] 각 팝업의 searchParams가 ASIS SetWindowOpen 파라미터와 일치
- [ ] 각 팝업의 onClose가 모든 리턴 필드를 state에 반영
- [ ] "생성 필요"였던 팝업 페이지가 모두 실제 생성됨

[툴바 버튼]
- [ ] 인벤토리의 각 버튼이 실제 핸들러 함수와 연결됨
- [ ] Etc1/Etc2 버튼의 실제 동작이 구현됨 (stub 아님)
- [ ] Print 버튼이 있으면 → `componentCode="ReportPopup"` 구현됨
- [ ] ReportName이 TOBE 화면ID 기반으로 변환됨 (`{TOBE_화면ID}P`, 여러 개면 `P`·`P_01`·`P_02`… 결번 압축) — ASIS 리포트명 그대로·ASIS명+값 이어붙이기 금지 (GC-065, scan REPORT-ASIS-NAME High)
- [ ] `path`가 TOBE 모듈 경로로 설정됨 (예: `'GEFF/GENA'`)
- [ ] ASIS 리포트명이 주석으로 보존됨 (예: `// ASIS: 'AAB10P'`)
- [ ] 마이그레이션 로그에 리포트명 변환 내용 기록됨

[버튼 기능 매핑 검증] ← ASIS 버튼 기능 ↔ TOBE 핸들러 1:1 대응 검증
> SPEC `### 버튼 기능 매핑 인벤토리` + `### 버튼 조건별 메시지 명세`를 기준으로 버튼 단위 검증
- [ ] SPEC에 기록된 모든 버튼(Search/Save/Delete/New/Etc)이 TOBE TSX에 핸들러 함수로 구현됨 (stub 없음)
- [ ] 각 버튼 핸들러가 호출하는 TOBE SP + 엔드포인트가 SPEC `TOBE SP + 엔드포인트` 열과 일치
- [ ] rowstate 결정 로직이 SPEC과 동일하게 구현됨
  - [ ] 신규/수정 분기 조건 (예: `gwanliNo === '' ? 'C' : 'U'`)이 TOBE 프론트에서 동일 조건으로 적용됨
  - [ ] Etc 버튼의 고정 rowstate 값 (예: `'E'`, `'T'`)이 TOBE 핸들러에서 그대로 전달됨
  - [ ] Delete 버튼: rowstate 없이 PK만 전달 (`_삭제` SP — rowstate 파라미터 없음 확인)
- [ ] 각 버튼의 파라미터가 SPEC `파라미터 소스` 열과 일치 (누락·추가 없음)
  - [ ] Save: 입력폼 `formData` 전체 필드 전달
  - [ ] Delete/Etc 다건: `getSelectedRows()` 사용
  - [ ] Etc 단건: SPEC에 명시된 특정 필드(날짜 범위 등)만 전달
- [ ] 다건/단건 처리가 SPEC `다건 여부` 열과 일치
  - [ ] SPEC `다건(foreach)` → TOBE에서 선택 행 배열을 순회하거나 배열로 일괄 전달
  - [ ] SPEC `단건` → TOBE에서 단일 객체 전달
- [ ] 후속 처리가 SPEC `후속 처리` 열과 일치 (재조회 → 메시지 → 폼 초기화 순서)
- [ ] New 버튼: 폼 초기화 + rowstate `"C"` 리셋이 TOBE에서 동일하게 동작

[버튼 조건별 메시지 검증] ← SPEC `### 버튼 조건별 메시지 명세` 기준
> msg_ko.json: `{TOBE_ROOT}\90.Web\acme.app.web\wwwroot\common\locale\msg_ko.json`
- [ ] SPEC `### 버튼 조건별 메시지 명세` 표가 모든 버튼의 조건 분기(성공/실패/빈 선택/confirm)를 포함함
- [ ] 메시지 결정 3점 교차 검증 완료:
  - [ ] ASIS `.aspx.cs`에서 Save/Delete onClick 또는 스크립트 바인딩을 확인함
  - [ ] `CommonMessage.js`에서 사용 코드의 실제 문자열을 확인함 (`msgList101`, `msgList103` 등)
  - [ ] TOBE `getMsg(코드)` 호출이 SPEC 표와 1:1로 일치함
- [ ] SPEC 표의 각 행에 대해:
  - [ ] TOBE 핸들러가 해당 조건 시 SPEC `TOBE getMsg 코드`를 사용함
  - [ ] msg_ko.json에서 해당 코드의 실제 문자열이 SPEC `실제 문자열` 컬럼과 일치
- [ ] ASIS에 없는 신규/수정(rowstate C/U)별 confirm 분기를 TOBE에서 임의 추가하지 않음
- [ ] ASIS Save가 confirm 없이 저장되는 화면은 TOBE도 동일 동작(무confirm) 또는 예외 적용 사유를 로그에 기록함
- [ ] `신규 생성` 결정 항목이 있으면 taa096m + msg_ko.json에 실제 등록됨
- [ ] `기존 사용(근사)` 항목: ASIS 원문 대비 의미 차이가 UX에 영향 없음을 확인
- [ ] 빈 선택 경고: 버튼 맥락에 맞는 코드 사용
  - [ ] 삭제 버튼 → `'10'` ("삭제 할 자료가 없습니다.")
  - [ ] 처리/이관/수령 등 Etc 다건 빈 선택 경고 → `'31'` ("선택된 데이터가 없습니다.")
  - [ ] Etc 처리 후 결과 없음(DB 조회·처리 결과 0건) → `'14'` ("처리할 데이터가 존재하지 않습니다.") ※ `'31'`과 사용 시점이 다름 — 혼용 금지
    - 이관(移管) 전용: 이관할 수 없는 상태(조건 불충족) 메시지는 `'13'` ("이관 데이터가 존재하지 않습니다.") 사용
- [ ] confirm 메시지: 버튼 동작 맥락과 일치
  - [ ] 이관 계열 → `'443'` ("이관하시겠습니까?")
  - [ ] 저장 계열 → `'412'` ("변경된 정보를 저장하시겠습니까?")
  - [ ] 삭제 계열 → `'413'` ("삭제하시겠습니까?")

[이벤트/인터랙션 (누락 금지) — SPEC `### 이벤트/인터랙션 분석` 1:1 대응]
- [ ] SPEC `### 이벤트/인터랙션 분석` 섹션의 **모든 이벤트**가 TOBE TSX에 1:1로 구현됨 (누락 금지)
- [ ] 달력/그리드/테이블 **셀 클릭 이벤트** (예: 날짜 셀 → 일별 팝업, 행 클릭 → 상세 팝업) 모두 `onClick` 핸들러 존재
- [ ] ASIS `<a onclick="PopUp(...)">` 로 호출되는 팝업이 `DynamicModal` 또는 `openModalWithComponent`로 구현됨
- [ ] 팝업에 전달하는 모든 파라미터(year, month, dt, gb 등)가 ASIS와 동일한 이름·값·타입으로 전달됨
- [ ] `onkeydown` (Enter 키 검색 등), `ondblclick`, `onblur` 이벤트가 있으면 모두 구현됨
- [ ] ASIS `string.Format("<a onclick='...'>")` 동적 생성 링크 (`.aspx.cs` 내부) 스캔 확인
- [ ] 날짜 색상 규칙(평일=검정, 토요일=파랑, 일요일/공휴일=빨강)이 ASIS와 동일하게 구현됨
- [ ] `Response.Redirect` → TOBE React state 변경으로 치환됨 (페이지 이동 없음)

[그리드 이벤트 (누락 금지)]
- [ ] SPEC `### 그리드 이벤트` 섹션의 **모든 항목**이 TOBE에 대응 코드 존재
- [ ] ASIS `RowCommand` 분기별 동작 → TOBE `onLinkClick` / `onChanged` / 버튼 핸들러로 구현됨
- [ ] ASIS `SelectedIndexChanged` → TOBE 행 클릭 시 하위 그리드 조회 / 상세 폼 갱신 구현됨
- [ ] ASIS `RowDataBound` 조건부 스타일링 → TOBE `onCellPrepared` 또는 `cellRender`로 구현됨
- [ ] ASIS 그리드 내 LinkButton/HyperLink → TOBE `type: 'hyperlink'` + `onLinkClick` 구현됨
- [ ] ASIS 그리드 내 CheckBox 토글 → TOBE `type: 'checkbox'` + `onChanged` 구현됨
- [ ] ASIS 그리드 내 ImageButton(삭제/편집 아이콘) → TOBE 컬럼 `type: 'button'` 또는 `cellRender` 구현됨
- [ ] 마스터-디테일 패턴: 그리드1 행 클릭 → 그리드2 데이터 리로드 로직 존재
- [ ] 그리드 이벤트에서 호출하는 SP가 백엔드 엔드포인트로 존재

[UI 액션]
- [ ] 연계 드롭다운이 useEffect + API 호출로 구현됨
- [ ] 탭 전환 시 각 탭의 SP 호출이 구현됨
- [ ] **탭 버튼 onClick에 `setActiveTab` 또는 라우팅 구현됨** — `viewAlert`만으로 탭 전환 대체 시 즉시 수정 (→ KI-037)
- [ ] 서브 페이지(_01/_02) 흐름이 구현됨

[트리뷰] (해당 시)
- [ ] TreeViewLv3Ctrl 사용 (직접 DevExtreme TreeView 사용 금지)
- [ ] tvConfig에 level1/level2 (필요 시 level3) 정의됨
- [ ] extraPayloadFields에 onLeafClick에서 사용하는 모든 필드 포함
- [ ] SearchTreeView01 엔드포인트 존재 (백엔드 + 프론트 URL 일치)
- [ ] onLeafClick에서 _raw로 원본 DTO 접근하여 그리드 파라미터 갱신

[다중 체크박스 삭제]
- [ ] ASIS에서 체크박스 순회 삭제가 있으면: GridCtrl `selectionType="multiple"` 적용됨
- [ ] 삭제 버튼이 `renderBeforeButtons` 또는 `renderAfterButtons`에 배치됨
- [ ] `renderBeforeButtons` / `renderAfterButtons`가 **배열(`React.ReactNode[]`)** 로 전달됨 (함수·Fragment 전달 시 `buttons.map is not a function` 런타임 오류 — 각 버튼에 `key` prop 필수)
- [ ] `handleDelete`에서 `getSelectedRows()` 사용 (선택 행 없으면 alert)
- [ ] ASIS 삭제 불가 조건이 있으면 `selectedDisabledColumns` 또는 필터로 구현됨
- [ ] 신규 행(DB 미저장)과 기존 행을 분리해 각각 처리함 (신규: 로컬 제거, 기존: API 호출)
- [ ] 삭제 Controller/Repository가 `List<{TOBE_ID}Grid01Dto>`의 PK 필드를 순회하며 `_삭제` SP 호출 (`DeleteBodyDto` 등 별도 삭제 DTO 생성 금지 — Grid01Dto가 삭제 겸용)
- [ ] Repository에서 grid01DtoList를 순회하며 **`_삭제` SP**를 개별 호출 (`_삭제`에는 `rowstate` 없음 — `refs/sp-creation-rules.md` 3절)

[getMsg 준수 검증]
- [ ] 모든 `viewAlert()` 첫 번째 인자가 `getMsg(코드)` 사용 (하드코딩 한국어 문자열 없음)
- [ ] **`useMessage()` 및 `getMsg()`가 컴포넌트 함수 내부에서만 사용됨** — 컴포넌트 바깥(모듈 레벨) 호출 0건 확인 (→ KI-032)
- [ ] 모든 `confirm()` 인자가 `getMsg(코드)` 또는 `getMsg` 조합 사용 (하드코딩 금지)
- [ ] `ButtonCtrl text` prop이 `getMsg()` 사용 (커스텀 버튼명 제외: Etc1~3 텍스트 등)
- [ ] 드롭다운 `placeholder`가 `getMsg('478')` 또는 `getMsg('541')` 사용

[TS 인터페이스 suffix 검증]
- [ ] 생성된 인터페이스 이름이 SPEC `### DTO 클래스 설계`의 클래스 목록과 1:1 일치
- [ ] 허용 suffix 외의 인터페이스 없음: `SearchDto`, `Grid01Dto~`, `ExcelGrid01Dto` 만 허용
- [ ] 금지 suffix(`GenerateDto`, `SaveDto`, `DeleteDto`, `DetailDto`, `RequestDto` 등) 없음
- [ ] SPEC에 없는 임의 추가 인터페이스가 있으면 → TSX에서도 미사용이면 즉시 삭제

[폼/섹션 가시성 검증] ← 발견 시 즉시 수정 필수
- [ ] SPEC `### 폼/섹션 초기 가시성` 섹션이 존재하는지 확인. **없으면** SPEC 누락으로 판단하여 모든 섹션을 `항상 표시`로 처리한다. (Phase 1 SPEC 보완 필요 — Phase 3에서 ASIS `.aspx` 파일을 직접 읽지 않는다)
- [ ] SPEC `항상 표시` (또는 Visible 속성 없음)인 섹션이 TOBE에서 `{someState && (...)}` 조건부 렌더링으로 **숨겨져 있으면 즉시 무조건 렌더링으로 수정**
- [ ] SPEC `조회 후 표시`인 섹션만 상태 변수(boolean)로 show/hide 처리. **폼 본체와 툴바를 함께 조건부로 묶지 않는다** (툴바만 조건부, 폼은 항상 표시가 정상)
- [ ] 폼이 항상 렌더링될 때 초기 상태(`null`, `''`, `0`)에서 컴포넌트가 런타임 오류 없이 빈 값으로 표시되는지 확인
- [ ] `formData && (...)` 패턴으로 폼 테이블 전체를 감싼 경우 → ASIS에서 항상 보이던 폼이면 **무조건 수정 대상**

[상태 관리 — 단일 훅 패턴 검증]
- [ ] 조회 조건 필드(`frDt`, `toDt`, `balgeubGb` 등 DTO 매핑 필드)가 개별 `useState<string>()` 없이 단일 `useState<IXxxSearchDto>({...})` 객체로 관리됨
- [ ] 입력폼 필드(DTO 매핑 필드)가 개별 `useState<string>()` 없이 단일 `useState<IXxxGrid01Dto>({...})` 객체로 관리됨
- [ ] 업데이트가 `setSearchParams((prev) => ({ ...prev, field: value }))` 패턴으로 이루어짐
- [ ] 예외 허용 보조 UI 상태(표시용 명칭 `sosogNm`, UI 토글 `rbtGbn`, 드롭다운 옵션 목록 등)만 개별 `useState`로 분리됨

[상태 일관성 검증 (폼 화면)]
- [ ] SPEC `### 연계 드롭다운`의 모든 연동 항목이 관련 상태 변수를 함께 갱신
- [ ] 드롭다운 선택 index 기반 계산이 있으면 (syhYn 등) index 상태와 code 상태가 항상 동기화됨
- [ ] SPEC에 "index 0 리셋" 언급이 있으면 해당 상태 변수(index)가 실제로 `0`으로 리셋됨
- [ ] 연동 계산(Unchecked/Checked 분기 등)이 SPEC 조건과 정확히 일치

[페이지 헤더]
- [ ] 일반/서브페이지: `<PageHeader />`가 return 최상단(content-inner 위)에 포함됨
- [ ] `import { PageHeader } from '@shared/ui/pages/components'` import 존재
- [ ] 독립 팝업 컴포넌트(`{SubsystemName}Page/` 폴더): PageHeader 미포함 확인
- [ ] **DynamicModal 팝업으로 열리는 서브페이지(`_NN.tsx`)**: PageHeader 미포함 확인 — SPEC에서 `openModalWithComponent` 대상 여부 확인 (→ KI-036)
- [ ] `pop/` 폴더에 파일이 생성된 경우 → 올바른 경로로 이동 (`pop/` 는 앱 모듈 사용 금지)
  - 서브페이지(`_NN`): `pages/{SubModule}/{TOBE_ID}.tsx`
  - 독립 팝업: `pages/{SubsystemName}Page/{TOBE_ID}.tsx`

[그리드 편집 취소]
- [ ] editing 설정 그리드에 외부 "취소" 버튼이 없음 (내장 상태열 X 버튼 + ESC로 충분)
- [ ] 취소 후 서버 재조회가 필요한 경우에만 외부 버튼 허용 (renderBeforeButtons + ETC3)

[복합 입력 컨트롤 — 숨김 라벨 검증]
- [ ] 날짜 범위(시작~종료), 학년도-학기 등 하나의 라벨에 복수 컨트롤이 있는 경우: `required` 후속 컨트롤에 `<label className="visually-hidden" htmlFor="...">` 존재
- [ ] 숨김 라벨의 `htmlFor`가 대상 컨트롤의 `id`와 일치
- [ ] 숨김 라벨 텍스트가 해당 필드의 의미를 명확히 전달 (예: "신청종료일자", "학기")

[컨트롤 id / htmlFor 명명 — GC-032 · KI-087]
- [ ] 모든 `id="…"` / `htmlFor="…"` 값이 `{TOBE_ID}(_NN)?_{약어}{PascalName}` (약어: lbl btn file sbtn txt chk rbt img ddl dt pop) — 레이아웃 래퍼 `id="content"` 제외 (scan `CTRL-ID-NAMING` High)
- [ ] 약어가 **TOBE 컨트롤 종류**와 일치 (`DxDateCtrl`→`dt`, `CommPopCtrl`→`pop`, `SelectCtrl`/`DDLCommCdCtrl`→`ddl`, `TextCtrl`→`txt`, 탭·버튼→`btn`, `type="submit"`→`sbtn`, 파일→`file`)
- [ ] `document.getElementById('…')` 등 id 문자열 참조가 새 id 와 일치 (포커스 이동 검증)
- [ ] 템플릿 리터럴 id(`id={`…`}`)의 접두 부분도 규칙 준수

[숫자 전용 입력 타입 검증]
- [ ] SPEC에 `inputType=number|decimal|currency|tel`로 표기된 컨트롤이 TOBE에서 `TextCtrl type="..."` 으로 반영됨
- [ ] SPEC에 명시 없더라도, ASIS `onkeypress` 숫자 필터 / `int.Parse` / `decimal.Parse` / 금액·건수·성적 필드가 `type` 없이 기본 text로 생성된 경우 → 즉시 수정
- [ ] 그리드 편집 컬럼의 숫자 필드가 `type: 'number'` 또는 `type: 'currency'`로 설정됨

[학년도-학기 복합 컨트롤 검증] ← 발견 시 즉시 수정 필수
- [ ] 검색 조건 또는 입력폼에 `yy`(연도)와 `haggi`(학기)가 **함께** 존재하는 경우, 아래를 모두 충족:
  - [ ] 학년도 컨트롤이 `DxDateCtrl` + `displayFormat="yyyy"` + `outputFormat="yyyy"` 사용 (`TextCtrl` 금지)
  - [ ] 학기 컨트롤이 `DDLCommCdCtrl`(selectType=p P1=10 P3=E82 P6={Y/N/%}, 값 app_cd1) 사용 (`TextCtrl`/`SelectCtrl` 금지; `aTableColumn="K01"` 'c'모드 금지)
  - [ ] `SCFFCommonHelper.getYyHaggi()` useEffect로 초기값 설정 (초기화 없이 빈값으로 시작하는 경우 수정)
  - [ ] 라벨이 `학년도-학기` **단일 라벨** (별도 `년도` / `학기` 라벨 2개 분리 금지)
  - [ ] 두 컨트롤 사이에 `<span>-</span>` 삽입
  - [ ] `label`의 `htmlFor`가 첫 번째 컨트롤(`DxDateCtrl`)의 `id`와 연결
- [ ] `yy`만 있고 `haggi`가 없는 경우: `DxDateCtrl yyyy` 사용, 라벨은 `학년도` (단독)
- [ ] `TextCtrl`로 `yy`(연도 4자리)를 입력받는 컨트롤이 있으면 **즉시 `DxDateCtrl`로 수정**

[GridCtrl 컬럼 정렬 속성 검증]
- [ ] GridCtrl 컬럼에 `alignment` 또는 `headerAlignment` 속성이 없음 (DevExtreme 직접 속성 금지)
- [ ] 정렬은 `align` / `headerAlign`만 사용됨
- [ ] `visible: false`가 아닌 모든 컬럼에 `headerAlign: 'center'` 명시됨 (누락 시 헤더가 좌측 정렬로 렌더링됨 → 즉시 수정)

[CheckboxCtrl / RadioboxCtrl props 검증]
- [ ] CheckboxCtrl: `data` (배열), `initialValues` (string[]), `onChange` (string[] 콜백) 사용 — `label`, `checked`, `items` 금지
- [ ] RadioboxCtrl: `data` (배열), `initialValue` (string), `onChange` (string 콜백) 사용 — `value`, `items`, `label` 금지

[search-box 생성 여부 검증 — SPEC `Search: O/X` 기준]
- [ ] SPEC 툴바 버튼 `Search: X` → TSX에 `<div className="search-box">` 없음 + `useNativeFormValidation` import 없음
- [ ] SPEC 툴바 버튼 `Search: X` → TSX에 `useEffect`에서 자동 조회 호출 존재
- [ ] SPEC 툴바 버튼 `Search: O` → search-box 존재

[search-box 구조 검증 — Search: O 인 경우에만 해당]
- [ ] `search-box` 클래스가 `<div>` 에만 적용됨 (`<form>`, `<section>` 등에 직접 적용 금지)
- [ ] 중첩 순서: `<form>` → `<div className="search-box">` → `<div className="form-table">` 준수
- [ ] search-box 내 `btn-gr`에 SEARCH 버튼 존재 + INSERT/DELETE/SAVE 버튼 미포함
- [ ] 입력폼(등록/수정 영역)에 `search-box` 클래스 미사용

[DDLCommCdCtrl — ASIS DDL 변환 검증] ← 발견 시 즉시 수정 필수
- [ ] SPEC `### DDL 공통코드 목록` 테이블의 행 수 == TSX 내 DDLCommCdCtrl 개수 일치 (누락 없음)
- [ ] 공통코드 드롭다운에 `SelectCtrl` 미사용 (DDLCommCdCtrl이 아닌 SelectCtrl로 공통코드 조회 금지)

  **패턴 A (ASIS ExDropDownList P1/P2/P3 속성) → `selectType="p"` 검증:**
- [ ] ASIS `.aspx` 태그에 P1/P2/P3 속성이 선언된 DDL → TOBE `selectType="p"` 사용 (`selectType="c"` 금지)
- [ ] `P1`, `P2`, `P3` prop 값이 ASIS 태그 속성 값과 일치
- [ ] TBG001M 계열 장학코드 DDL → `selectType="p"` + `pType="AN"` + `P1="TBG001M"` + `P2="13%"` 확인

  **패턴 B (ASIS SetDDL 함수 호출) → `selectType="c"` 검증:**
- [ ] ASIS `SetDDL()` 함수 호출로 설정되는 DDL → TOBE `selectType="c"` 사용
- [ ] 각 DDLCommCdCtrl의 `aSystemCd` 값이 SPEC 목록과 일치 (비어 있으면 오류)
- [ ] 각 DDLCommCdCtrl의 `aTableNm` 값이 실제 테이블명 (예: `"TAA020M"`) — `"COMM"` 등 임의값 금지
- [ ] 각 DDLCommCdCtrl의 `aTableColumn` 값이 실제 컬럼명 (예: `"COMM_CD"`) — 코드분류값(`"D27"` 등) 금지
- [ ] SPEC에 `aCd1` 있는 항목은 해당 `DDLCommCdCtrl`에 `aCd1` prop 존재

[로그인 사용자 정보 검증]
- [ ] ASIS `COMMCookies.APP_GaeinNo` 등 사용자 정보 → TOBE `/auth/user` API 호출로 변환됨
- [ ] `sessionStorage.getItem('sabeon')` 등 sessionStorage 직접 참조 없음 (csrf-token만 저장됨)

[Lint/타입 억제 주석 검증]
- [ ] 생성된 `.tsx` / `.ts` 파일에 `eslint-disable`, `@ts-ignore`, `@ts-nocheck`, `@ts-expect-error` 주석 없음

[SQL 키워드 대소문자 갭 검증] ← 발견 시 즉시 수정 필수
- [ ] 모든 SQL 키워드는 소문자 유지 (`select`, `from`, `where`, `join`, `case`, `when`, `then`, `else`, `end`, `exec` 등)
- [ ] SP 본문/동적 SQL/주석 제외 실행구문에서 대문자 키워드 잔존 0건 확인
- [ ] 대문자 키워드 발견 시: 수정 → 재검색 → 0건 확인까지 반복(확인만 하고 완료 처리 금지)
- [ ] 생성규칙(`refs/sp-creation-rules.md` 1-4절)과 동일 기준으로 검증

[useNativeFormValidation 검증 — Search: O 인 경우에만 해당]
- [ ] 조회 폼(search-box)이 `<form>` + `useNativeFormValidation` 구조로 감싸져 있음
- [ ] `useNativeFormValidation`이 반드시 `{ onValid: 콜백 }` 인자와 함께 호출됨 (인자 없이 `useNativeFormValidation()` 호출 금지 → 런타임 crash)
- [ ] `<form onSubmit={handleSubmit}>` 형태 — `handleSubmit(콜백)` 래퍼 호출 형태 금지
- [ ] 필수 입력 컨트롤에 `required` 속성 + label에 `className="req"` 존재

[날짜 컨트롤 검증]
- [ ] 모든 날짜 입력(년, 월, 일, 년월, 년월일)에 `DxDateCtrl` 사용 (`TextCtrl`로 날짜 입력 금지)
- [ ] `displayFormat` / `outputFormat`이 용도에 맞게 설정됨 (yyyy, yyyy.MM, yyyy.MM.dd 등)
- [ ] 오늘 날짜 초기값은 `util.getNowDate()` 사용 (`import { util } from '@shared/lib'`) — dayjs 직접 import 또는 로컬 헬퍼 함수 작성 금지

[Flex 레이아웃 GridCtrl 검증]
- [ ] `flex: 1` 또는 `flex-grow: 1` 패널 내 GridCtrl 존재 시 해당 패널에 `minWidth: 0` 명시

[lazy map 등록 검증]
- [ ] 새 페이지가 `packages/lib/pages/lazyMaps/` 의 `import.meta.glob` 패턴에 포함됨
- [ ] 포함되지 않으면 해당 lazyMap 파일에 등록됨

[GridCtrl props 검증] ← 발견 시 즉시 수정 필수
- [ ] `GridCtrl`에 `dataSource` prop 없음 — 반드시 `data` prop 사용 (`dataSource`는 GridCtrl 내부 전용, 외부에서 직접 전달 금지)
- [ ] `GridCtrl`에 `selection={{ mode: ... }}` prop 없음 — 반드시 `selectionType="multiple"` 사용
- [ ] **`<GridCtrl onLinkClick={...}>` 패턴 없음** — `onLinkClick`은 `type: 'hyperlink'` 컬럼 정의 내부에 배치됨 (→ KI-033)
- [ ] `renderBeforeButtons` / `renderAfterButtons`가 **배열(`React.ReactNode[]`)** 로 전달됨 (함수·Fragment 금지 — `buttons.map is not a function` 런타임 오류)
- [ ] 배열 내 각 버튼에 `key` prop 존재

[공통 컨트롤 필수 사용 검증]
- [ ] DevExtreme `DataGrid` 직접 사용 없음 (반드시 `GridCtrl` 사용)
- [ ] 버튼/체크박스/라디오/드롭다운/텍스트 등이 `@shared/ui/controls`에서 import됨
- [ ] **`DxGridColumnProps` 타입이 `@shared/lib/interface/devextreme/grid`에서 import됨** — `@shared/ui/controls` import 금지 (→ KI-031)
- [ ] **`TextCtrl` 여러 줄 입력에 `multiline` (소문자 l) 사용** — `multiLine` (대문자 L) 패턴 0건 확인 (→ KI-035)
- [ ] **`ButtonCtrl etcId` 값이 허용값 내에 있음** — `'search'` 등 비허용값 없음 (→ KI-034)

[백엔드 — DTO 프로퍼티 규칙 검증]
- [ ] 모든 DTO 프로퍼티가 nullable 타입 (`string?`, `int?`, `decimal?`, `bool?`) — `?` 없는 비nullable 타입 없음
- [ ] 모든 DTO 프로퍼티에 `[JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]` 존재
- [ ] DTO에 금지 입력 필드 없음: `Id`, `Ip`, `Userid`, `Clientip` (레거시 패턴 — 신규 코드 절대 금지)

[백엔드 — Repository using 검증]
- [ ] 이번에 생성·수정한 **`{TOBE_ID}Repository.cs`에 `using Acme.App.Dac;`가 있음** (`IDapperRepository` / 필요 시 `DapperContext` — 누락 시 `CS0246` 등 컴파일 오류)
- [ ] `Acme.App.Common.Helper`만 있고 `Acme.App.Dac`가 없는 Repository 파일 없음

[백엔드 — try/catch 작성 규칙 검증 (GC-030, scan.sh `C# CATCH-*` 6건)]
- [ ] catch 본문이 비어 있거나(주석만 포함) `return` 하나뿐인 곳 없음 — 최소 `Debug.WriteLine($"[경고] … 실패: {ex.Message}")` 로깅
- [ ] 특정 예외 catch(`IOException`/`DbException`/`HttpRequestException`/`SocketException`)만 두고 끝난 try 없음 — 마지막 `catch (Exception ex)` 존재
- [ ] `catch (Exception)`·변수 없는 `catch {` 없음 / Service·Controller 에 `catch (SqlException)` 없음(`DbException` 사용)
- [ ] 주석 처리된 옛 try/catch 블록 남아 있지 않음

[백엔드 — BaseDto 자동주입 검증]
- [ ] Repository param에서 입력자/수정자 ID → `dto.CurrentSabeon` 사용 (`dto.Id`, `dto.Ip` 금지)
- [ ] Repository param에서 입력자/수정자 IP → `dto.CurrentIp` 사용
- [ ] GridSaveDto 패턴 시: 리스트 아이템에서 `savebody.CurrentSabeon` 참조 (`dto.CurrentSabeon` 금지 — 리스트 아이템은 필터 미주입)

[백엔드 — 빈 문자열 → NULL 변환 검증]
- [ ] SP가 `ISNULL(@param, ...)` 또는 `@param IS NULL` 분기를 사용하는 경우: Repository에서 `string.IsNullOrEmpty(dto.Xxx) ? (string?)null : dto.Xxx` 변환 적용
- [ ] 빈 문자열 `""` 그대로 전달 시 ISNULL 기본값이 동작하지 않는 케이스 없음

[백엔드 — DynamicParameters null 전달 검증]
- [ ] 공통코드DDLB SP 등 모든 파라미터 필수인 SP 호출 시: `DynamicParameters.Add("P", null, DbType.String)` 방식 사용
- [ ] null 값을 익명 객체 속성으로 전달하는 패턴 없음 (Dapper 생략 위험)

[No placeholder 정책]
- [ ] 소스 전체에 "TODO", "미구현", "추후", "placeholder", stub alert 없음
- [ ] 모든 핸들러 함수가 실제 API 호출 또는 동작을 포함함

[파일 분리 유지 검증]
- [ ] ASIS에서 별도 .aspx로 존재했던 _01/_02/_03 등이 TOBE에서도 별도 파일로 생성됨
- [ ] 메인 Controller/Service/Repository에 타 서브페이지 로직이 병합되어 있지 않음
- [ ] 병합 예외를 적용한 경우 → 마이그레이션 로그에 사유가 기록되어 있음

[입력폼 테이블 레이아웃 검증]
> 판단 기준: 영역 성격 + ASIS 구조 — 상세 기준은 `phase2b/rules/forms.md` 참조
- [ ] **조회 조건 영역 (search-box 내부)** → `div.form-table` + `item-tit`/`item-cont` 확인 (`<table>` 사용 금지, 컬럼 수 무관)
- [ ] **데이터 영역 — ①rowspan≥2 ②colgroup≥6컬럼 ③colspan fill ④2계층th 중 하나라도** → `<table className="table table-bordered">` + `<colgroup>` + `<th scope="row">` 사용 확인
- [ ] **데이터 영역 — 위 조건 미해당** → `<div className="form-table">` + `item-tit`/`item-cont` 사용 확인 (`<table>` 사용 금지)
- [ ] table 조건 해당인데 `div.form-table` 패턴이 남아 있으면 → `<table>` 패턴으로 교체
- [ ] colgroup 열 수가 실제 th/td 셀 수와 일치함
- [ ] rowspan/colspan 있는 경우: ASIS 원본 값과 동일하게 적용됨
- [ ] 병합 셀 뒤에 불필요한 빈 `<td>` 없음

[한글 컬럼명 검증]
- [ ] DTO 속성명에 한글 없음
- [ ] TypeScript 인터페이스 필드명에 한글 없음
- [ ] GridCtrl dataField에 한글 없음
- [ ] 한글→영문 변환 항목이 마이그레이션 로그 `컬럼명 변경` 테이블에 기록됨

[저장 후 페이지 위치 고정]
- [ ] 페이징이 있는 그리드: `handleGrid01Search` 내 `resetGrid({ keepPaging: true })` 명시
- [ ] 저장 핸들러가 `handleGrid01Search()`를 호출 → keepPaging 자동 적용
- [ ] 삭제 핸들러도 동일하게 검색 재호출 패턴 사용

[그리드 저장 Validation]
- [ ] 필수 입력 컬럼에 `validationRules: [{ type: 'required' }]` 정의됨
- [ ] 저장 핸들러에서 `gridRef.current?.validate?.()` 호출 후 `isValid` 체크
- [ ] `isValid: false` 이면 API 호출 없이 즉시 return (GridCtrl이 오류 셀 하이라이트)

[마이그레이션 로그 최종 업데이트 — Phase 3가 SPEC 이력을 로그로 이관]
- [ ] `{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md` 파일이 존재함 (Phase 1이 생성한 골격)
- [ ] **SPEC의 `## 컬럼 변환 이력` 섹션**(Phase 2a 기록)을 읽어 로그의 `컬럼명 변경` 테이블로 이관
- [ ] **SPEC의 `## 기타 변경사항` 섹션**(Phase 2a가 DB 백업 등을 기록)을 읽어 로그의 `기타 변경사항` 테이블로 이관
- [ ] 파일 구조 변경 테이블 검증 (Phase 1 골격에 누락 항목이 있으면 Phase 3가 보완)
- [ ] SP 변경 테이블 검증 (모든 엔드포인트가 기록됨 — 누락 시 Phase 3가 보완)
- [ ] 함수 통합/분리 항목이 있으면 해당 테이블에 기록됨
- [ ] UI 구조 변경 항목이 있으면 해당 테이블에 기록됨
- [ ] 로그 파일 마지막에 갭 스캔 결과 섹션 추가:
      ```
      ## 갭 스캔 결과
      - 갭 항목 수: 0
      - 검증 완료 일시: YYYY-MM-DD HH:mm
      ```

[검증 — 최종 품질 게이트 (모든 항목 통과 필수)]
- [ ] 갭 스캔 결과: 미완성 항목 0개
- [ ] 위 모든 체크리스트 섹션에서 발견된 갭이 즉시 수정됨 (발견만 하고 미수정 상태로 완료 금지)
- [ ] 수정 후 재검증하여 동일 갭이 재발하지 않음을 확인
- [ ] 수정된 프로젝트의 빌드/타입체크 통과
- [ ] SPEC의 모든 SP 엔드포인트 ↔ TOBE Controller 액션 1:1 대응 최종 확인
- [ ] SPEC의 모든 그리드 이벤트 ↔ TOBE TSX 핸들러 1:1 대응 최종 확인
- [ ] SPEC의 모든 팝업 호출 ↔ TOBE DynamicModal/CommPopCtrl/ButtonModal 1:1 대응 최종 확인
- [ ] 주요 경로 수동 스모크 테스트 완료
````
