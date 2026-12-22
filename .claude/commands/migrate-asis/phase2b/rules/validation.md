# Phase 2b Rules — VALIDATION (조회·저장·그리드 저장 검증)

> **로딩 조건**: 조회/저장 버튼 또는 Grid 저장 액션이 있는 경우
> - useNativeFormValidation(조회), useNativeFormValidation(저장)
> - GridCtrl validationRules + gridRef.validate()

---

### 🛡️ UX 가드는 ASIS 무관 필수 (GC-017 · KI-083 — "ASIS에 없으므로 생략" 금지)

ASIS 원본에 없더라도 아래 가드는 **무조건 넣는다**. "ASIS에 없어서 생략"은 기능 로직(필터·파라미터)에만 적용되는 원칙이며 UX 가드에는 적용 금지 (SRI020 계열 수령팀 전면 복원 실증):

| 가드 | 규칙 |
|---|---|
| 필수 표시 | 조회/저장 SP가 NULL 불가로 요구하는 입력은 `<label className="req">` + 컨트롤 `required`/`Required` |
| 삭제·발송 확인 | 삭제, 메일발송 등 비가역 액션은 `confirm(getMsg('973', { 0: n }))` 필수 |
| 0건 가드 | 선택 0건이면 `viewAlert(getMsg('10'\|'31'\|'136'), 'warning')` 후 중단 — "0건도 그대로 진행" 금지 |
| 최초 진입 자동조회 | 기본형은 **query로 조회조건이 넘어온 경우에만** 자동 조회. 무조건 자동조회는 ASIS 실서버에서 첫 진입 자동조회가 실제 확인된 경우만 (`feedback_asis_source_vs_live_divergence` — Page_Load `if(!IsPostBack)…else Retrieve()`는 자동조회 아님) |
| 조회조건 변경 시 | 조건이 바뀌면 이전 결과가 화면에 남지 않도록 `setSearchParams` 시 `setGridData([])` 동반 (updateSearchParams 헬퍼) |

---

### 출력 Validation — 출력 버튼은 form 검증을 우회한다 (GC-046)

`ButtonModal`(ReportPopup) 클릭은 submit 이 아니라 `useNativeFormValidation` 이 돌지 않는다. 검색조건의 필수값을 출력 params 에 쓰면 `onClick` 에서 `e.preventDefault()` + `viewAlert` 로 막는다 — 패턴은 `actions.md` "출력(인쇄) 버튼" 절. scan: `REPORT-REQUIRED`

### 조회 Validation — `useNativeFormValidation`

조회 버튼 클릭 시 `submit` 처리로 validation 실행한다.
ASIS `.aspx.cs`의 유효성 검사 로직을 `.tsx`에서 구현한다.

**⚠️ search-box 생성 여부 판단 규칙 (SPEC `Search: O/X` 기준)**

| SPEC 툴바 버튼 | ASIS 패턴 | TOBE 처리 |
|---|---|---|
| `Search: O` | 조회 버튼 있음 (조건 있거나 없거나) | `useNativeFormValidation` + `<form>` + `search-box` 생성 |
| `Search: X` | 조회 버튼 없음 — `Page_Load`에서 자동 조회 | **search-box 생성 금지** — `useEffect`에서 `handleSearch()` 자동 호출만 |

**`Search: X` 패턴 구현 방법:**

```tsx
// ✅ 조회 버튼/search-box 없는 자동 조회 패턴
// useNativeFormValidation import 하지 않는다
// formRef, handleSubmit 선언하지 않는다

useEffect(() => {
  void handleSearch();
}, []);

// JSX에 <form>, <div className="search-box"> 렌더링하지 않는다
```

**`useNativeFormValidation` 호출 필수 규칙 (`Search: O` 경우에만 해당):**

- `useNativeFormValidation`은 반드시 `{ onValid: 콜백 }` 옵션 객체를 인자로 전달한다.
- 인자 없이 `useNativeFormValidation()` 호출하면 런타임 crash 발생 (`Cannot destructure property 'onValid' of 'options' as it is undefined`).
- `handleSubmit`은 `FormEventHandler`이므로 `<form onSubmit={handleSubmit}>` 에 직접 연결한다. `handleSubmit(콜백)` 형태로 호출 금지.

```tsx
// ✅ 올바른 사용
const { formRef, handleSubmit } = useNativeFormValidation<HTMLFormElement>({
  onValid: async () => {
    await handleSearch();
  },
});
<form ref={formRef} onSubmit={handleSubmit} noValidate>

// ❌ 금지 — 런타임 crash
const { formRef, handleSubmit } = useNativeFormValidation(); // options 누락
<form ref={formRef} onSubmit={handleSubmit(handleSearch)}>  // handleSubmit은 래퍼가 아님
```

