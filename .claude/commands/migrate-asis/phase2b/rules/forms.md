# Phase 2b Rules — FORMS (입력폼·조회카드·복합 컨트롤)

> **로딩 조건**: SPEC에 다음 중 하나라도 있을 때 로드
> - 조회 조건 영역(search-box) 존재
> - 입력폼(rowspan YES/NO 무관) 존재
> - 학년도-학기 복합 컨트롤 존재
> - 복합 입력 컨트롤(숨김 라벨 필요) 존재

---

### 조회 카드(search-box) 전체 구조 — 불변 패턴

`search-box` 클래스는 반드시 **`<div>` 태그에만** 적용한다. `<form>`, `<section>` 등 다른 태그에 직접 부여하는 것은 **금지**한다.

**search-box 여백 클래스 (GC-044 — 개발자디자인가이드 25번, 수령팀 지적 SOB002·SOC011·SOD012)**
- `mt-N` 은 search-box 에 쓰지 않는다.
- `mb-3` 은 search-box **바로 아래에 헤더 없이 컴포넌트가 올 때만** 붙인다. 바로 아래가 `sec-header` 이거나 `gridTitle` 을 준 `GridCtrl`(그리드가 헤더를 그림)이면 간격이 자동이므로 붙이지 않는다 (기본은 `className="search-box"`).
- scan: `SEARCHBOX-MARGIN` (tsx-style-checker)

**조회조건 배치 (GC-082 — 수령팀 물품마스터등록 확인사항, 2026-11-18)**
- `search-box` 안의 조회조건 항목은 모두 `col-md-6 col-xxl-3` 으로 둔다. 범위 입력처럼 컨트롤이 여러 개인 항목도 같다. `col-xxl-4`·`col-xxl-6` 등으로 바꾸지 않는다.

태그 중첩 순서는 아래가 **유일한 정답**이며 예외 없이 따른다:

```
<form>                          ← useNativeFormValidation 연결
  <div className="search-box">  ← search-box는 반드시 이 div에만
    <div className="form-table">
      <div className="row">
        <div className="col-md-6 col-xxl-3">
          <div className="item-tit">
            <label htmlFor="TXX001_txtField1" className="req">필드명</label>
          </div>
          <div className="item-cont">
            <TextCtrl id="TXX001_txtField1" required ... />
          </div>
        </div>
        {/* 추가 필드들 */}
      </div>
    </div>
    <div className="btn-gr text-end">
      <ButtonCtrl groupId="SEARCH" type="submit" text={getMsg('1')} />
    </div>
  </div>
</form>
```

**search-box 안 `btn-gr`에 배치할 버튼:**

- `SEARCH` 버튼 (조회) — 항상 포함, `type="submit"`
- `ETC1`~`ETC5` 버튼 중 검색 조건과 직접 연관된 것 (예: "3월1일~현재 조회")

**search-box 안 `btn-gr`에 배치하지 않는 버튼:**

- 그리드 행을 다루는 `INSERT` (추가) / `DELETE` (삭제) / `SAVE` (저장) → `GridCtrl`의 `renderBeforeButtons` / `renderAfterButtons`에 배치
- 입력폼의 `INSERT` (추가·신규) / `SAVE` (저장) → 입력폼 바로 아래 `btn-gr text-end` 에 배치 (GC-083)

**입력 폼** (등록/수정 데이터 입력 영역): `search-box` 클래스를 **절대 사용하지 않는다**.

판단 기준: ASIS `.aspx.cs`의 `SearchCmd` (또는 `btnSearch`)에서 사용하는 컨트롤이면 조회 조건 영역 → `search-box`.

---


---

### 학년도-학기 복합 컨트롤 레이아웃

