# Phase 2b Rules — CORE (항상 로드)

> 프론트엔드 생성 에이전트가 **매번 반드시 로드**하는 핵심 규칙.
> SPEC 특성에 따라 **forms.md / controls.md / validation.md / actions.md** 를 조건부 로드.
> 로딩 지침은 상위 인덱스 **phase2b/rules.md** 참조.

---

## ⚠️ 생성 전 필수 확인 — 자주 위반되는 규칙 TOP

> 이 섹션의 규칙은 본문보다 먼저 읽고 코드 생성 시 반드시 준수한다.
> 위반 시 갭 스캔에서 수정 대상이 되므로 처음부터 올바르게 생성한다.

### 규칙 A — 학년도-학기 복합 컨트롤 (가장 자주 위반)

ASIS에서 년도(TextBox)와 학기(DropDownList or TextBox)가 **같은 행**에 있으면:

| 항목          | ✅ 올바른 TOBE                                                | ❌ 금지                             |
| ------------- | ------------------------------------------------------------- | ----------------------------------- |
| 학년도 컨트롤 | `DxDateCtrl` + `displayFormat="yyyy"` + `outputFormat="yyyy"` | `TextCtrl` (maxLength=4 방식)       |
| 학기 컨트롤   | `DDLCommCdCtrl` (selectType="p" P1="10" P3="E82" P6="{Y/N/%}", 값=app_cd1) | `TextCtrl number` / `SelectCtrl` (구표준) |
| 초기값 설정   | `SCFFCommonHelper.getYyHaggi(sosogCd, eobmuGb)` (useEffect)   | 하드코딩 또는 초기화 없음           |
| 라벨          | `학년도-학기` **단일 라벨**                                   | `년도` / `학기` 2개 분리 라벨       |
| 라벨 표기     | 반드시 `학년도`                                               | `년도` (학사 맥락에서 금지)         |

- `yy`만 있고 `haggi`가 없는 경우 → `DxDateCtrl yyyy`, 라벨은 `학년도` (단독)
- SPEC의 "검색 조건 컨트롤" 항목에 학년도(yy)는 `DxDateCtrl`, 학기(haggi)는 `DDLCommCdCtrl(E82)`로 명시된 경우 그대로 따른다
- **`DDLCommCdCtrl aTableColumn="K01"`('c'모드)은 학기 컨트롤에 사용 금지** — 학기 신규 표준은 `selectType="p" P3="E82"`(공통코드 GetCommCdList)
- **학기 코드값(value) = `app_cd1`** (1학기=1·2학기=2·하계학기=3·동계학기=4). `comm_cd`(E82001…)·`sebu_cd`(001…) 아님. `P6`: Y=정규학기(1·2) / N=계절학기(하계·동계) / %=전체 — ASIS 학기옵션에 맞춰 결정. 백엔드 `@haggi` 및 명칭 JOIN 모두 `app_cd1` 기준.
- **적용 시점**: 이미 완료된 페이지(SIC002 등)는 그대로 둔다. 이후 신규 작업분부터 적용 (학기 표준 변경 2026-06 학교 요청).

### 규칙 B — TextCtrl로 연도 입력 금지

```tsx
// ❌ 절대 금지
<TextCtrl value={searchParams.yy} maxLength={4} />

// ✅ 필수
<DxDateCtrl
  value={searchParams.yy ?? ''}
  onChange={(v) => setSearchParams(p => ({ ...p, yy: v }))}
  displayFormat="yyyy"
  outputFormat="yyyy"
  min="2020" max="2035"
  dateBoxProps={{ width: 100 }}
/>
```

### 규칙 C — `getMsg()` 사용 (하드코딩 한국어 문자열 금지)

```tsx
// ❌ 금지
viewAlert('저장되었습니다.', 'success');
text="조회"

// ✅ 필수
viewAlert(getMsg('69'), 'success');
text={getMsg('1')}
```

### 규칙 D — DTO suffix 화이트리스트 (인터페이스도 동일, GC-013 확장)

| 허용 | 용도 |
|---|---|
| `SearchDto` / `Search0NDto` | 조회조건 |
| `Grid01Dto`~`Grid0NDto` | 그리드 행 (조회 결과) |
| `Form0NDto` | 단건 폼 조회/저장 |
| `Save0NDto` | 저장 페이로드 — **조회 컬럼과 저장 컬럼이 실질적으로 다를 때만** 분리 |
| `ExcelGrid0NDto` | 엑셀 전용 |
| `Batch0NDto` | 배치 실행 파라미터 |

- 금지: `DeleteDto`, `DetailDto`, `BodyDto`, `ReqDto`, `HagbigamCodeDto` 등 목록 외 suffix.
- 원칙은 여전히 **`Grid0NDto` 하나가 조회·저장·삭제 겸용**. 단 저장 페이로드가 조회 결과와 형상이 크게 다르면(표시전용 조인 컬럼 다수 등) `Save0NDto` 분리 허용 (수령팀 실관행: Search01Dto 191건·Save01Dto 81건·FormDto 195건).
- 넘버링(`SearchDto` vs `Search01Dto`)은 **동일 모듈 내 기존 파일을 따른다**.
- 팝업 반환 계약처럼 SPEC에 없는 타입이 필요하면 **페이지 .tsx 안에 선언·export 허용** (형제 파일이 상대경로 import).

