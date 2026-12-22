# Step 7 — Playwright 기능 검증 (오케스트레이터 직접 실행)

> **실행 조건**: `EXEC_PLAYWRIGHT = true`인 경우 실행한다. SUBPAGE 무관.  
> **❌ 건너뜀 금지**: `curl` 첫 실패 즉시 건너뜀 처리 금지. 반드시 `0-0)` 서버 재시작을 먼저 실행한 후, 90초 타임아웃이 발생했을 때만 건너뜀 처리한다.

> `STEP7_SERVER_RESTART_ENABLED`와 `STEP7_PLAYWRIGHT_ENABLED`는 독립적으로 동작한다.  
> 서버 재시작만 끄거나, Playwright 검증만 끄거나, 둘 다 끌 수 있다.

**0-0-A) 서버 재시작 여부 확인**

Step 0에서 결정된 `EXEC_SERVER_RESTART` 값을 확인한다.

- `true` → `0-0-B)`, `0-0)` 순서대로 실행
- `false` → 서버 재시작 전체 건너뜀. 아래 안내 출력 후 `0-1)` Playwright 검증 여부 확인으로 진행:

```
⏭️  서버 재시작 건너뜀 (STEP7_SERVER_RESTART_ENABLED = false)
    현재 실행 중인 서버 상태로 Playwright 검증을 진행합니다.
```

---

**0-0-B) 백엔드 API 서버 재시작 확인**

> 빌드가 성공했더라도 실행 중인 .NET 프로세스는 새 DLL을 자동 로드하지 않는다.
> config.md에 `BACKEND_API_PORT`가 설정된 경우 해당 포트 프로세스를 재시작한다.
> 설정이 없으면 이 단계를 건너뛴다.

```bash
# BACKEND_API_PORT가 config.md에 설정된 경우에만 실행
# 예: BACKEND_API_PORT=5000
MSYS_NO_PATHCONV=1 powershell -Command "
  \$port = {BACKEND_API_PORT};
  if (\$port) {
    \$proc = Get-NetTCPConnection -LocalPort \$port -ErrorAction SilentlyContinue | Select-Object -First 1;
    if (\$proc) { Stop-Process -Id \$proc.OwningProcess -Force -ErrorAction SilentlyContinue; Write-Host 'Backend process stopped on port' \$port }
    else { Write-Host 'No backend process found on port' \$port }
  }
"
```

> ⚠️ 백엔드 재시작은 자동화가 어려운 환경(IIS, 서비스 등)에서는 수동으로 처리한다.  
> 재시작 후 API 응답을 기다릴 필요 없음 — Playwright 검증 시 API 실패는 자동으로 기록된다.

**0-0) 백엔드 + 프론트엔드 서버 재시작 (Bash — `EXEC_SERVER_RESTART=true`인 경우만 실행)**

> 새 Controller(.cs)가 추가된 경우 백엔드 서버를 재시작해야 새 엔드포인트가 인식된다.  
> 새 TSX 파일이 추가된 경우 프론트엔드 서버를 재시작해야 페이지 로더가 인식한다.  
> 백엔드 미재시작 시 새 Controller → **405**, SP 오류 → **500** (KI-007, KI-008 참조)

**백엔드 서버(38091) 재시작:**
```bash
# 1. 38091 포트 프로세스 종료
BACKEND_PID=$(MSYS_NO_PATHCONV=1 powershell -Command "(Get-NetTCPConnection -LocalPort 38091 -ErrorAction SilentlyContinue).OwningProcess | Select-Object -First 1" 2>/dev/null | tr -d ' \r\n')
if [ -n "$BACKEND_PID" ] && [ "$BACKEND_PID" != "" ]; then
  MSYS_NO_PATHCONV=1 powershell -Command "Stop-Process -Id $BACKEND_PID -Force -ErrorAction SilentlyContinue"
  sleep 2
fi

# 2. 백엔드 재시작
cd "{TOBE_ROOT}/90.Web/acme.app.web" && MSYS_NO_PATHCONV=1 cmd /c "start /B dotnet run > /tmp/backend-server.log 2>&1"

# 3. 응답 대기 (최대 120초)
ELAPSED=0
until curl -s http://localhost:38091/napp/api/auth/isLogin > /dev/null 2>&1; do
  sleep 5; ELAPSED=$((ELAPSED+5))
  [ $ELAPSED -ge 120 ] && echo "⚠️ 백엔드 시작 타임아웃" && break
done
echo "백엔드 준비: ${ELAPSED}초 소요"
```
>
> FRONTEND_CLIENT_ROOT = `{TOBE_ROOT}\80.Client\acme.app.client`  
> (예: TOBE_ROOT가 `C:\AIWorkSpaces\Acme\LegacySolution2026\LegacySolution2026` 이면  
> FRONTEND_CLIENT_ROOT = `C:\AIWorkSpaces\Acme\LegacySolution2026\LegacySolution2026\80.Client\acme.app.client`)
>
> 권장: `config.md`에 `FRONTEND_CLIENT_ROOT` 변수를 별도 추가해두면 Step 0에서 직접 읽을 수 있다.

