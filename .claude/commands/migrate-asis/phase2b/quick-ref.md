# Phase 2b Quick-Ref — 프론트엔드 생성 핵심 규칙

> 상세 규칙: `instructions.md`(로딩 순서) + `rules.md`(인덱스) → `rules/core.md` 항상 + `rules/{forms,controls,validation,actions}.md` 조건부 로드.  
> ASIS **물리 `<table>`** 의 행·열·`rowspan`/`colspan`은 SPEC의 **HTML 발췌 + 요약 격자표**에 기록된 내용을 **그대로** 구현한다 (SPEC에 HTML 발췌·격자가 없으면 Phase 1 결함). 상세 규칙: `refs/patterns.md` §SPEC 기록·테이블 레이아웃 보존 원칙.
>
> **팝업 매핑 조회**: `popup-registry.md` view 또는 SQL 직접 조회
> → `sqlite3 "{DB_PATH}" "SELECT tobe_component, tobe_app_code, control_type FROM popup_asis_mapping WHERE asis_file=?"`
> 자세한 패턴: `refs/db-access.md`

## Interface 규칙
- 접두사 `I` + {TOBE_ID}{SUFFIX}{ClsName} (원형 유지, camelCase 변환 금지)
- 모든 필드: optional (`?`), camelCase 영문
- DTO와 동일한 suffix 규칙 적용 (`SearchDto`, `Grid01Dto` 등)
- **필드 영문명은 SP 실컬럼(camelCase 변환) 우선** — column_map은 SP에 없는 신규 명명에만 사용 (GC-007). `dataField`도 동일

## 드롭다운 컴포넌트 변환 (ExDropDownList)

| ASIS | TOBE | 비고 |
|------|------|------|
| `CodeType=_None` (Y/N/% 정적) | `SelectCtrl` | `data={[{code, codeNm}]}` — `DropdownCtrl` 금지(KI-060, GC-066 scan DROPDOWNCTRL-FORBIDDEN) |
| `CodeType=코드` (DB 코드테이블) | `DDLCommCdCtrl` | `aCd1`, `aTableNm` 등 SPEC 코드 참조 |
| 검색형 대량 목록 | `SelectCtrl` | 타이핑 필터 지원 |

- 조회조건 전체 placeholder: `{ code: '%', codeNm: getMsg('541') }`
- 입력폼 미선택 placeholder: `{ code: '', codeNm: getMsg('478') }`

## TSX 핵심 규칙

| 항목 | 규칙 |
|------|------|
| 그리드 | `GridCtrl` 사용 (`DataGrid` 직접 사용 금지) |
| 조회 조건 | `<div className="search-box">` |
| 검색조건 (search-box) | `<div className="form-table">` — 구조 무관 항상 |
| 데이터 영역 — ①rowspan≥2 ②컬럼≥6(쌍≥3) ③colspan fill ④2계층th 중 하나라도 | `<table className="table table-bordered">` + `<colgroup>` + `<th scope="row">` |
| 데이터 영역 — 위 조건 없음 | `<div className="form-table">` + `item-tit` / `item-cont` |
| PageHeader | 일반 페이지 필수 (`import { PageHeader }` + 렌더링), 팝업 제외 |
| 메시지 | `getMsg()` 사용 — `refs/getmsg-map.json` 조회 후 msg_id 확인 (map에 없는 텍스트는 한글 하드코딩 허용). **모듈 레벨 `const MSG_XXX = '...'` 상수 추출 금지** — 호출처 인라인 사용 필수 (`rules/core.md` §MSG_ 모듈 상수 추출 금지) |
| 날짜 | `DxDateCtrl` (TextCtrl로 날짜 입력 금지) |
| 오늘 날짜 초기값 | `util.getNowDate()` — `import { util } from '@shared/lib'` (dayjs 직접 import·로컬 헬퍼 함수 작성 금지) |
| lint 억제 | `eslint-disable`, `@ts-ignore`, `@ts-nocheck` 절대 금지 |
| 컨트롤 id/htmlFor | **`{TOBE_ID}(_NN)?_{약어}{PascalName}`** — 약어 `lbl btn file sbtn txt chk rbt img ddl dt pop` (예: `UAB013_02_txtSabeon`, `TJD007_dtPyeonggaYy`, `TJD007_popSabeon`, `TXX001_ddlHaggi`). `id`·`htmlFor` 속성 + `getElementById` 참조에만 적용, 상태 필드명 불변. 구 관례 `{TOBE_ID}_Name` 금지 (`rules/core.md` 규칙 F, GC-032) |

