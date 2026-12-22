# Phase 2b Rules — CONTROLS (개별 컨트롤 변환 규칙)

> **로딩 조건**: SPEC에 다음 컨트롤이 있을 때 해당 항목만 확인
> - GridCtrl 컬럼 정렬 → 그리드 존재 시
> - CheckboxCtrl/RadioboxCtrl → ExCheckBox/ExRadio 변환 시
> - DDLCommCdCtrl → 코드테이블 기반 드롭다운 시
> - 로그인 사용자 정보 표시 → /auth/user API 사용 시
> - TextCtrl type / DxDateCtrl → 숫자·날짜 입력 있을 때
>
> **getMsg 상세 규칙은 `core.md`에 있음** (모든 페이지 필수 규칙이므로 항상 로드).

---

### GridCtrl 컬럼 정렬 속성 — `align` / `headerAlign` 규칙

GridCtrl 컬럼 정의에서 정렬 속성은 `align`과 `headerAlign`을 사용한다.
**DevExtreme의 `alignment` 속성을 직접 사용하지 않는다** — GridCtrl이 내부에서 `align` → `alignment`로 매핑한다.

```tsx
// ✅ 올바른 사용 — align, headerAlign
columns={[
  { dataField: 'sabeon', caption: '사번', type: 'text', width: 100,
    align: 'center', headerAlign: 'center' },
  { dataField: 'nm', caption: '성명', type: 'text', width: 150,
    align: 'left', headerAlign: 'center' },
  { dataField: 'amt', caption: '금액', type: 'text', width: 120,
    align: 'right', headerAlign: 'center' },
]}

// ❌ 금지 — DevExtreme alignment 직접 사용
columns={[
  { dataField: 'sabeon', caption: '사번', alignment: 'center' },           // ← alignment 금지
  { dataField: 'nm', caption: '성명', headerAlignment: 'center' },        // ← headerAlignment 금지
]}
```

| prop          | 용도           | 값                                  | 기본값               |
| ------------- | -------------- | ----------------------------------- | -------------------- |
| `align`       | 데이터 셀 정렬 | `'left'` \| `'center'` \| `'right'` | `'left'`             |
| `headerAlign` | 헤더 셀 정렬   | `'left'` \| `'center'` \| `'right'` | 미지정 시 align 따름 |

**⚠️ `headerAlign: 'center'` 명시 필수 규칙**

ASIS WebForms GridView는 모든 컬럼 헤더가 `HeaderStyle-HorizontalAlign="Center"` (중앙 정렬)이 관례다.
`DefaultColumn.tsx`의 `makeHeaderRenderer`는 `headerAlign`이 미지정이면 `style={{ textAlign: undefined }}`를 렌더링하며, 이는 브라우저 기본값(블록 요소 좌측 정렬)으로 표시된다.
**모든 visible 컬럼에 `headerAlign: 'center'`를 명시해야 하며, 좌측/우측 정렬이 필요한 컬럼만 `'left'`/`'right'`를 명시한다.**

| 컬럼 타입 / 상황 | `headerAlign` | `align` |
|---|---|---|
| text (일반 문자열) | `'center'` ← **필수** | 생략 가능 (기본 left) |
| number / currency | `'center'` ← **필수** | `'right'` 권장 |
| date | `'center'` ← **필수** | `'center'` 권장 |
| hyperlink | `'center'` ← **필수** | `'center'` 권장 |
| checkbox | `'center'` ← **필수** | `'center'` 권장 |
| `visible: false` 컬럼 | 생략 가능 (화면 미표시) | 생략 가능 |

```tsx
// ✅ 올바른 사용 — 모든 visible 컬럼에 headerAlign: 'center' 명시
columns={[
  { dataField: 'sabeon',  caption: '사번', type: 'text',   width: 100, align: 'center', headerAlign: 'center' },
  { dataField: 'nm',      caption: '성명', type: 'text',   width: 150,                  headerAlign: 'center' },
  { dataField: 'amt',     caption: '금액', type: 'number', width: 120, align: 'right',  headerAlign: 'center' },
  { dataField: 'regDt',   caption: '등록일', type: 'date', width: 110, align: 'center', headerAlign: 'center' },
  { dataField: 'hiddenCd', caption: '코드', type: 'text', visible: false },  // visible:false → 생략 가능
]}

// ❌ 금지 — headerAlign 미지정 시 text 컬럼 헤더가 left 정렬로 렌더링됨
columns={[
  { dataField: 'nm', caption: '성명', type: 'text' },  // headerAlign 누락 → 헤더 좌측 정렬
]}
```

**ASIS 변환 패턴:**

| ASIS (GridView)                        | TOBE (GridCtrl)         |
| -------------------------------------- | ----------------------- |
| `ItemStyle-HorizontalAlign="Center"`   | `align: 'center'`       |
| `HeaderStyle-HorizontalAlign="Center"` | `headerAlign: 'center'` |
| `HorizontalAlign="Right"`              | `align: 'right'`        |
| 헤더 정렬 미기재 (ASIS 관례)           | `headerAlign: 'center'` — **기본값으로 반드시 추가** |

---

### ⚠️ CheckboxCtrl / RadioboxCtrl — props 필수 규칙

이 두 컨트롤은 네이티브 `<input>`과 **prop 이름이 완전히 다르다.** 잘못된 props를 사용하면 런타임 오류가 발생한다.

#### CheckboxCtrl