```tsx
const searchFormValidate = useNativeFormValidation<HTMLFormElement>({
  onValid: async () => {
    await handleGrid01Search();
  },
});

// ✅ 완전한 search-box 구조 — form > div.search-box > form-table 순서 불변
<form
  ref={searchFormValidate.formRef}
  onSubmit={searchFormValidate.handleSubmit}
  noValidate
>
  <div className="search-box">
    <div className="form-table">
      <div className="row">
        <div className="col-md-6 col-xxl-3">
          <div className="item-tit">
            <label htmlFor="TIE08U_FrDt" className="req">
              시작일
            </label>
          </div>
          <div className="item-cont">
            <DxDateCtrl
              id="TIE08U_FrDt"
              value={searchParams.frDt}
              onChange={(v: string) =>
                setSearchParams({ ...searchParams, frDt: v })
              }
              displayFormat="yyyy.MM.dd"
              outputFormat="yyyyMMdd"
              required
            />
          </div>
        </div>
      </div>
    </div>
    <div className="btn-gr text-end">
      <ButtonCtrl groupId="SEARCH" type="submit" text={getMsg("1")} />
    </div>
  </div>
</form>;
```

**validation 필수 기입 항목:**

| 속성      | 필수                                     | 비고              |
| --------- | ---------------------------------------- | ----------------- |
| `label`   | `htmlFor="컨트롤ID"` + `className="req"` | 필수 항목만 `req` |
| 컨트롤    | `id="컨트롤ID"`                          | `htmlFor`와 일치  |
| 필수 입력 | `required`                               | 필수값에만        |

---

### 저장 Validation — `useNativeFormValidation`

```tsx
const { formRef, handleSubmit } = useNativeFormValidation<HTMLFormElement>({
  onValid: async () => {
    await handleSave();
  },
});

<form ref={formRef} onSubmit={handleSubmit} noValidate>
  ...
</form>;
```

---

### 그리드 저장 Validation — `validationRules` + `gridRef.validate()`

배치/셀 편집 그리드에서 필수 입력 컬럼에 `validationRules`를 정의하고, 저장 전에 `gridRef.current?.validate()`를 호출한다.

**컬럼에 validationRules 정의:**

```tsx
const columnsGrid01: DxGridColumnProps[] = [
  {
    dataField: "gwamogCd",
    caption: "계정과목코드",
    type: "text",
    validationRules: [
      { type: "required", message: "계정과목코드는 필수입니다." },
    ],
  },
  {
    dataField: "semogNm",
    caption: "세목명",
    type: "text",
    validationRules: [
      { type: "required", message: "세목명을 입력하세요." },
      {
        type: "stringLength",
        max: 100,
        message: "세목명은 100자 이하로 입력하세요.",
      },
    ],
  },
];
```

**저장 핸들러에서 validate() 호출:**

```tsx
const handleSave = async () => {
  // 1) 그리드 유효성 검사 — required 컬럼 미입력 시 저장 차단
  const { isValid } = gridRef.current?.validate?.() ?? { isValid: true };
  if (!isValid) return; // GridCtrl이 내부적으로 saveEditData()를 호출해 오류 표시

  const isConfirm = await confirm("저장하시겠습니까?");
  if (!isConfirm) return;

  try {
    const { inserted, updated, removed } =
      (await gridRef.current?.getChangedRowsSnapshot<IXxxGrid01Dto>()) ?? {};
    const savebody = {
      insertList: inserted ?? [],
      updateList: updated ?? [],
      deleteList: removed ?? [],
    };

    if (
      [...savebody.insertList, ...savebody.updateList, ...savebody.deleteList]
        .length === 0
    ) {
      viewAlert("변경된 데이터가 없습니다.", "info");
      return;
    }

    await api.post("/module/ScreenId/Save", savebody);
    viewAlert(getMsg("69"), "success");
    await handleGrid01Search(); // keepPaging: true 적용
  } catch (err) {
    viewAlert(await exceptionHelper.getErrorMsgSqlSvr(err), "error");
  }
};
```

**복수 그리드 동시 validate():**

```tsx
const handleSaveAll = () => {
  const results = [
    grid01Ref.current?.validate?.(),
    grid02Ref.current?.validate?.(),
  ].filter(Boolean) as Array<{ isValid: boolean }>;

  const allValid = results.every((r) => r.isValid);
  if (!allValid) return; // 오류 있는 그리드에서 자동 하이라이트

  void saveAllGrids();
};
```

**`validate()` 동작 방식:**

- `required` 컬럼에 빈 값이 있으면 `isValid: false` 반환
- GridCtrl 내부에서 `saveEditData()`를 호출하여 DevExtreme이 오류 셀을 빨간색 테두리로 표시
- `message` 지정 시 셀 hover 시 툴팁으로 표시
- `required` 컬럼은 그리드 헤더에 `*` 표시 자동 추가

---