> ⚠️ **라벨 표기 필수 규칙**: `yy`(연도) 컨트롤은 학기 동반 여부와 관계없이 반드시 **'학년도'**로 표기한다.
> `'년도'` 표기는 비학사 순수 연도(`yyyy`, 4자리 고정 연도 필드)인 경우에만 허용한다.
>
> - ✅ `학년도-학기` / `학년도` (학사 맥락, `yy` 컨트롤)
> - ✅ `년도` (비학사 순수 연도, `yyyy` 고정 4자리 필드)
> - ❌ `년도-학기` / `년도` (학사 맥락인데 '학년도' 누락)

> ⚠️ **학년도 컨트롤 필수 규칙**: 학년도(연도) 입력에는 반드시 **`DxDateCtrl`** (날짜 전용 컨트롤)을 사용한다.
> `TextCtrl`로 학년도를 입력받는 것은 **금지**한다.
>
> - `displayFormat="yyyy"` + `outputFormat="yyyy"` → 연도 선택 피커 제공
> - 참조: `STC008.tsx`, `STO003.tsx`, `STA009_01.tsx`

학년도와 학기를 한 행에 표시할 때는 **단일 라벨 `학년도-학기`** 뒤에 두 컴포넌트를 `-` 기호로 연결한다.
라벨 하나 + 컴포넌트 - 컴포넌트 형태 (이미지 참조).

```tsx
{/* ✅ 올바른 패턴 A — 초기화: SCFFCommonHelper.getYyHaggi(), 학년도: DxDateCtrl, 학기: DDLCommCdCtrl(E82) */}

// 초기화 (useEffect)
useEffect(() => {
  const init = async () => {
    const result = await SCFFCommonHelper.getYyHaggi('C04001', 'C05006'); // eobmuGb는 화면 목적에 따라 결정
    const [data] = result;
    setSearchParams((prev) => ({ ...prev, yy: data.yy, haggi: data.haggi }));
  };
  void init();
}, []);

// JSX
<div className="col-md-6 col-xxl-3">
  <div className="item-tit">
    <label htmlFor="TXX001_dtYy" className="req">학년도-학기</label>
  </div>
  <div className="item-cont">
    <div className="d-flex align-items-center gap-1">
      <DxDateCtrl
        id="TXX001_dtYy"
        value={searchParams.yy ?? ''}
        onChange={(v: string) => setSearchParams((prev) => ({ ...prev, yy: v }))}
        displayFormat="yyyy"
        outputFormat="yyyy"
        required
        min="2020"
        max="2035"
        dateBoxProps={{ width: 100 }}
        calendarOptions={{ zoomLevel: 'decade', minZoomLevel: 'decade', maxZoomLevel: 'decade' }}
      />
      <span>-</span>
      <DDLCommCdCtrl
        id="TXX001_ddlHaggi"
        type="text"
        selectType="p"
        P1="10"
        P3="E82"
        P6="Y"             /* Y=1·2학기 / N=하계·동계 / %=전체 — ASIS 학기옵션 따라 결정 */
        placeholder="학기선택"
        selectedCode={searchParams.haggi || ''}
        onSelect={(item) => setSearchParams((prev) => ({ ...prev, haggi: item?.code ?? '' }))}
        style={{ width: 140 }}
        required
      />
    </div>
  </div>
</div>

{/* ❌ 금지 패턴 1 — TextCtrl로 학년도 입력 (날짜 컨트롤 미사용) */}
<TextCtrl id="TXX001_txtYy" value={searchParams.yy} maxLength={4} style={{ width: '80px' }} />

{/* ❌ 금지 패턴 2 — 라벨을 2개로 분리하거나 각각 별도 col로 배치 */}
<div className="col">
  <div className="item-tit"><label>학년도</label></div>
  <div className="item-cont"><DxDateCtrl ... /></div>
</div>
<div className="col">
  <div className="item-tit"><label>학기</label></div>
  <div className="item-cont"><DDLCommCdCtrl selectType="p" P1="10" P3="E82" P6="Y" ... /></div>
</div>

{/* ❌ 금지 패턴 3 — 학기를 TextCtrl/SelectCtrl(구표준)로 입력 (신규 표준은 E82 DDLCommCdCtrl, 값 app_cd1) */}
<TextCtrl id="TXX001_txtHaggi" type="number" maxLength={2} ... />
<SelectCtrl id="TXX001_ddlHaggi" data={haggiItems} ... />
```

