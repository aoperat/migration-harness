# pltest — Playwright 페이지 테스트

입력한 페이지 ID(ASIS 또는 TOBE)를 자동 판별하고, 해당 시스템에서 Playwright로 페이지를 테스트한 뒤 결과 파일을 생성한다.

## 입력
`$ARGUMENTS` — 테스트할 페이지 ID와 선택적 시스템 지정

형식:
- `{ID}` — tracker에서 자동 판별
- `{ID} tobe` — tracker 미등록 시 TOBE 강제 지정
- `{ID} asis` — tracker 미등록 시 ASIS 강제 지정

예: `VJD039`, `EDF11U`, `SLD004_01 tobe`

---

## STEP 0: ID 판별

`specs/progress-tracker.md` 파일을 Read 도구로 읽어 TOBE_ID / ASIS_ID 매핑을 파악한다.

입력을 파싱한다:
- 첫 번째 토큰 = `INPUT_ID`
- 두 번째 토큰(있으면) = `FORCE_SYSTEM` (`tobe` 또는 `asis`, 없으면 빈 값)

### 서브페이지 처리 규칙 (필수)

`INPUT_ID`가 `_{숫자}` 접미사를 포함하는 경우(예: `VJD039_06`, `SLD004_01`):

- `BASE_ID` = 접미사 제거 (예: `VJD039_06` → `VJD039`)
- `SUB_ID` = `INPUT_ID` 그대로 유지 (예: `VJD039_06`)
- Tracker 검색은 `BASE_ID`로 수행한다
- 메뉴 검색도 `BASE_ID`로 수행하여 부모 페이지에 먼저 접근한다
- **STEP 0.5**에서 서브페이지 실행 조건을 코드에서 파악한다

접미사가 없으면 `BASE_ID = SUB_ID = INPUT_ID`.

### Tracker 파싱 규칙
1. `TOBE_ID`와 `ASIS_ID` 컬럼명이 있는 헤더 행 찾기
2. `|---|` 구분자 이후 첫 `---` 수평선 이전 행만 파싱 대상
3. 각 행에서 첫 두 컬럼(`| (\S+)\s*\|`) 추출 → 공백 trim 후 비교
4. **서브페이지인 경우** `BASE_ID`로, 그렇지 않으면 `INPUT_ID`로 비교

### 판별 결과
- `BASE_ID`가 **TOBE_ID** 컬럼에 있으면 → `SYSTEM=TOBE`, `TOBE_ID=BASE_ID`, `ASIS_ID=매핑값`
- `BASE_ID`가 **ASIS_ID** 컬럼에 있으면 → `SYSTEM=ASIS`, `ASIS_ID=BASE_ID`, `TOBE_ID=매핑값`
- 어느 컬럼에도 없고 **`FORCE_SYSTEM`이 지정된 경우**:
  - `FORCE_SYSTEM=tobe` → `SYSTEM=TOBE`, `TOBE_ID=BASE_ID`, `ASIS_ID=알수없음`
  - `FORCE_SYSTEM=asis` → `SYSTEM=ASIS`, `ASIS_ID=BASE_ID`, `TOBE_ID=알수없음`
  - 계속 진행한다.
- 어느 컬럼에도 없고 `FORCE_SYSTEM`도 없으면 → **"tracker에 등록되지 않은 ID입니다. 시스템을 지정하려면 `{입력값} tobe` 또는 `{입력값} asis` 로 실행하세요."** 출력 후 즉시 중단

판별 결과를 출력한다:
```
판별 결과: SYSTEM={TOBE|ASIS}, TOBE_ID={값}, ASIS_ID={값}, SUB_ID={값 또는 없음}
```

---

## STEP 0.5: 서브페이지 실행 조건 파악 (SUB_ID가 있는 경우에만)

`SUB_ID`가 존재하는 경우, 소스코드를 읽어 해당 서브페이지의 **실행 조건과 접근 경로**를 파악한다.

1. `{TOBE_ROOT}/80.Client/acme.app.client/apps/ECFF/CORP/src/pages/**/{SUB_ID}.tsx` 파일을 Read로 읽는다
2. 파일 상단 주석(`호출:`, `searchParams:`)에서 호출 경로를 확인한다
3. 호출 경로가 명시된 부모 컴포넌트(`VJD039_01`, `VJD039_02` 등)도 Read로 읽어 버튼/탭 조건을 파악한다
4. 파악된 실행 조건을 출력한다:
   ```
   SUB_ID 실행 조건:
   - 접근 경로: {부모 → 탭/버튼 → SUB_ID}
   - 필요 조건: {권한 조건, 상태 조건 등}
   - 테스트 시나리오: {단계별 접근 방법}
   ```