```tsx
// ✅ 올바른 사용
<CheckboxCtrl
  data={[{ code: 'Y', codeNm: '급여공제' }]}   // 필수 — {code, codeNm}[] 형식
  initialValues={formData.geubyeoYn === 'Y' ? ['Y'] : []}  // 현재 선택값 배열
  onChange={(selected) =>                         // 인자는 string[] (boolean 아님)
    setFormData((prev) => ({ ...prev, geubyeoYn: selected.includes('Y') ? 'Y' : 'N' }))
  }
  disabled={!geubyeoEnabled}
/>

// 반복 체크박스 (요일 등) — data에 항목 1개, map 안에서 개별 렌더링
{DAYS_OF_WEEK.map((day) => (
  <CheckboxCtrl
    key={day}
    data={[{ code: day, codeNm: day }]}
    initialValues={selectedDays.includes(day) ? [day] : []}
    onChange={() => handleDayToggle(day)}
    disabled={!enabled}
  />
))}

// ❌ 금지 — 런타임 오류 발생 (Cannot read properties of undefined reading 'length')
<CheckboxCtrl label="급여공제" checked={true} onChange={(bool) => ...} />
```

#### ⚠️ ASIS CheckBoxList + 공통코드 API 패턴 → CheckboxCtrl 유지 (DDLCommCdCtrl 금지)

ASIS `CheckBoxList`가 `GetCommCodeList` / `SetDDL`로 항목을 동적 로드하는 경우,
**TOBE에서도 반드시 `CheckboxCtrl`을 사용한다. `DDLCommCdCtrl`로 변환하지 않는다.**

공통코드 항목을 직접 fetch해서 `data` prop에 바인딩한다:

```tsx
// ASIS: chk근로요일 (CheckBoxList) + SCFFCommon.GetCommCodeList("U59", ...)
// TOBE: CheckboxCtrl + 공통코드 fetch

const [geunroYoilItems, setGeunroYoilItems] = useState<{ code: string; codeNm: string }[]>([]);

useEffect(() => {
  const load = async () => {
    const res = await api.get<ApiResponse<{ code: string; codeNm: string }[]>>(
      '/api/comm/codes',
      { params: { cd1: 'U59' }, withCredentials: true }
    );
    setGeunroYoilItems(res.data.result ?? []);
  };
  void load();
}, []);

<CheckboxCtrl
  data={geunroYoilItems}
  initialValues={formData.geunroYoil ? formData.geunroYoil.split(',') : []}
  onChange={(selected) =>
    setFormData((prev) => ({ ...prev, geunroYoil: selected.join(',') }))
  }
/>
```

| ASIS 패턴 | TOBE 변환 |
|---|---|
| `CheckBoxList` + `GetCommCodeList("U59")` | `CheckboxCtrl` + 공통코드 fetch → `data` prop |
| `CheckBoxList` + `SetDDL(...)` | `CheckboxCtrl` + 공통코드 fetch → `data` prop |
| `RadioButtonList` + `GetCommCodeList(...)` | `RadioboxCtrl` + 공통코드 fetch → `data` prop |

> **선택값 저장**: ASIS가 선택값을 콤마 구분 문자열로 저장하는 경우(`SilseupYoil` 등),
> `initialValues`: `value.split(',')` / `onChange`: `selected.join(',')` 패턴을 사용한다.

#### RadioboxCtrl

```tsx
// ✅ 올바른 사용
<RadioboxCtrl
  data={[                                    // 필수 — {code, codeNm}[] 형식
    { code: '1', codeNm: '사번' },
    { code: '2', codeNm: '학번' },
  ]}
  initialValue={rbtGbn}                      // 현재 선택값 (string, 단수)
  onChange={(val) => setRbtGbn(val)}         // 인자는 string (boolean 아님)
/>

// ❌ 금지 — 런타임 오류 발생
<RadioboxCtrl value={rbtGbn} items={[{ value: '1', label: '사번' }]} onChange={(bool) => ...} />
```

| prop           | CheckboxCtrl                   | RadioboxCtrl                 |
| -------------- | ------------------------------ | ---------------------------- |
| 항목 목록      | `data: { code, codeNm }[]`     | `data: { code, codeNm }[]`   |
| 현재값         | `initialValues: string[]`      | `initialValue: string`       |
| 변경 콜백 인자 | `(selected: string[]) => void` | `(selected: string) => void` |
| **금지 props** | `label`, `checked`, `items`    | `value`, `items`, `label`    |

---


---

### DDLCommCdCtrl — ASIS DDL 변환 규칙 ⚠️

ASIS DDL 드롭다운은 **두 가지 패턴**이 있으며, TOBE에서 각각 다른 `selectType`을 사용한다.

---

#### 패턴 1 — `ExDropDownList` 속성 기반 (`P1/P2/P3`) → `selectType="p"`

ASIS `.aspx`에서 `P1`, `P2`, `P3` 속성이 직접 태그에 선언된 경우:

```html
<!-- ASIS -->
<cc1:ExDropDownList id="ddlDaehagGb" P3="C57" P2="1" P1="4" />
<cc1:ExDropDownList id="ddlJanghagCd" P1="TBG001M" P2="13%" CodeType="_일반" />
```

```tsx
// TOBE — selectType="p" 사용 (GetCommCdList API 호출)
<DDLCommCdCtrl
  selectType="p"
  P3="C57"
  P2="1"
  P1="4"
/>

<DDLCommCdCtrl
  selectType="p"
  pType="AN"
  P1="TBG001M"
  P2="13%"
/>
```

> `pType="AN"`은 TBG001M(장학코드) 계열에만 적용. P1/P2/P3는 ASIS 태그 속성을 **그대로** 복사한다.

---

#### 패턴 2 — `SetDDL()` 함수 호출 → `selectType="c"`

ASIS `.aspx.cs`에서 `COMMCommon.SetDDL`, `COMMDxControl.SetDDL`, `ADFFCommon.SetDDL` 함수로 동적으로 설정하는 경우:

```csharp
// ASIS — SetDDL(control, P1_aSystemCd, P2_aTableNm, P3_aTableColumn, P4_aCd1, ...)
COMMCommon.SetDDL(ddlJigeubGb, "COMM", "TAA020M", "COMM_CD", "D27", "", "", "", "", "");
COMMCommon.SetDDL(ddlBankGb,   "COMM", "TAA020M", "COMM_CD", "A05", "", "", "", "", "");
```