**적용 규칙:**

- ASIS `.aspx`에서 학년도(년도 TextBox)와 학기(학기 DropDownList/TextBox)가 한 행에 묶여 있으면 → 단일 라벨 패턴 적용
- **학년도 컨트롤**: `DxDateCtrl` + `displayFormat="yyyy"` + `outputFormat="yyyy"` 필수 (TextCtrl 금지)
- **학기 컨트롤**: `DDLCommCdCtrl`(selectType="p" P1="10" P3="E82" P6="{Y/N/%}", 값=`app_cd1`) 필수 (`TextCtrl`/`SelectCtrl` 구표준 금지). 값=`app_cd1`(1학기=1·2학기=2·하계=3·동계=4), `P6`: Y=정규(1·2)/N=계절(하계·동계)/%=전체. width 고정(예 140). 적용 시점: 이미 완료된 페이지(SIC002 등)는 유지, 이후 신규부터 적용 (2026-06 학교 요청).
- **초기값**: `SCFFCommonHelper.getYyHaggi()` useEffect에서 호출 (eobmuGb: `C05001`=학사일반, `C05006`=등록관련) — yy·haggi 초기값 세팅 용도로 유지
- `htmlFor`는 첫 번째 컨트롤(학년도) ID와 연결
- 두 컨트롤 사이에 `<span>-</span>` 삽입
- `table` 레이아웃에서도 동일 — `<td>` 하나에 두 컨트롤을 flex로 배치

```tsx
{
  /* table 레이아웃에서 학년도-학기 */
}
<tr>
  <th scope="row">
    <label htmlFor="TXX001_dtYy">학년도-학기</label>
  </th>
  <td>
    <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
      <DxDateCtrl
        id="TXX001_dtYy"
        value={yy}
        onChange={(v: string) => setYy(v)}
        displayFormat="yyyy"
        outputFormat="yyyy"
        min="2020"
        max="2035"
        dateBoxProps={{ width: 100 }}
      />
      <span>-</span>
      <DDLCommCdCtrl
        id="TXX001_ddlHaggi"
        type="text"
        selectType="p"
        P1="10"
        P3="E82"
        P6="Y"             /* Y=1·2학기 / N=하계·동계 / %=전체 */
        placeholder="학기선택"
        selectedCode={haggi || ''}
        onSelect={(item) => setHaggi(item?.code ?? '')}
        style={{ width: 140 }}
      />
    </div>
  </td>
</tr>;
```

---

### 복합 입력 컨트롤 — 숨김 라벨(`visually-hidden`) 필수 규칙

두 개 이상의 컨트롤이 하나의 라벨을 공유하는 경우 (날짜 범위, 학년도-학기, 코드+명칭 등), **라벨이 없는 후속 컨트롤에 `visually-hidden` 숨김 라벨을 반드시 추가**한다.

숨김 라벨이 없으면 `required` 필수 입력 컨트롤의 유효성 검사(native form validation) 시 "이 입력란을 작성하세요." 같은 기본 메시지만 표시되어 **어떤 필드인지 사용자가 알 수 없다.**

**프로젝트 표준:** `className="visually-hidden"` (Bootstrap 5 표준 유틸리티 클래스)