5. 이 조건에 따라 STEP 2~4의 시나리오를 조정한다 (메뉴 접근 → 조회 → 팝업 열기 → 서브 팝업 열기 순서로)

---

## STEP 1: 시스템 접속 + 로그인

SYSTEM 값에 따라 분기한다.

### ASIS 경로

```js
// 1. 로그인 페이지 접속
navigate: http://<APP_HOST>:8081/gapp/alchk.aspx

// 2. 로그인 (검증된 패턴)
document.getElementById('txtID').value = 'yaint';
document.getElementById('txtPW').value = '1';
document.getElementById('ibtnLogin').click();

// 3. Home.aspx 이동 확인
// URL에 Home.aspx가 포함되지 않으면 → "ASIS 로그인 실패" 출력 후 즉시 중단
```

### TOBE 경로

1. `http://localhost:5370/napp/` 접속
2. `textbox "userId"` → `yaint`, `textbox "Password"` → `1` + Enter
3. 홈 대시보드 이동 확인 — 로그인 화면 유지 시 "TOBE 로그인 실패" 출력 후 즉시 중단
4. `menuitem "원스탑"` 클릭

---

## STEP 2: 메뉴 검색 + 페이지 접근

### ASIS 메뉴 검색

```js
// DOM 이벤트 방식 필수 (React 방식 불가)
const input = Array.from(document.querySelectorAll('input'))
    .find(e => e.placeholder === '메뉴검색' && e.offsetParent);
input.value = '{ASIS_ID}';
input.dispatchEvent(new Event('input', {bubbles:true}));
input.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', keyCode:13, bubbles:true}));
input.dispatchEvent(new KeyboardEvent('keyup', {key:'Enter', keyCode:13, bubbles:true}));
```

1.5초 대기 후 드롭다운 TR 클릭:
```js
// 동일 ASIS_ID가 여러 경로에 등록될 수 있음 → 첫 번째 TR 선택
// 선택 시 "첫 번째 TR을 선택했습니다: {경로명}" 출력
const tr = Array.from(document.querySelectorAll('tr'))
    .find(e => e.offsetParent && e.textContent.includes('{ASIS_ID}'));
// tr이 없으면 "메뉴 검색 결과 없음" 출력 후 중단
tr.click();
```

2초 대기.

### TOBE 메뉴 검색

```python
page.get_by_role("searchbox", name="Search").fill("{TOBE_ID}")
page.get_by_role("button", name="메뉴검색").click()
page.get_by_role("listitem").filter(has_text="{TOBE_ID}").click()
```

2초 대기.

---

## STEP 3: 페이지 구조 분석 (시나리오 발견)

`browser_snapshot`으로 접근성 트리를 수집하고, 아래 **고정 taxonomy 6종** 중 이 페이지에 해당하는 타입을 발견한다.

snapshot 분석은 "어떤 타입이 존재하는가"를 찾는 역할만 담당한다. 판정 기준은 타입별로 고정되어 있다.

### 발견 기준

| 시나리오 타입 | 발견 조건 |
|-------------|---------|
| 페이지 로드 | 항상 포함 (모든 페이지 공통) |
| 조회 버튼 클릭 | `button` role 중 "조회"/"검색"/"Search" 텍스트 발견 |
| 엑셀 버튼 클릭 | `button` role 중 "엑셀"/"Excel" 텍스트 발견 |
| 탭 전환 | `tab` 또는 `tablist` role 발견 |
| 팝업 열기 | `button` role 중 "찾기"/"조회팝업"/"팝업" 텍스트 발견, 또는 그리드 내 `link` role 요소 발견 (hyperlink 컬럼 → onLinkClick 팝업 패턴) |
| 그리드 확인 | `grid`/`table` role 또는 DevExtreme `dxDataGrid` 패턴 발견 |

추가 기록 (실행하지 않음):
- **저장/삭제 버튼**: `button` role 중 "저장"/"삭제"/"Save"/"Delete" 텍스트 → **"발견됨 — 실행 금지"로 기록만**

발견된 시나리오 목록을 출력한다:
```
발견된 시나리오: [페이지 로드, 조회 버튼 클릭, 엑셀 버튼 클릭, ...]
실행 제외 (저장/삭제): [저장 버튼, ...]
```

---

## STEP 4: 시나리오별 테스트 실행

발견된 시나리오를 순서대로 실행한다. 실패해도 다음 시나리오로 계속 진행한다.

### PASS/FAIL 판정 기준 (고정)