```tsx
// TOBE — selectType="c" + P2→aTableNm, P3→aTableColumn, P4→aCd1 직접 매핑
<DDLCommCdCtrl
  selectType="c"
  aSystemCd="COMM"
  aTableNm="TAA020M"
  aTableColumn="COMM_CD"
  aCd1="D27"
/>
```

**🚨 `SetDDL` 파라미터 매핑 규칙 (예외 없음):**

| ASIS `SetDDL` 파라미터 위치 | TOBE props |
| --------------------------- | ---------- |
| P1 (예: `"COMM"`) | `aSystemCd` |
| P2 (예: `"TAA020M"`) | `aTableNm` — **반드시 P2 값 그대로** 사용. `"COMM"` 등 임의 값 금지 |
| P3 (예: `"COMM_CD"`) | `aTableColumn` |
| P4 (예: `"D27"`, `"A05"`) | `aCd1` |

> ❌ 절대 금지: `aTableNm="COMM"`, `aTableColumn="D27"` 조합 — `aTableNm`은 반드시 실제 테이블명(`"TAA020M"` 등)이어야 하고, 코드 분류값은 `aCd1`에 배치해야 한다.

---

#### 공통 핵심 props

| prop                | 타입                           | 필수            | 설명                                               |
| ------------------- | ------------------------------ | --------------- | -------------------------------------------------- |
| `selectType`        | `'p'` \| `'c'`                 | **Y**           | **패턴 1** → `'p'`, **패턴 2** → `'c'`             |
| `aSystemCd`         | `string`                       | 패턴 2만        | `"COMM"`, `"GEFF"`, `"SCFF"` 등 (P1 값)           |
| `aTableNm`          | `string`                       | 패턴 2만        | 실제 테이블명 (P2 값 그대로), 예: `"TAA020M"`      |
| `aTableColumn`      | `string`                       | 패턴 2만        | 컬럼명 (P3 값), 예: `"COMM_CD"`                    |
| `aCd1` ~ `aCd5`     | `string`                       | N               | 추가 조건 파라미터 (P4~P8 값)                      |
| `P1` ~ `P7`         | `string`                       | 패턴 1만        | ASIS 태그 속성 그대로 복사                         |
| `pType`             | `string`                       | N               | TBG001M 계열 장학코드에만 `"AN"` 지정              |
| `aAll`              | `string`                       | N               | 전체 항목 코드 (예: `"%"`)                         |
| `selectedCode`      | `string`                       | N               | 현재 선택값 (초기값 용도)                          |
| `onSelect`          | `(item?: ISelectItem) => void` | N               | 선택 변경 콜백                                     |
| `showAllSelect`     | `boolean`                      | N (기본 `true`) | `(전체)` 항목 포함 여부                            |
| `ref`               | `DDLCommCdCtrlHandle`          | N               | 명령형 API (`reload`, `setSelectedCode` 등)        |

`SelectCtrl` + `COMMCommonHelper.getCommCdList` 조합은 **금지**한다. `DDLCommCdCtrl`이 API 호출과 바인딩을 모두 처리한다.

> ⚠️ **SPEC의 `### DDL 공통코드 목록` 테이블**을 반드시 확인하고 각 행의 `selectType`, `aTableNm`, `aTableColumn`, `aCd1` 값을 그대로 사용한다.

#### `showAllSelect` 규칙

- 검색 조건 드롭다운 → `true` (기본값, 생략 가능) → "(전체)" 항목 포함
- 입력폼 필수 선택 드롭다운 → `false`

#### `ref` 활용 — 명령형 API (`DDLCommCdCtrlHandle`)

`DDLCommCdCtrl`은 `ref`를 통해 아래 메서드를 제공한다:

| 메서드                                          | 설명                |
| ----------------------------------------------- | ------------------- |
| `reload()`                                      | 서버에서 다시 로드  |
| `setSelectedCode(code)`                         | 코드로 선택         |
| `setSelectedIndex(index)`                       | 인덱스로 선택       |
| `getSelectedCode()`                             | 현재 선택 코드 반환 |
| `getItems()`                                    | 현재 목록 반환      |
| `addItem(item, index?)`                         | 항목 추가/수정      |
| `addItemAndSelect(item, insertIndex?, select?)` | 추가 + 즉시 선택    |
| `removeItem(code)`                              | 항목 삭제           |
| `removeItemAndSelect(code, opts?)`              | 삭제 + 다음 선택    |

```tsx
// ref 선언
const ddlRef = useRef<DDLCommCdCtrlHandle>(null);

// 사용 예시
ddlRef.current?.reload();
ddlRef.current?.setSelectedCode("001");
const items = ddlRef.current?.getItems() ?? [];
```

#### import

```tsx
import { DDLCommCdCtrl } from "@shared/ui/controls";
import type { DDLCommCdCtrlHandle } from "@shared/ui/controls/systemctrls/DDLCommCdCtrl";
import type { ISelectItem } from "@shared/lib/interface/common/control";
```

> **`SelectCtrl`은 공통코드 드롭다운에 사용 금지.** 정적 데이터 배열을 직접 바인딩하는 경우에만 `SelectCtrl`을 사용할 수 있다.

**⚠️ 드롭다운 컴포넌트 선택 기준 — 반드시 아래 표를 확인 후 결정 (→ KI-022 관련):**

| ASIS 패턴 | 시나리오 | 사용할 컴포넌트 |
|-----------|---------|--------------|
| `CodeType=_None` (Y/N 등 고정값, SetDDL 없음) | 고정값 2~3개 | `SelectCtrl` (`DropdownCtrl` 금지 — KI-060·GC-066) |
| `CodeType=공통코드` + SetDDL 호출 | 공통코드 API 연동 | `DDLCommCdCtrl` |
| 정적 배열 직접 바인딩 (하드코딩 목록) | 코드가 아닌 직접 목록 | `SelectCtrl` |