```tsx
{/* ✅ 올바른 패턴 — 날짜 범위: 시작일 visible 라벨 + 종료일 숨김 라벨 */}
<div className="col-md-6 col-xxl-3">
  <div className="item-tit">
    <label htmlFor="TXX001_dtFrDt" className="req">신청일자</label>
    <label htmlFor="TXX001_dtToDt" className="visually-hidden">신청종료일자</label>
  </div>
  <div className="item-cont">
    {/* 범위(날짜·금액)는 row g-1 + col / col-auto ~ / col (GC-067, 작업자 관례·TOBE 691파일). d-flex+<span>~</span>·dateBoxProps width 금지 */}
    <div className="row g-1 align-items-center">
      <div className="col">
        <DxDateCtrl id="TXX001_dtFrDt" value={searchParams.frDt}
          onChange={(v: string) => setSearchParams((p) => ({ ...p, frDt: v }))}
          displayFormat="yyyy.MM.dd" outputFormat="yyyyMMdd" required />
      </div>
      <div className="col-auto">~</div>
      <div className="col">
        <DxDateCtrl id="TXX001_dtToDt" value={searchParams.toDt}
          onChange={(v: string) => setSearchParams((p) => ({ ...p, toDt: v }))}
          displayFormat="yyyy.MM.dd" outputFormat="yyyyMMdd" required />
      </div>
    </div>
  </div>
</div>

{/* ✅ table 레이아웃에서도 동일 */}
<tr>
  <th scope="row">
    <label htmlFor="TXX001_dtFrDt" className="req">신청기간</label>
    <label htmlFor="TXX001_dtToDt" className="visually-hidden">신청종료일자</label>
  </th>
  <td>
    <div className="row g-1 align-items-center">
      <div className="col"><DxDateCtrl id="TXX001_dtFrDt" ... required /></div>
      <div className="col-auto">~</div>
      <div className="col"><DxDateCtrl id="TXX001_dtToDt" ... required /></div>
    </div>
  </td>
</tr>

{/* ❌ 잘못된 패턴 — 종료일에 라벨 없어 validation 시 필드명 미표시 */}
<div className="item-tit">
  <label htmlFor="TXX001_dtFrDt" className="req">신청일자</label>
</div>
<div className="item-cont">
  <DxDateCtrl id="TXX001_dtFrDt" ... required />
  <span>~</span>
  <DxDateCtrl id="TXX001_dtToDt" ... required />  {/* ← 라벨 없음! */}
</div>
```

**적용 대상:**

| 패턴                  | visible 라벨 | 숨김 라벨 필요 대상                                   |
| --------------------- | ------------ | ----------------------------------------------------- |
| 날짜 범위 (시작~종료) | 시작일자     | 종료일자 (`visually-hidden`)                          |
| 학년도-학기           | 학년도-학기  | 학기 (`visually-hidden`) — 학기가 `required`인 경우만 |
| 코드+명칭 입력        | 코드명       | 명칭 TextCtrl — `required`이고 readOnly가 아닌 경우만 |

**적용 조건:** 후속 컨트롤에 `required` 속성이 있을 때만 숨김 라벨 필수. `required`가 없으면 생략 가능.

---


---

### 입력 폼 구조

ASIS `class`, `style`은 **가져오지 않는다**. 그리드 컬럼 사이즈·align은 필요한 경우만 적용.
`card`, `d-inline-block`, `Width="65px"` 등 ASIS 스타일 직접 사용 금지.

---

#### 입력폼 제목 · 조회 전용 영역 · 안내문 (GC-072·073·075 — 수령팀 물품등록 수정요청 2026-11-06)

**① 입력폼 위 제목 (GC-075, scan `FORM-HEADER`)** — 페이지(탭 포함)의 입력폼(`form-table`) 바로 위에 `sec-header` 제목을 둔다.
그리드 다음에 오는 입력폼도 따로 제목을 단다(VFB004_03 "배정정보 등록"). 모달(`onClose` prop · `ModalBase` 안)은 창 제목이 대신하므로 생략한다.

```tsx
<div className="sec-header">
  <div className="header-gr">
    <h3 className="tit-h3">회계정보 등록</h3>
  </div>
</div>
<div className="form-table">…</div>
```

**② 조회 전용 영역 (GC-072, scan `READONLY-TEXTCTRL`)** — 입력 컨트롤이 하나도 없는 표시 전용 영역(물품명·총수량처럼 값만 보여 주는 표)은
`TextCtrl` 을 쓰지 않고 값을 바로 바인딩한다. 입력폼 안에 섞인 일부 표시 필드는 기존대로 `disabled` TextCtrl(GC-068).