```bash
# 1. 5370 포트 기존 프로세스 종료 (Windows)
MSYS_NO_PATHCONV=1 powershell -Command "Stop-Process -Id (Get-NetTCPConnection -LocalPort 5370 -ErrorAction SilentlyContinue).OwningProcess -Force -ErrorAction SilentlyContinue; Start-Sleep 2"

# 2. 프론트엔드 클라이언트 루트에서 pnpm run start 백그라운드 실행
cd "{FRONTEND_CLIENT_ROOT}" && MSYS_NO_PATHCONV=1 cmd /c "start /B pnpm run start > /tmp/frontend-server.log 2>&1"

# 3. 서버 응답 대기 (최대 90초)
ELAPSED=0
until curl -s http://localhost:5370/napp/ > /dev/null 2>&1; do
  sleep 5; ELAPSED=$((ELAPSED+5))
  [ $ELAPSED -ge 90 ] && echo "⚠️ 서버 시작 타임아웃 — Playwright 검증 건너뜀" && break
done
echo "서버 준비: ${ELAPSED}초 소요"
```

- 서버 재시작 실패(90초 타임아웃) → Playwright 검증 건너뜀, 결과 로그에 기록 후 최종 요약으로 진행
- 서버 재시작 성공 → 아래 Playwright 검증 진행

**0-1) Playwright 검증 실행 여부 확인**

Step 0에서 결정된 `EXEC_PLAYWRIGHT` 값을 확인한다.

- `true` → 아래 단계 진행
- `false` → 아래 안내를 출력하고 최종 요약으로 건너뜀:

```
⏭️  Playwright 검증 건너뜀 (STEP7_PLAYWRIGHT_ENABLED = false)
    검증이 비활성화되어 있습니다. config.md에서 활성화할 수 있습니다.
```

로그에 다음을 기록한다 (Edit tool):
```markdown
## Playwright 검증 결과
- 검증 일시: —
- 결과: ⏭️ 건너뜀 (STEP7_PLAYWRIGHT_ENABLED = false)
```

마이그레이션 시간 섹션도 업데이트한다:
```
- Playwright 검증 완료 일시: (Step 7에서 기록)  →  - Playwright 검증 완료 일시: 건너뜀
- 최종 완료 일시: (Step 7 완료 후 기록)  →  - 최종 완료 일시: {현재시각}
```

---

**0) Playwright 도구 사전 로드 (ToolSearch)**

Playwright MCP 도구는 deferred이므로 사용 전 반드시 스키마를 로드한다:

```
ToolSearch: query="select:mcp__playwright__browser_navigate,mcp__playwright__browser_take_screenshot,mcp__playwright__browser_console_messages,mcp__playwright__browser_network_requests,mcp__playwright__browser_snapshot,mcp__playwright__browser_fill,mcp__playwright__browser_click,mcp__playwright__browser_wait_for", max_results=8
```

**1) 서버 접속 확인**

> ⚠️ 이 단계는 반드시 `0-0)` 서버 재시작 이후에 실행한다.  
> `0-0)`을 건너뛰고 이 단계에서 "연결 실패 → 건너뜀" 처리하는 것은 **금지**다.

`mcp__playwright__browser_navigate` 로 `http://localhost:5370/napp/` 접속을 시도한다.
- 정상 응답 → 검증 진행
- 연결 실패(오류 발생) → `0-0)` 서버 재시작을 실행했는지 확인한다.
  - 실행했고 90초 타임아웃이 발생한 경우에만 아래 안내 출력 후 **최종 요약으로 건너뜀**:

  ```
  ⚠️  Playwright 검증 건너뜀 (서버 재시작 90초 타임아웃)
      검증이 필요하면 서버 시작 후 /playwright-tobe-test {TOBE_ID} 를 실행하세요.
  ```
  - `0-0)`을 아직 실행하지 않은 경우 → **반드시 `0-0)`으로 돌아가 서버를 재시작한다.**

**2) 재로그인 + 페이지 접근** (`.claude/playwright-tobe.md` 절차 준수)

Step 6에서 프로그램 등록이 완료된 경우 → 로그아웃 후 재로그인 필요 (세션 갱신)
```
browser_click: button "로그아웃"
browser_fill: textbox "userId" → "yaint"
browser_fill: textbox "Password" → "1"
browser_click: textbox "Password" → press Enter
browser_click: searchbox "Search" → type "{TOBE_ID}"
browser_click: button "메뉴검색"
browser_click: listitem (has_text="{TOBE_ID}")
browser_wait_for: 2000ms
```