> **혼용 금지**: 공통코드 API 연동이 필요한 드롭다운에 `SelectCtrl`을 사용하지 않는다. `DropdownCtrl`은 어떤 경우에도 사용하지 않는다(KI-060).  
> 정적 목록에 `DDLCommCdCtrl`을 사용하지 않는다.  
> ASIS 코드를 읽어 패턴을 확인한 후 결정한다.

---

### 로그인 사용자 정보 표시 — `/auth/user` API 필수 규칙 ⚠️

ASIS의 `COMMCookies.APP_GaeinNo` / `APP_UserNm` / `APP_InsaSosogNm` 표시를 TOBE로 변환할 때:

**`sessionStorage`에는 `csrf-token`만 저장됨 — `sabeon`, `nm`, `buseoNm` 등의 키는 존재하지 않는다.**

```tsx
// ❌ 잘못된 패턴 — sessionStorage에 해당 키가 없어서 항상 빈 값
const sabeon = sessionStorage.getItem("sabeon") ?? "";

// ✅ 올바른 패턴 — /auth/user API 호출
import type { IUserInfo } from "@shared/lib/interface/auth/auth";

const [loginSabeon, setLoginSabeon] = useState("");
const [loginNm, setLoginNm] = useState("");
const [loginBuseo, setLoginBuseo] = useState("");

useEffect(() => {
  const loadUserInfo = async () => {
    try {
      const res = await api.get<ApiResponse<IUserInfo>>("/auth/user", {
        withCredentials: true,
      });
      const user = res.data.result;
      setLoginSabeon(user?.sabeon ?? "");
      setLoginNm(user?.userNm ?? "");
      setLoginBuseo(user?.sosogNm ?? "");
    } catch (err) {
      console.error("사용자 정보 로드 실패", err);
    }
  };
  void loadUserInfo();
}, []);
```

**`IUserInfo` 필드 → ASIS `COMMCookies` 매핑 (GC-033):**

근거: ASIS `COFF/CCOMM.BIZ/COMMCookies.cs`의 쿠키 키 ↔ TOBE `UserInfoService.cs`(합본 `EobmuSosog`을 고정폭 파싱). 쿠키 키 이름과 TOBE 필드명이 같다.

| ASIS `COMMCookies`                       | 쿠키 키     | TOBE `IUserInfo` 필드 |
| ---------------------------------------- | ----------- | --------------------- |
| `APP_GaeinNo` (사번)                    | `5`         | `user?.sabeon`        |
| `APP_UserNm` (성명)                     | `2`         | `user?.userNm`        |
| `APP_RoleCd` (롤)                       | `4`         | `user?.roleId`        |
| `APP_InsaCheoCd` (인사 처/대학)         | `daehag`    | `user?.daehagCd`      |
| `APP_InsaBuCd` (인사 부/학부)           | `hagbu`     | `user?.hagbuCd`       |
| `APP_InsaSosogCd` (인사소속코드)        | `sosog`     | `user?.sosogCd`       |
| `APP_InsaSosogNm` (인사소속명)          | `sosog_nm`  | `user?.sosogNm`       |
| `APP_EobmuCheoCd` (업무 처/대학)        | `daehag2`   | `user?.daehag2`       |
| `APP_EobmuBuCd` (업무 부/학부)          | `hagbu2`    | `user?.hagbu2`        |
| `APP_EobmuSosogCd` (업무소속코드)       | `sosog2`    | `user?.sosog2`        |
| `APP_EobmuSosogNm` (업무소속명)         | `sosog_nm2` | `user?.sosogNm2`      |

> 🚫 **`user.eobmuSosog`는 코드가 아니다** — `"11333 11335 11335 OO처 OO팀"` 같은 합본 문자열이다.
> 5자리 코드와 비교(`=== '11017'`)하면 **항상 false** → 권한 조건부 버튼이 누구에게도 안 보인다.
> API body의 코드 필드에 넣어도 SP 매칭이 실패한다. 코드가 필요하면 위 표의 `daehag2`/`hagbu2`/`sosog2`를 쓴다.
> (실사례: VJA006·SLB001_03·TJB001_01/03/06 — 합본 비교로 권한 버튼 영구 미노출. scan `USERINFO-COMBINED-CMP`가 검출)
>
> ⚠️ **세그먼트 혼동 금지** — ASIS가 `APP_EobmuBuCd`면 `hagbu2`, `APP_EobmuSosogCd`면 `sosog2`다. 같은 코드값(예: `11027`)이라도
> 다른 세그먼트와 비교하면 소속 계층이 다른 사용자에게서 결과가 갈린다 (실사례: TEC010_01 — ASIS `EobmuBuCd`인데 TOBE `sosog2`).

#### 권한·사용자조건 분기 변환 (GC-033)

ASIS는 버튼·패널·탭 노출을 공통 권한이 아니라 **페이지 코드에 하드코딩**한다 (`if (COMMCookies.APP_EobmuSosogCd == "11017") btnX.Visible = true;`,
`if (IsAdmin)`, `IsYesanAdmin(sabeon)` 등). TOBE `taa151m` 버튼권한은 이 분기를 대신하지 않는다(미등록 = 전부 노출).
SPEC `### 권한·사용자조건 분기표`의 **모든 행**을 TSX에 1:1 구현한다:

- 조건 필드는 위 매핑표대로 변환 — 비교 연산자·코드 목록·`else` 분기를 ASIS 그대로 옮긴다 (코드 목록은 상수 배열로 추출 가능).
- `Visible` → 조건부 렌더링(`{canX && <ButtonCtrl … />}`), `Enabled`/`ClientEnabled` → `disabled={!canX}`. 둘을 바꿔 쓰지 않는다.
- 사용자 정보가 로드되기 전에는 권한 버튼을 **숨김(false) 기본값**으로 둔다 (로드 전 깜빡 노출 금지).
- 서버가 판단해야 하는 값(`IsAdmin`·`IsYesanAdmin` 등 DB 조회형)은 프론트에서 추정하지 말고 SPEC에 기재된 백엔드 판단 경로(`dto.CurrentPageIsAdmin`·전용 조회 API)를 따른다.
- 분기표가 "데이터 범위"(조회 파라미터를 사용자 값으로 고정 등)인 행은 백엔드에서 세션 값으로 주입하는 것을 우선한다(KI-069).