### 규칙 E — useCallback 전면 사용 금지 (필요한 곳에만)

`useCallback`은 **자식 컴포넌트에 props로 전달되어 참조 안정성이 실제로 필요한 함수에만** 적용한다.

| 적용 ✅ | 미적용 (일반 함수 선언) ❌→✅ |
|---|---|
| `DDLCommCdCtrl`의 `onSelect`/`onDataChange`/`onResolvedSelect` (effect 의존성 — KI 필수) | 버튼 `onClick` 전용 핸들러 (`handleSave`, `handleSearch`, `handleDelete` 등) |
| 자식 컴포넌트 props로 넘어가 그 자식의 `useEffect` 의존성 배열에 들어가는 함수 | 페이지 내부에서만 호출되는 함수, 이벤트 핸들러 |
| `useEffect` 의존성 배열에 직접 넣는 함수 | 렌더 중 즉시 실행되는 유틸 함수 |

> 지침·KI 예제 코드 일부가 `useCallback`으로 작성되어 있어도 **모방하지 말 것** — 적용 기준은 본 규칙이 우선한다.
> "모든 핸들러에 useCallback"은 코드만 늘리고 의존성 배열 관리 부담을 추가하는 안티패턴이다 (수령팀 피드백 2026-07).

### 규칙 F — 컨트롤 `id` / `htmlFor` 명명 (수령팀 통일 요청 2026-09-15 · GC-032 · KI-087)

`id="…"` / `htmlFor="…"` 값은 **`{TOBE_ID}_{약어}{PascalName}`** 으로 쓴다. 서브페이지는 `{TOBE_ID}_NN_{약어}{Name}` (예: `UAB013_02_txtSabeon`).
유효성검증·접근성 검사가 `htmlFor` ↔ `id` 로 대상 컨트롤을 찾으므로 **`id`·`htmlFor` 두 속성(+ 그 id를 참조하는 `getElementById` 문자열)에만 적용**하고, 상태 필드명·`dataField`·DTO 속성명은 바꾸지 않는다.

| 컨트롤 | 약어 | 예 |
|---|---|---|
| Label (표시 전용 라벨에 id를 줄 때) | `lbl` | `UAC001_lblProgramNm` |
| Button (`ButtonCtrl`·`ButtonModal`·`ExcelButtonCtrl`·탭 `<button>`) | `btn` | `UAC002_btnButtonName` |
| 파일 (`FileUploadCtrl`·`AAA26UFileCtrl`) | `file` | `UAC002_fileFileName` |
| SubmitButton (`type="submit"`) | `sbtn` | `UAC004_sbtnProgramDate` |
| TextField (`TextCtrl`·Textarea — readOnly 포함) | `txt` | `UAC005_txtProgramId` |
| CheckBox (`CheckboxCtrl`) | `chk` | `UAC006_chkProgramName` |
| RadioButton (`RadioboxCtrl`에 id를 줄 때) | `rbt` | `UAC007_rbtProgramCode` |
| Image | `img` | `UAC008_imgProgramImage` |
| DropDownList (`SelectCtrl`·`DDLCommCdCtrl`) | `ddl` | `UAC009_ddlProgramCity` |
| Date (`DxDateCtrl` — 년·년월·년월일 전부) | `dt` | `UAC001_dtProgramDt` |
| Popup (`CommPopCtrl` 등 코드검색 팝업 입력) | `pop` | `UAC001_popProgramPop` |

```tsx
{/* ✅ 약어 포함 — label 과 control 의 id 가 같은 문자열 */}
<div className="item-tit">
  <label htmlFor="UAB013_02_txtSabeon">사번</label>
</div>
<div className="item-cont">
  <TextCtrl id="UAB013_02_txtSabeon" value={searchData.sabeon || ''}
    onChange={(val) => handleChangeSearchData('sabeon', val)} maxLength={50} />
</div>

{/* ✅ 다른 컨트롤 */}
<DxDateCtrl id="TJD007_dtPyeonggaYy" ... />          // Date → dt
<CommPopCtrl id="TJD007_popSabeon" ... />            // Popup → pop
<DDLCommCdCtrl id="TXX001_ddlHaggi" ... />           // DropDownList → ddl
<button id={`TJD007_btnTab${tab.idNm}`} ... />      // 템플릿 리터럴도 접두 부분이 규칙을 따른다

{/* ❌ 구 관례 — 약어 없음 (scan CTRL-ID-NAMING High) */}
<label htmlFor="UAB013_02_Sabeon">사번</label>
<TextCtrl id="UAB013_02_Sabeon" ... />
```

