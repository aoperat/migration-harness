# Playwright ASIS 테스트 지침

Playwright로 ASIS 시스템을 테스트할 때 반드시 이 지침을 따른다.

---

## 접속 정보

| 항목 | 값 |
|------|-----|
| 로그인 URL | `http://<APP_HOST>:8081/gapp/alchk.aspx` |
| 홈 URL | `http://<APP_HOST>:8081/gapp/Home.aspx` |
| 계정 | `yaint` |
| 비밀번호 | `1` |

---

## 페이지 접근 절차 (검증된 실제 흐름)

### STEP 1. 로그인 페이지 접속
`http://<APP_HOST>:8081/gapp/alchk.aspx` 접속
- 로그인 폼: `textbox "APP-ID"`, `textbox "Password"`, `button "LOGIN"`

### STEP 2. 로그인
- `textbox "APP-ID"` → `yaint`
- `textbox "Password"` → `1` 입력 후 Enter
- `Home.aspx` 로 자동 이동

### STEP 3. 메뉴 검색
- 좌측 사이드바 `input[placeholder="메뉴검색"]` 에 **ASIS 프로그램 ID** 또는 **메뉴명** 입력
- React 제어 입력이 아닌 DOM 이벤트 방식 필요:
  ```js
  input.value = 'KAL10P';
  input.dispatchEvent(new Event('input', {bubbles:true}));
  input.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', keyCode:13, bubbles:true}));
  ```
- 입력 후 드롭다운 테이블 팝업 표시:
  - 컬럼: **경로명** | **메뉴명**
  - 형식: `{모듈} > {중분류} > {소분류} | {메뉴명} [{ASIS_ID}]`

### STEP 4. 검색 결과 클릭
- 드롭다운 `TR` 요소 클릭 (`cursor: pointer`)
- 클릭 후 콘텐츠 영역에 해당 페이지 오픈
- 2초 대기 후 렌더링 확인

---

## Playwright 구현 패턴 (검증된 코드)

```python
# 1. 로그인
page.goto("http://<APP_HOST>:8081/gapp/alchk.aspx")
page.get_by_role("textbox", name="APP-ID").fill("yaint")
page.get_by_role("textbox", name="Password").fill("1")
page.get_by_role("textbox", name="Password").press("Enter")
page.wait_for_url("**/Home.aspx")

# 2. 메뉴 검색 (DOM 이벤트 방식 필수)
page.evaluate("""
    const input = Array.from(document.querySelectorAll('input'))
        .find(e => e.placeholder === '메뉴검색' && e.offsetParent);
    input.value = 'KAL10P';
    input.dispatchEvent(new Event('input', {bubbles:true}));
    input.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', keyCode:13, bubbles:true}));
    input.dispatchEvent(new KeyboardEvent('keyup', {key:'Enter', keyCode:13, bubbles:true}));
""")
page.wait_for_timeout(1000)

# 3. 검색 결과 클릭
page.evaluate("""
    const tr = Array.from(document.querySelectorAll('tr'))
        .find(e => e.offsetParent && e.textContent.includes('KAL10P')
              && e.textContent.includes('연구비현황(총괄)'));
    if(tr) tr.click();
""")
page.wait_for_timeout(2000)
```

---

## TOBE와 연계 테스트 흐름

ASIS → TOBE 비교 테스트 시:

| 구분 | ASIS | TOBE |
|------|------|------|
| URL | `<APP_HOST>:8081/gapp/alchk.aspx` | `localhost:5370/napp/` |
| 계정 | yaint / 1 | yaint / 1 |
| 검색 input | `placeholder="메뉴검색"` (DOM 이벤트) | `role="searchbox"` + 버튼 클릭 |
| 결과 클릭 | `TR` 행 클릭 | `listitem` 클릭 |
| ID 체계 | ASIS ID (예: KAL10P) | TOBE ID (예: VJA006) |

---

## 스크린샷 저장 경로

`browser_take_screenshot` 호출 시 반드시 아래 경로 규칙을 사용한다:

```
filename: "playwright-results/ASIS/{ASIS_ID}-{단계}.png"
```

예시:
- `playwright-results/ASIS/kal10p-page.png`
- `playwright-results/ASIS/kal10p-final.png`

> `playwright-results/` 는 `.gitignore` 처리되어 있어 커밋되지 않는다.

---

## 주의사항

- 외부 서버(`<APP_HOST>:8081`) 접속 — 네트워크 연결 필수
- 메뉴 검색 입력은 React 방식이 아닌 DOM 이벤트 직접 디스패치 필요
- 검색 결과 TR은 `style.cursor: pointer`가 아닌 querySelector로 찾을 것
- 동일 ASIS ID가 여러 경로에 등록될 수 있음 — 경로명으로 구분