```tsx
// ASIS(KDB06U): if (COMMCookies.APP_EobmuBuCd == "11027" || ... == "11803") tlbBtn.Etc2Visible = true; else false;
const GUMAE_BU_CD = ['11027', '11803'];
const [canCancel, setCanCancel] = useState(false);            // 로드 전 숨김
// /auth/user 로드 후
setCanCancel(GUMAE_BU_CD.includes(user?.hagbu2 ?? ''));       // EobmuBuCd → hagbu2
// 렌더
{canCancel && <ButtonCtrl groupId="ETC2" text="완료취소" onClick={handleCancel} />}
```

**자동입력 패턴** — ASIS가 `COMMCookies`로 폼 초기값을 세팅하는 경우:

```tsx
// 마운트 시 로그인 사용자 정보로 폼 초기값 세팅
useEffect(() => {
  const loadUserInfo = async () => {
    try {
      const res = await api.get<ApiResponse<IUserInfo>>("/auth/user", {
        withCredentials: true,
      });
      const user = res.data.result;
      setSearchParams((prev) => ({
        ...prev,
        sosogCd: user?.sosogCd ?? "", // 인사소속코드 자동입력
      }));
      setSosogNm(user?.sosogNm ?? ""); // 명칭은 별도 state
    } catch (err) {
      console.error("사용자 정보 로드 실패", err);
    }
  };
  void loadUserInfo();
}, []);
```

---


---

### TextCtrl `maxLength` — 모든 텍스트 입력에 필수 지정

`TextCtrl`(검색조건·입력폼·그리드 인라인 입력 불문, `type` 값 무관)은 **항상 `maxLength`를 지정**한다.
누락 시 입력 길이 제한이 없어 DB 컬럼 길이를 초과한 값이 저장 시도되어 오류·데이터 잘림을 유발한다.

값 결정 우선순위:
1. ASIS `<asp:TextBox MaxLength="N">` 값이 있으면 그대로 이전
2. 없으면 대상 DB 컬럼 길이(SPEC·column-naming-map 참고)로 지정
3. 둘 다 확인 불가하면 필드 성격에 맞는 안전한 기본값을 지정하고 SPEC에 "⚠️ 확인 필요"로 표기

**예외**: 표시 전용(사용자 입력 불가) 필드는 생략 가능. 표시 전용 속성은 **같은 모듈 형제 페이지의 다수 관행**(`disabled` 또는 `readOnly`)을 따른다 — ECFF/ARTI 는 `disabled`(실측 273:6, 작업자 수정 VFE002_01·VFF001_01·VFF002_01) (GC-068, component-standard-checker 판정).

```tsx
// ✅ 올바른 사용
<TextCtrl id="TXX001_txtNm" value={formData.nm} maxLength={50}
  onChange={(v) => setFormData((p) => ({ ...p, nm: v }))} />

// ❌ 금지 — maxLength 누락
<TextCtrl id="TXX001_txtNm" value={formData.nm}
  onChange={(v) => setFormData((p) => ({ ...p, nm: v }))} />

// ✅ 예외 — 표시 전용 필드는 생략 가능 (disabled/readOnly 는 모듈 관행 — GC-068)
<TextCtrl id="TXX001_txtNm" value={formData.nm} disabled />
```

---

### 컨트롤 inline style 금지 — 표준 예외만 허용 (KI-062)

검색폼·조회폼·입력폼의 **컨트롤(TextCtrl/SelectCtrl/DDLCommCdCtrl/DxDateCtrl/CommPopCtrl 등)에 임의 inline style을 추가하지 않는다.**
DevExtreme/Bootstrap 컴포넌트는 내부 padding·border를 자체 처리하므로, 임의 style은 셀 크기를 표준에서 벗어나게 한다. 폭은 컨테이너(`col-md-6 col-xxl-3` 등)가 결정한다.

**허용 예외 (이것만)**:

| 예외 | 용도 |
|---|---|
| `style={{ width: 60 }}` | 학기 등 단독 소형 입력칸 (quick-ref 표준 패턴) |
| `style={{ width: '80px' }}` | 연도(yy) 4자리 입력칸 |
| `style={{ width: 140 }}` | 날짜(DxDateCtrl) 표준 폭 |
| `style={{ display: 'none' }}` | 숨김 DDL 로더 패턴 |
| 레이아웃 **컨테이너 div**의 `flex`/`minWidth: 0` | 그리드 오버플로우 방지 (patterns.md) |

```tsx
// ❌ 금지 — 임의 padding/width/fontSize/color 추가
<SelectCtrl style={{ width: 120, padding: '8px', boxSizing: 'border-box' }} ... />
<TextCtrl style={{ width: 200 }} ... />

// ✅ 표준 — inline style 없이 컨테이너에 맞춰 자동 폭
<div className="col-md-6 col-xxl-3">
  <SelectCtrl id="TXX001_ddlGubun" ... />
</div>
```

> W-\* 폭 조정 클래스와 그 밖의 inline style은 **부득이한 경우가 아니면 사용 금지** (developer_guide). ASIS 픽셀 폭을 그대로 옮기지 말 것 — 수령팀 피드백(2026-07) "인라인스타일 빼기".

---

### TextCtrl `type` 속성 — ASIS 숫자 전용 입력 변환 필수 규칙

ASIS에서 숫자만 입력받는 컨트롤은 TOBE에서 `TextCtrl`의 `type` prop으로 반드시 변환한다.
SPEC의 컨트롤 목록에 `inputType=...`이 표기된 필드는 해당 type을 그대로 적용한다.
SPEC에 명시되지 않았더라도, ASIS 코드·페이지 맥락·필드명에서 숫자 전용임이 판단되면 적절한 type을 적용한다.