```tsx
// ✅ 작업자 VFB004_03
<div className="item-cont">
  <div id="VFB004_03_txtMulpumQty">{gumaeInfo.qty}</div>
</div>
// ❌ 영역 전체가 disabled TextCtrl
<div className="item-cont"><TextCtrl id="VFB004_03_txtMulpumQty" value={gumaeInfo.qty} disabled /></div>
```

**③ 안내문 (GC-073, scan `NOTICE-CLASS`)** — 한 줄은 `info-text`, 두 줄 이상은 `message-box01`. `※` 안내문을 일반 `<p>`·`<span className="text-danger">` 등에 두지 않는다
(입력칸 옆 짧은 단위 주석 "※ 부가세 제외" 는 예외).

```tsx
<p className="info-text">※ 반영 및 삭제 후 저장 버튼을 클릭하셔야 최종 배정이 완료됩니다.</p>

<div className="message-box01">
  <div className="icon">
    <i className="bi bi-info" aria-hidden="true"></i>
  </div>
  <div className="txt">
    <ul className="list-style01">
      <li>첫째 안내</li>
      <li>둘째 안내</li>
    </ul>
  </div>
</div>
```

---

#### 🚨 ASIS 비-입력폼 테이블 (통계/요약/결과) → ASIS 구조 보존 (필수)

**입력폼·그리드·달력을 제외한 모든 `<table>`** (건수 요약, 집계표, 결과 요약 등)은 **ASIS 원본 구조를 그대로 재현**한다.  
임의로 "구분\|값\|비고" 세로 목록 또는 반응형 카드로 **변형하지 않는다**.

> SPEC `### 테이블 레이아웃 분석` 섹션을 **반드시 먼저 읽는다**. 여기에 기재된 구조 유형·헤더 순서·좌우 분할·범례 등을 **한 줄씩 그대로 재현**한다.

**유형 A — 가로 3열 격자 (헤더행+값행 교대) 예시 (VJD036):**

```tsx
{/* ✅ ASIS 3×3 격자 그대로 재현 — 세로 목록으로 변형 금지 */}
<div className="row mt-3 align-items-start">
  <div className="col-lg-8">
    <table className="table table-bordered mb-0">
      <colgroup>
        <col style={{ width: '33%' }} />
        <col style={{ width: '33%' }} />
        <col />
      </colgroup>
      <tbody>
        <tr>
          <th scope="col" className="text-center">선행기술조사</th>
          <th scope="col" className="text-center">명세서</th>
          <th scope="col" className="text-center">중간사건</th>
        </tr>
        <tr>
          <td className="text-center">{getTotalSummaryValue('seonhaengCnt')}</td>
          <td className="text-center">{getTotalSummaryValue('myeongsaeCnt')}</td>
          <td className="text-center">{getTotalSummaryValue('jungganCnt')}</td>
        </tr>
        {/* ... 6행까지 반복 ... */}
      </tbody>
    </table>
  </div>
  <div className="col-lg-4 text-end" style={{ fontSize: '0.85rem' }}>
    <div><strong style={{ color: '#000' }}>검은색 : 작성완료</strong></div>
    <div><strong style={{ color: '#dc3545' }}>빨간색 : 작성미완료</strong></div>
  </div>
</div>
```

**금지 사항:**
- ❌ 세로 목록 재구성 (`<th>구분</th><th>건수</th><th>비고</th>` + 9행)
- ❌ `<thead>` 별도 헤더 분리 (ASIS가 `tbody` 내 `<tr>` 교대 구조면 그대로)
- ❌ 원본에 없는 "비고" 등 컬럼 추가
- ❌ 좌우 분할 무시 (ASIS가 좌·우로 분리되면 `row > col-lg-8 + col-lg-4` 유지)

