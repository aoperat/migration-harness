# Phase 2b Rules — ACTIONS (버튼·상태훅·그리드 액션)

> **로딩 조건**: 다음 중 하나 이상이 SPEC에 있을 때
> - 툴바 버튼(INSERT/SAVE/DELETE/SEARCH/ETC/PRINT) 존재
> - 그리드 추가/삭제/편집 취소 필요
> - 페이징 그리드(keepPaging) 필요
> - 상태 관리 훅(단일 훅 패턴) 필요
> - ASIS 아이콘 버튼·출력(인쇄) 버튼 존재

---

### 상태 관리 — 단일 훅 패턴

조회 조건, 입력폼 데이터 모두 개별 상태 대신 **단일 객체 훅**으로 관리한다. 개별 `useState<string>()` 여러 개로 분리하지 않는다.

```tsx
// ✅ 조회 조건 — DTO 인터페이스 타입의 단일 객체
const [searchParams, setSearchParams] = useState<IXxxSearchDto>({
  frDt: firstDayOfYear,
  toDt: todayStr,
  balgeubGb: "%",
});

// ✅ 입력폼 — DTO 인터페이스 타입의 단일 객체
const [formData, setFormData] = useState<IXxxGrid01Dto>({
  rowstate: "C",
  sabeon: "",
  nm: "",
});

// ✅ 업데이트 패턴 — 항상 함수형 spread 사용
setSearchParams((prev) => ({ ...prev, frDt: value }));
setFormData((prev) => ({ ...prev, nm: value }));

// ❌ 금지 — DTO 필드를 개별 useState로 분리
const [frDt, setFrDt] = useState(firstDayOfYear);
const [toDt, setToDt] = useState(todayStr);
const [balgeubGb, setBalgeubGb] = useState("%");
```

**예외 — DTO 필드에 직접 매핑되지 않는 보조 UI 상태는 개별 `useState` 허용:**

```tsx
// ✅ OK — 순수 UI/표시용, API 전송 안 함
const [sosogNm, setSosogNm] = useState(""); // 팝업 코드의 표시용 명칭
const [rbtGbn, setRbtGbn] = useState("1"); // UI 패널 토글
const [balgeubGbList, setBalgeubGbList] = useState<ISelectItem[]>([]); // 드롭다운 옵션 목록
```

---

### 버튼 groupId 규칙

| groupId         | 용도          |
| --------------- | ------------- |
| `SEARCH`        | 검색          |
| `INSERT`        | 추가          |
| `SAVE`          | 저장          |
| `DELETE`        | 삭제          |
| `EXCEL`         | 엑셀          |
| `PRINT`         | 출력          |
| `BATCH`         | 배치          |
| `ETC1` ~ `ETC5` | 기타1 ~ 기타5 |

> ※ `ButtonCtrl groupId="EXCEL"` 사용 금지 — `ExcelButtonCtrl` 컴포넌트 사용 (phase2b/rules/core.md 참조)

- **인쇄 → 출력** 용어 사용
- 참고 예제: `TEST21` (테스트컨트롤러)

---


---

### 버튼 위치

| 버튼 종류                     | 배치 위치                                                                                      |
| ----------------------------- | ---------------------------------------------------------------------------------------------- |
| SEARCH (조회)                 | `search-box` 내부 `<div className="btn-gr text-end">` — `type="submit"` 필수                   |
| INSERT (추가) / DELETE (삭제) | `GridCtrl`의 `renderBeforeButtons` (기본) — ASIS ExToolBar 순서에 따라 `renderAfterButtons` 사용 가능 |
| SAVE (저장) / INSERT (추가·신규) | 입력폼 대상 → **입력폼 바로 아래 `<div className="btn-gr text-end">`** (GC-083). 좌그리드+우폼, 그리드 아래 단독폼, 모달 모두 같다 |
| ETC1~ETC5                     | 동작 성격에 따라: 조회 관련이면 `search-box` 내 `btn-gr`, 그리드 액션이면 `renderAfterButtons` |

