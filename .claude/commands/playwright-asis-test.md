# ASIS Playwright 테스트

ASIS 시스템의 특정 페이지를 Playwright로 테스트한다.
접속 정보 및 네비게이션 상세는 `.claude/playwright-asis.md` 참조.

## 입력
$ARGUMENTS — ASIS_ID 또는 메뉴명과 경로 힌트 (예: `KAL10P`, `KAL10P 연구비현황(총괄)`)

---

## 테스트 절차

### STEP 1: 서버 접속 확인
- `http://<APP_HOST>:8081/gapp/alchk.aspx` navigate
- `textbox "APP-ID"` 노출 여부 확인
- 실패 시: 네트워크/서버 상태 확인 후 중단

### STEP 2: 로그인
- `textbox "APP-ID"` → `yaint`
- `textbox "Password"` → `1` + Enter
- `Home.aspx` 로 이동 확인

### STEP 3: 페이지 접근 (메뉴 검색 — DOM 이벤트 방식)
1. `input[placeholder="메뉴검색"]` 에 `$ARGUMENTS`의 ASIS ID 입력
   ```js
   // React 제어 입력이 아니므로 DOM 이벤트 직접 디스패치
   input.value = 'KAL10P';
   input.dispatchEvent(new Event('input', {bubbles:true}));
   input.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', keyCode:13, bubbles:true}));
   ```
2. 1초 대기 → 드롭다운 테이블 팝업 확인
   - 컬럼: 경로명 | 메뉴명
3. 원하는 경로의 `TR` 클릭
   ```js
   const tr = Array.from(document.querySelectorAll('tr'))
       .find(e => e.offsetParent && e.textContent.includes('ASIS_ID')
             && e.textContent.includes('메뉴명 힌트'));
   tr.click();
   ```
4. 2초 대기 → 콘텐츠 영역에 페이지 열림 확인

> **주의**: `page.fill()` 또는 `browser_type` 사용 불가 — 반드시 `browser_evaluate`로 DOM 이벤트 직접 디스패치.

### STEP 4: 페이지 테스트

#### 4-1. 렌더링 확인
- `browser_snapshot` — 페이지 제목, 컨트롤 구조 확인
- `browser_take_screenshot` (fullPage) — `playwright-results/ASIS/{ASIS_ID}-final.png` 로 저장

#### 4-2. 초기 컨트롤 상태
- 날짜 컨트롤 기본값 확인
- 라디오/드롭다운 기본 선택값 확인
- 버튼 존재 여부 확인 (엑셀, 조회 등)

#### 4-3. 버튼 동작 확인
- **엑셀 버튼**: 클릭 → confirm 다이얼로그 확인 → 취소
- **조회 버튼**: 클릭 → 그리드/결과 로드 확인
- **저장/삭제 버튼**: 클릭 금지 (데이터 변경 방지)

#### 4-4. 콘솔/네트워크 확인
- `browser_console_messages(level="error")` — JS 에러 확인
- `browser_network_requests(filter="/api/")` — 4xx/5xx 오류 확인

### STEP 5: TOBE 연계 비교 (선택)

ASIS 테스트 후 TOBE 동일 화면과 비교:
1. TOBE 로그인 (`localhost:5370/napp/`)
2. 원스탑 → 메뉴검색 → TOBE ID 입력 → 결과 클릭
3. 양쪽 화면 스크린샷 비교

| 비교 항목 | ASIS | TOBE |
|-----------|------|------|
| 컨트롤 구성 | - | - |
| 버튼 종류 | - | - |
| 초기값 | - | - |

### STEP 6: 결과 보고

```
## {ASIS_ID} ASIS 테스트 결과

### ✅ 성공
- 서버 접속 및 로그인 성공
- 메뉴 검색으로 페이지 접근 성공 (경로: {경로명})
- 페이지 렌더링 정상
- 초기 컨트롤 상태 정상
- 버튼 동작 확인

### ❌ 실패 / ⚠️ 이슈
- [항목]: [내용]

### TOBE 대비 차이점
- [항목]: ASIS [값] → TOBE [값]

### 스크린샷
- asis-{ID}.png
```
