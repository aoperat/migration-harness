# Playwright TOBE 테스트 지침

Playwright로 TOBE 시스템을 테스트할 때 반드시 이 지침을 따른다.

---

## 접속 정보

| 항목 | 값 |
|------|-----|
| URL | `http://localhost:5370/napp/` |
| 계정 | `yaint` |
| 비밀번호 | `1` |

---

## 페이지 접근 절차 (검증된 실제 흐름)

### STEP 1. 서버 확인
`http://localhost:5370/napp/` 접속 → 로그인 화면 노출 확인

### STEP 2. 로그인
- `textbox "userId"` → `yaint` 입력
- `textbox "Password"` → `1` 입력 후 Enter (또는 로그인 버튼 클릭)
- 로그인 성공 시 홈 대시보드로 이동

### STEP 3. 원스탑 클릭
- 상단 `menuitem "원스탑"` 클릭
- 상단 네비게이션 왼쪽에 검색창 노출됨

### STEP 4. 메뉴 검색
- `searchbox "Search"` 에 **TOBE ID** 또는 **메뉴명** 입력
- `button "메뉴검색"` 클릭
- 검색창 아래에 **드롭다운 팝업**으로 결과 표시됨
  - 형식: `{모듈} > {중분류} > {소분류} > {메뉴명} [{TOBE_ID}]`

### STEP 5. 검색 결과 클릭
- 드롭다운에서 원하는 `listitem` 클릭
- 콘텐츠 영역에 새 탭으로 해당 페이지 열림

---

## Playwright 구현 패턴 (검증된 코드)

```python
# 1. 로그인
page.goto("http://localhost:5370/napp/")
page.get_by_role("textbox", name="userId").fill("yaint")
page.get_by_role("textbox", name="Password").fill("1")
page.get_by_role("textbox", name="Password").press("Enter")

# 2. 원스탑 클릭
page.get_by_role("menuitem", name="원스탑", exact=True).click()

# 3. 메뉴 검색
page.get_by_role("searchbox", name="Search").fill("VJA006")  # TOBE ID 입력
page.get_by_role("button", name="메뉴검색").click()

# 4. 검색 결과 클릭 (드롭다운 팝업)
page.get_by_role("listitem").filter(has_text="VJA006").click()

# 5. 페이지 로드 대기
page.wait_for_timeout(2000)
```

---

## 스크린샷 저장 경로

`browser_take_screenshot` 호출 시 반드시 아래 경로 규칙을 사용한다:

```
filename: "playwright-results/TOBE/{TOBE_ID}-{단계}.png"
```

예시:
- `playwright-results/TOBE/vja006-page.png`
- `playwright-results/TOBE/vja006-final.png`

> `playwright-results/` 는 `.gitignore` 처리되어 있어 커밋되지 않는다.

---

## 주의사항

- 로컬 개발 서버(`localhost:5370`)가 실행 중이어야 한다.
- SPA 라우팅 방식 — 직접 URL 입력은 동작하지 않음. 반드시 메뉴 검색을 통해 접근.
- 메뉴 검색은 TOBE ID(예: VJA006) 또는 한글 메뉴명 둘 다 지원한다.
- 검색 결과는 `searchbox` 아래 `list` → `listitem` 형태로 렌더링된다.
- 엑셀 버튼 클릭 시 `confirm` 다이얼로그 발생 → `browser_handle_dialog`로 처리.

---

## 알려진 경고 (무시 가능)

| 경고 | 원인 | 조치 |
|------|------|------|
| `W0019 - DevExtreme: Unable to Locate a Valid License Key` | 개발 라이선스 미등록 | 개발환경 특성, 무시 |
| `production build of Inferno in development mode` | 빌드 설정 | 개발환경 특성, 무시 |