> **그리드 행 작업 버튼은 그리드 상단 우측 (GC-076, scan `GRID-BUTTON-PLACE` — 수령팀 물품등록 수정요청 #6·#7)**
> 선택행 **삭제**, 행 **추가·삭제·저장** 버튼(핸들러가 `gridRef.current?.getSelectedRows/getSelectedKeys/addRow/save/getChangedRowsSnapshot` 사용)은
> `GridCtrl renderBeforeButtons/renderAfterButtons`(또는 그리드 바로 위 `sec-header`)에 둔다. **그리드 아래·입력폼 하단 `btn-gr` 에 두지 않는다.**
> ASIS 에서 버튼이 그리드 아래에 있어도 TOBE 는 그리드 툴바로 옮긴다. 선택 팝업의 확인·결재·복사 같은 동작 버튼은 대상 아님.
> 입력폼 값을 다루는 추가·저장 버튼은 이 규칙이 아니라 아래 GC-083 을 따른다.

**🚨 입력폼의 추가·저장 버튼은 입력폼 하단 (GC-083 — 수령팀 물품마스터등록 확인사항, 2026-11-18) — 반드시 준수**

그리드가 아닌 입력폼에서 작성하는 화면의 추가(신규)·저장 버튼은 **입력폼 바로 아래 `<div className="btn-gr text-end">`** 에 둔다.
좌그리드+우폼, 그리드 아래 단독폼, 모달 모두 같다. `sec-header` 타이틀 우측이나 `GridCtrl renderAfterButtons` 에 두지 않는다 (이전 규칙 폐기).
버튼 순서: **INSERT(추가·신규) → SAVE(저장)** 순서 고정. 입력폼 위 제목(`sec-header`, GC-075)은 그대로 둔다.

**버튼 위치별 순서 규칙 (전체):**

| 위치 | 버튼 순서 |
|------|----------|
| 입력폼 하단 `btn-gr text-end` | INSERT(추가·신규) → SAVE(저장) |
| `GridCtrl renderBeforeButtons` (그리드, 추가/삭제) | INSERT(추가) → DELETE(삭제) |
| `GridCtrl renderBeforeButtons` (삭제만) | DELETE |
| `GridCtrl renderBeforeButtons` (ETC + 삭제) | **ETC 버튼(들) → DELETE** (ASIS ExToolBar: Etc가 Delete 앞) |
| `search-box > btn-gr` (조회만) | SEARCH (`type="submit"`) |
| `search-box > btn-gr` (ETC + 조회) | **ETC 버튼(들) → SEARCH** (ASIS ExToolBar: Etc가 Search 앞, 조회가 맨 우측) |

> **🔑 ASIS ExToolBar 버튼 렌더링 순서 원칙**: `Etc` 계열 버튼은 항상 `Search`·`Delete` 등 표준 버튼보다 **왼쪽(앞)** 에 위치한다.
> 별도 순서 지침이 없는 경우 ASIS ExToolBar 속성 선언 순서를 따른다.

**ETC 핸들러 빈 선택 경고 메시지 코드 규칙:**
- DELETE 버튼 빈 선택(`selectedRows.length === 0`) → `getMsg('10')` ("삭제 할 자료가 없습니다.")
- ETC 버튼 빈 선택(`selectedRows.length === 0`) → `getMsg('31')` ("선택된 데이터가 없습니다.")
- 코드 혼용 금지 — 존재하지 않는 코드 사용 시 경고창에 숫자만 표시되는 버그 발생

```tsx
{/* ✅ 올바른 패턴 — 제목은 sec-header, 버튼은 입력폼 바로 아래 */}
<div className="sec-header">
  <div className="header-gr">
    <h3 className="tit-h3">호실 정보</h3>
  </div>
</div>
<div className="form-table">
  {/* 폼 내용 */}
</div>
<div className="btn-gr text-end">
  <ButtonCtrl groupId="INSERT" text={getMsg('2')} onClick={handleNew} />
  <ButtonCtrl groupId="SAVE" text={getMsg('3')} onClick={async () => { await handleSave(); }} />
</div>

{/* ❌ 금지 — groupId와 variant 병기. ButtonCtrl은 groupId가 있으면 variant를 무시한다
    (ButtonCtrl.tsx: (groupId && defaultVariantMap[groupId]) || variant). 죽은 속성 = 스캔 대상 (GC-008) */}
<ButtonCtrl groupId="SAVE" variant="primary" ... />

{/* ❌ 잘못된 패턴 — 입력폼의 저장 버튼을 제목 줄에 배치 */}
<div className="sec-header">
  <div className="header-gr"><h3 className="tit-h3">호실 정보</h3></div>
  <div className="btn-gr">  {/* ← 금지: 입력폼 버튼은 폼 하단 */}
    <ButtonCtrl groupId="SAVE" ... />
  </div>
</div>
<div className="form-table">...</div>
```

> ⚠️ **`renderBeforeButtons` / `renderAfterButtons` 타입 규칙 — 반드시 준수**
>
> 이 두 prop의 타입은 `React.ReactNode[]` **(배열)**이다.
> 함수(`() => JSX`)를 전달하면 `buttons.map is not a function` 런타임 오류가 발생한다.
>
> ```tsx
> // ✅ 올바름 — React.ReactNode[] (배열)
> renderBeforeButtons={[
>   <ButtonCtrl key="add" text={getMsg('2')} onClick={() => handleNew()} />,
>   <ButtonCtrl key="del" text={getMsg('4')} onClick={() => void handleDelete()} />,
> ]}
>
> // ❌ 오류 — 함수 전달 금지
> const renderButtons = () => <><ButtonCtrl .../><ButtonCtrl .../></>;
> renderBeforeButtons={renderButtons}        // 함수 참조 — 런타임 crash
> renderBeforeButtons={renderButtons()}      // Fragment 반환 — 배열 아님, crash
> renderBeforeButtons={<><ButtonCtrl /></>}  // Fragment — 배열 아님, crash
> ```
>
> 각 버튼 요소에 고유한 `key` prop을 반드시 지정한다.

---

### ↩️ 그리드 편집 취소 — 내장 취소 기능 사용 (외부 취소 버튼 금지)

**그리드 내 데이터 변경을 취소할 때 외부 "취소" 버튼을 추가하지 않는다.**
`GridCtrl`에 `editing` 설정 시 아래 두 가지 취소 메커니즘이 자동으로 제공된다.

| 취소 방식           | 동작                                                                             | 자동 제공 여부          |
| ------------------- | -------------------------------------------------------------------------------- | ----------------------- |
| **행 단위 취소**    | "상태" 컬럼(43px)에 X 버튼(`bi-x-circle`) 자동 표시 → 해당 행만 되돌림           | ✅ editing 설정 시 자동 |
| **전체 취소 (ESC)** | 편집 중 ESC 키 → "수정된 내용이 있습니다. 취소하시겠습니까?" 확인 후 전체 초기화 | ✅ 항상 동작            |

```tsx
{/* ✅ 올바른 패턴 — 외부 취소 버튼 없음 */}
<GridCtrl<IXxxDto>
  ref={gridRef}
  gridTitle="{그리드 제목}"
  keyExpr="pkId"
  data={gridData}
  columns={gridColumns}
  editing={{ type: 'batch', allowUpdating: true }}  // ← 상태 컬럼 + ESC 취소 자동 활성화
  renderBeforeButtons={[
    <ButtonCtrl key="save" groupId="SAVE" text="저장" onClick={() => void handleSave()} />,
  ]}
/>

{/* ❌ 금지 패턴 — 외부에 별도 취소 버튼 추가 */}
<GridCtrl ... />
<ButtonCtrl groupId="ETC3" text="취소" onClick={() => gridRef.current?.instance()?.cancelEditData()} />
```

**예외 — 외부 취소 버튼이 허용되는 경우:**

그리드 취소 후 **서버에서 데이터를 재조회**해야 하는 경우 (ASIS에서 취소 시 목록 새로고침 동작이 있었던 경우)에만 외부 버튼을 허용한다. 이 경우도 `ETC3` groupId를 사용하고 `renderBeforeButtons`에 배치한다.

```tsx
{/* 허용 — 취소 후 서버 재조회가 필요한 경우만 */}
renderBeforeButtons={[
  <ButtonCtrl
    key="cancel"
    groupId="ETC3"
    text="취소"
    onClick={() => {
      gridRef.current?.instance()?.cancelEditData?.();
      void handleSearch();  // 서버 재조회
    }}
  />,
]}
```

---

### 📄 저장 후 페이지 위치 고정 — `keepPaging: true` (페이징 있는 그리드 필수)

페이징이 있는 그리드에서 **저장 또는 조회 후에도 현재 페이지 위치가 유지**되도록 `resetGrid({ keepPaging: true })`를 사용한다.
`keepPaging`의 기본값은 `true`이지만, **의도를 명시하기 위해 항상 명시적으로 선언**한다.

```tsx
// ✅ 조회 핸들러 — keepPaging: true 명시
const handleGrid01Search = async () => {
  const resetResult = await grid01Ref.current?.resetGrid({ keepPaging: true });
  if (!resetResult) return;
  const resultData = await getGrid01ListAsync();
  if (resultData) setGrid01Data(resultData);
};

// ✅ 저장 핸들러 — 저장 후 handleGrid01Search 재호출 → 페이지 위치 자동 유지
const handleSave = async () => {
  const isConfirm = await confirm("저장하시겠습니까?");
  if (!isConfirm) return;
  try {
    await api.post("/module/ScreenId/Save", payload);
    viewAlert(getMsg("69"), "success");
    await handleGrid01Search(); // ← keepPaging: true 적용된 search 호출
  } catch (err) {
    viewAlert(await exceptionHelper.getErrorMsgSqlSvr(err), "error");
  }
};
```

**적용 규칙:**

| 상황                             | `keepPaging`         | 이유                                   |
| -------------------------------- | -------------------- | -------------------------------------- |
| 저장 후 그리드 재조회            | `true`               | 사용자가 편집 중이던 페이지 유지       |
| 삭제 후 그리드 재조회            | `true`               | 사용자가 삭제 중이던 페이지 유지       |
| 검색 조건 변경 후 조회 버튼 클릭 | `true`               | 동일 조건으로 계속 탐색 중             |
| 새 검색 조건으로 처음 조회       | `true` (기본값 유지) | 사용자 경험상 페이지 유지가 자연스러움 |

> **주의:** 그리드에 `paging` prop이 없거나 `paging={false}`인 경우(전체 행 표시) `keepPaging`은 의미 없음 — 적용 불필요.

---

### ↩️ 목록↔상세 이동 시 조회조건 유지 (목록 버튼 복귀 필수 규칙)

목록 페이지에서 상세로 이동했다가 **목록 버튼으로 돌아오면 조회조건과 조회 결과가 그대로 복원**되어야 한다 (수령팀 피드백 2026-07).
ASIS는 postback으로 상태가 유지됐지만 TOBE의 `replaceWith`는 탭을 새로 마운트하므로, **조회조건을 params로 왕복 전달**하지 않으면 빈 화면으로 돌아온다.

**params·query 키 명명 — camelCase 필수 (KI-079, 수령팀 피드백 2026-08-20 SRI020_04):**

- `replaceWith`의 `params` 키와 이를 받는 `query` prop 키는 **camelCase 영문**으로 작성한다 (TS 인터페이스 필드와 동일 규칙).
- ASIS QueryString 이름을 snake_case 그대로 옮기지 말 것 — `seolmun_seq` → `seolmunSeq`, `daehag_cd` → `daehagCd`.
- 보내는 쪽(부모/목록)과 받는 쪽(자식/상세)이 한 쌍의 계약이므로, 이동·복귀 경로 전체에서 같은 camelCase 키를 쓴다.
- **예외**: 메뉴 등록 파라미터(taa005m `parameter`)로 유입되는 키는 등록된 그대로 읽는다 (`term_gb`, `jageob_gb` 등 기존 snake_case 등록분 — scan.sh 화이트리스트 관리). 신규 메뉴 파라미터를 등록할 때는 camelCase로 등록한다.

**params 구성 관용구 (수령팀 표준, GC-016):**

- 행 데이터를 넘길 때는 개별 키 나열 대신 **행 DTO 통째 전개**: `params: { ...row, from: 'VEE004' }` (DTO 필드가 이미 camelCase라 위반 없음)
- `from: '<보낸 페이지 ID>'` 출처 표식을 관용적으로 추가
- `reuseIfExists`: 목록 → 상세 진입은 `false`(새로 열기), 상세 → 목록 복귀는 `true`(기존 탭 재사용)

**1. 목록 → 상세**: 현재 `searchParams`를 params에 함께 싣는다.

```tsx
replaceWith({
  path: 'SCFF/INTN/B/SIB003_01',
  title: '기업정보등록',
  params: { gb: 'U', eobcheCd: cd, ...searchParams },  // ← 조회조건 동반 전달 (키는 camelCase)
  activate: true,
});
```

**2. 상세 → 목록 복귀 (목록 버튼 / 저장 후)**: 받은 조회조건을 그대로 되돌려 준다.

```tsx
// 상세 페이지 — query prop으로 받은 조회조건을 복귀 시 반환
replaceWith({
  path: 'SCFF/INTN/B/SIB003',
  title: '기업목록',
  params: { yy: query?.yy ?? '', haggi: query?.haggi ?? '', keyword: query?.keyword ?? '' },
  activate: true,
});
```

**3. 목록 페이지 — query prop으로 복원 + 자동 재조회** (KI-056 query prop 패턴과 동일, `useLocation` 금지):

```tsx
export default function SIB003({ query }: { query?: Record<string, string> }) {
  const [searchParams, setSearchParams] = useState<ISib003SearchDto>({
    yy: query?.yy ?? String(new Date().getFullYear()),
    haggi: query?.haggi ?? '',
    keyword: query?.keyword ?? '',
  });

  useEffect(() => {
    if (query?.yy) void handleGrid01Search();  // 복귀 진입이면 이전 조건으로 자동 재조회
  }, []);  // 최초 마운트 1회
```

> 상세 페이지가 조회조건을 사용하지 않더라도 **params는 그대로 보존해서 되돌려주는 것**이 규칙이다. 유실되면 사용자가 매번 조건을 다시 입력해야 한다.

---

### 🗑️ 그리드 다중 체크박스 삭제 패턴 (ASIS 반복 루프 → TOBE 일괄 전송)

ASIS에서 체크박스를 순회하며 행마다 SP를 호출하는 패턴은 TOBE에서 **선택 행을 일괄 수집 → 단일 API 호출**로 변환한다.

#### ASIS 패턴 (변환 대상)

```csharp
// ASIS: 체크박스 순회 → SP 개별 호출
foreach (GridViewRow row in grdList.Rows)
{
    CheckBox chk = (CheckBox)row.FindControl("chkSelect");
    if (chk != null && chk.Checked)
    {
        QP[0].SetParam("@rowstate", "D");
        QP[0].SetParam("@pk_id", row.Cells[0].Text);
        ServiceBroker.Request(QP);
    }
}
```

#### TOBE 프론트엔드 패턴 (필수 구조)

**Step 1 — GridCtrl 선택 모드 활성화:**

```tsx
<GridCtrl<IXxxGrid01Dto>
  ref={gridRef}
  gridTitle="{그리드 제목}"
  keyExpr="pkId" // 고유 키 — 실제 DB PK 컬럼명 (camelCase). 복합키는 배열: keyExpr={['seolmunSeq','munhangSeq']}
  // PK가 없는 순수 조회 그리드는 조회 결과에 rowKey를 주입하고 keyExpr="rowKey" 사용 (수령팀 표준, 코드베이스 63파일):
  //   setGrid01Data((resultData ?? []).map((item, index) => ({ ...item, rowKey: index })));
  //   인터페이스에 rowKey?: number 추가
  data={gridData}
  columns={gridColumns}
  selectable={true} // 선택 열 활성화 (기본값 true이므로 생략 가능)
  selectionType="multiple" // "multiple" → 체크박스 | "single" → 라디오
  // 특정 조건 행은 체크박스 비활성화:
  selectedDisabledColumns={[
    { dataField: "statusNm", values: ["완료", "처리중"] },
    { dataField: "pkId", values: [null, undefined] },
  ]}
  renderBeforeButtons={[
    <ButtonCtrl
      key="delete"
      groupId="DELETE"
      text="삭제"
      onClick={() => void handleDelete()}
    />,
  ]}
/>
```

**Step 2 — handleDelete 핸들러 (표준 패턴):**

```tsx
const handleDelete = async () => {
  // 1) 선택 행 수집 — 0건 가드와 confirm은 ASIS에 없어도 무조건 넣는다 (GC-017: UX 가드는 ASIS 무관 필수)
  const selectedRows = await gridRef.current?.getSelectedRows<IXxxGrid01Dto>();
  if (!selectedRows || selectedRows.length === 0) {
    viewAlert(getMsg('10'), 'warning'); // "삭제 할 자료가 없습니다."
    return;
  }
  if (!(await confirm(getMsg('973', { 0: selectedRows.length })))) return; // "{0}개 열을 삭제 하시겠습니까?"

  // 2) 삭제 불가 조건 제거 (ASIS 업무 규칙 반영)
  const targetRows = selectedRows.filter((r) => r.statusNm !== "완료");
  if (targetRows.length === 0) {
    viewAlert("완료된 항목은 삭제할 수 없습니다.");
    return;
  }

  // 3) 확인
  const confirmed = await confirm("선택한 행을 삭제하시겠습니까?");
  if (!confirmed) return;

  // 4-A) 신규 행(DB 미저장)과 기존 행 분리
  const newRows = targetRows.filter((r) => !r.pkId || r.isNew);
  const existingRows = targetRows.filter((r) => r.pkId && !r.isNew);

  // 4-B) 신규 행 → 로컬 state에서 제거
  if (newRows.length > 0) {
    const removeKeys = new Set(newRows.map((r) => r.pkId));
    setGridData((prev) => prev.filter((r) => !removeKeys.has(r.pkId)));
  }

  // 4-C) 기존 행 → API 일괄 삭제 (선택 행 배열 전송 — IXxxDeleteBodyDto 등 별도 인터페이스 생성 금지, Grid01Dto 겸용)
  if (existingRows.length > 0) {
    try {
      const res = await api.post<
        ApiResponse<IXxxGrid01Dto[]>,
        IXxxGrid01Dto[]
      >("/module/ScreenId/Delete", existingRows);
      setGridData(res.data.result ?? []);
      viewAlert(getMsg('128'));
    } catch (err) {
      viewAlert(await exceptionHelper.getErrorMsgSqlSvr(err), 'error');
    }
  } else if (newRows.length > 0) {
    viewAlert("삭제되었습니다.");
  }
};
```

**`getSelectedRows` vs `getSelectedRowsSnapshot` 선택 기준:**

| 메서드                         | 사용 시점                                                                |
| ------------------------------ | ------------------------------------------------------------------------ |
| `getSelectedRows<T>()`         | 일반 조회 전용 그리드 삭제 — 서버 저장 데이터를 선택해 삭제              |
| `getSelectedRowsSnapshot<T>()` | 배치 편집 그리드 삭제 — 편집 중 변경값(셀 편집 중인 값 포함)이 필요할 때 |

**`selectedDisabledColumns` 사용 규칙:**

ASIS에서 특정 상태의 행에만 체크박스를 비활성화하는 경우 → `selectedDisabledColumns`로 구현:

```tsx
// ASIS: jinhaengGbNm === "발급" 이면 체크박스 disabled
selectedDisabledColumns={[
  { dataField: 'jinhaengGbNm', values: ['발급'] },
]}

// ASIS: sanchulgeungeoNo 빈값 행 → 선택 불가
selectedDisabledColumns={[
  { dataField: 'sanchulgeungeoNo', values: ['', null, 'null'] },
]}
```

**단순 삭제 (신규 행 분리 불필요한 경우):**

그리드에 신규 행 추가 기능이 없고 기존 데이터만 삭제하는 경우 → 분기 생략:

> 그리드에 신규 행 추가 기능이 있고 Insert/Update/Delete를 함께 처리하는 배치 편집 그리드는 `validation.md`의 `{ insertList, updateList, deleteList }` 컨테이너 패턴을 사용한다.

```tsx
const handleDelete = async () => {
  const selectedRows = await gridRef.current?.getSelectedRows<IXxxGrid01Dto>();
  if (!selectedRows || selectedRows.length === 0) {
    viewAlert("삭제할 행을 선택하세요.");
    return;
  }
  const confirmed = await confirm("선택한 행을 삭제하시겠습니까?");
  if (!confirmed) return;

  try {
    const res = await api.post<ApiResponse<IXxxGrid01Dto[]>, number[]>(
      "/module/ScreenId/Delete",
      selectedRows.map((r) => r.pkId).filter((id): id is number => id !== undefined),
    );
    setGridData(res.data.result ?? []);
    viewAlert("삭제되었습니다.");
  } catch (err) {
    viewAlert(await exceptionHelper.getErrorMsgSqlSvr(err), 'error');
  }
};
```

---

### 🔍 ASIS 아이콘 버튼 → TOBE 인라인 조회 버튼 (필수 보존)

ASIS `.aspx`에서 **`btn_icon search`** CSS 클래스를 사용하는 버튼은 돋보기(🔍) 아이콘만 표시하는 인라인 검색 버튼이다.
TOBE에서도 반드시 **인라인 조회 버튼으로 유지**해야 하며, 인라인 위치(텍스트박스 옆)에 둔다.

> ⚠️ **`etcId="search"` 절대 금지 (KI-034)** — `ButtonCtrl`의 `etcId` 타입(`packages/lib/interface/common/control.ts`)에 `'search'`는 정의되어 있지 않다. `etcIconMap`에도 `search` 키가 없다. 사용 시 빌드 오류(`Type '"search"' is not assignable to type 'EtcId | undefined'`)가 발생한다. 자세한 허용값과 대체 패턴은 `phase2b/rules/controls.md` KI-034 참조.

| ASIS 버튼 패턴                                                   | TOBE 변환                                                                  |
| ---------------------------------------------------------------- | -------------------------------------------------------------------------- |
| `<input class="btn_icon search" ...>`                            | `<ButtonCtrl variant="light" text={getMsg('1')} onClick={...} />` (인라인) |
| `<input class="btn_m00" value="수당선택" ...>` (팝업 오픈)       | `<ButtonCtrl variant="light" text="수당선택" onClick={...} />` (인라인)    |
| `<input class="btn_m00" value="기승인내역검색" ...>` (팝업 오픈) | `<ButtonCtrl variant="light" text="기승인내역검색" onClick={...} />`       |

**판단 기준 — ASIS 클래스에 상관없이, 인라인 팝업 오픈/코드 검색 버튼은 인라인 위치를 유지한다:**

- 팝업 오픈 버튼 (`SetWindowOpen` 연결) → 텍스트박스 옆 인라인 `ButtonCtrl`
- 코드 조회 버튼 (사업코드, 계정과목, 단위사업 등) → 텍스트박스 옆 인라인 `ButtonCtrl`
- 툴바 수준의 독립 동작 버튼 (일괄생성, 엑셀다운, 결재취소 등) → 툴바 영역에 그대로 배치

**올바른 사용 예시 (사업코드/단위사업코드/계정과목 인라인 조회 버튼):**

```tsx
{/* ✅ ASIS btn_icon search → TOBE 인라인 ButtonCtrl (etcId 사용 금지)
    레이아웃은 인라인 style 금지 — Bootstrap 유틸리티 클래스 사용 (GC-008. 컨트롤 폭 지정 style={{width}}만 예외) */}
<div className="d-flex align-items-center gap-1">
  <TextCtrl id="TCB099_02_txtSaeobCd" value={saeobCd} onChange={setSaeobCd} maxLength={5} />
  <ButtonCtrl variant="light" text={getMsg('1')} onClick={() => { void handleSaeobSearch(); }} />
  <TextCtrl id="TCB099_02_txtSaeobNm" value={saeobNm} readOnly />
</div>

{/* ❌ 금지 — etcId="search"는 EtcId 타입에 없음 (빌드 오류) */}
<ButtonCtrl groupId="ETC5" etcId="search" onClick={...} />
```

---

### 출력(인쇄) 버튼 — `ButtonModal`

```tsx
<ButtonModal<ModalResultType>
  ref={reportButtonRef}
  title="교육실습학교별지도교수 출력"   // {프로그램명} 출력 — "출력"·getMsg('5') 만 쓰는 것 금지 (GC-045)
  componentCode="ReportPopup"
  appCode="system"
  payload={{
    path: "GEFF/GENA", // 모듈 경로 (ASIS 경로 아님)
    params: "",
    ReportName: "UXX000P", // ASIS: 'AXX000P'
  }}
  label="출력"
  groupId="PRINT"
/>
```

**출력 title (GC-045 — 수령팀 지적 SOB004·SOB005·SOD011·SOD014)**: 출력 팝업 제목은 `{프로그램명} 출력`. 출력구분(selectCtrl)으로 리포트가 나뉘면 구분별 제목(`title={selectedReportOption.label}` 등). `"출력"`·`"인쇄"`·`{getMsg('5')}`·빈 값만 쓰는 것은 금지 — scan: `REPORT-TITLE`

**ReportName = TOBE 이름 (GC-065·KI-092 — VFF004 출력 11종 미동작 실사고)**: ASIS 리포트명(`KEF04S_01`·`BGB02P` 등)을 그대로 쓰면 리포트 서버에 없어 출력이 열리지 않는다.
- 프로그램 목록(PL)의 리포트 칸에 TOBE 리포트명이 있으면 그 값을 쓴다(예: `VCF001P_01`).
- 없으면 단일 리포트는 `{TOBE_ID}P`, 여러 개면 ASIS 순서대로 `{TOBE_ID}P` → `{TOBE_ID}P_01` → `_02` … (ASIS 결번은 건너뛰고 번호를 당긴다).
- 출력구분 값으로 고르면 `const REPORT_NAME_MAP: Record<string, string> = { '01': 'VFF004P', '02': 'VFF004P_01', … }` 처럼 매핑 상수로 둔다. ``ReportName: `KEF04S_${printGb}` `` 처럼 ASIS 이름에 값을 이어 붙이는 것은 금지.
- ASIS 이름은 주석으로만 남긴다(`// ASIS: KEF04S_01`). 다른 TOBE 페이지 리포트를 공유하면 그 TOBE 이름(`SIB006_01P`)을 쓴다.
- scan: `REPORT-ASIS-NAME`(High). verifier 는 이 문제를 "Step 7 확인"으로 넘기지 않고 결함으로 판정한다.

**출력 params 의 isadmin (GC-064 — 수령팀 2026-11-05)**: 출력물 SP 가 `@isadmin` 을 받으면 프론트에서 **현재 메뉴의 관리자권한**을 넘긴다. `'1'`·`'0'`·`true`·`false` 고정 금지(페이지별 관리자권한은 시스템이 부여 — TOBE 269파일 관례).

```tsx
const { globalSelectedMenu } = useGlobal();

// #region Hook 선언
const isAdmin = globalSelectedMenu.isAdmin ? '1' : '0';
// … 출력 params 조립 시 isAdmin 을 해당 인자 위치에 넣는다
```

- 백엔드를 거치는 조회·저장은 프론트가 admin 값을 보내지 않는다 — Repository 가 `isadmin = dto.CurrentPageIsAdmin` (phase2a core.md).
- scan: `ISADMIN-HARDCODED-TSX`(scan.sh, High) / `ISADMIN-HARDCODED`(sp-checker Rule 35, Repository, High)

**출력 시 필수 검색조건 검증 (GC-046 — 수령팀 최다 지적: SOC003·SOC004·SOC005·SOC006·SOD003·SOD013·SOD014·SOE009)**: 출력 버튼은 form submit 을 타지 않아 `required`/`Required` 검증을 우회한다. 출력 params 가 검색조건을 쓰고 검색영역에 필수 컨트롤이 있으면 `onClick` 에서 막는다 (SOC003 실제 코드):

```tsx
<ButtonModal<ModalResultType>
  title="교육실습학교별지도교수 출력"
  componentCode="ReportPopup"
  appCode="system"
  groupId="PRINT"
  label={getMsg('5')}
  payload={{ path: 'SCFF/TPRO', params: printParams, ReportName: 'SOC003P' }}
  onClick={(e) => {
    if (!searchParams.sosogCd) {
      e.preventDefault();
      viewAlert(`소속${getMsg('28')}`, 'warning');
    }
  }}
/>
```

- 그리드 행 출력(params 가 `cell.data`·`row` 값)이나 로그인 사용자 값만 쓰는 출력은 해당 없음. 출력 때만 필수인 조건은 안내문구("출력 시에만 필수")를 함께 둔다.
- scan: `REPORT-REQUIRED` (tsx-style-checker)

**`params` 조립 방식 — SPEC `## 백엔드 생성 여부` 판정에 따라 둘 중 하나:**

| SPEC 판정 | params 조립 위치 | 패턴 |
|---|---|---|
| 백엔드 생략 (출력전용) | **프론트 직접 join** — API 호출 없음 | 아래 "출력전용 — 프론트 직접 파라미터 조립" 참조 |
| BuildReportPayload 경량 패턴 | 서버 조립 (서버 전용 값 주입 필요) | `useEffect`로 검색조건 변경 시 `POST .../BuildReportPayload` 호출 → 응답 `{path, reportName, params}`를 state에 반영 후 `payload`에 사용. 레퍼런스: `SOC005.tsx` |

#### 출력전용 — 프론트 직접 파라미터 조립 (SOC003 `printParams` 패턴)

```tsx
// ASIS ShowReport: 빈 값은 'NULL' 치환 후 콤마 결합, 인자 순서 그대로 유지
const printParams = [searchParams.yy, searchParams.haggi, searchParams.sosogCd]
  .map((v) => (v && v.trim() ? v : 'NULL'))
  .join(',');

<ButtonModal<ModalResultType>
  title="교육실습학교별지도교수 출력"
  componentCode="ReportPopup"
  appCode="system"
  groupId="PRINT"
  label={getMsg('5')}
  payload={{ path: 'GEFF/GENA', params: printParams, ReportName: 'UXX000P' }}
/>
```

- ASIS `ShowReport(arg1, arg2, ...)` 인자 **순서·개수 그대로** join (SPEC에 조합식 고정 기재됨)
- 서버 전용 값(로그인 사용자 관리자 여부 등)이 필요하면 이 패턴 사용 금지 → BuildReportPayload로 전환

**숨김 버튼 + ref 트리거 (조회 직후 자동 출력 등, 수령팀 표준)** — 버튼 UI 없이 코드에서 출력을 열어야 하면 `d-none` 숨김 `ButtonModal` + `ref.current?.click()`:

```tsx
<div className="d-none">
  <ButtonModal ref={reportButtonRef} componentCode="ReportPopup" appCode="system" payload={...} />
</div>
// 트리거 시점: useEffect(() => { if (조건) reportButtonRef.current?.click(); }, [조건]);
```

**폐지된 크리스탈리포트 (수령팀 표준 안내, 코드베이스 60파일)** — ASIS 리포트가 TOBE 미지원(크리스탈리포트)이면 버튼은 유지하되 `onClick`에서 `preventDefault`/`stopPropagation` 후 안내만 띄운다 (`viewAlert`는 HTML `<br>` 렌더 가능):

```tsx
viewAlert(`크리스탈리포트 지원종료.
  <br>리포트 ID: {ASIS_리포트ID}
  <br>담당 부서 문의
  <br>메일(<SCHOOL_CONTACT_EMAIL>) 또는 전화(T.1740)`, 'warning');
```

---

### 안내 메모

컨텐츠 최상단에 화면 설명을 표시할 때 사용한다.

```tsx
<p className="info-text">컨텐츠 최상단에 컨텐츠 설명으로 들어갑니다.</p>
```

한 줄만 `info-text`. 두 줄 이상이면 `message-box01`(아이콘 + `ul.list-style01`) — 예제는 `rules/forms.md` §입력폼 제목·조회 전용 영역·안내문 (GC-073).