**3) 검증 항목**

아래 항목을 순서대로 확인한다. 실패해도 검증을 중단하지 않고 모든 항목을 완료한다.

| # | 항목 | 방법 | 실패 조건 |
|---|------|------|-----------|
| 1 | 페이지 렌더링 | `browser_snapshot` | 빈 화면 또는 에러 페이지 |
| 2 | 콘솔 에러 | `browser_console_messages` | `error` 레벨 메시지 (무시 목록 제외) |
| 3 | 조회 버튼 클릭 | `browser_click` → `browser_wait_for(2000)` | 버튼 없거나 클릭 후 오류 |
| 4 | API 응답 | `browser_network_requests` | 4xx / 5xx 응답 코드 (단, 로그인·메뉴 요청 제외) |
| 5 | 스크린샷 | `browser_take_screenshot` | — (항상 저장) |

**콘솔 무시 목록** (알려진 개발환경 경고 — 실패로 처리하지 않음):
- `W0019 - DevExtreme: Unable to Locate a Valid License Key`
- `production build of Inferno in development mode`

**스크린샷 저장 경로:**
```
playwright-results/MIGRATE/{TOBE_ID}-verify.png
```

**3.5) Playwright 검증 완료 시각 캡처 (Bash)**
```bash
date "+%Y-%m-%d %H:%M"
```
→ 출력값을 `PW_END_TIME`으로 기억한다. 소요 시간 계산: `START_TIME`과의 차이를 분 단위로 계산해 `TOTAL_ELAPSED`로 기억한다.

**4) 결과 기록 (Edit tool)**

마이그레이션 로그(`{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md`) 에 아래 섹션을 추가한다:

```markdown
## Playwright 검증 결과
- 검증 일시: {PW_END_TIME}
- 페이지 렌더링: ✅ 정상 / ❌ (사유)
- 콘솔 에러: 없음 / ⚠️ {에러 목록}
- 조회 버튼: ✅ 정상 / ❌ (사유) / ⏭️ 버튼 없음
- API 응답: ✅ 정상 / ❌ {오류 응답 목록}
- 스크린샷: playwright-results/MIGRATE/{TOBE_ID}-verify.png
```

**4.5) 마이그레이션 시간 최종 업데이트 (Edit tool)**

`{LOGS_ROOT}/{TOBE_ID}_MIGRATE_LOG.md`에서 아래 세 줄을 찾아 업데이트한다:
```
- Playwright 검증 완료 일시: (Step 7에서 기록)  →  - Playwright 검증 완료 일시: {PW_END_TIME}
- 최종 완료 일시: (Step 7 완료 후 기록)  →  - 최종 완료 일시: {PW_END_TIME}
- 소요 시간: (최종 완료 일시 − 시작 일시)  →  - 소요 시간: {TOTAL_ELAPSED}분
```

**5) tracker Playwright 컬럼 갱신 (Bash + sqlite3)**

```bash
# PW_RESULT: '✅' / '❌'
sqlite3 "{WORKSPACE_ROOT}/state/migration.db" \
  "UPDATE tracker SET playwright = '${PW_RESULT}' WHERE tobe_id = '{TOBE_ID}';"
```

- 검증 성공: `playwright = '✅'`
- 검증 실패: `playwright = '❌'`
- 건너뜀(`EXEC_PLAYWRIGHT=false` 또는 타임아웃): UPDATE 실행 안 함 — Step 4.5의 `⏭` 유지

**6) Markdown view 일괄 재생성 (마이그레이션 워크플로 종료 직전)**

Step 4.5/5/6/7이 SQL UPDATE로 누적한 결과를 사람이 읽는 `progress-tracker.md` 와 기타 view 에 반영한다:

```bash
bash "{WORKSPACE_ROOT}/tools/db-render-views.sh" --in-place
```

- `specs/progress-tracker.md` ← `tracker` 테이블
- `.claude/commands/migrate-asis/refs/column-naming-map.md` ← `column_map`
- `.claude/commands/migrate-asis/refs/popup-registry.md` ← `popup_registry` + `popup_asis_mapping` + `view_templates`
- `.claude/commands/migrate-asis/refs/known-issues.md` ← `known_issues`

**7) DB dump 갱신 (git 추적용)**

```bash
bash "{WORKSPACE_ROOT}/tools/db-dump.sh"
```

→ `state/migration.dump.sql` 갱신. 다음 commit 에 함께 stage.

> ⚠️ view 재생성·dump 갱신은 워크플로 종료 직전 1회만 실행 (매 단계 호출 금지).
> `EXEC_PLAYWRIGHT=false`이면 5)는 건너뛰되, **6)/7)은 그대로 실행** — Step 4~6 의 UPDATE 결과를 view·dump 에 반영해야 한다.