| TextCtrl type | 동작                               | 적용 대상                            |
| ------------- | ---------------------------------- | ------------------------------------ |
| `'number'`    | 숫자 외 문자 실시간 제거 (`/\D/g`) | 건수, 차수, 학번, 사번, 순번 등 정수 |
| `'decimal'`   | 숫자 + 소수점 1개만 허용           | 성적, 비율, 평점, 환율 등            |
| `'currency'`  | 숫자 + 천단위 쉼표 자동 포매팅     | 금액, 단가, 예산액 등                |
| `'tel'`       | 숫자 + 전화번호 형식 자동 포매팅   | 전화번호, 팩스번호                   |

```tsx
// ASIS: <asp:TextBox ID="txtCnt" onkeypress="fn_OnlyNum()" MaxLength="3" />
// TOBE:
<TextCtrl id="TXX001_txtCnt" type="number" maxLength={3}
  value={formData.cnt ?? ''} onChange={(v) => setFormData((p) => ({ ...p, cnt: v }))} />

// ASIS: <asp:TextBox ID="txtAmt" onkeypress="fn_OnlyNum()" /> (금액 필드)
// TOBE:
<TextCtrl id="TXX001_txtAmt" type="currency" maxLength={15}
  value={formData.amt ?? ''} onChange={(v) => setFormData((p) => ({ ...p, amt: v }))} />

// ASIS: <asp:TextBox ID="txtScore" /> + .aspx.cs에서 decimal.Parse 사용
// TOBE:
<TextCtrl id="TXX001_txtScore" type="decimal" maxLength={5}
  value={formData.score ?? ''} onChange={(v) => setFormData((p) => ({ ...p, score: v }))} />

// ASIS 컬럼이 decimal(p,s)인 필드 — 자릿수 제한 prop으로 정밀도 강제 (2026-08-18 공통컨트롤 추가, GC-020)
// 예: decimal(7,2) → integerDigits={5} decimalDigits={2}  (integerDigits = p - s)
<TextCtrl id="TXX001_txtHwanyul" type="decimal" integerDigits={5} decimalDigits={2}
  value={formData.hwanyul ?? ''} onChange={(v) => setFormData((p) => ({ ...p, hwanyul: v }))} />
```

**`integerDigits` / `decimalDigits` 주의 (type="decimal" 전용):**
- 두 prop 중 하나라도 지정하면 **onChange로 올라오는 값 자체가 잘린 값**이다 — 상위 state·저장 페이로드에 원본이 남지 않으므로, 저장 직전 별도 반올림·자릿수 검증 코드를 중복으로 넣지 않는다.
- 자릿수 제한은 이 두 prop으로 일원화한다 — `maxLength`로 어림잡는 방식(소수점·부호 포함 계산)은 사용하지 않는다.
- `decimalDigits={0}`은 소수부를 통째로 버리고 정수부만 반환한다.

**판단 기준 우선순위:**

1. SPEC `inputType=...` 표기가 있으면 → 그대로 적용 (최우선)
2. ASIS `.aspx`에 `onkeypress`/`onkeydown` 숫자 필터 함수가 있으면 → 필드 성격에 맞는 type 적용
3. ASIS `.aspx.cs`에서 해당 필드를 숫자형으로 변환(`int.Parse`, `decimal.Parse`)하면 → type 적용
4. 필드명·라벨이 명백히 숫자 성격(금액, 건수, 차수, 성적, 전화번호 등)이면 → type 적용

**`type` 미지정 시 기본값은 `'text'`** — 숫자 전용이 아닌 일반 텍스트 필드는 type을 생략하거나 `type="text"`를 사용한다.

---

### TextCtrl `multiline` prop — 소문자 l 필수 ⚠️ (→ KI-035)

여러 줄 입력이 필요한 경우 반드시 `multiline` **(소문자 l)** prop을 사용한다.

```tsx
// ✅ 올바른 사용
<TextCtrl multiline={true} rows={5} value={formData.memo ?? ''} onChange={(v) => ...} />

// ❌ 절대 금지 — multiLine (대문자 L)은 존재하지 않는 prop → 빌드 오류
<TextCtrl multiLine={true} value={...} onChange={...} />
```

| prop | 올바른 형태 | 금지 형태 |
|------|-----------|---------|
| 여러 줄 입력 | `multiline` (소문자 l) | `multiLine` (대문자 L) |

---

### GridCtrl 하이퍼링크 — `onLinkClick` 배치 규칙 ⚠️ (→ KI-033)

`onLinkClick`은 **`GridCtrl` 컴포넌트 prop이 아니라**, `type: 'hyperlink'` **컬럼 정의 내부** prop이다.

> **hyperlink 컬럼 상단 필터 (2026-08-18 공통컨트롤 변경, GC-020)** — hyperlink 컬럼도 이제 상단 필터 행이 기본 활성화된다(정렬·헤더 드롭다운 필터는 여전히 차단). 끄려면 컬럼에 `cssClass: 'subheader-hidden'`. ASIS에 없던 필터 행이 hyperlink 컬럼에 보이는 것은 **컨트롤 기본동작이며 결함이 아니다** (검증 시 오탐 금지).

```tsx
// ❌ 절대 금지 — GridCtrl props에 직접 전달 → 빌드 오류
<GridCtrl
  data={gridData}
  columns={columns}
  onLinkClick={handleLinkClick}   // ← GridCtrl에 없는 prop
/>

// ✅ 올바른 패턴 — 컬럼 정의에 배치
const columns: DxGridColumnProps[] = [
  {
    dataField: 'gwanliNo',
    caption: '관리번호',
    type: 'hyperlink',
    onLinkClick: handleLinkClick,   // ← 컬럼 정의 내부 ✅
    align: 'center',
    headerAlign: 'center',
  },
];

<GridCtrl gridTitle="{그리드 제목}" data={gridData} columns={columns} />
```

---

### ButtonCtrl `etcId` 허용값 규칙 ⚠️ (→ KI-034)