## 학년도-학기·학년도(yyyy) 단독 입력 컨트롤 (자주 위반)
```tsx
{/* 학년도-학기 패턴 */}
<DxDateCtrl displayFormat="yyyy" outputFormat="yyyy" ... />
<span>-</span>
<DDLCommCdCtrl type="text" selectType="p" P1="10" P3="E82" P6="{Y/N/%}" placeholder="학기선택"
  selectedCode={searchParams.haggi || ''}
  onSelect={(item) => setSearchParams((p) => ({ ...p, haggi: item?.code ?? '' }))}
  style={{ width: 140 }} required />
{/* 학기 = E82 공통코드 DDLCommCdCtrl, 값=app_cd1(1/2/3/4); P6 Y=정규·N=계절·%=전체 (TextCtrl/SelectCtrl 금지, 2026-06) */}
{/* 라벨: "학년도-학기" 단일 라벨 — "년도"/"학기" 분리 금지 */}
{/* 초기값: SCFFCommonHelper.getYyHaggi(sosogCd, eobmuGb) */}
```

`displayFormat="yyyy"` (학년도 단독) 또는 `"yyyy.MM"` (년월 단독)일 때 **`calendarOptions`로 zoomLevel 강제 필수** — 누락하면 캘린더가 풀(월/일) 모드로 열려 학년도 선택 불가하고, input 직접 입력은 onChange 미트리거로 React state 갱신 안 됨 (KI-042).

| 단독 입력 단위 | zoomLevel |
|---|---|
| `yyyy` (학년도) | `'decade'` |
| `yyyyMM` (년월) | `'year'` |

```tsx
<DxDateCtrl
  displayFormat="yyyy" outputFormat="yyyy" required
  dateBoxProps={{ placeholder: '년도', width: 100 }}
  calendarOptions={{ zoomLevel: 'decade', minZoomLevel: 'decade', maxZoomLevel: 'decade' }}
/>
```

## 팝업 패턴
- `DynamicModal` / `DynamicGridModal` / `CommPopCtrl` / `ButtonModal`
- **조회 팝업 버튼은 코드 입력칸에 붙인다 (GC-074, scan `POPUP-TEXT-BUTTON`)** — `CommPopCtrl`(코드+버튼, `system/testpages/TEST11.tsx` 예제) 또는 같은 `input-group` 안 `TextCtrl` + 아이콘 `ButtonCtrl`. 입력칸과 떨어진 별도 "검색" 버튼(`col-auto` 등) 금지
- `componentName`: popup-registry.md 매핑 확인
- `onClose`: 모든 반환 필드를 state에 반영 (일부 생략 금지)
- **팝업 TSX props: `searchParams` 필수** — `query` 절대 사용 금지 (KI-009)
  ```tsx
  // ✅ 올바른 패턴
  const MyPopup = ({ searchParams }: { searchParams: Record<string, string> }) => {
    const val = searchParams?.year ?? '';
  // ❌ 잘못된 패턴 — query는 DynamicModal에서 전달되지 않음
  // const MyPopup = ({ query }: ...) => { ... }
  ```

## 페이지 간 이동 params 키 (KI-079)
- `replaceWith` `params`·`query` prop 키는 **camelCase** — ASIS QueryString snake_case 그대로 금지 (`seolmun_seq` ❌ → `seolmunSeq` ✅)
- 예외: 메뉴 등록 파라미터(taa005m) 기존 등록 키(`term_gb`, `jageob_gb` 등)는 등록된 그대로 (actions.md 참조)

### 자식 모달 호출 — stub 금지 (KI-044, Zero-Gap 위반)
ASIS `window.open` / `OpenLayerPopup` / `Popup_*` → 반드시 **실제 호출로 변환**. `viewAlert('별도 마이그레이션 후 연결됩니다')` stub 절대 금지.

```tsx
// ✅ 실제 호출 — popup-registry.md에서 매핑 컴포넌트 확인 후 사용
const { openModalWithComponent, ModalContainer } = DynamicModal();

const handleOpenChild = async () => {   // 버튼 onClick 전용 — useCallback 불필요 (core.md 규칙 E)
  await openModalWithComponent(
    '제목',
    'VJD034_02',          // popup-registry 또는 동일 모듈 내 자동 탐지
    'ECFF/CORP/D/',
    { gwanliNo },
    (result) => { /* 닫힘 콜백 */ },
    900, 600,
  );
};

// JSX 끝부분 — 변수 형태 {ModalContainer} 금지, 반드시 <ModalContainer /> JSX 형태 (KI-045)
return (<div>{/* ... */}<ModalContainer /></div>);
```