> 자세한 패턴은 `refs/patterns.md` §테이블 레이아웃 보존 원칙 참조 (유형 A 가로격자, 유형 B 좌우분할, 건수 헬퍼 함수 포함).

---

#### 🚨 ASIS 입력폼 레이아웃 → TOBE 변환 규칙 (필수 준수)

**영역 성격**과 **ASIS 테이블 구조**를 함께 판단한다.

> SPEC의 `ROWSPAN 사용`, `COLSPAN 사용`, `ASIS 컬럼 수` 값을 반드시 확인한다.

| 조건 | TOBE 변환 방식 |
| --- | --- |
| **조회 조건** (search-box 내부) — 구조 무관 | `<div className="form-table">` + `item-tit` / `item-cont` |
| **데이터 영역 — 아래 table 조건 1개 이상 해당** | `<table className="table table-bordered">` + `<colgroup>` + `<th scope="row">` |
| **데이터 영역 — table 조건 미해당** | `<div className="form-table">` + `item-tit` / `item-cont` |
| `<asp:Panel>` Visible 토글 | `{showPanel && <div>...</div>}` 조건부 렌더 |

**`<table>` 패턴 사용 조건 (하나라도 해당하면 table):**

| # | 조건 | 예시 |
|---|------|------|
| ① | rowspan ≥ 2 존재 | `rowSpan={2}`, `rowSpan={3}` |
| ② | ASIS 데이터 영역 colgroup 컬럼 ≥ 6 (th/td 쌍 ≥ 3개/행) | 8컬럼 [10%×4쌍] → BHC06U |
| ③ | **내용 없는 빈 td를 메우는** colspan 구조 (행마다 컬럼 수 불일치) | `<td colSpan={2}></td>` fill |
| ④ | 같은 tr 안에 대분류 th + 소분류 th 혼재 (2계층 헤더) | `<th>책정금액</th><th>입학금</th>…` |

> **검색조건 영역은 무조건 form-table** — ASIS colgroup이 6컬럼(3쌍)이어도 search-box 내부면 form-table.  
> 예: CCB190_01 검색조건(6컬럼) → TCB009_01 form-table ✓

> ⚠️ **조건 ③ 반례 (GC-018, SRI020_03 수령팀 교정 사례)** — 값 셀을 **넓히기 위한** colspan(예: 설문제목 입력이 `colSpan={3}`로 전폭 차지)은 "빈 td 메우기"가 아니므로 table 사유가 **아니다**. form-table에서 `col-12`(전폭)로 자연 표현된다. rowspan 없음 + 규칙적 colgroup + 값 확장 colspan뿐이면 form-table 선택.
> form-table 라벨 폭이 기본보다 넓어야 하면 `item-tit item-tit-220` 클래스 사용.

**입력폼 — rowspan 없음 예시 (`div.form-table` 패턴):**

```tsx
{/* ✅ rowspan 없는 입력폼: form-table 패턴 */}
<div className="form-table">
  <div className="row">
    <div className="col-md-12 col-xxl-12">
      <div className="item-tit">
        <label htmlFor="XXXX_field1">항목1</label>
      </div>
      <div className="item-cont">
        <TextCtrl id="XXXX_field1" value={formData.field1 ?? ''} onChange={(v) => handleChangeFormData('field1', v)} />
      </div>
    </div>
    <div className="col-md-12 col-xxl-12">
      <div className="item-tit">
        <label htmlFor="XXXX_field2">항목2</label>
      </div>
      <div className="item-cont">
        <TextCtrl id="XXXX_field2" value={formData.field2 ?? ''} onChange={(v) => handleChangeFormData('field2', v)} />
      </div>
    </div>
  </div>
</div>
<div className="btn-gr text-end">
  <ButtonCtrl groupId="INSERT" text={getMsg('2')} onClick={handleNew} />
  <ButtonCtrl groupId="SAVE" text={getMsg('3')} onClick={() => void handleSave()} />
</div>
```