`ButtonCtrl`의 `etcId` prop은 **프레임워크에서 정의한 허용값**만 사용 가능하다.  
허용값 목록에 없는 값(예: `'search'`)은 빌드 오류를 발생시킨다.

```tsx
// ❌ 절대 금지 — 허용값 아님 → 빌드 오류
<ButtonCtrl etcId="search" text={getMsg('1')} onClick={handleSearch} />

// ✅ 올바른 패턴 — etcId 없이 사용 (버튼 기능에 영향 없음)
<ButtonCtrl text={getMsg('1')} onClick={handleSearch} />

// ✅ 허용값 사용 예시
<ButtonCtrl etcId="reset" text={getMsg('542')} onClick={handleReset} />
<ButtonCtrl etcId="download" text={getMsg('6')} onClick={handleDownload} />
```

**원칙**: `etcId` 사용 전 프레임워크 타입 정의에서 허용값 확인. 확신이 없으면 `etcId` prop 자체를 사용하지 않는다.

---

### 날짜 컨트롤 — `DxDateCtrl` 필수

모든 날짜 입력(년, 월, 일, 년월, 년월일 단일 입력 포함)에 **반드시** `DxDateCtrl`을 사용한다.

```tsx
<DxDateCtrl
  id="TIE08U_dtFrDt"
  value={searchParams.frDt}
  onChange={(v: string) => setSearchParams({ ...searchParams, frDt: v })}
  displayFormat="yyyy.MM.dd"
  outputFormat="yyyyMMdd"
  required
/>
```

#### 학년도(yyyy)·년월(yyyyMM) 단독 입력 — `calendarOptions.zoomLevel` **필수**

ASIS가 **학년도만**(`yyyy`) 또는 **년월만**(`yyyyMM`) 받는 입력일 때, `displayFormat`/`outputFormat`만 지정하면 캘린더가 풀(월/일) 모드로 열려 사용자가 학년도/월을 선택할 수 없다. 추가로 사용자가 input에 직접 텍스트 입력해도 controlled component라 onChange가 트리거되지 않아 React state가 갱신되지 않는다 → 검색 시 항상 초기값으로 SP 호출.

따라서 아래 두 옵션을 **반드시** 함께 지정한다.

| ASIS 입력 단위 | displayFormat / outputFormat | calendarOptions zoomLevel |
|---|---|---|
| 학년도만 (yyyy) | `"yyyy"` / `"yyyy"` | `'decade'` |
| 년월 (yyyyMM) | `"yyyy.MM"` / `"yyyyMM"` | `'year'` |

```tsx
{/* 학년도(yyyy) 단독 입력 — SLB002·SLB004 패턴 */}
<DxDateCtrl
  id="SLB004_dtYy"
  value={searchParams.yy ?? ''}
  onChange={(v) => setSearchParams((prev) => ({ ...prev, yy: v }))}
  required={true}
  displayFormat="yyyy"
  outputFormat="yyyy"
  dateBoxProps={{ placeholder: '년도', width: 100 }}
  calendarOptions={{
    zoomLevel: 'decade',
    minZoomLevel: 'decade',
    maxZoomLevel: 'decade',
  }}
/>
```

```tsx
{/* 년월(yyyyMM) 단독 입력 */}
<DxDateCtrl
  id="..._dtYyMm"
  value={searchParams.yyMm ?? ''}
  onChange={(v) => setSearchParams((prev) => ({ ...prev, yyMm: v }))}
  required={true}
  displayFormat="yyyy.MM"
  outputFormat="yyyyMM"
  calendarOptions={{
    zoomLevel: 'year',
    minZoomLevel: 'year',
    maxZoomLevel: 'year',
  }}
/>
```

> **금지**: `displayFormat="yyyy"`만 두고 `calendarOptions`를 생략하는 패턴.  
> Phase 3 갭 스캔이 이를 Critical 갭으로 잡는다 (KI-042).

---

### 조회 팝업 버튼 — 코드 입력칸에 붙인 조합 (GC-074, scan `POPUP-TEXT-BUTTON`)

ASIS 의 "텍스트박스 + 돋보기 버튼(btn_icon search)" 은 **`CommPopCtrl`**(코드+버튼+명, `system/src/pages/testpages/TEST11.tsx` 예제)로 옮긴다.
CommPopCtrl 로 담기 어려운 특수 구성(조회 조건에 따라 코드/명 입력이 바뀌는 등)은 **같은 `input-group` 안**에 `TextCtrl` + 아이콘 `ButtonCtrl` 을 붙인다(작업자 VFB004_01 물품분류코드).

```tsx
// ✅ 기본 — CommPopCtrl
<CommPopCtrl<ICPopHosilInfoDto> id="TXX001_popHosilNo" codeValue={form.hosilNo} nameValue={form.hosilNm} … componentCode="CPopHosilSearch01" appCode="system" />

// ✅ 특수 구성 — input-group 에 붙인 아이콘 버튼
<div className="input-group">
  <TextCtrl id="TXX001_txtMulpumCd" value={form.mulpumCd} onChange={…} />
  <ButtonCtrl id="TXX001_btnMulpum" groupId="SEARCH" variant="light" type="button" onClick={() => void openMulpumPopup()} />
</div>

// ❌ 입력칸과 떨어진 별도 "검색" 버튼
<div className="col"><TextCtrl id="TXX001_txtCd" … /></div>
<div className="col-auto"><ButtonCtrl text="검색" onClick={() => void openPopup()} /></div>
```

---

### 소속검색 팝업 — ASIS AAA16U는 반드시 `SosogSearch` (KI-081, GC-012)

ASIS `AAA16U.aspx`/`AAA26U 외 AAA16U.ascx`(공통 소속검색)는 TOBE **`SosogSearch`**(`apps/system/src/pages/common/pop/`)로 변환한다. `SosogSearch`는 여러 ASIS 소속검색 팝업을 흡수한 **다형 팝업**으로, `type: 'aaa16u'` 판별자 또는 `searchMode`(geff/geff_yesan/ecff_yesan/corp/gigwan/geff_acnt) 분기가 **배타적**으로 동작한다.

