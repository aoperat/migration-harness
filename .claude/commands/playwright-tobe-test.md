# TOBE Playwright 테스트

TOBE 시스템의 특정 페이지를 Playwright로 테스트한다.
접속 정보 및 네비게이션 상세는 `.claude/playwright-tobe.md` 참조.

## 입력
$ARGUMENTS — TOBE_ID 또는 메뉴명 (예: `VJA006`, `연구비현황`)

---

## 테스트 절차

### STEP 1: 서버 기동 확인
- `http://localhost:5370/napp/` navigate
- 로그인 화면(`textbox "userId"`) 노출 여부 확인
- 실패 시: 사용자에게 서버 기동 요청 후 중단

### STEP 2: 로그인
- `textbox "userId"` → `yaint`
- `textbox "Password"` → `1` + Enter
- 홈 대시보드 로드 확인

### STEP 3: 페이지 접근 (메뉴 검색 경유 — SPA 필수 절차)
1. `menuitem "원스탑"` 클릭 → 상단 검색창 노출 확인
2. `searchbox "Search"` → `$ARGUMENTS` 입력
3. `button "메뉴검색"` 클릭
4. 검색창 아래 드롭다운 팝업에서 `listitem` 확인
   - 형식: `{모듈} > {중분류} > {소분류} > {메뉴명} [{TOBE_ID}]`
5. 해당 `listitem` 클릭 → 콘텐츠 영역에 탭으로 열림
6. 2초 대기 후 페이지 렌더링 확인

> **주의**: 직접 URL 입력(`/ecff/corp/vja006`)은 SPA 특성상 동작하지 않음.
> 반드시 원스탑 → 메뉴 검색 → 결과 클릭 경로를 사용할 것.

### STEP 4: 페이지 테스트

#### 4-1. 렌더링 확인
- `browser_snapshot` — 페이지 제목(h2), breadcrumb, 컨트롤 구조 확인
- `browser_take_screenshot` (fullPage) — `playwright-results/TOBE/{TOBE_ID}-final.png` 로 저장

#### 4-2. 초기 컨트롤 상태
- 날짜 컨트롤 기본값 확인 (회계연도: `YYYY.01.01` ~ `YYYY.12.31`)
- 라디오/드롭다운 기본 선택값 확인
- 필수 버튼 존재 여부 확인 (엑셀, 조회 등 SPEC 기준)

#### 4-3. 버튼 동작 확인
- **엑셀 버튼**: 클릭 → `confirm` 다이얼로그 발생 확인 → `browser_handle_dialog(accept=false)` 취소
- **조회 버튼** (있는 경우): 클릭 → 네트워크 요청 발생 확인
- **저장/삭제 버튼**: 클릭 금지 (데이터 변경 방지)

#### 4-4. 콘솔 에러 확인
- `browser_console_messages(level="warning")` — 에러 0건 확인
- 허용 경고: DevExtreme 라이선스, Inferno production build (개발환경 특성)

#### 4-5. 네트워크 확인
- `browser_network_requests(filter="/api/")` — 4xx/5xx 오류 없음 확인

### STEP 5: 결과 보고

```
## VJA006 테스트 결과

### ✅ 성공
- 서버 접속 확인
- 로그인 성공 (yaint)
- 메뉴 검색으로 페이지 접근 성공
- 페이지 렌더링 정상 (콘솔 에러 0건)
- 날짜 기본값 정상: YYYY.01.01 ~ YYYY.12.31
- 라디오 기본값: [값] checked 확인
- 엑셀 버튼 → confirm 다이얼로그 정상 발생 (코드: [코드])
- API 요청 전체 200 OK

### ❌ 실패 / ⚠️ 이슈
- [항목]: [내용]

### SPEC 대비 차이점
- [SPEC 예상값] vs [실제값]

### 스크린샷
- vja006-final.png
```