- 약어 뒤 이름은 PascalCase (`txtSabeon`, `dtFrDt`, `popSosogCd`). 약어는 **TOBE 에서 렌더하는 컨트롤 종류** 기준이다 — ASIS `asp:Label` 을 `TextCtrl readOnly` 로 옮겼으면 `txt`.
- `document.getElementById('TJD007_txtNm')?.focus()` 처럼 **id 문자열 참조도 함께** 바꾼다 (안 바꾸면 포커스 이동이 조용히 깨진다).
- 대상 아님: 레이아웃 래퍼 `id="content"`, `groupId`/`etcId`/`keyExpr` 속성, `RadioboxCtrl name="…"`(그룹명), `data-*`.
- 기존 완료 페이지는 수령팀 지침대로 **소급 수정하지 않는다** — 2026-09-17 이후 신규 생성분부터 적용. `scan.sh` `CTRL-ID-NAMING`(High) 이 약어 누락을 검출하고, 약어↔컨트롤 종류 불일치는 `component-standard-checker` 가 판정한다.

### ⚠️ getMsg 필수 적용 규칙

모든 `viewAlert` / `confirm` 호출의 메시지 인자에 **하드코딩 한국어 문자열 금지**. 반드시 `getMsg(코드)` 사용.

**코드 결정 순서:**
1. 아래 "자주 쓰는 메시지 코드 목록"에서 먼저 확인
2. 목록에 없으면 → `getmsg-map.json`의 `messages`에서 한국어 텍스트로 검색하여 `msg_id` 확인
3. map에도 없으면 → 한글 하드코딩 허용 (무리하게 `getMsg('28')` 조합 금지)

```tsx
// ✅ 올바른 사용
viewAlert(getMsg("17"), "warning"); // "조회된 정보가 없습니다."
viewAlert(getMsg("69"), "success"); // "저장되었습니다."
viewAlert(getMsg("971"), "error"); // "저장 중 오류가 발생했습니다."
viewAlert(getMsg("10"), "warning"); // "삭제 할 자료가 없습니다."
viewAlert(getMsg("14"), "warning"); // "처리할 데이터가 존재하지 않습니다."
viewAlert(getMsg("26"), "success"); // "처리 되었습니다."
viewAlert(getMsg('28', { 0: '학번' }), 'warning'); // 치환 인자 객체 — "{0} 을(를) 선택하여 주십시오."
confirm(getMsg('973', { 0: selected.length })); // "{0}개 열을 삭제 하시겠습니까?"
```

**치환 인자 시그니처 (GC-016 정본)** — 메시지에 `{0}`, `{1}` 자리표시자가 있으면 **2번째 인자에 치환 객체**를 넘긴다. 문자열 결합(`` `학번 ${getMsg('28')}` ``)은 자리표시자 위치가 어긋나므로 사용하지 않는다 (수령팀 325파일 표준).

```tsx
viewAlert(getMsg('91', { 0: '환불일자' }), 'error');
confirm(getMsg('973', { 0: selected.length }));

// ❌ 절대 금지
viewAlert("학번을 입력하여 주십시오.", "warning");
confirm("해당 학번의 등록금을 생성 하시겠습니까?");
```

**자주 쓰는 메시지 코드 목록:**

| 코드    | 내용                                                 |
| ------- | ---------------------------------------------------- |
| `'1'`   | 조회                                                 |
| `'2'`   | 추가                                                 |
| `'3'`   | 저장                                                 |
| `'4'`   | 삭제                                                 |
| `'5'`   | 출력                                                 |
| `'6'`   | 엑셀                                                 |
| `'7'`   | 편집                                                 |
| `'9'`   | 변경된 정보가 없습니다.                              |
| `'10'`  | 삭제 할 자료가 없습니다.                             |
| `'14'`  | 처리할 데이터가 존재하지 않습니다.                   |
| `'17'`  | 조회된 정보가 없습니다.                              |
| `'19'`  | 변경된 내용이 있습니다. 저장 후 작업하시기 바랍니다. |
| `'25'`  | 작업이 취소되었습니다.                               |
| `'26'`  | 처리 되었습니다.                                     |
| `'28'`  | 을(를) 선택하여 주십시오.                            |
| `'31'`  | 선택된 데이터가 없습니다.                            |
| `'69'`  | 저장되었습니다.                                      |
| `'227'` | 을(를) 정확하게 입력하여 주세요.                     |
| `'476'` | 확인                                                 |
| `'478'` | 선택 (placeholder)                                   |
| `'541'` | 전체 (placeholder)                                   |
| `'542'` | 초기화                                               |
| `'971'` | 저장 중 오류가 발생했습니다.                         |
| `'974'` | 개 열을 삭제 하시겠습니까?                           |
| `'978'` | 엑셀업로드                                           |

적용 범위:

- ✅ `viewAlert()` 첫 번째 인자 — `getMsg` 필수
- ✅ `confirm()` 인자 — `getMsg` 필수
- ✅ `ButtonCtrl text` / `label` — `getMsg` 사용 (커스텀 명칭 제외: Etc1~3 텍스트 등)
- ✅ `GridCtrl rules[].message` — `getMsg` 사용 (필드명은 직접 한국어 prefix)
- ✅ 드롭다운 `placeholder` — `getMsg('478')` 또는 `getMsg('541')`
- ✅ label / column caption — 직접 한국어 하드코딩 허용 (msg 파일 미등록 항목)

### ⚠️ MSG_ 모듈 상수 추출 금지 — 인라인 사용 필수

메시지 텍스트를 **모듈 레벨 `const MSG_XXX = '...'` 상수로 추출하지 않는다.**  
각 호출처에서 **인라인으로 직접 작성**한다. 두 경우뿐이다:

| 메시지가 `getmsg-map.json` 에 | 작성 방식 |
|---|---|
| **있다** | `viewAlert(getMsg('413'), 'warning')` — `getMsg(코드)` 인라인 |
| **없다** | `viewAlert('신청취소하시겠습니까?', 'warning')` — 한국어 인라인 |

```tsx
// ❌ 절대 금지 — MSG_ 모듈 상수 추출
const MSG_DELETE_CONFIRM = '삭제하시겠습니까?';
const MSG_BANK_REQUIRED = '은행명은 필수입력사항입니다.';
const MSG_OVER_LIMIT = (area: string) => `${area}은(는) 최대 5개까지 입력 가능합니다.`;
// ...
viewAlert(MSG_BANK_REQUIRED, 'warning');
const ok = await confirm(MSG_DELETE_CONFIRM);
viewAlert(MSG_OVER_LIMIT('외국어'), 'warning');

// ✅ 필수 — 인라인 사용 (map 매칭 시 getMsg, 아니면 한국어 인라인)
viewAlert('은행명은 필수입력사항입니다.', 'warning');   // map에 없음 → 한국어 인라인
const ok = await confirm(getMsg('413'));                // map의 '413' = '삭제하시겠습니까?'
viewAlert(`외국어은(는) 최대 ${MAX_ITEMS}개까지 입력 가능합니다.`, 'warning');  // 템플릿 인라인
```

**이유:**
- `MSG_XXX` 상수는 같은 텍스트를 두 번 이상 쓰지 않는 한 **불필요한 추상화**다.
- 호출처에서 직접 읽히는 것이 의미가 더 명확하다 (변수명 → 상수 정의 → 텍스트의 3단 점프 제거).
- `getMsg` 매칭 누락을 발견하기 어렵게 만든다 — 상수에 한국어가 박혀 있으면 표준 우회로가 된다.

**예외 없음**: 동일 메시지가 5회 이상 반복되더라도 `getmsg-map.json`에 등록을 우선 검토하고, 등록 불가 시에만 한국어 인라인을 반복한다.  
검사: Phase 3 갭 스캔이 `const MSG_[A-Z0-9_]+\s*[:=]` 패턴을 Low 갭으로 잡는다.

---

### ⚠️ useMessage Hook 위치 규칙 — 컴포넌트 바깥 호출 절대 금지 (→ KI-032)

`useMessage()`와 `getMsg()`는 반드시 **컴포넌트 함수 내부**에서 사용한다.  
모듈 레벨(컴포넌트 바깥)에서 호출하면 React Hook 규칙 위반으로 빌드/런타임 오류가 발생한다.

```tsx
// ❌ 절대 금지 — 모듈 레벨(컴포넌트 바깥)에서 getMsg 호출
const ITEMS_ALL = [
  { code: 'ALL', codeNm: getMsg('541') },   // ← Hook 규칙 위반 → 빌드 오류
];
export default function MyPage() { ... }

// ✅ 필수 — 컴포넌트 함수 내부에서 선언
export default function MyPage() {
  const { getMsg } = useMessage();   // ← 컴포넌트 내부 최상위 선언

  const ITEMS_ALL = [
    { code: 'ALL', codeNm: getMsg('541') },   // ← 컴포넌트 내부 ✅
  ];
}
```

**확인 체크포인트**: 컴포넌트 함수 선언(`export default function ...`) **바깥**에 `getMsg(` 또는 `useMessage(` 패턴이 있으면 즉시 내부로 이동한다.

---

## 7단계 — 프론트엔드 파일 생성

### (e) TypeScript 인터페이스: `{인터페이스 루트}/{SubModule}/{TOBE_ID}.ts` (SPEC `### 경로 정보` 섹션 참조 — 화면 전용은 `apps/` 하위, 공통은 `packages/lib/interface/`)

**1개 파일에 모든 인터페이스를 flat export로 작성한다. C# 내부 클래스 구조를 그대로 반영한다.**