> 🚫 **`CommonSosogSearch` 사용 금지 (AAA16U 대체로)** — 이름이 비슷하지만 파라미터가 `{dtGb, searchNm}` 2개뿐인 전혀 다른 팝업(ASIS `CPopSosogSearchR2.aspx` 대응). AAA16U의 기준일(`frDt`)·소속레벨·주야구분 필터가 통째로 유실된다 (SIB006~009 실사고). **팝업은 이름 유사성이 아니라 popup-registry 매핑으로 선택한다.**

**표준 호출 (CommPopCtrl + payloadBuilder):**

```tsx
import { ISosogSearchData } from '@shared/lib/interface/pop/common/SosogSearch';

<CommPopCtrl<ISosogSearchData>
  id="{PAGE_ID}_popSosog"
  codeValue={searchParams.sosogCd} nameValue={searchParams.sosogNm}
  onChangeCode={(v) => handleChangeSearchParam('sosogCd', v)}
  onChangeName={(v) => handleChangeSearchParam('sosogNm', v)}
  getCode={(r) => r.sosogCd ?? ''}
  getName={(r) => r.sosogNm ?? ''}
  title="소속코드조회"
  componentCode="SosogSearch"
  appCode="system"
  payloadBuilder={({ codeValue, isEnter }) => ({
    Keyword: codeValue,        // ⚠️ 대문자 K — 소문자 keyword는 초기 키워드가 통째로 유실됨
    type: 'aaa16u',            // ⚠️ 누락 시 searchMode 분기로 새서 다른 SP를 탐
    date: util.getNowDate(),   // 화면이 학년도 등 기준일을 요구하면 그 값을 유지 (오늘로 바꾸지 말 것)
    sosog: '', sosogCode: '',  // sosogCode=초기 코드값, sosogCd=상위 소속 필터 (별개 의미)
    select: '1', arg: '1', isAllShow: true, isEnter,
  })}
  codeMaxLength={5} nameMaxLength={20}
  modalWidth={800}
/>
```

- `codePlaceholder`/`namePlaceholder`/`codeWidthClass`/`nameWidthClass`/`nameDisabled`는 기본값(코드/명·col-5·col-7·true)과 같으면 생략.
- **계층 코드가 필요한 화면**(ASIS `hidFirst`/`hidSecond`/`hidThird` 사용): 제네릭을 `SosogInfo`(`@shared/lib/types/pop/common/commontypes`)로 잡고 `r.sosogCd1`/`sosogCd2`/`sosogCd3` 사용 — `hidFirst/hidSecond/hidThird`는 새 계약에 존재하지 않는다.
- 구 타입 `IAAA16UGrid01Dto`·`componentCode="AAA16U"`는 **폐기 예정** — 신규 생성 금지 (scan 검출).

---

### ASIS `visible="false"` 컨트롤 — TOBE 노출·SP 파라미터화 금지 (KI-077)

ASIS `.aspx`에서 컨트롤(또는 그 컨트롤을 감싼 부모 `<div>`)에 **`visible="false"`가 걸려 있으면, 화면에 보이지 않고 사용자가 값을 바꿀 수 없다.** 이런 컨트롤은 대부분 세션 쿠키 값으로만 세팅되어 페이저 URL 구성 등 내부 용도로만 쓰이고, 실제 조회 SP 호출에는 파라미터로 전달되지 않는 경우가 많다(`.aspx.cs`의 실제 `Retrieve()`/SP 호출부에서 해당 컨트롤 값이 `SetParam`되는지 직접 확인할 것).

**TOBE 변환 시**:
1. `visible="false"` 컨트롤은 **화면에 노출된 편집 가능 필드로 만들지 않는다** — SPEC이 "미노출 유지"라고 명시했으면 그대로 따른다.
2. ASIS 실제 SP 호출부(`Retrieve()` 등)에 해당 값이 파라미터로 전달되지 않는다면, **TOBE SP 호출·DTO에도 그 파라미터를 새로 만들어 넣지 않는다** — ASIS에 없던 필터를 TOBE가 임의로 추가하면 실제 동작(검색 결과 범위)이 ASIS와 달라진다.
3. SPEC 특이사항에 "미노출/미사용"으로 기록된 컨트롤을 Phase 2b가 노출시키면, 화면상 편집 가능해 보이는 필드가 실제로는 아무것도 제어하지 않거나(ASIS와 동일하게 조회 SP가 사용 안 함) 반대로 ASIS엔 없던 필터가 생겨 팀 내 "이 필드 바꾸면 왜 반영이 안 되나/왜 결과가 달라지나" 혼란을 유발한다(SID005 실사례).

```tsx
// ASIS: <div class="form-group..." visible="false">
//         <asp:Label>모집소속</asp:Label><uc1:aaa16u id="AAA16U1" .../>
//       </div>
// Retrieve()의 실제 SP 호출에 해당 값 SetParam 없음 → TOBE도 검색폼에 노출 금지, SP 파라미터화 금지

// ❌ 금지 — SPEC이 미노출 유지라고 했는데 검색폼에 편집 가능 필드로 노출
<CommPopCtrl id="SID005_popSosogCd" codeValue={searchParams.sosogCd} ... />

// ✅ 올바름 — 화면에서 제외 (SPEC 미노출 지시 그대로 따름, DTO/SP 파라미터도 추가하지 않음)
```

> **확인 방법**: SPEC에 "visible=false"/"미노출" 특이사항이 있으면, ASIS `.aspx.cs`의 실제 조회 SP 호출부(`Retrieve()`/`btn조회_Click` 등)를 열어 해당 컨트롤 값이 `SetParam`되는지 직접 대조한다. 안 쓰이면 TOBE도 노출·파라미터화 둘 다 금지.

---

