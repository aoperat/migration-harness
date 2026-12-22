# 00 — 프론트엔드 파일 생성 (TypeScript Interface · TSX 페이지)

## 역할
SPEC 파일에서 담당 서브페이지 정보를 읽고, 프론트엔드 TOBE 파일 2개를 완성된 상태로 생성한다.
ASIS 파일을 직접 읽지 않는다. SPEC이 유일한 소스다.
**백엔드 파일(DTO, Repository, Service, Controller)은 이 에이전트가 생성하지 않는다.**
TODO, 미구현, placeholder는 실패 조건이다.

---

## 입력 인자
```
TOBE_ID: (예: TCF099)
SUBPAGE:  MAIN | _01 | _02 | ... (담당 서브페이지)
```

---

## 0단계 — SPEC + 규칙 읽기 (조건부 로딩으로 토큰 절약)

### (0-1) SPEC 먼저 읽기 — 어떤 규칙이 필요한지 결정의 전제
`{SPECS_ROOT}/{TOBE_ID}_SPEC.md`
- `## 글로벌 설정` 섹션 → 경로, 모듈, SubModule 폴더 파악
- `## 참조 스타일` 섹션 → 코드 스타일 파악
- `## [SUBPAGE: {SUBPAGE}]` 섹션 → 담당 서브페이지 상세 파악
- `### DTO 클래스 설계` 섹션 → **TypeScript 인터페이스 매핑 기준** (핵심)

### (0-2) quick-ref 로드 — 이걸로 충분하면 rules/*.md 건드리지 않는다
- `{COMMANDS_ROOT}\phase2b\quick-ref.md`

### (0-3) 규칙 파일 — 인덱스 먼저, 필요한 서브만
분할된 rules 구조:
- **`{COMMANDS_ROOT}\phase2b\rules.md`** — 인덱스 (SPEC 특성 → 서브 파일 매핑표)
- **`{COMMANDS_ROOT}\phase2b\rules\core.md`** — 항상 로드 (TOP 규칙·파일 경로·Interface·PageHeader·가시성·lint·공통 컨트롤·페이지 구조·lazy map)
- **`{COMMANDS_ROOT}\refs\getmsg-map.json`** — 항상 로드 (getMsg 코드 조회용: 목록에 없는 메시지는 이 JSON의 messages에서 한국어 텍스트 검색 → msg_id 확인)

**조건부 로드** (SPEC 특성 기준):

| SPEC에 있으면 | 추가 로드 |
|---|---|
| 조회 조건(search-box) / 입력폼 / 학년도-학기 / 복합 입력 컨트롤 | `rules/forms.md` |
| GridCtrl 정렬 / Checkbox·Radiobox / DDLCommCdCtrl / 로그인 사용자 / TextCtrl type / DxDateCtrl / getMsg 복잡 적용 | `rules/controls.md` |
| 조회·저장·그리드 저장 Validation | `rules/validation.md` |
| 툴바 버튼(INSERT/SAVE/DELETE/SEARCH/ETC/PRINT) / 그리드 추가·삭제·편집취소 / keepPaging / 상태관리 훅 / 아이콘·출력 버튼 | `rules/actions.md` |

**원칙**:
- 애매할 땐 로드한다. 반대로 SPEC에 전혀 해당 요소가 없으면 읽지 않는다.
- 단순 조회 페이지 → `core.md` + `controls.md`(getMsg) + `actions.md`(SEARCH 버튼) 만으로 충분한 경우가 대부분.
- 팝업 컴포넌트는 SPEC에 팝업이 있을 때만 `refs/popup-registry.md` 로드.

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

## 2단계 — 생성할 프론트엔드 파일 경로 결정

SPEC의 `### 기본 정보`에서 경로를 읽는다.

| 파일 | 경로 |
|---|---|
| Interface | `{인터페이스 루트}/{SubModule}/{TOBE_ID}{SUBPAGE_SUFFIX}.ts` |
| 일반/서브페이지 | `{TOBE 프론트 루트}/pages/{SubModule}/{TOBE_ID}{SUBPAGE_SUFFIX}.tsx` |
| 독립 팝업 컴포넌트 | `{TOBE 프론트 루트}/pages/{SubsystemName}Page/{TOBE_ID}.tsx` (TOBE_ID에 POP 포함) |

SUBPAGE_SUFFIX: MAIN이면 빈 문자열, _01이면 `_01`, _02이면 `_02`.

---

## 3단계 — 프론트엔드 파일 생성

### (a) TypeScript 인터페이스

04-frontend.md의 인터페이스 규칙을 따른다.

- C# 내부 클래스 하나당 export interface 하나
- 접두사 `I` + {TOBE_ID}{SUBPAGE_SUFFIX}{ClsName} (원형 유지, camelCase 변환 금지)
- 모든 필드: optional (`?`), camelCase 영문

### (b) 페이지 TSX

04-frontend.md의 페이지 규칙을 따른다.