```typescript
// ✅ 파일: packages/lib/interface/A/TIA02U.ts
// C# TIA02UDto 내부 클래스 → TypeScript flat export 인터페이스
// I 접두사 필수 (PascalCase ScreenId 그대로 유지)

export interface ITIA02USearchDto {
  // ← C# TIA02USearchDto
  jonglyuGb?: string;
  jeobsuFrDt?: string;
  munseoNo?: string;
}

export interface ITIA02UGrid01Dto {
  // ← C# TIA02UGrid01Dto
  seq?: number;
  munseoJemog?: string;
  jonglyuGb?: string;
}

export interface ITIA02UGrid02Dto {
  // ← C# TIA02UGrid02Dto (있는 경우)
  subSeq?: number;
  subField?: string;
}

// ❌ 구버전 패턴 금지 — DeleteDto / DetailMasterDto / DetailResultDto 등 별도 suffix 사용 불가
// → 위의 Grid01Dto 하나가 조회·저장·삭제를 겸용한다 (분리 금지)
```

**인터페이스 네이밍 규칙:**

- 접두사 `I` + ScreenId 원형(`TIA02U`) + C# 내부 클래스명 그대로
- 예: `TIA02UGrid01Dto` → `ITIA02UGrid01Dto` (Tia02u 같은 camelCase 변환 금지)
- **SPEC `### DTO 클래스 설계`에 기재된 클래스만 인터페이스로 생성한다. SPEC에 없는 인터페이스 임의 추가 금지.**