매핑 우선순위:
1. `refs/popup-registry.md`에서 ASIS 팝업명 → TOBE 컴포넌트 조회
2. 없으면 동일 모듈 내 `pages/{SubModule}/` Glob으로 동일 ASIS_BASE_ID의 TOBE 컴포넌트 자동 탐지
3. 어떤 매핑도 없으면 stub 대신 **빈 컴포넌트 신규 생성 후 호출**

## 📎 파일 업로드 (FileUploadCtrl 표준 — KI-072)

> SPEC에 파일 첨부가 있으면 `refs/file-upload-pattern.md` 따라 **FileUploadCtrl**(`fileUid`·`uploadFiles()→GUID`·`uploadTrigger="external"`) 사용. 저장 시 GUID를 `filesId`로 백엔드에 전달. **자체 `<a href=".../Download?...">` 다운로드 링크 금지** — FileUploadCtrl이 `fileUid`로 다운로드/미리보기를 자체 제공한다(자체 링크 만들면 404). 레퍼런스: `pages/D/SID006_02.tsx`.
>
> **🚨 예외 — ASIS `<uc1:AAA26U ...>` 사용 화면 (KI-074)**: ASIS `.aspx`에 `Register Src="~/COFF/CCONTROL/COFF/AAA26U.ascx"` + `<uc1:AAA26U>` 태그가 있으면 **`FileUploadCtrl`이 아니라 `AAA26UFileCtrl`**을 사용한다 (`gubun`/`gwanliNo`/`seq` 키 기반 공통파일관리 모델 — `initData={createFileInitData(gubun, gwanliNo, fileRem, filePath)}`). 레퍼런스: `packages/ui/controls/systemctrls/AAA26UFileCtrl.tsx`, 사용 예 `pages/D/VJD021_01.tsx`. 상세: `refs/file-upload-pattern.md §8`.

## ⚡ SPEC 특성 → 조건부 rules 로드 트리거 (토큰 절약)

| SPEC에 다음이 있으면 | 반드시 추가 로드 |
|---|---|
| 저장/삭제/그리드 저장 버튼 존재 | `rules/validation.md` |
| 입력폼(rowspan 유무 무관) / 학년도-학기 / 복합 입력 | `rules/forms.md` |
| GridCtrl 정렬·Checkbox·DDLCommCdCtrl·로그인 사용자·TextCtrl type·DxDateCtrl·`visible=false`/미노출 컨트롤 | `rules/controls.md` |
| 툴바 버튼·그리드 추가/삭제·keepPaging·상태훅·아이콘·출력 | `rules/actions.md` |

> **안전망**: 애매하면 로드한다. `rules/core.md`는 항상 로드.

## 재사용 판정 기준 — **ALL 충족 시만** 기존 파일 재사용
1. 동일한 SP를 모두 사용
2. DTO 필드 80% 이상 일치 (컬럼명 기준)
3. SubPage 구조가 동일 (MAIN-only vs MAIN+_NN)
→ 하나라도 미충족이면 **신규 생성**

## 버튼 위치 및 순서 규칙

| 버튼 | 위치 | 순서 |
|------|------|------|
| SEARCH (조회만) | `search-box` 내 `btn-gr`, `type="submit"` | SEARCH |
| ETC + SEARCH | `search-box` 내 `btn-gr` | **ETC → SEARCH** (조회가 맨 우측) |
| 입력폼의 INSERT(추가·신규)/SAVE(저장) — 좌그리드+우폼, 그리드 아래 단독폼, 모달 포함 | **입력폼 바로 아래 `btn-gr text-end`** (GC-083) | INSERT → SAVE |
| 그리드 자체 추가/삭제 | `GridCtrl renderBeforeButtons` | INSERT → DELETE |
| DELETE만 있는 경우 | `GridCtrl renderBeforeButtons` | DELETE |
| ETC + DELETE | `GridCtrl renderBeforeButtons` | **ETC → DELETE** |