| # | 시나리오 타입 | PASS 조건 | FAIL 조건 |
|---|-------------|-----------|-----------|
| 1 | **페이지 로드** | console error 없음 + 주요 컨트롤(버튼/입력) visible | console error 발생 또는 주요 컨트롤 미표시 |
| 2 | **조회 버튼 클릭** | 클릭 후 5초 내 새 console error 없음 + 4xx/5xx 응답 없음 + snapshot 데이터 행 1개 이상 변화 | 새 console error 또는 4xx/5xx 응답 또는 데이터 행 변화 없음 |
| 3 | **엑셀 버튼 클릭** | dialog(confirm) 발생 또는 다운로드 시작; 취소 후 PASS | dialog/다운로드 미발생 |
| 4 | **탭 전환** | 클릭 후 snapshot 변화 확인 | snapshot 변화 없음 |
| 5 | **팝업 열기** | 새 창/dialog/modal role 요소 출현 | 팝업 요소 미출현 |
| 6 | **그리드 확인** | `row` role 요소 1개 이상 존재 | `row` role 요소 없음 |

### 각 시나리오 실행 절차

1. **동작 수행**: 해당 버튼/탭/요소 클릭 (또는 로드 확인)
2. **2초 대기**
3. **증거 수집**:
   - `browser_console_messages(level="error")` — console error 확인
   - `browser_network_requests` — 4xx/5xx 응답 확인
   - `browser_snapshot` — DOM 변화 확인
4. **스크린샷 캡처**:
   - ASIS: `playwright-results/ASIS/{ASIS_ID}-{시나리오타입}.png`
   - TOBE: `playwright-results/TOBE/{TOBE_ID}-{시나리오타입}.png`
5. **PASS/FAIL 판정**: 위 고정 기준 적용
6. **엑셀 버튼 클릭 시**: `browser_handle_dialog` 로 confirm 취소 처리

### 에러 처리
- 페이지 로드 5초 초과 → 해당 시나리오 FAIL, 비고에 "타임아웃" 기록 후 다음 진행
- 시나리오 실행 중 예외 → 해당 시나리오 FAIL, 비고에 예외 내용 기록 후 다음 진행

---

## STEP 5: 결과 파일 생성

결과 파일은 **항상 TOBE_ID를 canonical key로** 사용한다. 입력 ID가 ASIS든 TOBE든 동일 페이지는 같은 파일로 수렴한다.

저장 경로: `playwright-results/{TOBE_ID}_pltest.md`

```markdown
ASIS_ID: {ASIS_ID} | TOBE_ID: {TOBE_ID} | 테스트 시스템: {ASIS/TOBE}

# {TOBE_ID} pltest 결과

## 페이지 정보
- TOBE ID: {TOBE_ID}
- ASIS ID: {ASIS_ID}
- 테스트 시스템: {ASIS / TOBE}
- 테스트 일시: {timestamp}

## 페이지 구조
- 버튼: [발견된 버튼 목록]
- 탭: [발견된 탭 목록 또는 "없음"]
- 팝업: [발견된 팝업 버튼 목록 또는 "없음"]
- 그리드: [발견된 그리드 목록 또는 "없음"]
- 저장/삭제 (미실행): [발견된 목록 또는 "없음"]

## 테스트 결과

| # | 시나리오 타입 | 대상 | 결과 | 판정 근거 | 비고 |
|---|-------------|------|------|----------|------|
| 1 | 페이지 로드 | - | PASS/FAIL | console error 없음, 주요 컨트롤 visible | |
| 2 | 조회 버튼 클릭 | "조회" 버튼 | PASS/FAIL | 5초 내 에러 없음, 데이터 행 변화 | |
| N | ... | ... | ... | ... | |

## 콘솔 에러
- [에러 목록 또는 "없음"]

## 네트워크 오류 (4xx/5xx)
- [목록 또는 "없음"]

## 스크린샷
- [저장된 스크린샷 경로 목록]
```

결과 파일 생성 후 경로를 출력한다:
```
결과 파일 생성 완료: playwright-results/{TOBE_ID}_pltest.md
```

---

## 제약사항 (필수)

- **저장/삭제/수정** 동작은 절대 실행하지 않는다
- **tracker 미등록 ID**는 `tobe`/`asis` 시스템을 명시해야 실행한다. 미명시 시 중단한다.
- 로그인 실패 시 즉시 중단한다
- ASIS 메뉴 검색 입력은 반드시 **DOM 이벤트 방식**(`dispatchEvent`)으로 처리한다
- TOBE는 반드시 **원스탑 → 메뉴검색** 경로로 접근한다 (직접 URL 입력 불가)