**인터페이스 suffix 제한 (C# DTO 규칙과 동일):**

| 허용 suffix               | 금지 suffix                              |
| ------------------------- | ---------------------------------------- |
| `SearchDto`               | `GenerateDto`, `SaveDto`, `DeleteDto`    |
| `Grid01Dto` ~ `Grid0NDto` | `DetailDto`, `RequestDto`, `ResponseDto` |
| `ExcelGrid01Dto`          | `BodyDto`, `ReqDto`, `ResDto`            |

- 허용 목록 외의 suffix는 **절대 생성하지 않는다**
- `Grid01Dto` 하나가 조회·저장·삭제를 겸용한다 (분리 금지)

### (f) 페이지 경로 — 유형별 저장 위치

| 유형 | 경로 패턴 | 예시 |
|------|-----------|------|
| 일반 페이지 | `pages/{SubModule}/{TOBE_ID}.tsx` | `pages/F/VDF006.tsx` |
| 서브페이지(`_NN`) | `pages/{SubModule}/{TOBE_ID}_NN.tsx` (메인과 동일 폴더) | `pages/F/VDF006_01.tsx` |
| 독립 팝업 컴포넌트 | `pages/{SubsystemName}Page/{TOBE_ID}.tsx` (TOBE_ID에 `POP`/`Pop` 포함) | `pages/CORPPage/VJPOPSaeobjaSearch.tsx` |

**`pop/` 폴더는 앱 모듈에서 사용하지 않는다** (system 모듈 전용).  
서브페이지(`_NN`)는 ASIS에서 팝업 창으로 열리더라도 메인과 동일한 `{SubModule}/` 폴더에 저장한다.

---

### 🔖 페이지 헤더 — `PageHeader` 필수 (일반 페이지)

**일반 페이지(팝업 제외)** 의 return 최상단에 `<PageHeader />`를 반드시 포함한다.
`PageHeader`는 breadcrumb 경로, 페이지 제목, 즐겨찾기 버튼을 자동으로 렌더링한다.

```tsx
// ✅ 필수 import
import { PageHeader } from "@shared/ui/pages/components";

// ✅ return 구조 — PageHeader가 content-inner 위에 위치
export default function TXX001() {
  return (
    <>
      <PageHeader /> {/* ← 반드시 첫 번째 */}
      <div id="content" className="content-inner">
        {/* 페이지 본문 */}
      </div>
    </>
  );
}

// DynamicModal을 사용하는 경우 — ModalContainer는 PageHeader 앞에 배치
export default function TXX001() {
  const { openModalWithComponent, ModalContainer } = DynamicModal();
  return (
    <>
      <ModalContainer /> {/* ← DynamicModal 있을 때만 */}
      <PageHeader />
      <div id="content" className="content-inner">
        {/* 페이지 본문 */}
      </div>
    </>
  );
}
```

**독립 팝업 컴포넌트(`{SubsystemName}Page/` 폴더)는 `PageHeader`를 포함하지 않는다.**

| 페이지 유형 | 열리는 방식 | PageHeader 포함 |
| ------------------------------------------------------------ | ------------- | ---------------- |
| 일반 페이지 (`pages/X/TXX001.tsx`) | 탭/라우팅 | ✅ 필수 |
| 서브페이지 (`pages/X/TXX001_01.tsx`) | 탭/라우팅 (별도 탭) | ✅ 필수 |
| 서브페이지 (`pages/X/TXX001_01.tsx`) | **DynamicModal 팝업** | ❌ 포함하지 않음 (→ KI-036) |
| 독립 팝업 컴포넌트 (`pages/CORPPage/VJPOPXxx.tsx`) | DynamicModal 팝업 | ❌ 포함하지 않음 |

> **판단 방법**: SPEC 또는 ASIS 코드에서 해당 `_NN` 파일이 `openModalWithComponent`(팝업)로 열리는지, 별도 탭으로 라우팅되는지 확인 후 결정한다.

---


---

### ⚠️ ASIS 가시성 충실 재현 원칙

**ASIS에서 초기에 항상 보이던 섹션은 TOBE에서도 항상 렌더링해야 한다.**

ASIS WebForm에서 `Visible` 속성이 없거나 기본값인 섹션(Panel, div, table 등)은 페이지 로드 시 무조건 표시된다. 이를 TOBE에서 `{someState && (...)}` 조건부 렌더링으로 변환하면 ASIS와 다른 UX가 된다.

**SPEC의 `### 폼/섹션 초기 가시성` 항목을 반드시 따른다:**

| SPEC 기재                                  | TOBE 구현                          |
| ------------------------------------------ | ---------------------------------- |
| `항상 표시 (ASIS Visible 속성 없음)`       | 조건부 렌더링 금지 — 무조건 렌더링 |
| `조회 후 표시 (ASIS Visible=False → True)` | 조회 성공 시 표시 상태 변경        |
| `ExToolBar2 등 툴바만 조건부`              | 툴바만 조건부, 폼 본체는 항상 표시 |

```tsx
// ✅ ASIS에서 항상 보이던 폼 — TOBE도 항상 렌더링
<div className="mt-2">
  <table className="table table-bordered form-table-detail">
    {/* formData가 null이어도 렌더링, 빈 값으로 표시 */}
    ...
  </table>
</div>

// ✅ 툴바만 조건부 (ASIS: ExToolBar2.Visible=true/false)
{toolbar2Visible && (
  <div className="btn-gr text-end">
    <ButtonCtrl text={getMsg('3')} ... />
  </div>
)}

// ❌ 잘못된 변환 — ASIS에서 항상 보이던 폼을 조건부로 숨김
{formData && (
  <table>...</table>    {/* 조회 전에 폼이 사라짐 — ASIS와 다른 UX */}
)}
```

---

### 🚫 Lint/타입 억제 주석 금지 (절대 규칙)

`.tsx` / `.ts` 파일 생성 시 아래 주석을 **절대 사용하지 않는다**:

```
// eslint-disable
// eslint-disable-next-line
// eslint-disable-line
// @ts-ignore
// @ts-nocheck
// @ts-expect-error
/* eslint-disable */
/* eslint-disable-next-line ... */
```

- lint/타입 오류가 발생하면 **주석으로 억제하지 말고 코드를 수정**하여 해결한다.
- 억제 주석이 생성된 파일은 **완성 기준 미달**이다.

**명시 예외 2가지 (GC-010, 수령팀 표준)** — 아래 경우는 억제 주석이 **필수/허용**이며 위 금지의 예외다:

1. **`_NN` 서브페이지 함수명 (필수)** — `SRI020_01`처럼 언더스코어가 든 `export default function` 이름은 `@typescript-eslint/naming-convention`을 회피할 수 없다. 함수 선언 직전에 정확히 한 줄:
   ```tsx
   // eslint-disable-next-line @typescript-eslint/naming-convention
   export default function SRI020_01({ query }: ...) {
   ```
2. **마운트 1회 useEffect (허용)** — 최초 진입 자동조회처럼 의도적으로 빈 deps를 쓰는 `useEffect`에 한해 `// eslint-disable-next-line react-hooks/exhaustive-deps` 허용.

그 외 억제(`@ts-ignore` 등)는 여전히 전면 금지.

---

### 공통 컨트롤 필수 사용 규칙

아래 컨트롤이 필요한 경우 `packages/ui/controls/` 에 이미 구현된 컨트롤을 **반드시** `@shared/ui/controls`에서 import하여 사용한다. 직접 구현하거나 다른 경로의 컴포넌트를 사용하는 것은 **금지**한다.

| 필요 기능                         | 사용할 컨트롤                                        | import 경로           |
| --------------------------------- | ---------------------------------------------------- | --------------------- |
| 버튼                              | `ButtonCtrl`                                         | `@shared/ui/controls` |
| 체크박스                          | `CheckboxCtrl`                                       | `@shared/ui/controls` |
| 드롭다운 (정적 목록)              | `SelectCtrl` (`DropdownCtrl` 금지 — KI-060)          | `@shared/ui/controls` |
| 코드 드롭다운 (공통코드 API 연동) | `DDLCommCdCtrl`                                      | `@shared/ui/controls` |
| 텍스트 입력                       | `TextCtrl`                                           | `@shared/ui/controls` |
| 숫자 전용 입력                    | `TextCtrl` + `type="number\|decimal\|currency\|tel"` | `@shared/ui/controls` |
| 라디오버튼                        | `RadioboxCtrl`                                       | `@shared/ui/controls` |
| 엑셀 다운로드 버튼                | `ExcelButtonCtrl`                                    | `@shared/ui/controls` |
| 엑셀 업로드 버튼                  | `ExcelUploadButtonCtrl`                              | `@shared/ui/controls` |
| 파일 업로드 (일반)                | `FileUploadCtrl`                                     | `@shared/ui/controls` |
| 파일 업로드 (ASIS `AAA26U.ascx` 사용 화면 — KI-074) | `AAA26UFileCtrl` (`FileUploadCtrl` 대체 금지) | `@shared/ui/controls` |
| 이미지 표시                       | `ImageCtrl`                                          | `@shared/ui/controls` |
| 이미지 업로드                     | `ImageUploaderCtrl`                                  | `@shared/ui/controls` |
| 전체 버튼 그룹                    | `GrobalButtonCtrl`                                   | `@shared/ui/controls` |

**그리드 필수 규칙**: 모든 그리드는 반드시 `@shared/ui/controls`의 `GridCtrl`을 사용한다.
DevExtreme `DataGrid`를 페이지에서 직접 사용하는 것은 **금지**한다.

**`gridTitle` 필수 (GC-081 — 수령팀 물품마스터등록 확인사항, 2026-11-18)**: 모든 `GridCtrl` 에 `gridTitle` 을 준다.
값은 SPEC·ASIS 의 그리드 제목을 쓰고, 없으면 그리드 내용을 나타내는 이름(`{업무명} 목록`)으로 정한다.
그리드 바로 위에 제목만 있는 `sec-header` 는 만들지 않는다 (제목이 두 번 보인다).

**⚠️ 그리드 컬럼 타입 import 경로 규칙** (→ KI-031):

```tsx
// ✅ 올바른 import — 반드시 이 경로 사용
import type { DxGridColumnProps } from '@shared/lib/interface/devextreme/grid';

// ❌ 절대 금지 — @shared/ui/controls에 DxGridColumnProps가 없음 → 빌드 오류 발생
import type { DxGridColumnProps } from '@shared/ui/controls';
```

---


---

### 🚫 임의 UX 판단 금지 — ASIS 레이아웃 그대로 따르기

ASIS에서 항상 표시되는 영역(패널, 입력폼, 섹션)을 **임의로 숨기거나 조건부 렌더로 변경하지 않는다.**

| ASIS 패턴                                          | TOBE 변환                                               |
| -------------------------------------------------- | ------------------------------------------------------- |
| `divStyleXXR` (우측 패널) — 조건부 없이 항상 표시  | 항상 표시 (초기 `useState(true)` 또는 조건부 없이 렌더) |
| `asp:Panel Visible="False"` — 특정 조건에서만 표시 | 해당 조건 기반 `useState` + 조건부 렌더                 |
| `asp:Panel Visible="True"` — 기본 표시             | 항상 표시 (조건부 렌더 추가 금지)                       |

**금지 패턴:**

```tsx
// ❌ ASIS에서 항상 표시였는데 임의로 버튼 클릭 후 표시로 변경
const [isFormVisible, setIsFormVisible] = useState(false);
{
  isFormVisible && <form>...</form>;
}

// ✅ ASIS가 항상 표시 → 그대로
<form>...</form>;
```

---

### ASIS `.ascx` UserControl → TOBE tsx 변환 규칙

ASIS `.aspx`에서 `<%@ Register ... %>` + `<uc:XXX />` 형태의 `.ascx` UserControl을 참조하는 경우:

1. **먼저 기존 파일 확인**: `packages/ui/controls/usercontrols/` 디렉토리를 Glob으로 탐색하여 동일한 컨트롤의 TOBE tsx 파일이 이미 존재하는지 확인한다.
   - 존재하면 → 해당 파일을 그대로 사용한다 (재생성 금지).
   - 존재하지 않으면 → 아래 규칙에 따라 생성한다.

2. **파일 생성 위치**: `80.Client/acme.app.client/packages/ui/controls/usercontrols/<ComponentName>.tsx`

3. **네이밍 규칙**:
   - ASIS `.ascx` 파일명의 `_` (언더스코어)는 **사용하지 않는다**.
   - PascalCase로 변환한다. 예: `hagjeog_base_gibon.ascx` → `HagjeogBaseGibon.tsx`
   - ASIS ID 첫 글자 `C` → `T` 변환 규칙을 컨트롤명에도 적용한다.

4. **props 설계**: ASIS `.ascx` + `.ascx.cs`를 읽어 입력 파라미터와 출력 이벤트를 파악하고, 동일한 인터페이스를 `searchParams` / `onClose` 또는 일반 props로 설계한다.

5. **import 경로**: 생성된 컨트롤은 페이지에서 상대경로 또는 `@shared/ui/controls/usercontrols/<ComponentName>`으로 import한다.

---

### 페이지 기본 구조

```tsx
import {
  GridCtrl,
  ButtonCtrl,
  TextCtrl,
  SelectCtrl,
  CheckboxCtrl,
  RadioboxCtrl,
  ExcelButtonCtrl,
  GrobalButtonCtrl,
} from "@shared/ui/controls"; // ← 반드시 이 경로
import type { DxGridColumnProps, IDataGridForwardRefProps } from '@shared/lib/interface/devextreme/grid';
// ⚠️ IDataGridForwardRefProps는 DxGridColumnProps와 같은 파일에서 import (KI-031과 동일 경로).
//    '@shared/lib/types'에는 이 타입이 존재하지 않는다 — import 시 빌드 실패 (GC-004에서 지침 오기재 정정).
// 그리드: GridCtrl<T> ref 방식, keyExpr = 실제 고유키
// API: api.post<Res, Req>(url, data)
// 팝업: DynamicModal with componentName, searchParams, onClose
// 날짜: DxDateCtrl
// 조건부 렌더: useState 기반
```

**본문 구획 — `#region` 3구획 골격 (수령팀 표준, 코드베이스 75%)**

```tsx
export default function XXX000({ query }: { query?: Record<string, string> }) {
  // #region Hook 선언
  ...useState/useRef/커스텀 훅...
  // #endregion

  // #region 함수 선언
  ...조회/저장/삭제/핸들러...
  // #endregion

  // #region 그리드컬럼 선언
  ...DxGridColumnProps[]...
  // #endregion

  return ( ... );
}
```

팝업·경량 페이지처럼 구획이 무의미하게 짧으면 생략 가능하나, 일반 CRUD 페이지는 3구획을 기본으로 한다.

---

### 메인 페이지 구현 체크리스트 (인벤토리 기준)

- [ ] 인벤토리의 **모든 툴바 버튼** 구현 (특히 Etc1/Etc2 — 실제 동작까지)
- [ ] 인벤토리의 **모든 팝업** → 아래 팝업 연결 규칙에 따라 완전 구현
  - **먼저** `popup-registry.md`의 "ASIS→TOBE 매핑표"에서 TOBE componentCode 확인
  - 코드+명칭 세트 입력 → `CommPopCtrl`
  - 버튼 → 다중선택/단순액션 팝업 → `ButtonModal`
  - 위 두 컨트롤로 안 되는 경우만 → `DynamicModal (openModalWithComponent)`
  - `onClose(result)` 에서 모든 리턴 필드를 대상 state에 반영
- [ ] 인벤토리의 **모든 그리드 이벤트** 누락 없이 구현 (SPEC `### 그리드 이벤트` 섹션 1:1 대응 필수):
  - RowCommand 분기별 → `onLinkClick` / 버튼 핸들러
  - SelectedIndexChanged → 행 클릭 시 하위 그리드 조회 / 상세 폼 갱신
  - RowDataBound 조건부 스타일 → `onCellPrepared` / `cellRender`
  - 그리드 내 LinkButton/HyperLink → `type: 'hyperlink'` + `onLinkClick`
  - 그리드 내 CheckBox 토글 → `type: 'checkbox'` + `onChanged`
  - 마스터-디테일 패턴 → Grid1 행 클릭 시 Grid2 리로드 로직
- [ ] 인벤토리의 **모든 연계 드롭다운** → `useEffect` + API 호출로 구현
- [ ] 인벤토리의 **모든 탭** → `useState` + 조건부 렌더 또는 TabCtrl  
  **탭 버튼 onClick에 `setActiveTab` 또는 라우팅 구현 필수 — `viewAlert`만으로 탭 전환 대체 절대 금지** (→ KI-037)
- [ ] 인벤토리의 **서브 페이지 (\_01/\_02)** → 결정된 방식(탭/별도/상태토글)으로 구현
- [ ] 인벤토리의 **요약/통계 표시** → `useState` + 값 직접 바인딩(`<div>{값}</div>`·`<span>`). 영역 전체를 disabled TextCtrl 로 채우지 않는다 (GC-072)
- [ ] 인벤토리의 **조건부 Panel** → `useState` boolean + 조건부 렌더
- [ ] 인벤토리에 **엑셀 다운로드**가 있으면 → `excelHelper` 또는 filedownload 패턴 구현
- [ ] 인벤토리에 **이메일 발송**이 있으면 → 별도 엔드포인트 호출 버튼 구현
- [ ] 인벤토리에 **트리뷰**가 있으면 → `TreeViewLv3Ctrl` 사용 (`@shared/ui/controls` import, `UAE022.tsx` 참조)
- [ ] **Flex 레이아웃에서 GridCtrl이 있는 패널**에 `minWidth: 0` 명시 — `flex: 1`인 패널에 GridCtrl 포함 시 `style={{ flex: 1, minWidth: 0 }}` 필수 (`refs/patterns.md` §Flex 레이아웃 참조)
  - `flex: 1` 또는 `flex-grow: 1`인 패널에 GridCtrl이 있으면 반드시 `style={{ flex: 1, minWidth: 0 }}`

**페이지 작성 후 체크:** 인벤토리의 각 항목에 대응하는 코드가 존재하는지 줄 단위로 대조

---

### lazy map 등록 확인

- `packages/lib/pages/lazyMaps/` 디렉토리 확인
- 새 페이지가 `import.meta.glob` 패턴에 포함되는지 확인
- 포함되지 않으면 해당 lazyMap 파일에 등록

---

---