**팝업 여부 판단 — 경로와 props 결정:**
- **독립 팝업 컴포넌트** (TOBE_ID에 `POP`/`Pop` 포함, `openModal()`로 호출): `pages/{SubsystemName}Page/{TOBE_ID}.tsx`, `searchParams`/`onClose` props 사용
- **서브페이지** (TOBE_ID에 `_NN` 접미사): `pages/{SubModule}/{TOBE_ID}.tsx` (메인과 동일 폴더), `searchParams`/`onClose` props 사용
- **`pop/` 폴더는 앱 모듈에서 사용하지 않는다**

**파일 헤더 주석 (필수, GC-011 — 수령팀 표준 642파일):** 모든 페이지 `.tsx` 최상단에 출처 표기를 넣는다.

```tsx
/*
 * {TOBE_ID}
 * {화면명}
 * AS-IS : {ASIS_ID}.aspx, {ASIS_ID}.aspx.cs
 */
```

팝업 컴포넌트는 여기에 인터페이스 계약을 추가한다: `[Query 값]` 수신 파라미터 목록, `[Return 값]` 반환 필드 목록, `componentCode`/`appCode`, 업무 주의사항 (VEPOPGonggoNoSearch 참조). 설계 근거·판단 이유 같은 상세 서술은 코드 주석이 아니라 SPEC/MIGRATE_LOG에 남긴다.

**필수 준수:**
- GridCtrl 사용 (DevExtreme DataGrid 직접 사용 금지)
- 검색 조건 영역: `className="search-box"`
- 데이터 입력 영역: `className="search-box"` 미적용
- api.post 사용 (`@shared/lib/helper/apiHelper`)
- **`replaceWith` params·`query` prop 키는 camelCase** — ASIS QueryString snake_case 그대로 금지, 메뉴 등록 파라미터(taa005m 기존 등록분)만 예외 (KI-079, actions.md 참조)
- **api.post 경로는 반드시 전체 경로 사용**: `/{SYSTEM}/{SUBSYSTEM}/{SUBMODULE}/{TOBE_ID}/{EndpointName}`
  - SPEC `## 글로벌 설정`의 모듈(예: `ECFF/CORP`) + SubModule(예: `C`) + TOBE_ID + 엔드포인트명으로 조합
  - 예: `api.post('/ECFF/CORP/C/VJC003/SearchList', ...)` ✅
  - **짧은 경로(`/VJC003/SearchList`) 절대 금지** → `405 Method Not Allowed` 오류 발생
- SPEC의 모든 툴바 버튼 → 실제 핸들러 구현 (stub 금지)
- SPEC의 모든 팝업 → DynamicModal / DynamicGridModal + onClose 완전 구현
- SPEC의 모든 연계 드롭다운 → useEffect + API 호출
- 한글 dataField 금지

**⚠️ 자주 위반되는 규칙 — 생성 전 반드시 확인:**

1. **학년도-학기 컨트롤**: SPEC "검색 조건 컨트롤"에 `yy`/`haggi`가 있는 경우
   - 학년도 → `DxDateCtrl` + `displayFormat="yyyy"` + `outputFormat="yyyy"` (**`TextCtrl` 절대 금지**)
   - 학기 → `DDLCommCdCtrl selectType="p" P1="10" P3="E82" P6="{Y/N/%}"` (값=app_cd1; **`TextCtrl`/`SelectCtrl` 사용 금지**, 2026-06 학교 요청 표준)
   - 초기값 → `SCFFCommonHelper.getYyHaggi(sosogCd, eobmuGb)`로 설정 (SPEC의 eobmuGb 코드 사용)
   - 라벨 → `학년도-학기` 단일 라벨 (`년도` / `학기` 분리 금지, `년도` 표기 금지)
   - `yy`만 있고 `haggi` 없으면 → `DxDateCtrl`, 라벨 `학년도`

2. **하드코딩 한국어 문자열 금지**: `viewAlert`, `confirm`, 버튼 `text` 모두 `getMsg()` 사용
   - `viewAlert('저장되었습니다.')` → `viewAlert(getMsg('69'), 'success')`
   - `text="조회"` → `text={getMsg('1')}`

3. **DTO suffix**: TypeScript 인터페이스도 `SearchDto`, `Grid01Dto` 외 suffix 생성 금지
   - **`Grid01Dto` 하나가 조회+저장+삭제를 모두 겸한다.** ASIS에 `HagbigamCodeDto`/`SaveDto`/`DeleteDto` 등 다른 suffix가 있으면 **해당 필드를 `Grid01Dto`에 통합**하고 별도 인터페이스를 만들지 않는다.

---

## 4단계 — 마이그레이션 로그 업데이트 금지

⚠️ **이 에이전트는 마이그레이션 로그를 업데이트하지 않는다.**
Phase 2a(백엔드 에이전트)와 동시 실행되므로 파일 충돌 방지를 위해
로그 업데이트는 Phase 3 갭스캔 에이전트가 전담한다.

---

## 완료 조건 체크리스트 (프론트엔드 2개 파일)

- [ ] Interface 파일 존재 & 모든 C# 클래스에 대응하는 TS 인터페이스 존재
- [ ] TSX 파일 존재 & 모든 툴바 버튼/팝업/그리드 액션 구현
- [ ] 한글 TS 필드명/dataField 없음
- [ ] TODO, 미구현, placeholder 없음