**입력폼 — rowspan 있음 예시 (`<table>` 패턴):**

```tsx
{/* ✅ rowspan 있는 입력폼: table 패턴 */}
<table className="table table-bordered" style={{ tableLayout: 'fixed' }}>
  <colgroup>
    <col style={{ width: '12%' }} />
    <col style={{ width: '21%' }} />
    <col style={{ width: '12%' }} />
    <col style={{ width: '55%' }} />
  </colgroup>
  <tbody>
    <tr>
      <th scope="row" rowSpan={2}>rowspan항목</th>
      <td rowSpan={2}><TextCtrl value={formData.field1 ?? ''} onChange={(v) => setFormData((p) => ({ ...p, field1: v }))} /></td>
      <th scope="row">항목2</th>
      <td><TextCtrl value={formData.field2 ?? ''} onChange={(v) => setFormData((p) => ({ ...p, field2: v }))} /></td>
    </tr>
    <tr>
      <th scope="row">항목3</th>
      <td><TextCtrl value={formData.field3 ?? ''} onChange={(v) => setFormData((p) => ({ ...p, field3: v }))} /></td>
    </tr>
  </tbody>
</table>
<div className="btn-gr text-end">
  <ButtonCtrl groupId="INSERT" text={getMsg('2')} onClick={handleNew} />
  <ButtonCtrl groupId="SAVE" text={getMsg('3')} onClick={() => void handleSave()} />
</div>
```

**colgroup 열 너비 기준 (table 패턴 사용 시):**
- 3쌍(6열): th≈12%, td≈21% × 3 (합계 99%)
- 4쌍(8열): th≈11%, td≈14% × 4 (합계 100%)
- th는 레이블이므로 좁게(10~12%), td는 입력 컨트롤이므로 넓게(14~23%)

**조회 조건 폼 예시 (`div.form-table` 패턴):**

```tsx
{/* ✅ 조회 조건 입력: form-table 패턴 (search-box 내부) */}
<div className="search-box">
  <div className="form-table">
    <div className="row">
      <div className="col-md-6 col-xxl-3">
        <div className="item-tit">
          <label>학년도</label>
        </div>
        <div className="item-cont">
          <DxDateCtrl
            value={searchParams.yy ?? ''}
            onChange={(v: string) => setSearchParams((p) => ({ ...p, yy: v }))}
            displayFormat="yyyy"
            outputFormat="yyyy"
            calendarOptions={{ zoomLevel: 'decade', minZoomLevel: 'decade', maxZoomLevel: 'decade' }}
            dateBoxProps={{ width: 100 }}
          />
        </div>
      </div>
    </div>
  </div>
  <div className="btn-gr text-end">
    <ButtonCtrl text={getMsg('1')} onClick={() => void handleSearch()} />
  </div>
</div>
```

**판단 기준 요약:**

- 검색조건 영역(search-box) → `div.form-table` (구조 무관)
- 데이터 영역 — ①rowspan≥2 / ②컬럼≥6 / ③colspan fill / ④2계층 th 중 하나라도 → `<table>`
- 데이터 영역 — 위 조건 없음 → `div.form-table`

여러 컨트롤이 한 공간에 있는 경우 (`개발자디자인가이드.pptx` 23p 참고):

```tsx
<div className="row g-1">
  <div className="col">
    <DxDateCtrl
      id="TIE08U_frDt"
      value={searchParams.frDt}
      onChange={(v: string) => setSearchParams({ ...searchParams, frDt: v })}
      displayFormat="yyyy.MM.dd"
      outputFormat="yyyyMMdd"
      required
    />
  </div>
  <div className="col-auto">~</div>
  <div className="col">
    <DxDateCtrl
      id="TIE08U_toDt"
      value={searchParams.toDt}
      onChange={(v: string) => setSearchParams({ ...searchParams, toDt: v })}
      displayFormat="yyyy.MM.dd"
      outputFormat="yyyyMMdd"
      required
    />
  </div>
</div>
```

---