> **그리드 행 작업 버튼 (GC-076)** — 선택행 삭제, 행 추가·삭제·저장은 ASIS 위치와 무관하게 그리드 상단 우측(툴바). 그리드 아래·폼 하단에 두지 않는다. 입력폼 값을 다루는 추가·저장은 GC-083 을 따른다.
> **gridTitle 필수 (GC-081)** — 모든 `GridCtrl` 에 `gridTitle` 을 준다. 상세는 `rules/core.md`.
> **조회조건 배치 (GC-082)** — `search-box` 안 항목은 모두 `col-md-6 col-xxl-3`. 상세는 `rules/forms.md`.
> **입력폼 위 제목 (GC-075)** — 페이지·탭의 입력폼 위에 `sec-header > header-gr > h3.tit-h3` (모달 제외).
> **조회 전용 영역 (GC-072)** — 입력이 하나도 없는 표시 영역은 `<div>{값}</div>` 직접 바인딩(disabled TextCtrl 금지).
> **안내문 (GC-073)** — 한 줄 `info-text`, 두 줄 이상 `message-box01`. 상세·예제는 `rules/forms.md`.

> **ASIS ExToolBar 원칙**: Etc 계열은 항상 Search·Delete 등 표준 버튼보다 **앞(좌측)** 에 위치.
> 실사용 근거: VJH001, VJA001, VJA002, VJA003, VJD003 모두 INSERT → SAVE 순서 일치
> 빈 선택 경고 코드:
> - DELETE 버튼 → `getMsg('10')` ("삭제 할 자료가 없습니다.")
> - ETC 버튼 → `getMsg('31')` ("선택된 데이터가 없습니다.")
> ※ 코드 혼용 금지 — 존재하지 않는 코드 사용 시 경고창에 숫자만 표시되는 버그 발생

## API 경로 규칙 (405 오류 방지)

```tsx
// ✅ 올바른 전체 경로 (SYSTEM/SUBSYSTEM/SUBMODULE/TOBE_ID/엔드포인트)
api.post('/ECFF/CORP/C/VJC003/SearchList', ...)
api.post('/ECFF/CORP/C/VJC003/Save', ...)
api.post('/ECFF/CORP/C/VJC003/Delete', ...)

// ❌ 금지 — 짧은 경로 → 405 Method Not Allowed
api.post('/VJC003/SearchList', ...)
```

- SPEC `## 글로벌 설정`의 **모듈**(예: `ECFF/CORP`) + **SubModule**(예: `C`) + `TOBE_ID` + 엔드포인트명
- `VITE_API_BASE_URL`이 `/napp/api`이므로 **짧은 경로**는 `/napp/api/VJC003/…`로 오매핑됨 (405의 원인은 짧은 경로다 — 선행 `/` 유무는 `joinUrl()`이 정규화하므로 기능상 무관하나 `/` 붙임을 표준으로 함)

**호출 관용구 (수령팀 표준, 코드베이스 88%)** — 제네릭 2개 + 3번째 인자 상시 첨부:

```tsx
const res = await api.post<ApiResponse<IXxxGrid01Dto[]>, IXxxSearchDto>(
  '/SCFF/STUD/A/SRA002/SearchGrid01',
  { mojibYy: searchParams.mojibYy ?? '', nm: searchParams.nm ?? '' },
  { withCredentials: true, headers: { 'Content-Type': 'application/json' } },
);
return res.data.result; // 성공 판정: res.data.code === 200
```

> 3번째 인자는 axios 전역 설정과 중복이지만 수령팀 관용구이므로 그대로 따른다.

## 완료 체크
- [ ] Interface suffix: 화이트리스트(`Search0N`/`Grid0N`/`Form0N`/`Save0N`/`ExcelGrid0N`/`Batch0N`) 외 없음 (core.md 규칙 D)
- [ ] 파일 상단 AS-IS 헤더 주석 존재 (instructions.md 템플릿)
- [ ] 모든 툴바 버튼 핸들러 실제 구현 (stub 금지)
- [ ] **자식 모달 호출 stub 금지** (KI-044) — `viewAlert('xxx 별도 마이그레이션 후 연결됩니다')` 패턴 발견 시 → `openModalWithComponent` 실제 호출로 교체
- [ ] **`<ModalContainer />` JSX 형태 렌더** (KI-045) — `{ModalContainer}` 변수 형태 금지
- [ ] **DDL 검색 default `'%'`/합성코드 `'000000'` 정규화** (KI-017) — 검색 axios 호출 직전 빈 문자열로 변환 (또는 Repository에서 NormalizeSearch)
- [ ] 팝업 onClose 완전 구현 (반환 필드 전부)
- [ ] api.post 경로 전체 경로 사용 (`/SYSTEM/SUBSYSTEM/SUBMODULE/TOBE_ID/엔드포인트`)
- [ ] 마이그레이션 로그 업데이트 **하지 않음** (Phase 3 전담)
- [ ] TODO/미구현/placeholder 없음
